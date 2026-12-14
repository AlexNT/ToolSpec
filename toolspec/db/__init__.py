"""Шар доступу до бази даних. Лише модулі цього пакета пишуть SQL.

Repositories збирає всі репозиторії над одним з'єднанням, щоб сервісам
передавати один об'єкт.
"""

from __future__ import annotations

from dataclasses import dataclass

from .database import Database
from .files_repo import FilesRepo
from .folders_repo import FoldersRepo
from .items_repo import ItemsRepo
from .media_repo import MediaRepo
from .revisions_repo import RevisionsRepo
from .schema import create_schema
from .spec_repo import SpecRepo
from .users_repo import UsersRepo


@dataclass
class Repositories:
    db: Database
    users: UsersRepo
    items: ItemsRepo
    revisions: RevisionsRepo
    spec: SpecRepo
    media: MediaRepo
    files: FilesRepo
    folders: FoldersRepo


def open_database(url: str) -> Repositories:
    """Відкриває базу, створює відсутні таблиці і повертає репозиторії."""
    db = Database(url)
    create_schema(db)
    return Repositories(
        db=db,
        users=UsersRepo(db),
        items=ItemsRepo(db),
        revisions=RevisionsRepo(db),
        spec=SpecRepo(db),
        media=MediaRepo(db),
        files=FilesRepo(db),
        folders=FoldersRepo(db),
    )
