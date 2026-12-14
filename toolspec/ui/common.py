"""Спільне для вікон: сесія користувача і показ помилок сервісів.

Сервіси повідомляють про порушення правил винятками з українським текстом.
guarded ловить саме їх і показує як попередження; інші винятки (помилки в
коді) не ловляться, щоб їх було видно в консолі, а не ховало вікно.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable

from PySide6.QtWidgets import QMessageBox, QWidget

from ..models import User
from ..services import AppServices
from ..services.auth_service import AuthError
from ..services.media_limits import MediaError
from ..services.guards import CatalogError
from ..services.permissions import AccessDenied, can_edit

USER_ERRORS = (CatalogError, AuthError, AccessDenied, MediaError, ValueError)


@dataclass
class Session:
    """Хто працює і через які сервіси. Передається в усі вікна."""

    services: AppServices
    user: User

    @property
    def can_edit(self) -> bool:
        """Чи має роль право правити взагалі (показувати кнопки правки)."""
        return can_edit(self.user)

    def can_edit_item(self, item_id: int) -> bool:
        """Чи може користувач правити саме цей виріб (автор, замок адміністратора)."""
        return bool(item_id) and self.services.catalog.can_edit_item(self.user, item_id)

    def can_edit_revision(self, revision_id: int) -> bool:
        """Ревізія доступна для правки: виріб дозволений і ревізія ще чернетка."""
        if not revision_id:
            return False
        rev = self.services.catalog.get_revision(revision_id)
        return not rev.is_released and self.can_edit_item(rev.item_id)


def guarded(parent: QWidget, action: Callable[[], Any]) -> tuple[bool, Any]:
    """Виконує action; при помилці правил показує повідомлення.

    Повертає (успіх, результат action).
    """
    try:
        return True, action()
    except USER_ERRORS as exc:
        QMessageBox.warning(parent, "ToolSpec", str(exc))
        return False, None


def confirm(parent: QWidget, text: str) -> bool:
    answer = QMessageBox.question(parent, "ToolSpec", text)
    return answer == QMessageBox.StandardButton.Yes
