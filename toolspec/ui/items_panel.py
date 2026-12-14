"""Ліва панель: таблиця оснасток і модулів з фільтром за типом і пошуком.

Колонки: тип, позначення, назва, напрям, автор (логін того, хто створив
виріб) і стан редагування (чи закрив його адміністратор).
"""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QComboBox, QHBoxLayout, QHeaderView, QLineEdit, QTreeWidget, QTreeWidgetItem,
    QVBoxLayout, QWidget,
)

from ..models import DISCIPLINE_LABELS, KIND_LABELS, KIND_MODULE, KIND_TOOL
from .common import Session

HEADERS = ["Тип", "Позначення", "Назва", "Напрям", "Автор", "Редагування"]
COL_AUTHOR = 4
COL_LOCK = 5


class ItemsPanel(QWidget):
    """Випромінює item_selected(id виробу) або item_selected(0), коли вибір знято."""

    item_selected = Signal(int)

    def __init__(self, session: Session, parent=None):
        super().__init__(parent)
        self.session = session

        self.kind_combo = QComboBox()
        self.kind_combo.addItem("Усі", None)
        self.kind_combo.addItem("Оснастки", KIND_TOOL)
        self.kind_combo.addItem("Модулі", KIND_MODULE)
        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("Пошук за позначенням або назвою")
        # QTreeWidget без вкладеності замість QTableWidget: рядок виділяється
        # цілим і є сортування кліком по заголовку без додаткового коду.
        self.list = QTreeWidget()
        self.list.setHeaderLabels(HEADERS)
        self.list.setRootIsDecorated(False)
        self.list.setSortingEnabled(True)
        self.list.sortByColumn(1, Qt.SortOrder.AscendingOrder)
        self.list.header().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)

        top = QHBoxLayout()
        top.addWidget(self.kind_combo)
        top.addWidget(self.search_edit, 1)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addLayout(top)
        layout.addWidget(self.list)

        self.kind_combo.currentIndexChanged.connect(self.reload)
        self.search_edit.textChanged.connect(self.reload)
        self.list.currentItemChanged.connect(self._on_current)

    def current_item_id(self) -> int:
        current = self.list.currentItem()
        return current.data(0, Qt.ItemDataRole.UserRole) if current else 0

    def reload(self, select_id: int | None = None) -> None:
        """Перечитує список. select_id: який виріб виділити (за замовчуванням поточний)."""
        keep = select_id if isinstance(select_id, int) and select_id else self.current_item_id()
        self.list.blockSignals(True)
        self.list.clear()
        items = self.session.services.catalog.list_items(
            self.kind_combo.currentData(), self.search_edit.text()
        )
        selected = None
        for item in items:
            row = QTreeWidgetItem([
                KIND_LABELS[item.kind], item.code, item.name,
                DISCIPLINE_LABELS[item.discipline], item.author_login or "-",
                "закрито" if item.edit_locked else "відкрито",
            ])
            row.setData(0, Qt.ItemDataRole.UserRole, item.id)
            self.list.addTopLevelItem(row)
            if item.id == keep:
                selected = row
        for col in (0, 1, 3, COL_AUTHOR, COL_LOCK):
            self.list.resizeColumnToContents(col)
        if selected is not None:
            self.list.setCurrentItem(selected)
        self.list.blockSignals(False)
        # Сигнал вручну: при blockSignals зміна поточного рядка не повідомлялась.
        self.item_selected.emit(self.current_item_id())

    def _on_current(self, *_args) -> None:
        self.item_selected.emit(self.current_item_id())
