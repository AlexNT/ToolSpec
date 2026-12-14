"""Бізнес-логіка. AppServices збирає всі сервіси над однією базою, інтерфейс
отримує лише цей об'єкт і до репозиторіїв напряму не звертається."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from ..db import Repositories, open_database
from .auth_service import AuthService
from .catalog_service import CatalogService
from .composition_service import CompositionService
from .folder_service import FolderService
from .legacy_files import migrate_legacy_files
from .media_service import MediaService


@dataclass
class AppServices:
    repos: Repositories
    auth: AuthService
    catalog: CatalogService
    composition: CompositionService
    folders: FolderService
    media: MediaService

    def close(self) -> None:
        self.repos.db.close()


def build_services(database_url: str, legacy_files_dir: Path | None = None,
                   temp_dir: Path | None = None) -> AppServices:
    """legacy_files_dir: папка фото версії 1, звідки вони переносяться в базу.
    temp_dir: куди розпаковувати відео для перегляду (None: системна тимчасова)."""
    repos = open_database(database_url)
    if legacy_files_dir is not None:
        migrate_legacy_files(repos, legacy_files_dir)
    return AppServices(
        repos=repos,
        auth=AuthService(repos),
        catalog=CatalogService(repos),
        composition=CompositionService(repos),
        folders=FolderService(repos),
        media=MediaService(repos, temp_dir),
    )
