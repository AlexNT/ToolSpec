"""Вікно вибору позиції номенклатури для рядка специфікації (21.12.2026).

Прохання Oleksii: у діалозі рядка (spec_line_dialog.py) вибирати назву
не лише зі списку з автодоповненням, а через інтерфейс з каталогами, як у
вікні «Номенклатура». Тут те саме дерево груп і підгруп ліворуч
(PartGroupsPanel без кнопок керування), праворуч пошук за назвою або КТ,
таблиця позицій вибраної групи з мініатюрами і більше фото вибраної.

Показуються лише схвалені позиції: тільки їх можна поставити в рядок
(SpecService.add_line). Вибір: подвійний клік, Enter або кнопка «Вибрати».
Нічого тут не змінюється в базі, вікно лише повертає вибрану позицію.

Подвійний клік по мініатюрі в колонці «Фото» або по великому фото
праворуч не вибирає позицію, а збільшує картинку, для друкованої деталі
показує велику 3D-модель (zoom_view.py, 21.12.2026).

З 29.12.2026 (прохання Oleksii) вікно відкривається в групі, з якої позицію
вибрали минулого разу, і після перезапуску програми теж (Session.picker_group,
ключ picker_group у toolspec.json). Скасування вікна групу не запам'ятовує.
"""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import (
    QAbstractItemView, QDialog, QDialogButtonBox, QHBoxLayout, QLineEdit,
    QSplitter, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from ..models import CatalogPart
from .column_widths import ColumnWidths
from .common import USER_ERRORS, Session
from .part_groups_panel import NO_GROUP, PartGroupsPanel
from .part_photo import make_preview_label, show_photo
from .spec_thumbs import THUMB_H, THUMB_W, SpecThumbs
from .table_fit import fit_columns, grow_after_show
from .zoom_view import on_double_click, open_zoom

HEADERS = ["Фото", "Назва", "КТ", "Група", "Виготовлення"]
_PHOTO_COL = HEADERS.index("Фото")
_NAME_COL = HEADERS.index("Назва")


class PartPickerDialog(QDialog):
    """Вибір схваленої позиції. selected_id: позиція, яку виділити одразу
    (та, що вже стоїть у рядку). Після exec() вибрана в selected_part()."""

    def __init__(self, session: Session, parent=None, selected_id: int | None = None):
        super().__init__(parent)
        self.session = session
        self.setWindowTitle("Вибір позиції номенклатури")
        self.parts: list[CatalogPart] = sorted(
            session.services.parts.list_approved(), key=lambda p: p.name.lower())
        self.group_paths = session.services.part_groups.paths()
        self.thumbs = SpecThumbs(session.services)

        self.groups_panel = PartGroupsPanel(session, manage=False)
        self._open_group(selected_id)
        self.filter_edit = QLineEdit()
        self.filter_edit.setPlaceholderText("Пошук за назвою або КТ")
        self.filter_edit.setClearButtonEnabled(True)
        self.table = QTableWidget(0, len(HEADERS))
        self.table.setHorizontalHeaderLabels(HEADERS)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setIconSize(QSize(THUMB_W, THUMB_H))
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(THUMB_H + 4)
        # Ширина стовпців за вмістом, вікно під таблицю (table_fit.py, 22.12.2026).
        self.widths = ColumnWidths(self.table, "part_picker", session)
        self._grown = False
        self.preview = make_preview_label()

        self.buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        self.ok_btn = self.buttons.button(QDialogButtonBox.StandardButton.Ok)
        self.ok_btn.setText("Вибрати")
        self.buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("Скасувати")

        right = QWidget()
        middle = QHBoxLayout()
        middle.addWidget(self.table, 1)
        middle.addWidget(self.preview, 0, Qt.AlignmentFlag.AlignTop)
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.addWidget(self.filter_edit)
        right_layout.addLayout(middle)
        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.addWidget(self.groups_panel)
        splitter.addWidget(right)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([240, 760])
        self.splitter = splitter
        layout = QVBoxLayout(self)
        layout.addWidget(splitter, 1)
        layout.addWidget(self.buttons)

        self._fill()
        self.filter_edit.textChanged.connect(self._apply_filter)
        self.groups_panel.group_selected.connect(self._apply_filter)
        self.table.itemSelectionChanged.connect(self._on_selection)
        self.table.doubleClicked.connect(self._on_double_click)
        on_double_click(self.preview, self.zoom_selected)
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        self.resize(1000, 520)
        self._apply_filter()
        if selected_id is not None:
            self.select(selected_id)
        self._on_selection()
        self.filter_edit.setFocus()

    def _open_group(self, selected_id: int | None) -> None:
        """Виділяє в дереві групу минулого вибору.

        Якщо її вже видалили, лишаються «Усі позиції». Позиція, що вже стоїть
        у рядку, має бути видна: коли запам'ятована група (з підгрупами) її
        не містить, відкривається група самої позиції.
        """
        if self.session.picker_group is None:
            return
        self.groups_panel.select(self.session.picker_group)
        current = next((p for p in self.parts if p.id == selected_id), None)
        groups = self.groups_panel.filter_ids()
        if current is not None and groups is not None and current.group_id not in groups:
            self.groups_panel.select(
                current.group_id if current.group_id is not None else NO_GROUP)

    def _fill(self) -> None:
        self.table.setRowCount(len(self.parts))
        for row, part in enumerate(self.parts):
            values = ("", part.name, part.kt, self.group_paths.get(part.group_id, ""),
                      part.manufacture_summary)
            for col, text in enumerate(values):
                cell = QTableWidgetItem(text)
                cell.setData(Qt.ItemDataRole.UserRole, part.id)
                self.table.setItem(row, col, cell)
            pixmap = self.thumbs.for_part(part)
            if pixmap is not None:
                self.table.item(row, _PHOTO_COL).setData(
                    Qt.ItemDataRole.DecorationRole, pixmap)
        # Стовпець мініатюр сталий: за вмістом він підігнався б під саму картинку.
        fit_columns(self.table, fixed={_PHOTO_COL: THUMB_W + 12})
        self.widths.apply()  # виставлені мишею важливіші за вміст

    def showEvent(self, event) -> None:  # noqa: N802 (ім'я з Qt)
        """Після першого показу вікно ширшає під таблицю (table_fit.py)."""
        super().showEvent(event)
        if not self._grown:
            self._grown = True
            grow_after_show(self.table, self.splitter)

    def _apply_filter(self, *_args) -> None:
        """Ховає позиції поза вибраною групою (з підгрупами) і ті, де ні
        назва, ні КТ не містять введеного (без урахування регістру). Якщо
        виділена позиція сховалась, виділяється перша видима, щоб Enter
        одразу брав те, що людина бачить."""
        needle = self.filter_edit.text().strip().casefold()
        groups = self.groups_panel.filter_ids()
        for row, part in enumerate(self.parts):
            hidden = (groups is not None and part.group_id not in groups) or (
                bool(needle) and needle not in part.name.casefold()
                and needle not in part.kt.casefold())
            self.table.setRowHidden(row, hidden)
        if self.selected_part() is None:
            visible = [r for r in range(len(self.parts)) if not self.table.isRowHidden(r)]
            if visible:
                self.table.selectRow(visible[0])
            else:
                self.table.clearSelection()
                self.table.setCurrentCell(-1, -1)
        self._on_selection()

    def visible_names(self) -> list[str]:
        """Назви позицій, що зараз видно (для тестів)."""
        return [p.name for row, p in enumerate(self.parts) if not self.table.isRowHidden(row)]

    def select(self, part_id: int) -> bool:
        """Виділяє позицію part_id, якщо вона видима. False, якщо ні."""
        for row, part in enumerate(self.parts):
            if part.id == part_id and not self.table.isRowHidden(row):
                self.table.selectRow(row)
                return True
        return False

    def selected_part(self) -> CatalogPart | None:
        """Виділена видима позиція або None."""
        row = self.table.currentRow()
        selected = self.table.selectionModel().selectedRows()
        if not selected or not (0 <= row < len(self.parts)) or self.table.isRowHidden(row):
            return None
        return self.parts[row]

    def _on_selection(self) -> None:
        part = self.selected_part()
        self.ok_btn.setEnabled(part is not None)
        self.preview.setToolTip("")
        if part is None:
            show_photo(self.preview, b"", "Виберіть позицію")
            return
        data = b""
        try:
            if part.photo_file_id is not None:
                data = self.session.services.parts.photo_bytes(part)
            elif part.model_thumb_file_id is not None:
                data = self.session.services.print_models.thumb_bytes(part)
        except USER_ERRORS as exc:
            # Недоступний Диск не заважає вибрати назву: лише пояснення.
            self.preview.setToolTip(str(exc))
            show_photo(self.preview, b"", "Фото недоступне: " + str(exc))
            return
        show_photo(self.preview, data)

    def _on_double_click(self, index) -> None:
        """По мініатюрі збільшення, по решті колонок вибір позиції."""
        if index.column() == _PHOTO_COL and self.zoom_selected() is not None:
            return
        self.accept()

    def zoom_selected(self):
        """Збільшений перегляд вибраної позиції; вікно або None."""
        part = self.selected_part()
        if part is None:
            return None
        return open_zoom(self.session, self, part.name,
                         part.photo_file_id or part.model_thumb_file_id, part)

    def accept(self, *_args) -> None:
        """Закривається лише з вибраною позицією і запам'ятовує її групу в дереві."""
        if self.selected_part() is not None:
            self.session.remember_picker_group(self.groups_panel.current_value())
            super().accept()


def pick_part(session: Session, parent, selected_id: int | None = None) -> CatalogPart | None:
    """Відкриває вікно вибору і повертає вибрану позицію або None (скасовано).
    Окремою функцією, щоб тести діалогу рядка підміняли її без показу вікна."""
    dialog = PartPickerDialog(session, parent, selected_id)
    return dialog.selected_part() if dialog.exec() else None
