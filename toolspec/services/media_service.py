"""Фото і відео ревізії. Вміст файлів зберігається в базі (таблиця files).

Правки дозволені лише в чернетці і лише тому, хто може правити виріб
(guards.require_revision_editable). Після кожного видалення прибираються
рядки files, на які більше ніхто не посилається.

Відео для перегляду розпаковується в тимчасову папку системи
(%TEMP%\\ToolSpec), бо зовнішній плеєр уміє відкрити лише файл на диску.
"""

from __future__ import annotations

import tempfile
from pathlib import Path

from ..db import Repositories
from ..models import Photo, User, Video
from .guards import CatalogError, require_revision_editable
from .media_limits import check_photo, check_video, read_checked


class MediaService:
    def __init__(self, repos: Repositories, temp_dir: Path | None = None):
        self.repos = repos
        self.temp_dir = Path(temp_dir) if temp_dir else Path(tempfile.gettempdir()) / "ToolSpec"

    # ---- фото ----

    def list_photos(self, revision_id: int) -> list[Photo]:
        return self.repos.media.list_photos(revision_id)

    def photo_bytes(self, photo: Photo) -> bytes:
        """Вміст фото для показу. Порожньо, якщо файл не перенесено (старий шлях)."""
        if photo.file_id is None:
            return b""
        return self.repos.files.content(photo.file_id)

    def _check_line(self, revision_id: int, spec_line_id: int | None) -> None:
        if spec_line_id is None:
            return
        line = self.repos.spec.get_line(spec_line_id)
        if line is None or line.revision_id != revision_id:
            raise CatalogError("Рядок специфікації належить іншій ревізії")

    def add_photo(self, user: User, revision_id: int, source: Path,
                  caption: str = "", spec_line_id: int | None = None) -> int:
        """Додає фото з файлу на диску. spec_line_id=None означає фото виробу загалом."""
        require_revision_editable(self.repos, user, revision_id)
        self._check_line(revision_id, spec_line_id)
        source = Path(source)
        data = read_checked(source, check_photo)
        with self.repos.db.transaction():
            file_id = self.repos.files.add(source.name, source.suffix.lower(), data)
            return self.repos.media.add_photo(revision_id, file_id, caption, spec_line_id)

    def add_photo_data(self, user: User, revision_id: int, data: bytes, suffix: str = ".png",
                       caption: str = "", spec_line_id: int | None = None) -> int:
        """Фото з пам'яті (буфер обміну). Інтерфейс сам кодує картинку в PNG,
        щоб сервіс не залежав від Qt."""
        require_revision_editable(self.repos, user, revision_id)
        self._check_line(revision_id, spec_line_id)
        check_photo(suffix, len(data))
        with self.repos.db.transaction():
            file_id = self.repos.files.add(f"буфер{suffix}", suffix.lower(), data)
            return self.repos.media.add_photo(revision_id, file_id, caption, spec_line_id)

    def delete_photo(self, user: User, photo_id: int) -> None:
        photo = self.repos.media.get_photo(photo_id)
        if photo is None:
            raise CatalogError("Фото не знайдено")
        require_revision_editable(self.repos, user, photo.revision_id)
        with self.repos.db.transaction():
            self.repos.media.delete_photo(photo_id)
            self.repos.files.delete_orphans()

    # ---- відео ----

    def list_videos(self, revision_id: int) -> list[Video]:
        return self.repos.media.list_videos(revision_id)

    def add_video(self, user: User, revision_id: int, source: Path, caption: str = "") -> int:
        require_revision_editable(self.repos, user, revision_id)
        source = Path(source)
        data = read_checked(source, check_video)
        with self.repos.db.transaction():
            file_id = self.repos.files.add(source.name, source.suffix.lower(), data)
            return self.repos.media.add_video(revision_id, file_id, caption)

    def delete_video(self, user: User, video_id: int) -> None:
        video = self.repos.media.get_video(video_id)
        if video is None:
            raise CatalogError("Відео не знайдено")
        require_revision_editable(self.repos, user, video.revision_id)
        with self.repos.db.transaction():
            self.repos.media.delete_video(video_id)
            self.repos.files.delete_orphans()

    def export_video(self, video: Video) -> Path:
        """Записує відео в тимчасовий файл і повертає шлях для системного плеєра.

        Ім'я містить id файлу в базі: повторне відкриття того самого відео не
        пише його вдруге. Вміст у базі незмінний (новий файл дає новий id),
        тож застарілої копії бути не може.
        """
        self.temp_dir.mkdir(parents=True, exist_ok=True)
        target = self.temp_dir / f"video_{video.file_id}{video.suffix}"
        if not target.is_file() or target.stat().st_size != video.size_bytes:
            target.write_bytes(self.repos.files.content(video.file_id))
        return target
