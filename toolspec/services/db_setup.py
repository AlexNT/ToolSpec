"""Налаштування підключення до спільної бази PostgreSQL (Neon).

Цим користується вікно «База даних» (ui/db_settings_dialog.py) ще до входу,
коли AppServices може й не бути: наприклад, база недоступна або рядок ще
не задано. Тому тут окремі функції, які самі відкривають і закривають
з'єднання.

Звідки береться рядок підключення, описано в shared_connection.py.
У коді, README і git рядка немає.

Перенесення з локальної SQLite було разовим (15.12.2026) і з програми
прибране разом із самою SQLite.
"""

from __future__ import annotations

# is_postgres_url і DatabaseError імпортує звідси інтерфейс: UI звертається лише до сервісів.
from ..db import Database, DatabaseError, is_postgres_url, mask_url

# Сховище безкоштовного плану Neon: 1 ГБ на проєкт (neon.com/docs/introduction/free-plan,
# грудень 2026). Фото і відео лежать на Google Диску, у базі лише записи.
NEON_FREE_STORAGE_BYTES = 1_000_000_000


def describe_url(url: str) -> str:
    """Коротко, куди веде рядок підключення, без пароля: для підписів у вікнах."""
    if not url:
        return "не задано"
    if is_postgres_url(url):
        host = mask_url(url).split("@")[-1].split("/")[0].split("?")[0]
        return f"PostgreSQL, {host}"
    return mask_url(url)


def check_connection(url: str) -> str:
    """Пробує під'єднатись і повертає опис сервера та стану бази.

    Схему не створює і нічого не пише. Помилки: DatabaseError.
    """
    if not is_postgres_url(url):
        raise DatabaseError("Рядок має починатись з postgresql:// або postgres://")
    db = Database(url)
    try:
        version = db.query_one("SELECT version() AS v")["v"].split(" on ")[0]
        has_tables = db.query_one(
            "SELECT COUNT(*) AS n FROM information_schema.tables"
            " WHERE table_schema = current_schema() AND table_name = 'users'"
        )["n"]
        if has_tables:
            users = db.query_one("SELECT COUNT(*) AS n FROM users")["n"]
            state = f"таблиці ToolSpec є, користувачів: {users}"
        else:
            state = "база порожня, таблиці створяться при першому запуску"
        return f"{version}; {state}"
    except Exception as exc:
        if isinstance(exc, DatabaseError):
            raise
        raise DatabaseError(f"Помилка запиту: {exc}") from exc
    finally:
        db.close()
