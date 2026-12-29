"""Вкладка «Специфікація» картки виробу.

Посилання на комплектуючі з 18.12.2026 (прохання Oleksii) видно прямо в
таблиці, колонка «Посилання». Повна адреса там не пишеться, бо довгі адреси
магазинів роздували таблицю: у клітинці лише підкреслений підпис
«Посилання» кольором посилання, а адреса в даних клітинки (UserRole) і в
підказці при наведенні. Клік по підпису відкриває адресу в браузері,
подвійний клік по ньому нічого більше не робить (інакше браузер відкрився б
двічі), подвійний клік по іншій колонці відкриває рядок на правку. Порожнє
посилання дає порожню клітинку. Окремої вкладки «Посилання» немає.

Колонка «Позначення» з 18.12.2026 показується лише тоді, коли хоч один
рядок виробу має позначення зі старих часів: нові рядки його не мають
(назва береться з номенклатури, див. spec_line_dialog.py).

Колонки «Тип» (деталь, покупний виріб, матеріал) з 18.12.2026 немає
(прохання Oleksii). Колонка spec_lines.line_type у базі лишилась зі
значенням за замовчуванням, інтерфейс її не показує і не змінює.

Ціни з 18.12.2026 (схема v15) зберігаються в доларах, а таблиця і сума
показують гривні за поточним курсом НБУ (прохання Oleksii: у звітах усе в
гривнях). Колонка «Ціна, $» показує збережене значення; у старого рядка,
ще не переведеного в $, там «-», а гривнева ціна береться як була.
Без курсу гривні для рядків у $ не рахуються: у клітинках «-», а сума
показує, що курсу немає, замість неповного числа.

Колонка «Фото» (18.12.2026, прохання Oleksii) показує мініатюру 48x36:
фото позиції номенклатури, а без нього перше фото рядка. Читання й кеш у
spec_thumbs.py; без фото чи з недоступним файлом клітинка порожня.
Подвійний клік по мініатюрі (21.12.2026) збільшує її, а для друкованої
деталі з моделлю показує велику 3D-модель з поворотом (zoom_view.py).

Колонка «Виготовлення» (v20, 24.12.2026, до того «Друк»): тип виготовлення,
для 3D друку ще пластик і вага («3D друк, PETG, 12,5 г»). Далі про v17:
друковані деталі (21.12.2026, прохання Oleksii), колонка з
пластиком і вагою («PETG, 12,5 г») показується, лише якщо у виробі є такі
рядки. Мініатюра 3D-моделі йде в колонку «Фото», коли іншого фото в рядку
немає (spec_thumbs.py). З 21.12.2026 друк у діалозі рядка не правиться:
рядок бере його з друкованої позиції номенклатури (spec_service.py).

Колонка «Бухзвіт» (29.12.2026, до того «Бухг.» з текстом «так» або «-»):
зелений значок і «Так» або сірий і «Ні», чи йде рядок у звіт для
бухгалтерії (accounting_mark.py). Лише показ, правиться в діалозі рядка.

Кнопки «Звіт повний» (з фото; до 21.12.2026 «Звіт PDF») і «Звіт скорочений» (18.12.2026,
прохання Oleksii) видно всім ролям: звіт лише читає специфікацію. Сама
робота в ui/report_export.py. Поруч кнопка «3D-моделі (zip)...»
(21.12.2026): з'являється, коли в рядках є 3D-моделі, архів збирає
services/model_archive.py, зберігає ui/model_zip_export.py. Іконки кнопок
малює icons.py кольором палітри, після зміни теми changeEvent їх
перемальовує.

Копіювання і вставка рядків (контекстне меню таблиці) у spec_clipboard.py.
"""

from __future__ import annotations

from PySide6.QtCore import QEvent, QSize, QUrl, Qt, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QAbstractItemView, QApplication, QHBoxLayout, QLabel, QPushButton,
    QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from ..models import SpecLine, format_money, format_usd
