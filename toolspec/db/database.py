"""Підключення до бази даних і виконання запитів.

Це єдине місце, яке знає, з яким драйвером працює програма. Репозиторії
пишуть SQL з плейсхолдером `?` і стандартним синтаксисом, спільним для
SQLite і PostgreSQL (INSERT ... RETURNING id, CHECK, FOREIGN KEY).
Під PostgreSQL плейсхолдери замінюються на `%s`, бо так їх чекає psycopg.

Гілка PostgreSQL написана заздалегідь для переносу в Cloud SQL, але на
реальному сервері ще не перевірена (перевірити перед переносом).
"""

from __future__ import annotations

import re
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator, Sequence

SQLITE = "sqlite"
POSTGRES = "postgresql"

# Знак питання поза лапками. Рядкових літералів з `?` у нашому SQL немає,
# тому простої заміни досить; складний парсер тут був би зайвим.
_PLACEHOLDER = re.compile(r"\?")


class Database:
    """Обгортка над DB-API з'єднанням.

    Рядки результату повертаються як dict (ім'я колонки -> значення), щоб
    репозиторії не залежали від порядку колонок і від типу рядка драйвера.
    """

    def __init__(self, url: str):
        self.url = url
        if url.startswith("sqlite:///"):
            self.dialect = SQLITE
            self._conn = self._connect_sqlite(url[len("sqlite:///"):])
        elif url.startswith(("postgresql://", "postgres://")):
            self.dialect = POSTGRES
            self._conn = self._connect_postgres(url)
        else:
            raise ValueError(f"Непідтримуваний рядок підключення: {url}")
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

    @staticmethod
    def _connect_postgres(url: str):
        # Імпорт тут, щоб для роботи з SQLite psycopg не був потрібен.
        import psycopg  # type: ignore[import-not-found]

        return psycopg.connect(url)

    def _sql(self, sql: str) -> str:
        if self.dialect == POSTGRES:
            return _PLACEHOLDER.sub("%s", sql)
        return sql

    def _rows(self, cursor) -> list[dict[str, Any]]:
        if cursor.description is None:
            return []
        names = [col[0] for col in cursor.description]
        return [dict(zip(names, row)) for row in cursor.fetchall()]

    def execute(self, sql: str, params: Sequence[Any] = ()) -> None:
        """Виконує запит без результату (UPDATE, DELETE, DDL)."""
        cur = self._conn.cursor()
        cur.execute(self._sql(sql), tuple(params))
        self._autocommit()

    def insert(self, sql: str, params: Sequence[Any] = ()) -> int:
        """Виконує INSERT ... RETURNING id і повертає новий id."""
        cur = self._conn.cursor()
        cur.execute(self._sql(sql), tuple(params))
        # fetchall, а не fetchone: у SQLite запит з RETURNING вважається
        # незавершеним, поки не прочитані всі рядки, і commit тоді падає.
        new_id = cur.fetchall()[0][0]
        self._autocommit()
        return int(new_id)

    def query_all(self, sql: str, params: Sequence[Any] = ()) -> list[dict[str, Any]]:
        cur = self._conn.cursor()
        cur.execute(self._sql(sql), tuple(params))
        return self._rows(cur)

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
