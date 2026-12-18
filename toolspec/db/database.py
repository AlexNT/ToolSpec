"""Підключення до бази даних і виконання запитів.

Це єдине місце, яке знає, з яким драйвером працює програма. Репозиторії
пишуть SQL з плейсхолдером `?` і стандартним синтаксисом, спільним для
SQLite і PostgreSQL (INSERT ... RETURNING id, CHECK, FOREIGN KEY).
Під PostgreSQL плейсхолдери замінюються на `%s`, бо так їх чекає psycopg.

PostgreSQL перевірено на Neon (PostgreSQL 18, безкоштовний план). Особливості
хмарної бази, під які тут є код:
- Neon присипляє сервер після 5 хвилин простою і рве з'єднання. Тому
  запит поза транзакцією, що впав на розірваному з'єднанні, повторюється
  один раз після перепідключення (_run).
- Перше з'єднання після сну триває кілька секунд, звідси connect_timeout.
- Пул з'єднань Neon (адреса з -pooler) працює в режимі транзакцій, де
  підготовлені запити psycopg ламаються, тому prepare_threshold=None.
"""

from __future__ import annotations

import re
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Callable, Iterator, Sequence

SQLITE = "sqlite"
POSTGRES = "postgresql"

# Скільки секунд чекати з'єднання з PostgreSQL. Neon після сну піднімає
# сервер 1-5 секунд, із запасом на повільну мережу виходить 20.
PG_CONNECT_TIMEOUT = 20

# Знак питання поза лапками. Рядкових літералів з `?` у нашому SQL немає,
# тому простої заміни досить; складний парсер тут був би зайвим.
_PLACEHOLDER = re.compile(r"\?")


class DatabaseError(Exception):
    """Базу не вдалось відкрити: немає з'єднання, неправильний рядок, немає драйвера.

    Інтерфейс показує текст цієї помилки людині, тому в ньому не має бути
    рядка підключення з паролем.
    """


def is_unique_violation(exc: BaseException) -> bool:
    """Чи помилка драйвера означає порушення UNIQUE (SQLite або PostgreSQL)."""
    if isinstance(exc, sqlite3.IntegrityError):
        return "UNIQUE" in str(exc)
    # SQLSTATE 23505 unique_violation; атрибут є в помилок psycopg.
    return getattr(exc, "sqlstate", None) == "23505"


def is_postgres_url(url: str) -> bool:
    return url.startswith(("postgresql://", "postgres://"))


def mask_url(url: str) -> str:
    """Рядок підключення без пароля, щоб його можна було показати чи записати в лог."""
    return re.sub(r"(://[^:/@]+):[^@]*@", r"\1:***@", url)


