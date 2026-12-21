"""Усі 3D-моделі специфікації виробу одним zip (21.12.2026, прохання Oleksii).

Кнопка «3D-моделі (zip)...» у вкладці «Специфікація» (ui/model_zip_export.py)
бере звідси готовий архів і пише його туди, куди вкаже людина.

Модель рядка: власна (spec_lines.model_file_id), інакше модель його
позиції номенклатури (catalog_parts.model_file_id). Та сама модель у
кількох рядках кладеться в архів один раз. Ім'я в архіві: назва рядка
(без заборонених у Windows символів) і розширення файлу моделі; однакові
назви отримують « (2)», « (3)». Мініатюри не кладуться, лише моделі.

Файл, якого Google Диск ще не синхронізував, не зупиняє архів: він
пропускається, а його назва повертається в missing, щоб людина знала, чого
бракує. Архів збирається в пам'яті: моделі до 100 МБ кожна, а у виробі
зазвичай одиниці друкованих деталей.
"""

from __future__ import annotations

import io
import zipfile
from dataclasses import dataclass, field
from pathlib import PurePath

from ..db import Repositories
from ..models import SpecLine
from .file_store import safe_part
from .guards import CatalogError, get_current_revision
from .media_service import MediaService


@dataclass
class ModelZip:
    """Готовий архів. names: імена файлів усередині, missing: назви рядків,
    чиї моделі не вдалося прочитати."""

    data: bytes
    names: list[str] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)


class ModelArchiveService:
    def __init__(self, repos: Repositories, media: MediaService):
        self.repos = repos
        self.media = media

    def model_file_id(self, line: SpecLine) -> int | None:
        """files.id моделі рядка: власна, інакше його позиції; None, якщо немає."""
        if line.model_file_id is not None:
            return line.model_file_id
        if line.part_id is not None:
            part = self.repos.parts.get(line.part_id)
            if part is not None:
                return part.model_file_id
        return None

    def has_models(self, lines: list[SpecLine]) -> bool:
        """Чи є в рядках хоч одна модель (для показу кнопки)."""
        return any(self.model_file_id(line) is not None for line in lines)

    def build_zip(self, item_id: int) -> ModelZip:
        """Архів моделей робочої специфікації виробу.

        CatalogError: виробу немає, у специфікації немає жодної моделі або
        жодну не вдалося прочитати (тоді в тексті перелік рядків).
        """
        revision = get_current_revision(self.repos, item_id)
        buffer = io.BytesIO()
        result = ModelZip(b"")
        seen: set[int] = set()
        taken: set[str] = set()
        with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
            for line in self.repos.spec.list_lines(revision.id):
                file_id = self.model_file_id(line)
                if file_id is None or file_id in seen:
                    continue
                seen.add(file_id)
                meta = self.repos.files.meta(file_id)
                try:
                    data = self.media.file_bytes(file_id)
                except CatalogError:  # FileStoreError теж: Диск не віддав файл
                    result.missing.append(line.name)
                    continue
                suffix = (meta["suffix"] if meta and meta["suffix"]
                          else PurePath(meta["file_name"] if meta else "").suffix) or ".stl"
                name = _free_name(safe_part(line.name, "модель"), suffix.lower(), taken)
                archive.writestr(name, data)
                result.names.append(name)
        if not seen:
            raise CatalogError("У специфікації виробу немає 3D-моделей")
        if not result.names:
            raise CatalogError("Жодну 3D-модель не вдалося прочитати з папки Диска: "
                               + ", ".join(result.missing))
        result.data = buffer.getvalue()
        return result

    def default_file_name(self, item_id: int) -> str:
        """«ОС-1 Стенд, 3D-моделі.zip» для діалогу «Зберегти як»."""
        item = self.repos.items.get(item_id)
        base = safe_part(f"{item.code} {item.name}".strip(), "") if item else ""
        return f"{base}, 3D-моделі.zip" if base else "3D-моделі.zip"


def _free_name(stem: str, suffix: str, taken: set[str]) -> str:
    """«stem.suffix», а якщо зайнято (без урахування регістру), «stem (2).suffix»..."""
    name = stem + suffix
    number = 2
    while name.lower() in taken:
        name = f"{stem} ({number}){suffix}"
        number += 1
    taken.add(name.lower())
    return name
