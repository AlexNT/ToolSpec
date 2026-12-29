"""Дані для звітів по специфікації виробу (прохання Oleksii 18.12.2026).

Тут лише збирання даних, без Qt: шапка (виріб, каталог, автор, дата, курс),
рядки з гривневими цінами за поточним курсом НБУ і, для повного звіту, фото.
Перетворення на PDF лежить у toolspec/export/spec_pdf.py, кнопки у
вкладці «Специфікація» (ui/spec_tab.py).

Два види звіту:
- повний: фото виробу, у кожному рядку фото позиції номенклатури (або,
  якщо в позиції фото немає, перше фото, прив'язане до рядка), усі колонки,
  включно з посиланням і приміткою;
- скорочений: назва, КТ, кількість, одиниця, ціна, сума, без фото.

В обох звітах після специфікації йде окрема таблиця деталей, які
виготовляють (прохання Oleksii 29.12.2026): SpecReport.made_lines, з вагою
рядка (вага однієї деталі на кількість). У скороченому це теж лише рядки з
галочкою бухгалтерії, і вага внизу рахується за ними. Вага в базі є лише для 3D друку.

КТ (з 29.12.2026) береться з позиції номенклатури, у самому рядку його немає.

Повний містить усі рядки специфікації. Скорочений лише ті, що мають галочку
«Переносити у звіт для бухгалтерії» (SpecLine.to_accounting, прохання Oleksii
29.12.2026): сума рахується за ними ж, а номери йдуть підряд, без пропусків
на місці відкинутих рядків.

Фото читаються зі спільної папки на Google Диску. Якщо файл недоступний
(Диск не синхронізував, папку не знайдено), звіт усе одно будується, а
замість фото стоїть прочерк; кількість таких фото є в missing_photos.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from ..db import Repositories
from ..models import CatalogPart, SpecLine
from .catalog_service import CatalogService
from .exchange_rate import ExchangeRates
from .file_store import FileStoreError
from .folder_service import FolderService
from .guards import CatalogError
from .media_service import MediaService
from .parts_service import PartsService

# Скільки фото виробу класти в повний звіт. Більше на аркуші вже не
# читається, а PDF росте на мегабайти.
MAX_ITEM_PHOTOS = 12

# Чим може закінчитись читання фото: файл не синхронізовано, запису немає,
# диск недоступний. Інше (помилка бази) має дійти до людини як є.
_PHOTO_ERRORS = (FileStoreError, CatalogError, OSError)


@dataclass
class ReportLine:
    """Рядок звіту: вже пораховані гривні і, для повного звіту, фото."""

    position: int
    name: str
    quantity: float
    unit: str
    unit_price_uah_cents: int | None  # None: ціна в $, а курсу немає
    total_uah_cents: int | None
    url: str = ""
    note: str = ""
    designation: str = ""
    kt: str = ""                      # КТ позиції номенклатури, «» якщо не заданий
    photo: bytes | None = None        # None: фото немає або недоступне
    photo_missing: bool = False       # фото є в базі, але файл не прочитався
    manufacture: str = ""             # «3D друк, PETG»; «» для покупної позиції
    weight_mg: int = 0                # вага однієї деталі, 0: не вказана

    @property
    def total_weight_mg(self) -> int:
        """Вага всіх деталей рядка; 0, якщо вагу однієї не вказано."""
        return round(self.quantity * self.weight_mg)


@dataclass
class SpecReport:
    """Усе, що потрібно для друку звіту."""

    full: bool
    code: str
    name: str
    folder: str           # шлях каталогу, «» якщо виріб поза каталогами
    author: str           # items.author, довільний текст
    added_by: str         # хто вніс виріб у програму
    description: str
    created_at: datetime  # коли сформовано звіт, місцевий час
    rate: float | None    # гривень за 1 $
    rate_date: str        # дата курсу НБУ
    lines: list[ReportLine] = field(default_factory=list)
    item_photos: list[bytes] = field(default_factory=list)
    missing_photos: int = 0
    skipped_lines: int = 0  # рядки без галочки бухгалтерії, не взяті у скорочений

    @property
    def total_uah_cents(self) -> int | None:
        """Сума за рядками звіту; None, якщо хоч один рядок без курсу не рахується."""
        totals = [line.total_uah_cents for line in self.lines]
        return None if None in totals else sum(totals)

    @property
    def made_lines(self) -> list[ReportLine]:
        """Рядки для таблиці виготовлених деталей, з тих, що ввійшли у звіт."""
        return [line for line in self.lines if line.manufacture]

    @property
    def title(self) -> str:
        kind = "Специфікація" if self.full else "Специфікація (скорочена)"
        return f"{kind}: {self.code} {self.name}".strip()


class ReportService:
    def __init__(self, repos: Repositories, catalog: CatalogService, folders: FolderService,
                 media: MediaService, parts: PartsService, rates: ExchangeRates):
        self.repos = repos
        self.catalog = catalog
        self.folders = folders
        self.media = media
        self.parts = parts
        self.rates = rates

    def build(self, item_id: int, full: bool, now: datetime | None = None) -> SpecReport:
        """Збирає звіт по робочій ревізії виробу.

        full: True для повного звіту з фото, False для скороченого.
        now: час формування (для тестів); за замовчуванням місцевий поточний.
        Помилки: CatalogError, якщо виробу немає.
        Права не перевіряються: читати специфікацію може кожна роль.
        """
        item = self.catalog.get_item(item_id)
        revision = self.catalog.current_revision(item_id)
        current = self.rates.current
        rate = current.rate if current else None
        report = SpecReport(
            full=full, code=item.code, name=item.name,
            folder=self.folders.path(item.folder_id), author=item.author,
            added_by=item.author_full, description=item.description,
            created_at=now or datetime.now(), rate=rate,
            rate_date=current.date if current else "",
        )
        spec_lines = self.repos.spec.list_lines(revision.id)
        # Уся номенклатура одним запитом: окремий на кожен рядок ішов би в хмару.
        parts = {part.id: part for part in self.repos.parts.list()}
        line_photos: dict[int, int] = {}
        if full:
            photos = self.media.list_photos(revision.id)
            item_photo_list = [p for p in photos if p.spec_line_id is None][:MAX_ITEM_PHOTOS]
            for photo in item_photo_list:
                data = self._read(report, lambda p=photo: self.media.photo_bytes(p))
                if data:
                    report.item_photos.append(data)
            # Перше фото кожного рядка: запасний варіант, якщо в позиції фото немає.
            by_id = {p.id: p for p in photos}
            for photo in photos:
                if photo.spec_line_id is not None:
                    line_photos.setdefault(photo.spec_line_id, photo.id)
            report.lines = [self._line(report, line, rate, parts, line_photos, by_id)
                            for line in spec_lines]
        else:
            chosen = [line for line in spec_lines if line.to_accounting]
            report.skipped_lines = len(spec_lines) - len(chosen)
            report.lines = [self._line(report, line, rate, parts) for line in chosen]
            for number, line in enumerate(report.lines, start=1):
                line.position = number
        return report

    def _line(self, report: SpecReport, line: SpecLine, rate: float | None,
              parts: dict[int, CatalogPart],
              line_photos: dict[int, int] | None = None, photos_by_id: dict | None = None
              ) -> ReportLine:
        part = parts.get(line.part_id)
        result = ReportLine(
            position=line.position, name=line.name, quantity=line.quantity, unit=line.unit,
            unit_price_uah_cents=line.unit_price_uah_cents(rate),
            total_uah_cents=line.total_uah_cents(rate),
            url=line.url, note=_note_with_print(line), designation=line.designation,
            kt=part.kt if part else "",
            manufacture=_manufacture_text(line), weight_mg=line.print_weight_mg,
        )
        if line_photos is None:
            return result
        if part is not None and part.photo_file_id is not None:
            data = self._read(report, lambda: self.parts.photo_bytes(part))
        elif line.id in line_photos:
            photo = photos_by_id[line_photos[line.id]]
            data = self._read(report, lambda: self.media.photo_bytes(photo))
        elif line.model_thumb_file_id is not None:
            # v17: друкована деталь без фото показується мініатюрою моделі.
            data = self._read(report, lambda: self.media.file_bytes(line.model_thumb_file_id))
        else:
            return result
        if data:
            result.photo = data
        else:
            result.photo_missing = True
        return result

    @staticmethod
    def _read(report: SpecReport, read) -> bytes | None:
        """Читає фото; недоступне рахує в missing_photos і повертає None."""
        try:
            data = read()
        except _PHOTO_ERRORS:
            data = b""
        if not data:
            report.missing_photos += 1
            return None
        return data


def _manufacture_text(line: SpecLine) -> str:
    """Тип виготовлення з пластиком, без ваги: у неї в таблиці свої стовпці."""
    return ", ".join(text for text in (line.manufacture_label, line.print_material) if text)


def _note_with_print(line: SpecLine) -> str:
    """Примітка рядка, а для деталі, що виготовляється (v20), ще й
    «Виготовлення: 3D друк, PETG, 12,5 г» чи «Виготовлення: Точіння»."""
    if not line.manufacture:
        return line.note
    printed = f"Виготовлення: {line.manufacture_summary}"
    return f"{line.note}; {printed}" if line.note else printed
