"""Спільні перевірки для сервісів каталогу і складу."""

from __future__ import annotations

from ..db import Repositories
from ..models import Item, Revision, User
from .permissions import require_edit_item


class CatalogError(Exception):
    """Дія порушує правила каталогу (правка зафіксованої ревізії, цикл у складі...)."""


def get_revision(repos: Repositories, revision_id: int) -> Revision:
    rev = repos.revisions.get(revision_id)
    if rev is None:
        raise CatalogError(f"Ревізію {revision_id} не знайдено")
    return rev


def get_item(repos: Repositories, item_id: int) -> Item:
    item = repos.items.get(item_id)
    if item is None:
        raise CatalogError(f"Виріб {item_id} не знайдено")
    return item


def require_draft(repos: Repositories, revision_id: int) -> Revision:
    """Повертає ревізію, якщо вона ще чернетка.

    Зафіксована ревізія незмінна: саме це гарантує, що склад і ціна старої
    ревізії лишаються такими, якими були на момент збирання.
    """
    rev = get_revision(repos, revision_id)
    if rev.is_released:
        raise CatalogError(
            f"Ревізія {rev.label} зафіксована, зміни можливі лише в новій ревізії"
        )
    return rev


def require_item_editable(repos: Repositories, user: User, item_id: int) -> Item:
    """Виріб, якщо користувачу дозволено його правити (роль, автор, замок)."""
    item = get_item(repos, item_id)
    require_edit_item(user, item)
    return item


def require_revision_editable(repos: Repositories, user: User, revision_id: int) -> Revision:
    """Ревізія, якщо користувач може правити її виріб і вона ще чернетка.

    Права перевіряються першими: людині без прав корисніше почути саме про
    права, а не про статус ревізії.
    """
    rev = get_revision(repos, revision_id)
    require_item_editable(repos, user, rev.item_id)
    return require_draft(repos, revision_id)
