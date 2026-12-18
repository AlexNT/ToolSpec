"""Доступ до груп номенклатури (таблиця part_groups, з v13).

Будова як у folders_repo.py для каталогів виробів. Правила (хто може,
унікальність назви, що видаляти можна) перевіряє
services/part_group_service.py, тут лише SQL.
"""

from __future__ import annotations

from ..models import PartGroup
from .database import Database
from .timeutil import now_iso


def _to_group(row: dict) -> PartGroup:
    return PartGroup(id=row["id"], parent_id=row["parent_id"], name=row["name"])


class PartGroupsRepo:
    def __init__(self, db: Database):
        self.db = db

    def add(self, name: str, parent_id: int | None, user_id: int | None) -> int:
        return self.db.insert(
            "INSERT INTO part_groups (parent_id, name, created_at, created_by)"
            " VALUES (?, ?, ?, ?) RETURNING id",
            (parent_id, name, now_iso(), user_id),
        )

    def get(self, group_id: int) -> PartGroup | None:
        row = self.db.query_one("SELECT * FROM part_groups WHERE id = ?", (group_id,))
        return _to_group(row) if row else None

    def list_all(self) -> list[PartGroup]:
        """Усі групи одним запитом: дерево будує сервіс, груп небагато.

        Порядок за назвою задає сервіс у Python (LOWER у SQLite не знає кирилиці).
        """
        return [_to_group(r) for r in self.db.query_all("SELECT * FROM part_groups")]

    def rename(self, group_id: int, name: str) -> None:
        self.db.execute("UPDATE part_groups SET name = ? WHERE id = ?", (name, group_id))

    def delete(self, group_id: int) -> None:
        self.db.execute("DELETE FROM part_groups WHERE id = ?", (group_id,))
