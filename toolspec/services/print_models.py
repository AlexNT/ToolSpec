"""3D-модель друкованої деталі в рядку специфікації (v17, 21.12.2026).

Прохання Oleksii: у рядку специфікації можна позначити «друкована
деталь» і прикріпити до неї файл моделі STL чи STEP, а програма сама
робить мініатюру. Тут лише збереження і читання файлів; розбір моделі
(model3d.py) і малювання мініатюри (ui/model_thumb.py) окремо, бо
сервіси не залежать від Qt. Інтерфейс малює PNG і передає його сюди
разом з моделлю, так само як фото з буфера (MediaService.add_photo_data).

Файли лежать у спільній папці (file_store.py) у папці виробу:
«<назва рядка>_<номер>.stl» і «<назва рядка>_мініатюра_<номер>.png».
В spec_lines лише model_file_id і model_thumb_file_id. Однаковий вміст
(sha256) не пишеться вдруге, як і для фото. При перенесенні виробу в
інший каталог ці файли їдуть разом з фото (media_layout.py,
FilesRepo.item_files).

Права ті самі, що на правку рядка: guards.require_revision_editable.

З v18 (21.12.2026) друкованою може бути і позиція номенклатури. Модель
позиції ставить PartsService.set_model, а методи читання нижче
(model_name, model_path, model_bytes, thumb_bytes) однаково працюють і з
рядком, і з позицією: їм потрібні лише model_file_id і
model_thumb_file_id. Рядок, де вибрано друковану позицію, отримує її
модель (ті самі files.id) у SpecService._validate_line.
"""

from __future__ import annotations

from pathlib import Path

from ..db import Repositories
from ..models import PrintedFields, SpecLine, User
from .file_store import item_dir_parts
from .guards import CatalogError, get_revision, require_revision_editable
from .media_limits import check_model, check_photo, read_checked
from .media_service import MediaService

# Додаток до назви файлу мініатюри, щоб нумерація не змішувалась з моделлю:
# «Кронштейн_1.stl» і «Кронштейн_мініатюра_1.png», а не «Кронштейн_2.png».
THUMB_SUFFIX_NAME = "_мініатюра"


class PrintModelService:
    def __init__(self, repos: Repositories, media: MediaService):
        self.repos = repos
        self.media = media

    def _editable_line(self, user: User, line_id: int) -> SpecLine:
        line = self.repos.spec.get_line(line_id)
        if line is None:
            raise CatalogError("Рядок специфікації не знайдено")
        require_revision_editable(self.repos, user, line.revision_id)
        return line

    def set_model(self, user: User, line_id: int, data: bytes | None, suffix: str = "",
                  thumb_png: bytes | None = None) -> None:
        """Ставить або прибирає (data=None) модель рядка разом з мініатюрою.

        suffix: розширення файлу моделі (.stl, .step, .stp).
        thumb_png: готова мініатюра; None, якщо її не вдалось намалювати
        (модель тоді зберігається без картинки).
        Помилки: AccessDenied або CatalogError (рядок не можна правити, рядок
        не позначено друкованим), MediaError (формат, розмір), FileStoreError
        (папка недоступна).
        """
        line = self._editable_line(user, line_id)
        if data is None:
            with self.repos.db.transaction():
                self.repos.spec.set_model(line_id, None, None)
                self.repos.files.delete_orphans()
            return
        if not line.manufacture:
            raise CatalogError("Модель можна додати лише до рядка, у якого вибрано тип виготовлення")
        check_model(suffix, len(data))
        if thumb_png is not None:
            check_photo(".png", len(thumb_png))
        item_id = get_revision(self.repos, line.revision_id).item_id
        folder = item_dir_parts(self.repos, item_id)
        # Файли пишуться до запису в базу: при збої лишиться зайвий файл,
        # а не посилання на файл, якого немає.
        model_id = self.media.store_bytes(data, folder, line.name, suffix)
        thumb_id = (self.media.store_bytes(thumb_png, folder, line.name + THUMB_SUFFIX_NAME,
                                           ".png")
                    if thumb_png is not None else None)
        with self.repos.db.transaction():
            self.repos.spec.set_model(line_id, model_id, thumb_id)
            self.repos.files.delete_orphans()

    def set_model_file(self, user: User, line_id: int, source: Path,
                       thumb_png: bytes | None = None) -> None:
        """Те саме з файлу на диску; розмір перевіряється до читання."""
        source = Path(source)
        data = read_checked(source, check_model)
        self.set_model(user, line_id, data, source.suffix, thumb_png)

    def model_name(self, line: PrintedFields) -> str:
        """Ім'я файлу моделі в папці («Кронштейн_1.stl»), порожньо без моделі.

        line: рядок специфікації або позиція номенклатури (як і в методах нижче).
        """
        if line.model_file_id is None:
            return ""
        meta = self.repos.files.meta(line.model_file_id)
        return meta["file_name"] if meta else ""

    def model_path(self, line: PrintedFields) -> Path:
        """Повний шлях до файлу моделі, щоб відкрити його програмою з системи.

        CatalogError, якщо моделі немає; FileStoreError, якщо Диск ще не
        синхронізував файл.
        """
        meta = self.repos.files.meta(line.model_file_id) if line.model_file_id else None
        if meta is None or not meta["rel_path"]:
            raise CatalogError("Файлу 3D-моделі немає")
        return self.media.store.path(meta["rel_path"], int(meta["size_bytes"]))

    def model_bytes(self, line: PrintedFields) -> bytes:
        """Вміст файлу моделі (для перемальовування мініатюри)."""
        if line.model_file_id is None:
            raise CatalogError("Файлу 3D-моделі немає")
        return self.media.file_bytes(line.model_file_id)

    def thumb_bytes(self, line: PrintedFields) -> bytes:
        """PNG мініатюри; порожньо, якщо її немає."""
        if line.model_thumb_file_id is None:
            return b""
        return self.media.file_bytes(line.model_thumb_file_id)
