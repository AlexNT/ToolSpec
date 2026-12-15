"""Доступ до фото (photos) і відео (videos) виробу.

Тут лише записи-посилання: який файл, до якої ревізії (робочої ревізії
виробу, див. revisions_repo.py) і деталі, підпис.
Сам вміст файлу в таблиці files (files_repo.py).
"""

from __future__ import annotations

from ..models import Photo, Video
from .database import Database
from .timeutil import now_iso

# Метадані файлу підтягуються JOIN-ом, щоб список показував ім'я і розмір
# без читання вмісту.
_PHOTO_SELECT = """
    SELECT p.id, p.revision_id, p.spec_line_id, p.caption, p.file_id, p.file_path,
           f.file_name, f.size_bytes
    FROM photos p
    LEFT JOIN files f ON f.id = p.file_id
"""

_VIDEO_SELECT = """
    SELECT v.id, v.revision_id, v.caption, v.file_id, f.file_name, f.suffix, f.size_bytes
    FROM videos v
    JOIN files f ON f.id = v.file_id
"""


def _to_photo(row: dict) -> Photo:
    return Photo(
        id=row["id"],
        revision_id=row["revision_id"],
        spec_line_id=row["spec_line_id"],
        file_id=row["file_id"],
        caption=row["caption"],
        file_name=row["file_name"] or "",
        size_bytes=row["size_bytes"] or 0,
        legacy_path=row["file_path"] or "",
    )


def _to_video(row: dict) -> Video:
    return Video(
        id=row["id"],
        revision_id=row["revision_id"],
        file_id=row["file_id"],
        caption=row["caption"],
        file_name=row["file_name"],
        suffix=row["suffix"],
        size_bytes=row["size_bytes"],
    )


class MediaRepo:
    def __init__(self, db: Database):
        self.db = db

    # ---- фото ----

    def add_photo(self, revision_id: int, file_id: int, caption: str = "",
                  spec_line_id: int | None = None) -> int:
        return self.db.insert(
            "INSERT INTO photos (revision_id, spec_line_id, file_id, caption, created_at)"
            " VALUES (?, ?, ?, ?, ?) RETURNING id",
            (revision_id, spec_line_id, file_id, caption, now_iso()),
        )

    def get_photo(self, photo_id: int) -> Photo | None:
        row = self.db.query_one(_PHOTO_SELECT + " WHERE p.id = ?", (photo_id,))
        return _to_photo(row) if row else None

    def list_photos(self, revision_id: int) -> list[Photo]:
        rows = self.db.query_all(
            _PHOTO_SELECT + " WHERE p.revision_id = ? ORDER BY p.spec_line_id, p.id",
            (revision_id,),
        )
        return [_to_photo(r) for r in rows]

    def delete_photo(self, photo_id: int) -> None:
        self.db.execute("DELETE FROM photos WHERE id = ?", (photo_id,))

    def list_legacy_photos(self) -> list[dict]:
        """Фото версії 1: файл ще на диску (file_path), у базі вмісту немає."""
        return self.db.query_all(
            "SELECT id, file_path FROM photos WHERE file_id IS NULL AND file_path <> ''"
        )

    def attach_file(self, photo_id: int, file_id: int) -> None:
        """Прив'язує перенесений у базу файл і стирає старий шлях."""
        self.db.execute(
            "UPDATE photos SET file_id = ?, file_path = '' WHERE id = ?", (file_id, photo_id)
        )

    # ---- відео ----

    def add_video(self, revision_id: int, file_id: int, caption: str = "") -> int:
        return self.db.insert(
            "INSERT INTO videos (revision_id, file_id, caption, created_at)"
            " VALUES (?, ?, ?, ?) RETURNING id",
            (revision_id, file_id, caption, now_iso()),
        )

    def get_video(self, video_id: int) -> Video | None:
        row = self.db.query_one(_VIDEO_SELECT + " WHERE v.id = ?", (video_id,))
        return _to_video(row) if row else None

    def list_videos(self, revision_id: int) -> list[Video]:
        rows = self.db.query_all(
            _VIDEO_SELECT + " WHERE v.revision_id = ? ORDER BY v.id", (revision_id,)
        )
        return [_to_video(r) for r in rows]

    def delete_video(self, video_id: int) -> None:
        self.db.execute("DELETE FROM videos WHERE id = ?", (video_id,))