class Database:
    """Обгортка над DB-API з'єднанням.

    Рядки результату повертаються як dict (ім'я колонки -> значення), щоб
    репозиторії не залежали від порядку колонок і від типу рядка драйвера.

    search_path: лише для PostgreSQL, схема, в якій живуть таблиці. Тести
    дають кожному тесту окрему схему, щоб не заважати один одному.
    """

    def __init__(self, url: str, search_path: str | None = None):
        self.url = url
        self.search_path = search_path
        if url.startswith("sqlite:///"):
            self.dialect = SQLITE
            self._conn = self._connect_sqlite(url[len("sqlite:///"):])
        elif is_postgres_url(url):
            self.dialect = POSTGRES
            self._conn = self._connect_postgres()
        else:
            raise DatabaseError(f"Непідтримуваний рядок підключення: {mask_url(url)}")
        # Скільки рівнів transaction() зараз відкрито: commit робимо лише
        # на зовнішньому, щоб сервіс міг загорнути кілька операцій в одну.
        self._tx_depth = 0

    @staticmethod
    def _connect_sqlite(path: str) -> sqlite3.Connection:
        if path != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(path)
        # У SQLite зовнішні ключі за замовчуванням вимкнені для сумісності
        # зі старими базами; без цього ON DELETE CASCADE не спрацює.
        conn.execute("PRAGMA foreign_keys = ON")
        # Вбудований LOWER у SQLite знижує регістр лише ASCII, «Плита» лишилась
        # би «Плита». Підміна на str.lower дає ту саму поведінку, що LOWER у
        # PostgreSQL, і SQL у репозиторіях не треба писати під кожну базу.
        conn.create_function(
            "LOWER", 1, lambda s: s.lower() if isinstance(s, str) else s,
            deterministic=True,
        )
        return conn

    def _connect_postgres(self):
        try:
            # Імпорт тут, щоб для роботи з SQLite psycopg не був потрібен.
            import psycopg  # type: ignore[import-not-found]
        except ImportError as exc:
            raise DatabaseError(
                "Для PostgreSQL потрібен пакет psycopg: python -m pip install \"psycopg[binary]\""
            ) from exc
        try:
            conn = psycopg.connect(
                self.url,
                connect_timeout=PG_CONNECT_TIMEOUT,
                application_name="ToolSpec",
                prepare_threshold=None,
            )
        except psycopg.Error as exc:
            # Текст помилки libpq рядка підключення не містить, лише хост.
            raise DatabaseError(f"Не вдалось під'єднатись до PostgreSQL: {exc}") from exc
        if self.search_path:
            # Через SET, а не параметр options у рядку: пул Neon options не приймає.
            conn.execute(f'SET search_path TO "{self.search_path}"')
            conn.commit()
        return conn

    def _sql(self, sql: str) -> str:
        if self.dialect == POSTGRES:
            # psycopg вважає % початком плейсхолдера, тож буквальний % подвоюємо.
            return _PLACEHOLDER.sub("%s", sql.replace("%", "%%"))
        return sql

    def _rows(self, cursor) -> list[dict[str, Any]]:
        if cursor.description is None:
            return []
        names = [col[0] for col in cursor.description]
        return [dict(zip(names, row)) for row in cursor.fetchall()]

    def _is_disconnect(self, exc: Exception) -> bool:
        """Чи помилка означає розірване з'єднання (сон Neon, обрив мережі)."""
        if self.dialect != POSTGRES:
            return False
        import psycopg  # type: ignore[import-not-found]

        return isinstance(exc, psycopg.OperationalError) and (
            self._conn.closed or self._conn.broken
        )

    def _run(self, action: Callable[[Any], Any]) -> Any:
        """Виконує action(cursor), при розірваному з'єднанні один раз перепідключається.

        Повтор лише поза transaction(): усередині транзакції частина змін
        уже пропала разом зі з'єднанням, і мовчки продовжувати не можна.
        Ризик подвійного запису мінімальний: з'єднання, яке Neon закрив під
        час сну, падає вже на відправленні запиту, до його виконання.
        """
        try:
            return action(self._conn.cursor())
        except Exception as exc:
            if self._tx_depth or not self._is_disconnect(exc):
                raise
        self._conn = self._connect_postgres()
        return action(self._conn.cursor())

    def execute(self, sql: str, params: Sequence[Any] = ()) -> None:
        """Виконує запит без результату (UPDATE, DELETE, DDL)."""
        self._run(lambda cur: cur.execute(self._sql(sql), tuple(params)))
        self._autocommit()

    def insert(self, sql: str, params: Sequence[Any] = ()) -> int:
        """Виконує INSERT ... RETURNING id і повертає новий id."""
        def action(cur):
            cur.execute(self._sql(sql), tuple(params))
            # fetchall, а не fetchone: у SQLite запит з RETURNING вважається
            # незавершеним, поки не прочитані всі рядки, і commit тоді падає.
            return cur.fetchall()[0][0]

        new_id = self._run(action)
        self._autocommit()
        return int(new_id)

    def query_all(self, sql: str, params: Sequence[Any] = ()) -> list[dict[str, Any]]:
        def action(cur):
            cur.execute(self._sql(sql), tuple(params))
            return self._rows(cur)

        rows = self._run(action)
        if self.dialect == POSTGRES:
            # psycopg відкриває транзакцію і на SELECT. Без commit з'єднання
            # висіло б «idle in transaction», а це тримає блокування схеми і
            # не дає іншим клієнтам виконати міграцію.
            self._autocommit()
        return rows

    def table_exists(self, table: str) -> bool:
        """Чи є таблиця в поточній схемі. Без помилки, яка в PostgreSQL зламала б транзакцію."""
        if self.dialect == POSTGRES:
            row = self.query_one(
                "SELECT COUNT(*) AS n FROM information_schema.tables"
                " WHERE table_schema = current_schema() AND table_name = ?", (table,)
            )
        else:
            row = self.query_one(
                "SELECT COUNT(*) AS n FROM sqlite_master WHERE type = 'table' AND name = ?",
                (table,),
            )
        return int(row["n"]) > 0

    def column_names(self, table: str) -> list[str]:
        """Імена колонок таблиці в порядку, в якому їх повертає SELECT *."""
        def action(cur):
            cur.execute(f"SELECT * FROM {table} WHERE 1 = 0")
            cur.fetchall()
            return [col[0] for col in cur.description]

        names = self._run(action)
        if self.dialect == POSTGRES:
            self._autocommit()  # та сама причина, що в query_all
        return names

    def query_one(self, sql: str, params: Sequence[Any] = ()) -> dict[str, Any] | None:
        rows = self.query_all(sql, params)
        return rows[0] if rows else None

    def _autocommit(self) -> None:
        # Поза явною транзакцією кожна зміна фіксується одразу.
        if self._tx_depth == 0:
            self._conn.commit()

    @contextmanager
    def transaction(self) -> Iterator[None]:
        """Групує кілька змін: або фіксуються всі, або жодна."""
        if self.dialect == POSTGRES and self._tx_depth == 0:
            # Усередині транзакції повтору після обриву немає (див. _run),
            # тому з'єднання перевіряється заздалегідь: після сну Neon воно
            # вже мертве, а дізнатись це можна лише запитом.
            self._run(lambda cur: cur.execute("SELECT 1"))
            self._conn.commit()
        self._tx_depth += 1
        try:
            yield
        except BaseException:
            self._tx_depth -= 1
            if self._tx_depth == 0:
                self._conn.rollback()
            raise
        else:
            self._tx_depth -= 1
            if self._tx_depth == 0:
                self._conn.commit()

    def close(self) -> None:
        self._conn.close()
