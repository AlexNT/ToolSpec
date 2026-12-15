"""Користувач бази toolspec_app, через якого працюють клієнти.

Обмеження ролі (дані так, схема ні) налаштовані один раз SQL-командами
власника, див. CLAUDE.md. Тут лише зміна її пароля, яку адміністратор
запускає з програми кнопкою «Оновити доступ клієнтів» (з підключенням
власника бази, бо міняти пароль іншої ролі може лише власник чи
користувач з CREATEROLE).
"""

from __future__ import annotations

import re
import secrets

from .database import Database

APP_ROLE = "toolspec_app"


def new_password() -> str:
    """Випадковий пароль: 32 знаки з літер, цифр, - і _ (близько 190 біт).

    Без символів, які довелося б екранувати в рядку підключення.
    """
    return secrets.token_urlsafe(24)


def set_app_role_password(db: Database, password: str) -> None:
    """ALTER ROLE toolspec_app ... Пароль у команді, тож її текст ніде не логується.

    Параметр-плейсхолдер у ALTER ROLE не підтримується, тому пароль
    вставляється літералом; new_password дає лише безпечні символи, а
    перевірка нижче не пропускає нічого іншого.
    """
    if not re.fullmatch(r"[A-Za-z0-9_-]{20,}", password):
        raise ValueError("Пароль має складатись з латинських літер, цифр, - і _")
    db.execute(f"ALTER ROLE {APP_ROLE} WITH LOGIN PASSWORD '{password}'")


def app_role_url(owner_url: str, password: str) -> str:
    """Рядок підключення toolspec_app: той самий сервер і база, що в owner_url."""
    return re.sub(r"//[^@/]+@", f"//{APP_ROLE}:{password}@", owner_url, count=1)