from .accounting_mark import HEADER as ACCOUNTING_HEADER
from .accounting_mark import HEADER_TIP, ICON_SIZE, mark_cell
from .column_widths import ColumnWidths
from .common import Session, confirm, guarded
from .icons import make_icon
from .model_zip_export import export_models_zip
from .report_export import export_spec_report
from .spec_clipboard import SpecCopyActions
from .spec_line_dialog import SpecLineDialog
from .spec_thumbs import THUMB_H, THUMB_W, SpecThumbs
from .table_fit import fit_columns
from .zoom_view import open_zoom

_HEADERS = ["№", "Фото", "Позначення", "Назва", "К-сть", "Од.", "Ціна, грн", "Сума, грн",
            "Ціна, $", ACCOUNTING_HEADER, "Виготовлення", "Посилання", "Примітка"]
_PHOTO_COL = _HEADERS.index("Фото")
_DESIGNATION_COL = _HEADERS.index("Позначення")
_NAME_COL = _HEADERS.index("Назва")
_URL_COL = _HEADERS.index("Посилання")
_PRINT_COL = _HEADERS.index("Виготовлення")
_ACCOUNTING_COL = _HEADERS.index(ACCOUNTING_HEADER)
# Що пишеться в клітинці замість повної адреси.
LINK_CAPTION = "Посилання"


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
        self.table.horizontalHeaderItem(_ACCOUNTING_COL).setToolTip(HEADER_TIP)
        # Стосується лише значків колонки «Бухзвіт»: мініатюри фото це QPixmap
        # у власному розмірі.
        self.table.setIconSize(QSize(ICON_SIZE, ICON_SIZE))
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        # Ширина стовпців за вмістом (table_fit.py, прохання Oleksii 22.12.2026):
        # раніше «Назва» розтягувалась лише на залишок і обрізалась. Колонка
        # мініатюр має сталу ширину, рядки на висоту мініатюри.
        self.table.setColumnWidth(_PHOTO_COL, THUMB_W + 8)
        self.widths = ColumnWidths(self.table, "spec", session)
        self.table.verticalHeader().setDefaultSectionSize(THUMB_H + 4)
        self.thumbs = SpecThumbs(session.services)
        self.total_label = QLabel()
        self.add_btn = QPushButton("Додати")
        self.edit_btn = QPushButton("Змінити")
        self.delete_btn = QPushButton("Видалити")
        self.report_btn = QPushButton("Звіт повний...")
        self.report_btn.setToolTip("Повний звіт: фото виробу і позицій, посилання, примітки")
        self.short_report_btn = QPushButton("Звіт скорочений...")
        self.short_report_btn.setToolTip(
            "Лише рядки з «Так» у колонці «Бухзвіт»:\n"
            "назва, КТ, кількість, одиниця, ціна і сума, без фото;\n"
            "нижче таблиця деталей, що виготовляються, з вагою")
        # Видно лише, коли у специфікації є хоч одна 3D-модель (_fill).
        self.models_btn = QPushButton("3D-моделі (zip)...")
        self.models_btn.setToolTip("Зберегти всі 3D-моделі друкованих деталей одним архівом")
        self.models_btn.setVisible(False)

        # Два ряди (29.12.2026): правка з сумою і звіти. В одному ряду вони
        # вимагали від картки понад 700 px ширини, і на екрані 1280x720 з
        # масштабом 125 % (1024 px) головне вікно не вміщалось.
        buttons = QHBoxLayout()
        for btn in (self.add_btn, self.edit_btn, self.delete_btn):
            btn.setVisible(session.can_edit)
            buttons.addWidget(btn)
        buttons.addStretch(1)
        buttons.addWidget(self.total_label)
        exports = QHBoxLayout()
        for btn in (self.report_btn, self.short_report_btn):
            btn.setEnabled(False)
            exports.addWidget(btn)
        exports.addWidget(self.models_btn)
        exports.addStretch(1)
        layout = QVBoxLayout(self)
        layout.addWidget(self.table)
        layout.addLayout(buttons)
        layout.addLayout(exports)

        self.add_btn.clicked.connect(self._add)
        self.edit_btn.clicked.connect(self._edit)
        self.delete_btn.clicked.connect(self._delete)
        self.report_btn.clicked.connect(lambda: self._report(full=True))
        self.short_report_btn.clicked.connect(lambda: self._report(full=False))
        self.models_btn.clicked.connect(self._export_models)
        # Іконки кнопок (21.12.2026, прохання Oleksii): назва з icons.py на кнопку.
        self._button_icons = {
            self.add_btn: "plus", self.edit_btn: "edit", self.delete_btn: "delete",
            self.report_btn: "report_full", self.short_report_btn: "report_short",
            self.models_btn: "zip_models",
        }
        self._apply_icons()
        self.table.cellClicked.connect(self._on_click)
        self.table.cellDoubleClicked.connect(self._on_double_click)
        # Курсор-рука над підписом посилання, як у браузері. cellEntered
        # приходить лише з увімкненим стеженням за мишею.
        self.table.setMouseTracking(True)
        self.table.cellEntered.connect(self._on_cell_entered)
        # Контекстне меню «Копіювати позицію / Вставити» і Ctrl+C, Ctrl+V
        # (18.12.2026), див. spec_clipboard.py.
        self.copy_actions = SpecCopyActions(self)

    def show_revision(self, revision_id: int, editable: bool) -> None:
        self.revision_id = revision_id
        self.editable = editable
        for btn in (self.add_btn, self.edit_btn, self.delete_btn):
            btn.setEnabled(editable)
        for btn in (self.report_btn, self.short_report_btn):
            btn.setEnabled(bool(revision_id))
        self._fill()

    def _fill(self) -> None:
        lines = self.session.services.spec.list_lines(self.revision_id) if self.revision_id else []
        rate = self.session.services.rates.rate
        thumbs = self.thumbs.for_lines(self.revision_id, lines)
        self.models_btn.setVisible(self.session.services.model_archive.has_models(lines))
        self.table.setRowCount(len(lines))
        for row, line in enumerate(lines):
            values = [
                str(line.position), "", line.designation, line.name,
                _qty(line.quantity), line.unit, format_money(line.unit_price_uah_cents(rate)),
                format_money(line.total_uah_cents(rate)), format_usd(line.unit_price_usd_e4),
                "", line.manufacture_summary,
                LINK_CAPTION if line.url else "", line.note,
            ]
            for col, text in enumerate(values):
                self.table.setItem(row, col, _cell(text, line.id if col == 0 else None))
            self.table.setItem(row, _ACCOUNTING_COL, mark_cell(line.to_accounting))
            if line.id in thumbs:
                photo_cell = self.table.item(row, _PHOTO_COL)
                photo_cell.setData(Qt.ItemDataRole.DecorationRole, thumbs[line.id])
                photo_cell.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            if line.url:
                # Колір посилання з палітри: видно, що по ньому можна клікнути,
                # і в темній темі теж.
                url_cell = self.table.item(row, _URL_COL)
                url_cell.setData(Qt.ItemDataRole.UserRole, line.url)
                url_cell.setForeground(QApplication.palette().link())
                # Підкреслення, як у браузері: колір сам по собі в таблиці легко
                # сплутати з виділенням.
                font = url_cell.font()
                font.setUnderline(True)
                url_cell.setFont(font)
                url_cell.setToolTip(line.url)
        # «Позначення»: лише для старих рядків, де воно заповнене.
        self.table.setColumnHidden(_DESIGNATION_COL, not any(line.designation for line in lines))
        # «Виготовлення» (v17 «Друк», з v20 будь-який тип): лише коли у виробі
        # є деталі, що виготовляються.
        self.table.setColumnHidden(_PRINT_COL, not any(line.manufacture for line in lines))
        # За вмістом підігналась би і колонка фото: їй стала ширина.
        fit_columns(self.table, fixed={_PHOTO_COL: THUMB_W + 8})
        self.widths.apply()  # виставлені мишею важливіші за вміст
        totals = [line.total_uah_cents(rate) for line in lines]
        if None in totals:
            self.total_label.setText("Разом за специфікацією: курс $ недоступний")
        else:
            self.total_label.setText(
                f"Разом за специфікацією: {format_money(sum(totals))} грн")

    def _report(self, full: bool) -> None:
        """Звіт по виробу, чия специфікація зараз відкрита."""
        if not self.revision_id:
            return
        ok, revision = guarded(self, lambda: self.session.services.catalog.get_revision(
            self.revision_id))
        if ok:
            export_spec_report(self, self.session, revision.item_id, full)

    def _apply_icons(self) -> None:
        """Малює іконки кнопок кольором поточної палітри."""
        palette = self.palette()
        for btn, name in self._button_icons.items():
            btn.setIcon(make_icon(name, palette))

    def changeEvent(self, event) -> None:
        """Після зміни теми іконки малюються заново: QIcon тримає готові пікселі,
        і без цього на темній темі лишились би темні лінії."""
        super().changeEvent(event)
        if event.type() == QEvent.Type.PaletteChange and hasattr(self, "_button_icons"):
            self._apply_icons()

    def _export_models(self) -> None:
        """Усі 3D-моделі специфікації одним zip (model_zip_export.py)."""
        if not self.revision_id:
            return
        ok, revision = guarded(self, lambda: self.session.services.catalog.get_revision(
            self.revision_id))
        if ok:
            export_models_zip(self, self.session, revision.item_id)

    def _current_line(self) -> SpecLine | None:
        row = self.table.currentRow()
        if row < 0:
            return None
        line_id = self.table.item(row, 0).data(Qt.ItemDataRole.UserRole)
        return self.session.services.repos.spec.get_line(line_id)

    def url_at(self, row: int) -> str:
        """Повна адреса посилання рядка таблиці або "", якщо його немає."""
        cell = self.table.item(row, _URL_COL)
        return (cell.data(Qt.ItemDataRole.UserRole) or "") if cell else ""

    def _on_click(self, row: int, col: int) -> None:
        """Клік по підпису «Посилання» відкриває адресу в браузері."""
        url = self.url_at(row) if col == _URL_COL else ""
        if url:
            # Сервіс пропускає лише http(s), тож file:// чи запуск програм тут неможливі.
            QDesktopServices.openUrl(QUrl(url))

    def _on_double_click(self, row: int, col: int) -> None:
        """Подвійний клік відкриває правку рядка, крім клітинки з посиланням
        і мініатюри.

        По посиланню перший клік уже відкрив браузер (_on_click), тож тут
        нічого не робимо, щоб не відкривати правку поверх браузера. По
        мініатюрі (21.12.2026) відкривається збільшений перегляд, а якщо
        показати нічого, то правка, як раніше.
        """
        if col == _URL_COL and self.url_at(row):
            return
        if col == _PHOTO_COL and self.zoom_row(row) is not None:
            return
        self._edit()

    def zoom_row(self, row: int):
        """Збільшене фото рядка або велика 3D-модель друкованої деталі
        (zoom_view.py). Повертає вікно або None, якщо показати нічого."""
        cell = self.table.item(row, 0)
        if cell is None:
            return None
        line = self.session.services.repos.spec.get_line(cell.data(Qt.ItemDataRole.UserRole))
        if line is None:
            return None
        file_id = self.thumbs.file_ids(self.revision_id, [line]).get(line.id)
        source = line if line.model_file_id is not None else None
        if source is None and line.part_id is not None:
            # Рядок, збережений до того, як позиції дали модель: беремо її з позиції.
            part = self.session.services.repos.parts.get(line.part_id)
            if part is not None and part.model_file_id is not None:
                source = part
        return open_zoom(self.session, self, line.name, file_id, source)

    def _on_cell_entered(self, row: int, col: int) -> None:
        """Рука над посиланням, звичайна стрілка над рештою клітинок."""
        if col == _URL_COL and self.url_at(row):
            self.table.viewport().setCursor(Qt.CursorShape.PointingHandCursor)
        else:
            self.table.viewport().unsetCursor()

    def _add(self) -> None:
        dialog = SpecLineDialog(self.session, parent=self)
        if dialog.exec():
            ok, line_id = guarded(self, lambda: self.session.services.spec.add_line(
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
