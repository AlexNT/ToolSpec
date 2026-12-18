"""Вкладка «Специфікація» картки виробу.

Посилання на комплектуючі з 18.12.2026 (прохання Oleksii) видно прямо в
таблиці, колонка «Посилання»: подвійний клік по ній відкриває адресу в
браузері, по будь-якій іншій колонці відкриває рядок на правку. Окремої
вкладки «Посилання» більше немає.

Колонка «Позначення» з 18.12.2026 показується лише тоді, коли хоч один
рядок виробу має позначення зі старих часів: нові рядки його не мають
(назва береться з номенклатури, див. spec_line_dialog.py).

Колонки «Тип» (деталь, покупний виріб, матеріал) з 18.12.2026 немає
(прохання Oleksii). Колонка spec_lines.line_type у базі лишилась зі
значенням за замовчуванням, інтерфейс її не показує і не змінює.
"""

from __future__ import annotations

from PySide6.QtCore import QUrl, Qt, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QAbstractItemView, QApplication, QHBoxLayout, QHeaderView, QLabel, QPushButton,
    QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from ..models import SpecLine, format_money
from .common import Session, confirm, guarded
from .spec_line_dialog import SpecLineDialog

_HEADERS = ["№", "Позначення", "Назва", "К-сть", "Од.", "Ціна", "Сума", "Бухг.",
            "Посилання", "Примітка"]
_URL_COL = _HEADERS.index("Посилання")


def _cell(text: str, line_id: int | None = None) -> QTableWidgetItem:
    cell = QTableWidgetItem(text)
    if line_id is not None:
        cell.setData(Qt.ItemDataRole.UserRole, line_id)
    return cell


def _qty(value: float) -> str:
    # 2.0 показуємо як «2», 1.5 як «1,5»: так читається звичніше.
    return f"{value:g}".replace(".", ",")


class SpecTab(QWidget):
    """Таблиця специфікації з кнопками правки. changed() після будь-якої зміни."""

    changed = Signal()

    def __init__(self, session: Session, parent=None):
        super().__init__(parent)
        self.session = session
        self.revision_id = 0
        self.editable = False

        self.table = QTableWidget(0, len(_HEADERS))
        self.table.setHorizontalHeaderLabels(_HEADERS)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        self.total_label = QLabel()
        self.add_btn = QPushButton("Додати")
        self.edit_btn = QPushButton("Змінити")
        self.delete_btn = QPushButton("Видалити")

        buttons = QHBoxLayout()
        for btn in (self.add_btn, self.edit_btn, self.delete_btn):
            btn.setVisible(session.can_edit)
            buttons.addWidget(btn)
        buttons.addStretch(1)
        buttons.addWidget(self.total_label)
        layout = QVBoxLayout(self)
        layout.addWidget(self.table)
        layout.addLayout(buttons)

        self.add_btn.clicked.connect(self._add)
        self.edit_btn.clicked.connect(self._edit)
        self.delete_btn.clicked.connect(self._delete)
        self.table.cellDoubleClicked.connect(self._on_double_click)

    def show_revision(self, revision_id: int, editable: bool) -> None:
        self.revision_id = revision_id
        self.editable = editable
        for btn in (self.add_btn, self.edit_btn, self.delete_btn):
            btn.setEnabled(editable)
        self._fill()

    def _fill(self) -> None:
        lines = self.session.services.spec.list_lines(self.revision_id) if self.revision_id else []
        self.table.setRowCount(len(lines))
        for row, line in enumerate(lines):
            values = [
                str(line.position), line.designation, line.name,
                _qty(line.quantity), line.unit, format_money(line.unit_price_cents),
                format_money(line.total_cents), "так" if line.to_accounting else "-",
                line.url, line.note,
            ]
            for col, text in enumerate(values):
                self.table.setItem(row, col, _cell(text, line.id if col == 0 else None))
            if line.url:
                # Колір посилання з палітри: видно, що по ньому можна клікнути,
                # і в темній темі теж.
                url_cell = self.table.item(row, _URL_COL)
                url_cell.setForeground(QApplication.palette().link())
                # Підкреслення, як у браузері: колір сам по собі в таблиці легко
                # сплутати з виділенням.
                font = url_cell.font()
                font.setUnderline(True)
                url_cell.setFont(font)
                url_cell.setToolTip("Подвійний клік відкриває посилання в браузері")
        # Колонка 1 «Позначення»: лише для старих рядків, де воно заповнене.
        self.table.setColumnHidden(1, not any(line.designation for line in lines))
        self.table.resizeColumnsToContents()
        total = sum(line.total_cents for line in lines)
        self.total_label.setText(f"Разом за специфікацією: {format_money(total)} грн")

    def _current_line(self) -> SpecLine | None:
        row = self.table.currentRow()
        if row < 0:
            return None
        line_id = self.table.item(row, 0).data(Qt.ItemDataRole.UserRole)
        return self.session.services.repos.spec.get_line(line_id)

    def _on_double_click(self, row: int, col: int) -> None:
        """Клік по заповненому посиланню відкриває браузер, решта відкриває правку."""
        url = self.table.item(row, _URL_COL).text() if col == _URL_COL else ""
        if url:
            # Сервіс пропускає лише http(s), тож file:// чи запуск програм тут неможливі.
            QDesktopServices.openUrl(QUrl(url))
        else:
            self._edit()

    def _add(self) -> None:
        dialog = SpecLineDialog(self.session, parent=self)
        if dialog.exec():
            ok, _ = guarded(self, lambda: self.session.services.spec.add_line(
                self.session.user, self.revision_id, **dialog.values()))
            if ok:
                self._fill()
                self.changed.emit()

    def _edit(self, *_args) -> None:
        line = self._current_line()
        if line is None or not self.editable:
            return
        dialog = SpecLineDialog(self.session, line, parent=self)
        if dialog.exec():
            ok, _ = guarded(self, lambda: self.session.services.spec.update_line(
                self.session.user, line.id, **dialog.values()))
            if ok:
                self._fill()
                self.changed.emit()

    def _delete(self) -> None:
        line = self._current_line()
        if line is None or not confirm(self, f"Видалити рядок «{line.name}» разом з його фото?"):
            return
        ok, _ = guarded(self, lambda: self.session.services.spec.delete_line(
            self.session.user, line.id))
        if ok:
            self._fill()
            self.changed.emit()
