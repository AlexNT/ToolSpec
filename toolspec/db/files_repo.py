"""Вміст файлів у базі (таблиця files).

Файл записується один раз: якщо в базі вже є рядок з тим самим sha256 і
розміром, повертається його id. Так нова ревізія, яка копіює записи фото,
і повторна вставка того самого знімка не подвоюють розмір бази.

Вміст читається окремим запитом лише коли він справді потрібен (показ фото,
відкриття відео): списки фото і відео тягнуть тільки метадані, інакше
відкриття ревізії з відео читало б з диска сотні мегабайт.
"""

from __future__ import annotations

import hashlib

from .database import Database
from .timeutil import now_iso


class FilesRepo:
    def __init__(self, db: Database):
        self.db = db

    def add(self, file_name: str, suffix: str, data: bytes) -> int:
        digest = hashlib.sha256(data).hexdigest()
        row = self.db.query_one(
            "SELECT id FROM files WHERE sha256 = ? AND size_bytes = ?", (digest, len(data))
        )
        if row is not None:
            return int(row["id"])
        return self.db.insert(
            "INSERT INTO files (file_name, suffix, size_bytes, sha256, content, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?) RETURNING id",
            (file_name, suffix, len(data), digest, data, now_iso()),
        )

    def content(self, file_id: int) -> bytes:
        """Вміст файлу. KeyError, якщо рядка немає."""
        row = self.db.query_one("SELECT content FROM files WHERE id = ?", (file_id,))
        if row is None:
            raise KeyError(file_id)
        # psycopg повертає memoryview для BYTEA, sqlite3 повертає bytes.
        return bytes(row["content"])

    def meta(self, file_id: int) -> dict | None:
        return self.db.query_one(
            "SELECT id, file_name, suffix, size_bytes FROM files WHERE id = ?", (file_id,)
        )

    def delete_orphans(self) -> int:
        """Видаляє файли, на які не посилається жодне фото чи відео. Повертає кількість."""
        orphan_where = (
            " WHERE id NOT IN (SELECT file_id FROM photos WHERE file_id IS NOT NULL)"
            " AND id NOT IN (SELECT file_id FROM videos)"
        )
        count = int(self.db.query_one("SELECT COUNT(*) AS n FROM files" + orphan_where)["n"])
        if count:
            self.db.execute("DELETE FROM files" + orphan_where)
        return count

    def count(self) -> int:
        return int(self.db.query_one("SELECT COUNT(*) AS n FROM files")["n"])
