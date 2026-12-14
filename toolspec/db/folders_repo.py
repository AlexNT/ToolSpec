"""Доступ до каталогів (таблиця folders)."""

from __future__ import annotations

from ..models import Folder
from .database import Database
from .timeutil import now_iso


def _to_folder(row: dict) -> Folder:
    return Folder(id=row["id"], parent_id=row["parent_id"], name=row["name"])


class FoldersRepo:
    def __init__(self, db: Database):
        self.db = db

    def add(self, name: str, parent_id: int | None, user_id: int | None) -> int:
        return self.db.insert(
            "INSERT INTO folders (parent_id, name, created_at, created_by)"
            " VALUES (?, ?, ?, ?) RETURNING id",
            (parent_id, name, now_iso(), user_id),
        )

    def get(self, folder_id: int) -> Folder | None:
        row = self.db.query_one("SELECT * FROM folders WHERE id = ?", (folder_id,))
        return _to_folder(row) if row else None

    def list_all(self) -> list[Folder]:
        """Усі каталоги одним запитом: дерево будує сервіс, каталогів небагато."""
        return [_to_folder(r) for r in self.db.query_all("SELECT * FROM folders ORDER BY name")]

    def rename(self, folder_id: int, name: str) -> None:
        self.db.execute("UPDATE folders SET name = ? WHERE id = ?", (name, folder_id))

    def set_parent(self, folder_id: int, parent_id: int | None) -> None:
        self.db.execute("UPDATE folders SET parent_id = ? WHERE id = ?", (parent_id, folder_id))

    def move_children(self, from_parent_id: int, to_parent_id: int | None) -> None:
        self.db.execute(
            "UPDATE folders SET parent_id = ? WHERE parent_id = ?", (to_parent_id, from_parent_id)
        )

    def delete(self, folder_id: int) -> None:
        self.db.execute("DELETE FROM folders WHERE id = ?", (folder_id,))

    def count_items(self, folder_id: int) -> int:
        row = self.db.query_one("SELECT COUNT(*) AS n FROM items WHERE folder_id = ?", (folder_id,))
        return int(row["n"])
