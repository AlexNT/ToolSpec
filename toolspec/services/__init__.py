"""Бізнес-логіка. AppServices збирає всі сервіси над однією базою, інтерфейс
отримує лише цей об'єкт і до репозиторіїв напряму не звертається."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from ..db import Repositories, open_database
from .auth_service import AuthService
from .catalog_service import CatalogService
from .exchange_rate import ExchangeRates
from .feedback_service import FeedbackService
from .folder_service import FolderService
from .legacy_files import migrate_legacy_files
from .drive_store import DriveStore, make_store
from .media_layout import MediaLayout
from .media_service import MediaService
from .model_archive import ModelArchiveService
from .part_group_service import PartGroupService
from .parts_service import PartsService
from .print_models import PrintModelService
from .report_service import ReportService
from .spec_service import SpecService


@dataclass
class AppServices:
    repos: Repositories
    auth: AuthService
    catalog: CatalogService
    spec: SpecService
    folders: FolderService
    media: MediaService
    feedback: FeedbackService
    parts: PartsService
    part_groups: PartGroupService
    # Поточний курс долара (v15): один об'єкт на CatalogService, SpecService і вікна.
    rates: ExchangeRates
    # Звіти по специфікації (дані без Qt; PDF у toolspec/export/spec_pdf.py).
    reports: ReportService
    # Перенесення фото і відео на Диску за деревом каталогів (media_layout.py).
    layout: MediaLayout
    # 3D-моделі друкованих деталей у рядках специфікації (v17, print_models.py).
    print_models: PrintModelService
    # Усі 3D-моделі специфікації одним zip (model_archive.py).
    model_archive: ModelArchiveService

    def close(self) -> None:
        self.repos.db.close()


def build_services(database_url: str, legacy_files_dir: Path | None = None,
                   temp_dir: Path | None = None, search_path: str | None = None,
                   files_root: Path | None = None,
                   drive: DriveStore | None = None) -> AppServices:
    """legacy_files_dir: папка фото версії 1, звідки вони переносяться в базу.
    temp_dir: куди розпаковувати відео для перегляду (None: системна тимчасова).
    search_path: схема PostgreSQL, лише для тестів.
    files_root: локальна копія спільної папки для фото і відео (Google Диск).
    drive: та сама папка через Drive API, для комп'ютерів без локальної копії.
    Якщо немає ні того, ні іншого, додати файл не можна, а старі файли з
    бази читаються як і раніше.
    Помилки: DatabaseError, якщо базу не вдалось відкрити."""
    repos = open_database(database_url, search_path)
    if legacy_files_dir is not None:
        migrate_legacy_files(repos, legacy_files_dir)
    store = make_store(files_root, drive)
    media = MediaService(repos, temp_dir, store)
    rates = ExchangeRates()
    # Розкладка файлів на Диску за деревом каталогів, спільна для виробів і каталогів.
    layout = MediaLayout(repos, store)
    catalog = CatalogService(repos, rates, layout)
    folders = FolderService(repos, layout)
    # Фото позицій номенклатури пишуться в ту саму спільну папку, що й фото виробів.
    parts = PartsService(repos, media)
    return AppServices(
        repos=repos,
        auth=AuthService(repos),
        catalog=catalog,
        spec=SpecService(repos, rates),
        folders=folders,
        media=media,
        feedback=FeedbackService(repos),
        parts=parts,
        part_groups=PartGroupService(repos),
        rates=rates,
        reports=ReportService(repos, catalog, folders, media, parts, rates),
        layout=layout,
        print_models=PrintModelService(repos, media),
        model_archive=ModelArchiveService(repos, media),
    )
