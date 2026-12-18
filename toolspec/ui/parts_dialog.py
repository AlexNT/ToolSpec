"""Вікно каталогу комплектації і форма однієї позиції.

Каталог відкривається кнопкою «Комплектація» на панелі головного вікна.
Адміністратор бачить запропоновані позиції вгорі зі станом «очікує
схвалення», схвалює, править і видаляє. Конструктор бачить той самий
список і може лише запропонувати нову позицію або відкликати свою
пропозицію, поки її не схвалили. Усі правила перевіряє
services/parts_service.py, тут лише кнопки.
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView, QDialog, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QMessageBox,
    QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout,
)

from ..models import LINE_TYPE_LABELS, PART_STATUS_LABELS, CatalogPart, format_money, parse_money
from ..services.permissions import can_moderate_parts
from .common import Session, confirm, guarded
from .dialogs import _FormDialog, _combo


class PartEditDialog(_FormDialog):
    """Нова позиція (part=None) або правка наявної. values() для PartsService.

    name: початкова назва нової позиції, наприклад те, що людина вже
    набрала в полі назви рядка специфікації.
    """

    def __init__(self, part: CatalogPart | None = None, name: str = "", parent=None):
        super().__init__("Позиція комплектації", parent)
        self.name_edit = QLineEdit(part.name if part else name)
        self.type_combo = _combo(LINE_TYPE_LABELS, part.line_type if part else "purchased")
        self.unit_edit = QLineEdit(part.unit if part else "шт")
        self.price_edit = QLineEdit(format_money(part.unit_price_cents) if part else "0,00")
        self.url_edit = QLineEdit(part.url if part else "")
        self.url_edit.setPlaceholderText("https://...")
        self.note_edit = QLineEdit(part.note if part else "")
        self.form.addRow("Назва", self.name_edit)
        self.form.addRow("Тип", self.type_combo)
        self.form.addRow("Одиниця", self.unit_edit)
        self.form.addRow("Ціна за од., грн", self.price_edit)
        self.form.addRow("Посилання", self.url_edit)
        self.form.addRow("Примітка", self.note_edit)
        self.resize(480, 260)

    def values(self) -> dict:
        """ValueError, якщо ціна не число."""
        try:
            price = parse_money(self.price_edit.text())
        except ValueError:
            raise ValueError("Ціна має бути числом, наприклад 12,50") from None
        return {
            "name": self.name_edit.text(),
            "line_type": self.type_combo.currentData(),
            "unit": self.unit_edit.text(),
            "unit_price_cents": price,
            "url": self.url_edit.text(),
            "note": self.note_edit.text(),
        }


def propose_part(session: Session, parent, name: str = "") -> CatalogPart | None:
    """Форма нової позиції і запис через сервіс. Спільна для вікна каталогу і
    діалогу рядка специфікації.

    Повертає створену позицію або None (скасовано чи помилка). Якщо позиція
    чекає схвалення, людині пояснюється, що вибрати її поки не можна.
    """
    dialog = PartEditDialog(name=name, parent=parent)
    if not dialog.exec():
        return None
    ok, part = guarded(parent, lambda: session.services.parts.propose(
        session.user, **dialog.values()))
    if ok and part.is_pending:
        QMessageBox.information(
            parent, "ToolSpec",
            f"Позицію «{part.name}» надіслано адміністратору на схвалення. Після"
            " схвалення вона з'явиться в списку назв.")
    return part if ok else None


_HEADERS = ["Назва", "Тип", "Од.", "Ціна", "Посилання", "Стан", "Вніс"]


class PartsDialog(QDialog):
    def __init__(self, session: Session, parent=None):
        super().__init__(parent)
        self.session = session
        self.moderator = can_moderate_parts(session.user)
        self.setWindowTitle("Каталог комплектації")
        self.parts: list[CatalogPart] = []

        self.filter_edit = QLineEdit()
        self.filter_edit.setPlaceholderText("Пошук за назвою")
        self.table = QTableWidget(0, len(_HEADERS))
        self.table.setHorizontalHeaderLabels(_HEADERS)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)

        # Адміністратор додає одразу в каталог, конструктор лише пропонує.
        self.add_btn = QPushButton("Додати" if self.moderator else "Запропонувати")
        self.edit_btn = QPushButton("Змінити")
        self.approve_btn = QPushButton("Схвалити")
        self.delete_btn = QPushButton("Видалити" if self.moderator else "Відкликати пропозицію")
        close_btn = QPushButton("Закрити")
        self.edit_btn.setVisible(self.moderator)
        self.approve_btn.setVisible(self.moderator)
        self.add_btn.setVisible(session.can_edit)
        self.delete_btn.setVisible(session.can_edit)

        hint = QLabel(
            "Нові позиції від конструкторів з'являються в списку назв специфікації"
            " після схвалення адміністратором.")
        hint.setWordWrap(True)
        buttons = QHBoxLayout()
        for btn in (self.add_btn, self.edit_btn, self.approve_btn, self.delete_btn):
            buttons.addWidget(btn)
        buttons.addStretch(1)
        buttons.addWidget(close_btn)
        layout = QVBoxLayout(self)
        layout.addWidget(self.filter_edit)
        layout.addWidget(self.table)
        layout.addWidget(hint)
        layout.addLayout(buttons)

        self.filter_edit.textChanged.connect(self._apply_filter)
        self.add_btn.clicked.connect(self._add)
        self.edit_btn.clicked.connect(self._edit)
        self.approve_btn.clicked.connect(self._approve)
        self.delete_btn.clicked.connect(self._delete)
        close_btn.clicked.connect(self.accept)
        if self.moderator:
            self.table.doubleClicked.connect(self._edit)
        self.resize(900, 480)
        self._fill()

    def _fill(self, select_id: int | None = None) -> None:
        self.parts = self.session.services.parts.list_all()
        self.table.setRowCount(len(self.parts))
        for row, part in enumerate(self.parts):
            values = (
                part.name, LINE_TYPE_LABELS.get(part.line_type, part.line_type), part.unit,
                format_money(part.unit_price_cents), part.url,
                PART_STATUS_LABELS.get(part.status, part.status), part.proposer_login,
            )
            for col, text in enumerate(values):
                cell = QTableWidgetItem(text)
                cell.setData(Qt.ItemDataRole.UserRole, part.id)
                self.table.setItem(row, col, cell)
            if part.id == select_id:
                self.table.selectRow(row)
        self.table.resizeColumnsToContents()
        self._apply_filter(self.filter_edit.text())

    def _apply_filter(self, text: str) -> None:
        """Ховає рядки, де назва не містить введеного (без урахування регістру)."""
        needle = text.strip().lower()
        for row, part in enumerate(self.parts):
            self.table.setRowHidden(row, bool(needle) and needle not in part.name.lower())

    def _current(self) -> CatalogPart | None:
        row = self.table.currentRow()
        return self.parts[row] if 0 <= row < len(self.parts) else None

    def _add(self) -> None:
        part = propose_part(self.session, self, self.filter_edit.text().strip())
        if part is not None:
            self._fill(part.id)

    def _edit(self, *_args) -> None:
        part = self._current()
        if part is None or not self.moderator:
            return
        dialog = PartEditDialog(part, parent=self)
        if dialog.exec():
            ok, _ = guarded(self, lambda: self.session.services.parts.update(
                self.session.user, part.id, **dialog.values()))
            if ok:
                self._fill(part.id)

    def _approve(self) -> None:
        part = self._current()
        if part is None:
            return
        ok, _ = guarded(self, lambda: self.session.services.parts.approve(
            self.session.user, part.id))
        if ok:
            self._fill(part.id)

    def _delete(self) -> None:
        part = self._current()
        if part is None:
            return
        question = (f"Відхилити пропозицію «{part.name}»?" if part.is_pending
                    else f"Видалити позицію «{part.name}» з каталогу?")
        if not confirm(self, question):
            return
        ok, _ = guarded(self, lambda: self.session.services.parts.delete(
            self.session.user, part.id))
        if ok:
            self._fill()
