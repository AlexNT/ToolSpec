"""Фото і відео виробу (прив'язані до його робочої ревізії).

Вміст нових файлів кладеться в спільну папку (file_store.py, Google Диск),
у базі лише запис з відносним шляхом. Файли, додані до версії схеми 6,
ще можуть лежати в самій базі (files.content), їх теж уміємо читати.

Правки дозволені лише тому, хто може правити виріб
(guards.require_revision_editable). Після кожного видалення прибираються
рядки files, на які більше ніхто не посилається.

Відео з папки відкривається плеєром прямо звідти. Відео, що лежить у
базі, для перегляду розпаковується в тимчасову папку системи
(%TEMP%\\ToolSpec), бо зовнішній плеєр уміє відкрити лише файл на диску.
"""

from __future__ import annotations

import hashlib
import tempfile
from pathlib import Path

from ..db import Repositories
from ..models import Photo, User, Video
from .file_store import FileStore, item_dir_parts
from .guards import CatalogError, get_revision, require_revision_editable
from .media_limits import check_photo, check_video, read_checked


class MediaService:
    def __init__(self, repos: Repositories, temp_dir: Path | None = None,
                 store: FileStore | None = None):
        self.repos = repos
        self.temp_dir = Path(temp_dir) if temp_dir else Path(tempfile.gettempdir()) / "ToolSpec"
        self.store = store or FileStore(None)

    def _store_file(self, revision_id: int, file_name: str, suffix: str, data: bytes) -> int:
        """Кладе вміст у спільну папку і повертає id запису files.

        Файл отримує нове ім'я «<назва виробу>_<номер>» (file_store.py),
        file_name (початкове ім'я) більше не використовується; у files.file_name
        пишеться нове ім'я, його й показує вкладка «Відео».

        Якщо такий самий вміст уже є (та сама картинка вдруге або в іншому виробі),
        повертається наявний запис і файл удруге не пишеться. Файл пишеться
        до запису в базу: якщо запис потім не вдасться, у папці лишиться
        зайвий файл, а не запис без файлу.
        """
        rev = get_revision(self.repos, revision_id)
        item = self.repos.items.get(rev.item_id)
        return self.store_bytes(data, item_dir_parts(self.repos, rev.item_id), item.name, suffix)

    def store_bytes(self, data: bytes, dir_parts: list[str], base_name: str, suffix: str) -> int:
        """Записує вміст у спільну папку як «<dir_parts>/<base_name>_<номер>» і
        повертає id запису files; однаковий вміст (sha256) не пишеться вдруге.

        Окремо від _store_file, бо фото позицій каталогу комплектації
        (parts_service.py) не належать жодному виробу і лежать у своїй папці.
        """
        digest = hashlib.sha256(data).hexdigest()
        existing = self.repos.files.find(digest, len(data))
        if existing is not None:
            return existing
        rel_path = self.store.save(data, dir_parts, base_name, suffix)
        new_name = rel_path.rsplit("/", 1)[-1]
        return self.repos.files.add_external(new_name, suffix.lower(), len(data), digest,
                                             rel_path)

    def file_bytes(self, file_id: int) -> bytes:
        """Вміст файлу з папки або, для старих записів, з бази."""
        meta = self.repos.files.meta(file_id)
        if meta is None:
            raise CatalogError("Файл не знайдено в базі")
        if meta["rel_path"]:
            return self.store.read(meta["rel_path"], int(meta["size_bytes"]))
        return self.repos.files.content(file_id)

    # ---- фото ----

    def list_photos(self, revision_id: int) -> list[Photo]:
        return self.repos.media.list_photos(revision_id)

    def photo_bytes(self, photo: Photo) -> bytes:
        """Вміст фото для показу. Порожньо, якщо файл не перенесено (старий шлях)."""
        if photo.file_id is None:
            return b""
        return self.file_bytes(photo.file_id)

    def _check_line(self, revision_id: int, spec_line_id: int | None) -> None:
        if spec_line_id is None:
            return
        line = self.repos.spec.get_line(spec_line_id)
        if line is None or line.revision_id != revision_id:
            raise CatalogError("Рядок специфікації належить іншому виробу")

    def add_photo(self, user: User, revision_id: int, source: Path,
                  caption: str = "", spec_line_id: int | None = None) -> int:
        """Додає фото з файлу на диску. spec_line_id=None означає фото виробу загалом."""
        require_revision_editable(self.repos, user, revision_id)
        self._check_line(revision_id, spec_line_id)
        source = Path(source)
        data = read_checked(source, check_photo)
        with self.repos.db.transaction():
            file_id = self._store_file(revision_id, source.name, source.suffix, data)
            return self.repos.media.add_photo(revision_id, file_id, caption, spec_line_id)

    def add_photo_data(self, user: User, revision_id: int, data: bytes, suffix: str = ".png",
                       caption: str = "", spec_line_id: int | None = None) -> int:
        """Фото з пам'яті (буфер обміну). Інтерфейс сам кодує картинку в PNG,
        щоб сервіс не залежав від Qt."""
        require_revision_editable(self.repos, user, revision_id)
        self._check_line(revision_id, spec_line_id)
        check_photo(suffix, len(data))
        with self.repos.db.transaction():
            file_id = self._store_file(revision_id, f"буфер{suffix}", suffix, data)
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
            file_id = self._store_file(revision_id, source.name, source.suffix, data)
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
        """Шлях до відео для системного плеєра.

        Відео в спільній папці віддається як є, без копіювання. FileStoreError,
        якщо Google Диск його ще не синхронізував. Відео, що лежить у базі,
        записується в тимчасовий файл. Ім'я містить id файлу в базі: повторне відкриття того самого відео не
        пише його вдруге. Вміст у базі незмінний (новий файл дає новий id),
        тож застарілої копії бути не може.
        """
        meta = self.repos.files.meta(video.file_id)
        if meta is not None and meta["rel_path"]:
            return self.store.path(meta["rel_path"], int(meta["size_bytes"]))
        self.temp_dir.mkdir(parents=True, exist_ok=True)
        target = self.temp_dir / f"video_{video.file_id}{video.suffix}"
        if not target.is_file() or target.stat().st_size != video.size_bytes:
            target.write_bytes(self.repos.files.content(video.file_id))
        return target
