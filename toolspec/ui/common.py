"""Спільне для вікон: сесія користувача і показ помилок сервісів.

Сервіси повідомляють про порушення правил винятками з українським текстом.
guarded ловить саме їх і показує як попередження; інші винятки (помилки в
коді) не ловляться, щоб їх було видно в консолі, а не ховало вікно.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QMessageBox, QWidget

from ..models import User
from ..services import AppServices
from ..services.auth_service import AuthError
from ..services.drive_store import DriveWriteNeeded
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


def guarded(parent: QWidget, action: Callable[[], Any]) -> tuple[bool, Any]:
    """Виконує action; при помилці правил показує повідомлення.

    Якщо для запису на Google Диск ще немає дозволу, питає людину, відкриває
    згоду Google і повторює action один раз (сервіси пишуть файл усередині
    транзакції, тож перша невдала спроба нічого не лишає).
    Повертає (успіх, результат action).
    """
    try:
        try:
            return True, action()
        except DriveWriteNeeded as need:
            if not confirm(parent, f"{need}\n\nВідкрити сторінку Google у браузері і дати дозвіл?"):
                return False, None
            _grant(need)
            return True, action()
    except USER_ERRORS as exc:
        QMessageBox.warning(parent, "ToolSpec", str(exc))
        return False, None


def _grant(need: DriveWriteNeeded) -> None:
    """Чекає згоди в браузері (до 5 хвилин, як і звичайний вхід)."""
    QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
    try:
        need.grant()
    finally:
        QApplication.restoreOverrideCursor()


def confirm(parent: QWidget, text: str) -> bool:
    answer = QMessageBox.question(parent, "ToolSpec", text)
    return answer == QMessageBox.StandardButton.Yes
