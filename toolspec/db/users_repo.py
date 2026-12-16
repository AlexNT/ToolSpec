"""Доступ до таблиці users. Хешування паролів тут не робиться, сюди вже
приходить готовий хеш із services/passwords.py."""

from __future__ import annotations

from ..models import ROLE_ADMIN, User
from .database import Database
from .timeutil import now_iso


def _to_user(row: dict) -> User:
    return User(
        id=row["id"],
        login=row["login"],
        full_name=row["full_name"],
        role=row["role"],
        is_active=bool(row["is_active"]),
        email=row.get("email") or "",
        pending=bool(row.get("pending") or 0),
        last_login_at=row.get("last_login_at") or "",
    )


class UsersRepo:
    def __init__(self, db: Database):
        self.db = db

    def count(self) -> int:
        return int(self.db.query_one("SELECT COUNT(*) AS n FROM users")["n"])

    def add(self, login: str, full_name: str, password_hash: str, role: str) -> int:
        return self.db.insert(
            "INSERT INTO users (login, full_name, password_hash, role, is_active, created_at)"
            " VALUES (?, ?, ?, ?, 1, ?) RETURNING id",
            (login, full_name, password_hash, role, now_iso()),
        )

    def get_with_hash(self, login: str) -> tuple[User, str] | None:
        """Користувач і хеш пароля за логіном, для перевірки входу."""
        row = self.db.query_one("SELECT * FROM users WHERE login = ?", (login,))
        if row is None:
            return None
        return _to_user(row), row["password_hash"]

    def add_pending(self, email: str, full_name: str, role: str) -> int:
        """Запит на доступ після першого входу через Google: вимкнений, чекає схвалення.

        Логін дорівнює пошті (він теж унікальний), пароль порожній: вхід
        паролем для такого запису неможливий, бо порожній хеш не перевіриться.
        """
        return self.db.insert(
            "INSERT INTO users (login, full_name, password_hash, role, is_active, created_at,"
            " email, pending) VALUES (?, ?, '', ?, 0, ?, ?, 1) RETURNING id",
            (email, full_name, role, now_iso(), email),
        )

    def get_by_email(self, email: str) -> User | None:
        row = self.db.query_one("SELECT * FROM users WHERE email = ?", (email,))
        return _to_user(row) if row else None

    def touch_last_login(self, user_id: int) -> None:
        """Записує поточний час як останній успішний вхід."""
        self.db.execute(
            "UPDATE users SET last_login_at = ? WHERE id = ?", (now_iso(), user_id)
        )

    def set_email(self, user_id: int, email: str) -> None:
        self.db.execute("UPDATE users SET email = ? WHERE id = ?", (email, user_id))

    def get(self, user_id: int) -> User | None:
        row = self.db.query_one("SELECT * FROM users WHERE id = ?", (user_id,))
        return _to_user(row) if row else None

    def list_all(self) -> list[User]:
        return [_to_user(r) for r in self.db.query_all("SELECT * FROM users ORDER BY login")]

    def update(self, user_id: int, full_name: str, role: str, is_active: bool) -> None:
        """Правка адміністратором. pending скидається: збереження і є розгляд запиту.

        Запис з роллю admin завжди зберігається активним (is_active = 1), навіть
        якщо передано False: адміністратор не може бути вимкненим. Сервіс таку
        спробу відхиляє з поясненням, а тут останній запобіжник для викликів в обхід
        сервісу. Наявні в базі вимкнені адміністратори не чіпаються, поки їх не
        збережуть.
        """
        active = bool(is_active) or role == ROLE_ADMIN
        self.db.execute(
            "UPDATE users SET full_name = ?, role = ?, is_active = ?, pending = 0 WHERE id = ?",
            (full_name, role, int(active), user_id),
        )

    def set_password_hash(self, user_id: int, password_hash: str) -> None:
        self.db.execute(
            "UPDATE users SET password_hash = ? WHERE id = ?", (password_hash, user_id)
        )

    def count_active_admins(self) -> int:
        row = self.db.query_one(
            "SELECT COUNT(*) AS n FROM users WHERE role = 'admin' AND is_active = 1"
        )
        return int(row["n"])
