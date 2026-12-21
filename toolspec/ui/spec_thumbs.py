"""Мініатюри фото в колонці «Фото» таблиці специфікації (18.12.2026).

Прохання Oleksii: у специфікації видно картинки позицій. Яке фото
показується, вирішено так само, як у повному звіті (services/report_service.py):
фото позиції номенклатури, а якщо в позиції фото немає, перше фото,
прив'язане до самого рядка (старі фото деталей до номенклатури), а без
обох мініатюра 3D-моделі друкованої деталі (v17, print_models.py).

Фото лежать у спільній папці Google Диска, і читати їх щоразу при
перемальовуванні таблиці було б повільно, тому готові мініатюри
кешуються за files.id. Кеш безпечний: файл з тим самим id не змінюється
(нове фото позиції завжди отримує новий рядок files, див. file_store.py).
Недоступне фото (Диск не синхронізував, папку не знайдено) дає порожню
клітинку, без вікна з помилкою: таблиця має відкриватись завжди.
"""

from __future__ import annotations

import logging

from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap

from ..models import CatalogPart, SpecLine
from .common import USER_ERRORS

log = logging.getLogger(__name__)

# Розмір мініатюри в пікселях, 4:3 як у сітці фото виробу. Висота рядка
# таблиці ставиться на кілька пікселів більшою (THUMB_H + 4).
THUMB_W = 48
THUMB_H = 36


class SpecThumbs:
    """Мініатюри для рядків специфікації з кешем за files.id."""

    def __init__(self, services):
        self.services = services
        # file_id -> мініатюра; None, якщо файл не прочитався чи не картинка
        # (щоб не пробувати знову при кожному оновленні таблиці).
        self._cache: dict[int, QPixmap | None] = {}

    def for_lines(self, revision_id: int, lines: list[SpecLine]) -> dict[int, QPixmap]:
        """Мініатюри за id рядка; рядків без фото в результаті немає."""
        result = {}
        for line_id, file_id in self.file_ids(revision_id, lines).items():
            pixmap = self._thumb(file_id)
            if pixmap is not None:
                result[line_id] = pixmap
        return result

    def file_ids(self, revision_id: int, lines: list[SpecLine]) -> dict[int, int]:
        """files.id картинки для кожного рядка (id рядка -> id файлу).

        Те саме правило, що й для мініатюр: фото позиції, перше фото рядка,
        мініатюра 3D-моделі. Окремо, щоб збільшений перегляд (zoom_view.py)
        показував той самий файл, що стоїть у клітинці."""
        if not lines:
            return {}
        parts = {p.id: p for p in self.services.parts.list_all()}
        line_photo: dict[int, int] = {}
        try:
            for photo in self.services.media.list_photos(revision_id):
                if photo.spec_line_id is not None and photo.file_id is not None:
                    line_photo.setdefault(photo.spec_line_id, photo.file_id)
        except USER_ERRORS as exc:
            log.warning("Фото рядків специфікації не прочитано: %s", exc)
        result = {}
        for line in lines:
            part = parts.get(line.part_id) if line.part_id else None
            file_id = part.photo_file_id if part and part.photo_file_id else line_photo.get(line.id)
            if not file_id:
                # v17: мініатюра 3D-моделі друкованої деталі, якщо фото немає.
                file_id = line.model_thumb_file_id
            if file_id:
                result[line.id] = file_id
        return result

    def for_part(self, part: CatalogPart) -> QPixmap | None:
        """Мініатюра позиції номенклатури: її фото, а без нього мініатюра
        3D-моделі (v18). None, якщо немає ні того, ні іншого або файл
        недоступний. Потрібна вікну вибору позиції (part_picker.py)."""
        file_id = part.photo_file_id or part.model_thumb_file_id
        return self._thumb(file_id) if file_id else None

    def _thumb(self, file_id: int) -> QPixmap | None:
        if file_id not in self._cache:
            self._cache[file_id] = self._load(file_id)
        return self._cache[file_id]

    def _load(self, file_id: int) -> QPixmap | None:
        try:
            data = self.services.media.file_bytes(file_id)
        except USER_ERRORS as exc:
            log.warning("Фото %s для специфікації недоступне: %s", file_id, exc)
            return None
        pixmap = QPixmap()
        if not data or not pixmap.loadFromData(data):
            return None
        return pixmap.scaled(THUMB_W, THUMB_H, Qt.AspectRatioMode.KeepAspectRatio,
                             Qt.TransformationMode.SmoothTransformation)
