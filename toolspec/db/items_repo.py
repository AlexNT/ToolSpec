"""Доступ до таблиці items (оснастки і модулі)."""

from __future__ import annotations

from ..models import Item
from .database import Database
from .timeutil import now_iso


def _to_item(row: dict) -> Item:
    return Item(
        id=row["id"],
        kind=row["kind"],
        code=row["code"],
        name=row["name"],
        discipline=row["discipline"],
        description=row["description"],
        created_by=row["created_by"],
        edit_locked=bool(row["edit_locked"]),
        author=row["author"] or "",
        author_login=row["author_login"] or "",
        author_name=row["author_name"] or "",
        author_email=row["author_email"] or "",
        folder_id=row["folder_id"],
        kt=row["kt"],
    )


# Логін, ім'я і пошта того, хто вніс виріб, підтягуються LEFT JOIN, бо автора може не бути (created_by NULL
# у виробах, внесених без користувача, або видалений користувач).
_SELECT = """
    SELECT i.*, u.login AS author_login, u.full_name AS author_name,
           u.email AS author_email
    FROM items i
    LEFT JOIN users u ON u.id = i.created_by
"""


class ItemsRepo:
    def __init__(self, db: Database):
        self.db = db

    def add(self, kind: str, code: str, name: str, discipline: str,
            description: str, user_id: int | None, folder_id: int | None = None,
            author: str = "", kt: str = "") -> int:
        return self.db.insert(
            "INSERT INTO items (kind, code, name, discipline, description, created_at,"
            " created_by, folder_id, author, kt) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"
            " RETURNING id",
            (kind, code, name, discipline, description, now_iso(), user_id, folder_id,
             author, kt),
        )

    def set_folder(self, item_id: int, folder_id: int | None) -> None:
        self.db.execute("UPDATE items SET folder_id = ? WHERE id = ?", (folder_id, item_id))

    def move_all(self, from_folder_id: int, to_folder_id: int | None) -> None:
        """Переносить усі вироби каталогу в інший (при видаленні каталогу)."""
        self.db.execute(
            "UPDATE items SET folder_id = ? WHERE folder_id = ?", (to_folder_id, from_folder_id)
        )

    def update(self, item_id: int, code: str, name: str, discipline: str,
               description: str, author: str = "", kt: str = "") -> None:
        self.db.execute(
            "UPDATE items SET code = ?, name = ?, discipline = ?, description = ?,"
            " author = ?, kt = ? WHERE id = ?",
            (code, name, discipline, description, author, kt, item_id),
        )

    def get(self, item_id: int) -> Item | None:
        row = self.db.query_one(_SELECT + " WHERE i.id = ?", (item_id,))
        return _to_item(row) if row else None

    def list(self, kind: str | None = None, text: str = "",
             folder_ids: list[int] | None = None) -> list[Item]:
        """Список виробів з фільтрами: тип, підрядок у коді, назві чи КТ, каталоги.

        folder_ids None означає «усі вироби»; список означає вироби, що лежать
        у будь-якому з цих каталогів (підкаталоги викликач додає сам).

        LOWER з обох боків замість ILIKE, бо ILIKE є лише в PostgreSQL.
        Вбудований LOWER у SQLite не чіпає кирилицю, тому database.py
        підміняє його на str.lower (див. _connect_sqlite).
        """
        sql = _SELECT + " WHERE 1 = 1"
        params: list = []
        if kind:
            sql += " AND i.kind = ?"
            params.append(kind)
        if folder_ids is not None:
            if not folder_ids:
                return []
            sql += f" AND i.folder_id IN ({', '.join('?' for _ in folder_ids)})"
            params += list(folder_ids)
        if text:
            sql += " AND (LOWER(i.code) LIKE ? OR LOWER(i.name) LIKE ? OR LOWER(i.kt) LIKE ?)"
            pattern = f"%{text.lower()}%"
            params += [pattern, pattern, pattern]
        sql += " ORDER BY i.kind DESC, i.code"
        return [_to_item(r) for r in self.db.query_all(sql, params)]

    def set_edit_locked(self, item_id: int, locked: bool) -> None:
        self.db.execute("UPDATE items SET edit_locked = ? WHERE id = ?", (int(locked), item_id))

    def delete(self, item_id: int) -> None:
        self.db.execute("DELETE FROM items WHERE id = ?", (item_id,))
