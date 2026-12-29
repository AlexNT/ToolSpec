"""Таблиця виробів з пошуком. Каталог для фільтра задає FoldersPanel через set_folder.

Колонки: позначення, назва, КТ (items.kt, v21), каталог (шлях), автор
(items.author), хто додав запис, стан редагування (чи закрив його адміністратор) і середня оцінка
зірками з кількістю голосів.
"""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QHeaderView, QLineEdit, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget,
)

from ..models import RatingSummary
from .column_widths import ColumnWidths
from .common import Session
from .table_fit import MAX_COLUMN_WIDTH

# «Автор» це items.author (вписують у формі виробу), «Додав» той, хто створив
# запис (users через items.created_by). З 18.12.2026 це різні колонки, бо
# це можуть бути різні люди (прохання Oleksii).
HEADERS = ["Позначення", "Назва", "КТ", "Каталог", "Автор", "Додав", "Редагування",
           "Оцінка"]
COL_KT = 2
COL_FOLDER = 3
COL_AUTHOR = 4
COL_ADDED_BY = 5
COL_LOCK = 6
COL_RATING = 7


class ItemsPanel(QWidget):
    """Випромінює item_selected(id виробу) або item_selected(0), коли вибір знято."""

    item_selected = Signal(int)

    def __init__(self, session: Session, parent=None):
        super().__init__(parent)
        self.session = session
        self.folder_id: int | None = None  # None: «Усі вироби»

        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("Пошук за позначенням, назвою або КТ")
        # QTreeWidget без вкладеності замість QTableWidget: рядок виділяється
        # цілим і є сортування кліком по заголовку без додаткового коду.
        self.list = QTreeWidget()
        self.list.setHeaderLabels(HEADERS)
        self.list.setRootIsDecorated(False)
        self.list.setSortingEnabled(True)
        self.list.sortByColumn(0, Qt.SortOrder.AscendingOrder)
        # Усі стовпці за вмістом, розтягується лише останній (прохання Oleksii
        # 22.12.2026): зі Stretch на «Назві» вона обрізалась до «Ст...».
        self.list.header().setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        self.widths = ColumnWidths(self.list, "items", session)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.search_edit)
        layout.addWidget(self.list)

        self.search_edit.textChanged.connect(self.reload)
        self.list.currentItemChanged.connect(self._on_current)

    def set_folder(self, folder_id: int | None) -> None:
        self.folder_id = folder_id
        self.reload()

    def current_item_id(self) -> int:
        current = self.list.currentItem()
        return current.data(0, Qt.ItemDataRole.UserRole) if current else 0

    def reload(self, select_id: int | None = None) -> None:
        """Перечитує таблицю. select_id: який виріб виділити (за замовчуванням поточний)."""
        keep = select_id if isinstance(select_id, int) and select_id else self.current_item_id()
        services = self.session.services
        folder_ids = (services.folders.descendant_ids(self.folder_id)
                      if self.folder_id is not None else None)
        self.list.blockSignals(True)
        self.list.clear()
        paths: dict[int | None, str] = {}
        selected = None
        # Оцінки всіх виробів одним запитом, а не запитом на кожен рядок:
        # з хмарною базою кожен запит коштує десятки мілісекунд.
        ratings = services.feedback.rating_summaries()
        for item in services.catalog.list_items(self.search_edit.text(), folder_ids):
            if item.folder_id not in paths:
                paths[item.folder_id] = services.folders.path(item.folder_id)
            row = QTreeWidgetItem([
                item.code, item.name, item.kt or "-", paths[item.folder_id] or "-",
                item.author or "-",
                item.author_display or "-",
                "закрито" if item.edit_locked else "відкрито",
                ratings.get(item.id, RatingSummary()).text,
            ])
            row.setData(0, Qt.ItemDataRole.UserRole, item.id)
            self.list.addTopLevelItem(row)
            if item.id == keep:
                selected = row
        for col in range(len(HEADERS)):
            self.list.resizeColumnToContents(col)
            # Дуже довга назва не має розтягувати таблицю на кілька екранів.
            if self.list.columnWidth(col) > MAX_COLUMN_WIDTH:
                self.list.setColumnWidth(col, MAX_COLUMN_WIDTH)
        self.widths.apply()  # виставлені мишею важливіші за вміст
        if selected is not None:
            self.list.setCurrentItem(selected)
        self.list.blockSignals(False)
        # Сигнал вручну: при blockSignals зміна поточного рядка не повідомлялась.
        self.item_selected.emit(self.current_item_id())

    def refresh_ratings(self) -> None:
        """Оновлює лише колонку оцінок, не чіпаючи вибору і сортування."""
        ratings = self.session.services.feedback.rating_summaries()
        for index in range(self.list.topLevelItemCount()):
            row = self.list.topLevelItem(index)
            item_id = row.data(0, Qt.ItemDataRole.UserRole)
            row.setText(COL_RATING, ratings.get(item_id, RatingSummary()).text)

    def _on_current(self, *_args) -> None:
        self.item_selected.emit(self.current_item_id())
