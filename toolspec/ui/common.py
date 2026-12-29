"""Спільне для вікон: сесія користувача і показ помилок сервісів.

Сервіси повідомляють про порушення правил винятками з українським текстом.
guarded ловить саме їх і показує як попередження; інші винятки (помилки в
коді) не ловляться, щоб їх було видно в консолі, а не ховало вікно.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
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

log = logging.getLogger(__name__)

USER_ERRORS = (CatalogError, AuthError, AccessDenied, MediaError, ValueError)


@dataclass
class Session:
    """Хто працює і через які сервіси. Передається в усі вікна.

    picker_group: група, в якій востаннє вибрали позицію для рядка
    специфікації (part_picker.py), None, якщо ще не вибирали. on_picker_group
    записує її в toolspec.json (ставить app.py); без нього, як у тестах,
    група пам'ятається лише до закриття програми.

    column_widths і on_column_width: так само для ширини стовпців, виставленої
    мишею (column_widths.py): таблиця -> назва стовпця -> пікселі.
    """

    services: AppServices
    user: User
    picker_group: int | None = None
    on_picker_group: Callable[[int], None] | None = None
    column_widths: dict[str, dict[str, int]] = field(default_factory=dict)
    on_column_width: Callable[[str, str, int | None], None] | None = None

    def remember_picker_group(self, group: int) -> None:
        """Запам'ятовує групу останнього вибору. Збій запису файлу лише в
        журнал: через нього вибір позиції зриватись не повинен."""
        if group == self.picker_group:
            return
        self.picker_group = group
        if self.on_picker_group is None:
            return
        try:
            self.on_picker_group(group)
        except (OSError, ValueError) as exc:  # ValueError: зіпсований JSON
            log.warning("Групу номенклатури не записано в налаштування: %s", exc)

    def remember_column_width(self, table: str, column: str, width: int | None) -> None:
        """Запам'ятовує ширину стовпця, None повертає ширину за вмістом.
        Збій запису файлу, як і з групою, лише в журнал."""
        columns = self.column_widths.setdefault(table, {})
        if columns.get(column) == width:
            return
        if width is None:
            del columns[column]
        else:
            columns[column] = width
        if self.on_column_width is None:
            return
        try:
            self.on_column_width(table, column, width)
        except (OSError, ValueError) as exc:
            log.warning("Ширину стовпця не записано в налаштування: %s", exc)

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
