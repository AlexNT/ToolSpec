"""Вікно номенклатури і форма однієї позиції.

Каталог відкривається кнопкою «Номенклатура» на панелі головного вікна.
Адміністратор бачить запропоновані позиції вгорі зі станом «очікує
схвалення», схвалює, править і видаляє. Конструктор бачить той самий
список і може лише запропонувати нову позицію або відкликати свою
пропозицію, поки її не схвалили. Усі правила перевіряє
services/parts_service.py, тут лише кнопки.

Ціни, посилання, типу і примітки у формі позиції немає з 18.12.2026
(прохання Oleksii): вони задаються в самому рядку специфікації
(spec_line_dialog.py). Одиниця виміру з 28.12.2026 (теж прохання Oleksii)
вписується тут і підставляється в рядок, коли позицію вибирають. Віджет
фото позиції лежить у part_photo.py.

Групи і підгрупи (v13): дерево ліворуч (part_groups_panel.py) фільтрує
таблицю, у формі позиції є список «Група». Нова позиція за замовчуванням
потрапляє в групу, вибрану в дереві.

Копіювання (18.12.2026): кнопка «Копіювати» і пункт контекстного меню
таблиці відкривають форму нової позиції з назвою «<назва> (копія)», групою
і фото вибраної. Запис через PartsService.copy, права ті самі, що в
«Додати»/«Запропонувати».

КТ і друкована деталь (v18, 21.12.2026, прохання Oleksii): у формі поле
«КТ» (внутрішній номер, ним теж шукають у вікні каталогу) і той самий
блок «Друкована деталь», що в рядку специфікації (print_part_box.py).
Модель записується після збереження позиції (_apply_model), як і фото.

Подвійний клік по колонці «Фото» або по фото праворуч (21.12.2026)
збільшує фото, а для друкованої деталі показує велику 3D-модель
(zoom_view.py). Це для всіх ролей; подвійний клік по іншим колонкам, як і
раніше, відкриває правку в адміністратора.
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView, QComboBox, QDialog, QHBoxLayout, QLabel, QLineEdit,
    QMenu, QMessageBox, QPushButton, QSplitter, QTableWidget, QTableWidgetItem, QVBoxLayout,
    QWidget,
)

from ..models import DEFAULT_UNIT, MAX_UNIT, PART_STATUS_LABELS, UNITS, CatalogPart
from ..services.permissions import can_moderate_parts
from .column_widths import ColumnWidths
from .common import USER_ERRORS, Session, confirm, guarded
from .dialogs import _FormDialog
from .part_groups_panel import PartGroupsPanel
from .part_photo import PartPhotoBox, make_preview_label, show_photo
from .print_part_box import PrintPartBox
from .table_fit import fit_columns, grow_after_show
from .zoom_view import on_double_click, open_zoom


class PartEditDialog(_FormDialog):
    """Нова позиція (part=None) або правка наявної: назва, КТ, одиниця, група, фото.

    name: початкова назва нової позиції, наприклад те, що людина вже
    набрала в полі назви рядка специфікації.
    photo: байти наявного фото для показу (читає викликач через сервіс).
    groups: пари (id, шлях) з PartGroupService.choices; group_id: група,
    вибрана спочатку (для нової позиції це група з дерева вікна).
    values() дає поля для PartsService, photo_change() нове фото або None,
    якщо фото не чіпали. Саме фото обробляє PartPhotoBox (part_photo.py),
    методи нижче лише передають йому виклики, щоб викликачам і тестам не
    треба було знати про вкладений віджет.
    """

    def __init__(self, part: CatalogPart | None = None, name: str = "", photo: bytes = b"",
                 parent=None, groups: list[tuple[int, str]] | None = None,
                 group_id: int | None = None, session: Session | None = None,
                 print_source: CatalogPart | None = None):
        """session: потрібна блоку «Виготовлення» (читання моделі з папки);
        без неї (старі тести) блоку немає. print_source: позиція, чиї поля
        друку й одиницю показати, якщо це не part (копія показує поля джерела)."""
        super().__init__("Позиція номенклатури", parent)
        self.name_edit = QLineEdit(part.name if part else name)
        self.kt_edit = QLineEdit(part.kt if part else "")
        self.kt_edit.setPlaceholderText("Внутрішній номер")
        # Одиниця виміру: список лише підказує, можна вписати свою.
        unit_source = part or print_source
        self.unit_combo = QComboBox()
        self.unit_combo.setEditable(True)
        self.unit_combo.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.unit_combo.addItems(UNITS)
        self.unit_combo.lineEdit().setMaxLength(MAX_UNIT)
        self.unit_combo.setCurrentText(unit_source.unit if unit_source else DEFAULT_UNIT)
        # Перший пункт «(без групи)» з даними None, далі групи шляхом «Група / Підгрупа».
        self.group_combo = QComboBox()
        self.group_combo.addItem("(без групи)", None)
        for gid, path in groups or []:
            self.group_combo.addItem(path, gid)
        wanted = part.group_id if part else group_id
        index = self.group_combo.findData(wanted) if wanted is not None else 0
        self.group_combo.setCurrentIndex(max(index, 0))
        self.photo_box = PartPhotoBox(photo)
        self.photo_label = self.photo_box.label
        self.clear_btn = self.photo_box.clear_btn
        self.form.addRow("Назва", self.name_edit)
        self.form.addRow("КТ", self.kt_edit)
        self.form.addRow("Одиниця виміру", self.unit_combo)
        self.form.addRow("Група", self.group_combo)
        self.form.addRow("Фото", self.photo_box)
        self.print_box: PrintPartBox | None = None
        if session is not None:
            self.print_box = PrintPartBox(session, print_source or part)
            self.form.addRow("Виготовлення", self.print_box)

    def values(self) -> dict:
        values = {"name": self.name_edit.text(), "kt": self.kt_edit.text(),
                  "unit": self.unit_combo.currentText(),
                  "group_id": self.group_combo.currentData()}
        if self.print_box is not None:
            values.update(self.print_box.values())
        return values

    def model_change(self):
        """Зміна 3D-моделі для PartsService.set_model або None (див. PrintPartBox)."""
        return self.print_box.model_change() if self.print_box is not None else None

    def photo_change(self) -> tuple[bytes | None, str] | None:
        """None: фото не змінювали. (None, ""): прибрати. (байти, ".png"): нове."""
        return self.photo_box.change

    def set_photo(self, data: bytes, suffix: str) -> None:
        self.photo_box.set_photo(data, suffix)

    def paste(self) -> bool:
        return self.photo_box.paste()

    def clear_photo(self, *_args) -> None:
        self.photo_box.clear()


def _apply_photo(session: Session, parent, part_id: int, dialog: PartEditDialog) -> bool:
    """Записує зміну фото з форми, якщо вона є. False, якщо сервіс відмовив."""
    change = dialog.photo_change()
    if change is None:
        return True
    data, suffix = change
    ok, _ = guarded(parent, lambda: session.services.parts.set_photo(
        session.user, part_id, data, suffix or ".png"))
    return ok


def _apply_model(session: Session, parent, part_id: int, dialog: PartEditDialog) -> bool:
    """Записує зміну 3D-моделі з форми (v18). False, якщо сервіс відмовив.

    Як і фото, окремим кроком після збереження позиції: при помилці Диска
    позиція лишається, а людина бачить причину.
    """
    change = dialog.model_change()
    if change is None:
        return True
    data, suffix, thumb = change
    ok, _ = guarded(parent, lambda: session.services.parts.set_model(
        session.user, part_id, data, suffix, thumb))
    return ok


def propose_part(session: Session, parent, name: str = "",
                 group_id: int | None = None) -> CatalogPart | None:
    """Форма нової позиції і запис через сервіс. Спільна для вікна каталогу і
    діалогу рядка специфікації.

    Повертає створену позицію або None (скасовано чи помилка). Якщо позиція
    чекає схвалення, людині пояснюється, що вибрати її поки не можна. Фото
    пишеться вже після створення позиції: якщо його не вдалось зберегти
    (наприклад, немає папки Диска), позиція лишається без фото, і людина
    бачить чому.
    """
    dialog = PartEditDialog(name=name, parent=parent,
                            groups=session.services.part_groups.choices(), group_id=group_id,
                            session=session)
    if not dialog.exec():
        return None
    ok, part = guarded(parent, lambda: session.services.parts.propose(
        session.user, **dialog.values()))
    if not ok:
        return None
    return _after_create(session, parent, part, dialog)


def _after_create(session: Session, parent, part: CatalogPart,
                  dialog: PartEditDialog) -> CatalogPart:
    """Спільний кінець створення і копіювання: фото з форми і пояснення
    конструкторові, що позиція чекає схвалення."""
    _apply_photo(session, parent, part.id, dialog)
    _apply_model(session, parent, part.id, dialog)
    if part.is_pending:
        QMessageBox.information(
            parent, "ToolSpec",
            f"Позицію «{part.name}» надіслано адміністратору на схвалення. Після"
            " схвалення вона з'явиться в списку назв.")
    return session.services.parts.get(part.id)


def copy_part(session: Session, parent, source: CatalogPart,
              photo: bytes = b"") -> CatalogPart | None:
    """Форма копії позиції source і запис через PartsService.copy.

    photo: байти фото джерела лише для показу у формі. Якщо фото у формі
    не чіпали, копія посилається на той самий файл, що й джерело (без
    повторного запису в папку Диска); якщо змінили чи прибрали, зміна
    стосується лише копії.
    Повертає нову позицію або None.
    """
    parts = session.services.parts
    dialog = PartEditDialog(name=parts.copy_name(source.id), photo=photo, parent=parent,
                            groups=session.services.part_groups.choices(),
                            group_id=source.group_id, session=session, print_source=source)
    dialog.setWindowTitle(f"Копія позиції «{source.name}»")
    dialog.name_edit.selectAll()  # назву майже завжди міняють: одразу під заміну
    if not dialog.exec():
        return None
    ok, part = guarded(parent, lambda: parts.copy(
        session.user, source.id, **dialog.values()))
    if not ok:
        return None
    return _after_create(session, parent, part, dialog)


# «КТ» і «Друк» (v18, з v20 «Виготовлення») в кінці, щоб не зсувати колонки,
# на які спираються тести.
_HEADERS = ["Назва", "Група", "Фото", "Стан", "Вніс", "КТ", "Виготовлення"]
_PHOTO_COL = _HEADERS.index("Фото")


class PartsDialog(QDialog):
    def __init__(self, session: Session, parent=None):
        super().__init__(parent)
        self.session = session
        self.moderator = can_moderate_parts(session.user)
        self.setWindowTitle("Номенклатура")
        self.parts: list[CatalogPart] = []
        self.group_paths: dict[int, str] = {}
        self.groups_panel = PartGroupsPanel(session)

        self.filter_edit = QLineEdit()
        self.filter_edit.setPlaceholderText("Пошук за назвою або КТ")
        self.table = QTableWidget(0, len(_HEADERS))
        self.table.setHorizontalHeaderLabels(_HEADERS)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        # Ширина стовпців за вмістом (table_fit.py), без Stretch на «Назві»:
        # так вона обрізалась до «Гвинт ...» (скарга Oleksii 22.12.2026).
        self.widths = ColumnWidths(self.table, "parts", session)
        self._grown = False
        # Фото вибраної позиції праворуч від таблиці.
        self.preview = make_preview_label()

        # Адміністратор додає одразу в каталог, конструктор лише пропонує.
        self.add_btn = QPushButton("Додати" if self.moderator else "Запропонувати")
        self.edit_btn = QPushButton("Змінити")
        self.copy_btn = QPushButton("Копіювати")
        self.approve_btn = QPushButton("Схвалити")
        self.delete_btn = QPushButton("Видалити" if self.moderator else "Відкликати пропозицію")
        close_btn = QPushButton("Закрити")
        self.edit_btn.setVisible(self.moderator)
        self.approve_btn.setVisible(self.moderator)
        self.add_btn.setVisible(session.can_edit)
        self.copy_btn.setVisible(session.can_edit)
        self.delete_btn.setVisible(session.can_edit)

        hint = QLabel(
            "Нові позиції від конструкторів з'являються в списку назв специфікації"
            " після схвалення адміністратором.")
        hint.setWordWrap(True)
        buttons = QHBoxLayout()
        for btn in (self.add_btn, self.copy_btn, self.edit_btn, self.approve_btn, self.delete_btn):
            buttons.addWidget(btn)
        buttons.addStretch(1)
        buttons.addWidget(close_btn)
        # Праворуч від дерева груп: пошук, таблиця і фото вибраної позиції.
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
        splitter.setSizes([260, 840])
        self.splitter = splitter
        layout = QVBoxLayout(self)
        layout.addWidget(splitter, 1)
        layout.addWidget(hint)
        layout.addLayout(buttons)

        self.filter_edit.textChanged.connect(self._apply_filter)
        # Нова чи перейменована група змінює і шляхи в колонці «Група».
        self.groups_panel.group_selected.connect(lambda _v: self._fill(self._selected_id()))
        self.table.itemSelectionChanged.connect(self._show_preview)
        self.add_btn.clicked.connect(self._add)
        self.edit_btn.clicked.connect(self._edit)
        self.copy_btn.clicked.connect(self._copy)
        self.approve_btn.clicked.connect(self._approve)
        self.delete_btn.clicked.connect(self._delete)
        close_btn.clicked.connect(self.accept)
        self.table.doubleClicked.connect(self._on_double_click)
        on_double_click(self.preview, self.zoom_selected)
        if session.can_edit:
            self.table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
            self.table.customContextMenuRequested.connect(self._context_menu)
        self.resize(1100, 520)
        self._fill()

    def _fill(self, select_id: int | None = None) -> None:
        self.parts = self.session.services.parts.list_all()
        self.group_paths = self.session.services.part_groups.paths()
        self.table.setRowCount(len(self.parts))
        for row, part in enumerate(self.parts):
            values = (
                part.name, self.group_paths.get(part.group_id, ""),
                "так" if part.photo_file_id is not None else "-",
                PART_STATUS_LABELS.get(part.status, part.status), part.proposer_login,
                part.kt, part.manufacture_summary,
            )
            for col, text in enumerate(values):
                cell = QTableWidgetItem(text)
                cell.setData(Qt.ItemDataRole.UserRole, part.id)
                self.table.setItem(row, col, cell)
            if part.id == select_id:
                self.table.selectRow(row)
        fit_columns(self.table)
        self.widths.apply()  # виставлені мишею важливіші за вміст
        self._apply_filter()
        self._show_preview()

    def showEvent(self, event) -> None:  # noqa: N802 (ім'я з Qt)
        """Після першого показу вікно ширшає під таблицю (table_fit.py)."""
        super().showEvent(event)
        if not self._grown:
            self._grown = True
            grow_after_show(self.table, self.splitter)

    def _apply_filter(self, *_args) -> None:
        """Ховає рядки поза вибраною групою (з підгрупами) і ті, де ні назва,
        ні КТ не містять введеного в пошуку (без урахування регістру)."""
        needle = self.filter_edit.text().strip().lower()
        groups = self.groups_panel.filter_ids()
        for row, part in enumerate(self.parts):
            hidden = (groups is not None and part.group_id not in groups) or (
                bool(needle) and needle not in part.name.lower()
                and needle not in part.kt.lower())
            self.table.setRowHidden(row, hidden)

    def visible_names(self) -> list[str]:
        """Назви позицій, що зараз видно в таблиці (для тестів і перевірок)."""
        return [p.name for row, p in enumerate(self.parts) if not self.table.isRowHidden(row)]

    def _current(self) -> CatalogPart | None:
        row = self.table.currentRow()
        if not (0 <= row < len(self.parts)) or self.table.isRowHidden(row):
            return None  # прихована фільтром позиція не має змінюватись кнопками
        return self.parts[row]

    def _selected_id(self) -> int | None:
        part = self._current()
        return part.id if part else None

    def _photo_bytes(self, part: CatalogPart) -> bytes:
        """Фото позиції або b"" з причиною в журналі: недоступна папка Диска
        не має заважати працювати з назвами."""
        try:
            return self.session.services.parts.photo_bytes(part)
        except USER_ERRORS as exc:
            self.preview.setToolTip(str(exc))
            return b""

    def _show_preview(self) -> None:
        part = self._current()
        self.preview.setToolTip("")
        if part is None:
            show_photo(self.preview, b"", "Виберіть позицію")
            return
        data = self._photo_bytes(part)
        if part.photo_file_id is None and part.model_thumb_file_id is not None:
            # Без фото показуємо мініатюру 3D-моделі друкованої позиції (v18).
            try:
                data = self.session.services.print_models.thumb_bytes(part)
            except USER_ERRORS as exc:
                self.preview.setToolTip(str(exc))
        if part.photo_file_id is not None and not data:
            show_photo(self.preview, b"", "Фото недоступне: " + self.preview.toolTip())
        else:
            show_photo(self.preview, data)

    def _add(self) -> None:
        part = propose_part(self.session, self, self.filter_edit.text().strip(),
                            self.groups_panel.current_group_id())
        if part is not None:
            self._fill(part.id)

    def _on_double_click(self, index) -> None:
        """По колонці «Фото» збільшення, по решті правка (лише адміністратор)."""
        if index.column() == _PHOTO_COL and self.zoom_selected() is not None:
            return
        if self.moderator:
            self._edit()

    def zoom_selected(self):
        """Збільшене фото або 3D-модель вибраної позиції; вікно або None."""
        part = self._current()
        if part is None:
            return None
        return open_zoom(self.session, self, part.name,
                         part.photo_file_id or part.model_thumb_file_id, part)

    def _edit(self, *_args) -> None:
        part = self._current()
        if part is None or not self.moderator:
            return
        dialog = PartEditDialog(part, photo=self._photo_bytes(part), parent=self,
                                groups=self.session.services.part_groups.choices(),
                                session=self.session)
        if dialog.exec():
            ok, _ = guarded(self, lambda: self.session.services.parts.update(
                self.session.user, part.id, **dialog.values()))
            if ok:
                _apply_photo(self.session, self, part.id, dialog)
                _apply_model(self.session, self, part.id, dialog)
                self._fill(part.id)

    def _copy(self, *_args) -> None:
        part = self._current()
        if part is None or not self.session.can_edit:
            return
        new = copy_part(self.session, self, part, self._photo_bytes(part))
        if new is not None:
            self._fill(new.id)

    def build_context_menu(self) -> QMenu:
        """Контекстне меню таблиці. Окремо від показу, щоб тести бачили пункти."""
        menu = QMenu(self)
        has_part = self._current() is not None
        menu.addAction("Копіювати", self._copy).setEnabled(has_part)
        if self.moderator:
            menu.addAction("Змінити", self._edit).setEnabled(has_part)
        return menu

    def _context_menu(self, pos) -> None:
        row = self.table.rowAt(pos.y())
        if row >= 0:
            self.table.selectRow(row)  # меню стосується рядка під курсором
        menu = self.build_context_menu()
        menu.exec(self.table.viewport().mapToGlobal(pos))
        menu.deleteLater()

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
