"""Шар доступу до бази даних. Лише модулі цього пакета пишуть SQL.

Repositories збирає всі репозиторії над одним з'єднанням, щоб сервісам
передавати один об'єкт.
"""

from __future__ import annotations

from dataclasses import dataclass

from .database import SQLITE, Database, DatabaseError, is_postgres_url, mask_url
from .feedback_repo import CommentsRepo, RatingsRepo
from .files_repo import FilesRepo
from .folders_repo import FoldersRepo
from .items_repo import ItemsRepo
from .media_repo import MediaRepo
from .part_groups_repo import PartGroupsRepo
from .parts_repo import PartsRepo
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
    comments: CommentsRepo
    ratings: RatingsRepo
    parts: PartsRepo
    part_groups: PartGroupsRepo


def open_database(url: str, search_path: str | None = None) -> Repositories:
    """Відкриває базу, створює відсутні таблиці і повертає репозиторії.

    search_path: схема PostgreSQL (лише тести). Помилки: DatabaseError.
    """
    db = Database(url, search_path)
    try:
        create_schema(db)
    except Exception as exc:
        db.close()
        if db.dialect == SQLITE or isinstance(exc, DatabaseError):
            raise
        # Помилка хмарної бази (обрив, немає прав) стає DatabaseError, щоб
        # інтерфейс показав вікно вибору бази, а не впав.
        raise DatabaseError(f"Не вдалось підготувати таблиці в PostgreSQL: {exc}") from exc
    return Repositories(
        db=db,
        users=UsersRepo(db),
        items=ItemsRepo(db),
        revisions=RevisionsRepo(db),
        spec=SpecRepo(db),
        media=MediaRepo(db),
        files=FilesRepo(db),
        folders=FoldersRepo(db),
        comments=CommentsRepo(db),
        ratings=RatingsRepo(db),
        parts=PartsRepo(db),
        part_groups=PartGroupsRepo(db),
    )
