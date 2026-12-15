"""Спільні перевірки для сервісів каталогу і складу."""

from __future__ import annotations

from ..db import Repositories
from ..models import Item, Revision, User
from .permissions import require_edit_item


class CatalogError(Exception):
    """Дія порушує правила каталогу (цикл у складі, порожня назва...)."""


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


def get_current_revision(repos: Repositories, item_id: int) -> Revision:
    """Робоча ревізія виробу: у ній лежать склад, специфікація, фото і відео.

    Виріб без ревізії буває лише в базі, яку правили руками; для нього
    робоча ревізія створюється тут же, щоб виріб можна було наповнювати.
    """
    get_item(repos, item_id)
    rev = repos.revisions.current_for_item(item_id)
    if rev is None:
        repos.revisions.add(item_id, "", None)
        rev = repos.revisions.current_for_item(item_id)
    return rev


def require_item_editable(repos: Repositories, user: User, item_id: int) -> Item:
    """Виріб, якщо користувачу дозволено його правити (роль, автор, замок)."""
    item = get_item(repos, item_id)
    require_edit_item(user, item)
    return item


def require_revision_editable(repos: Repositories, user: User, revision_id: int) -> Revision:
    """Ревізія, якщо користувач може правити її виріб.

    Статусу «зафіксована» з версії схеми 8 більше немає: від правок виріб
    захищає лише замок адміністратора (items.edit_locked).
    """
    rev = get_revision(repos, revision_id)
    require_item_editable(repos, user, rev.item_id)
    return rev
