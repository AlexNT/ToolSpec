"""Блок «Виготовлення» у формі позиції номенклатури.

З 24.12.2026 (схема v20, прохання Oleksii) замість галочки «Друкована
деталь» список типу виготовлення: «Не виготовляється», 3D друк,
фрезування, точіння, лазерна різка (models.MANUFACTURE_LABELS). Вага,
ціна грама і пластик видно лише для 3D друку, файл моделі для будь-якого
типу. Ім'я класу і модуля лишилось від друкованої деталі.

Історія блоку нижче.

Прохання Oleksii (21.12.2026): галочка «Друкована деталь», а коли вона
стоїть, поля ваги деталі, пластику і файл 3D-моделі STL чи STEP. Мініатюра
моделі малюється автоматично при виборі файлу (model_thumb.py).

Спершу (v17) блок стояв у діалозі рядка специфікації, того ж дня його
перенесли в позицію номенклатури (v18), а з діалогу рядка прибрали: рядок
бере друк зі своєї позиції в SpecService. line тут може бути і SpecLine, і
CatalogPart: поля друку в них однакові, читання файлів у PrintModelService
працює з обома.

Блок нічого не пише сам: values() дає поля для сервісу, а model_change()
каже, що робити з моделлю після збереження. Так нова позиція спершу
отримує id, а модель прикріплюється вже до неї (parts_dialog._apply_model,
PartsService.set_model).

Тип «Не виготовляється» ховає поля (до v20 так робила знята галочка);
після збереження сервіс очищає вагу, пластик і посилання на модель (services/print_fields.py).

Перегляд моделі (21.12.2026, прохання Oleksii): замість картинки 160x120
вікно 400x300 з поворотом мишею, стандартними ракурсами, стилем і
кольором (model_view.py). Мініатюра малюється в model_change(), тобто
в момент збереження, з тим ракурсом і виглядом, що стоять у вікні. Для
вже збереженої моделі файл читається з папки при відкритті форми; якщо
його повернули чи змінили вигляд, після збереження пишеться нова
мініатюра (сам файл моделі той самий, однаковий вміст не пишеться вдруге).

Ціна за грам (22.12.2026, прохання Oleksii): поле в гривнях за грам, під
ним ціна деталі (вага на ціну грама). values() передає її копійками в
print_price_g_cents, а рядок специфікації з цією позицією отримує ціну
з ваги (SpecService). Поле є лише в позиції номенклатури: у spec_lines
такої колонки немає.
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QUrl, Qt
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QApplication, QComboBox, QDoubleSpinBox, QFileDialog, QFormLayout, QHBoxLayout,
    QLabel, QPushButton, QVBoxLayout, QWidget,
)

from ..models import (
    MANUFACTURE_LABELS, MANUFACTURE_PRINT, MAX_PRINT_PRICE_G_CENTS, MAX_PRINT_WEIGHT_MG, PRINT_MATERIALS, PrintedFields, format_money,
    printed_price_cents,
)
from ..services.media_limits import check_model, read_checked
from ..services.model3d import ModelError, load_model
from .common import USER_ERRORS, Session, guarded
from .model_view import ModelViewPanel

MODEL_FILTER = "3D-моделі (*.stl *.step *.stp);;Усі файли (*)"


class PrintPartBox(QWidget):
    """Тип виготовлення і поля деталі: вага, пластик і ціна для 3D друку, модель.

    line: рядок специфікації або позиція номенклатури, що редагується
    (None для нового). Ім'я параметра лишилось від v17.
    """

    def __init__(self, session: Session, line: PrintedFields | None = None, parent=None):
        super().__init__(parent)
        self.session = session
        self.line = line
        # (вміст, розширення, PNG або None) для нового файлу, (None, "", None)
        # для «прибрати», None: модель не змінювали.
        self._change: tuple[bytes | None, str, bytes | None] | None = None
        # Звідки взято щойно вибраний файл: «Відкрити» до збереження рядка.
        self._chosen_path: Path | None = None
        # Збережена модель (вміст, розширення), прочитана для повороту, і чи
        # змінювали ракурс або вигляд після відкриття форми.
        self._saved: tuple[bytes, str] | None = None
        self._view_dirty = False

        # Тип виготовлення (v20): дані пунктів це коди з MANUFACTURE_LABELS.
        self.manufacture_combo = QComboBox()
        for code, label in MANUFACTURE_LABELS.items():
            self.manufacture_combo.addItem(label, code)
        index = self.manufacture_combo.findData(getattr(line, "manufacture", "") if line else "")
        self.manufacture_combo.setCurrentIndex(max(index, 0))

        self.weight_spin = QDoubleSpinBox()
        self.weight_spin.setDecimals(1)
        self.weight_spin.setRange(0, MAX_PRINT_WEIGHT_MG / 1000)
        self.weight_spin.setSuffix(" г")
        self.weight_spin.setValue((line.print_weight_mg / 1000) if line else 0)

        # Ціна за грам у гривнях, дві цифри після коми, як копійки в базі.
        self.price_spin = QDoubleSpinBox()
        self.price_spin.setDecimals(2)
        self.price_spin.setRange(0, MAX_PRINT_PRICE_G_CENTS / 100)
        self.price_spin.setSuffix(" грн/г")
        self.price_spin.setValue(getattr(line, "print_price_g_cents", 0) / 100 if line else 0)
        self.price_spin.setToolTip("З ваги і ціни за грам рахується ціна деталі в специфікації")
        self.cost_label = QLabel()

        self.material_combo = QComboBox()
        self.material_combo.setEditable(True)
        self.material_combo.addItems(PRINT_MATERIALS)
        self.material_combo.setEditText(line.print_material if line else "")
        self.material_combo.lineEdit().setPlaceholderText("Наприклад, PETG")

        self.view_panel = ModelViewPanel()
        self.viewer = self.view_panel.viewer
        self.file_label = QLabel()
        self.file_label.setWordWrap(True)
        self.choose_btn = QPushButton("Вибрати файл...")
        self.remove_btn = QPushButton("Прибрати")
        self.open_btn = QPushButton("Відкрити")
        self.open_btn.setToolTip("Відкрити модель програмою, пов'язаною з STL чи STEP у системі")

        model_buttons = QVBoxLayout()
        model_buttons.addWidget(self.file_label)
        for btn in (self.choose_btn, self.remove_btn, self.open_btn):
            model_buttons.addWidget(btn)
        model_buttons.addStretch(1)
        model_row = QWidget()
        model_layout = QHBoxLayout(model_row)
        model_layout.setContentsMargins(0, 0, 0, 0)
        model_layout.addWidget(self.view_panel)
        model_layout.addLayout(model_buttons, 1)

        self.details = QWidget()
        form = QFormLayout(self.details)
        form.setContentsMargins(0, 0, 0, 0)
        form.addRow("Вага деталі", self.weight_spin)
        form.addRow("Ціна за грам", self.price_spin)
        form.addRow("Ціна деталі", self.cost_label)
        form.addRow("Пластик", self.material_combo)
        form.addRow("Модель STL/STEP", model_row)
        self._form = form
        # Рядки, що мають сенс лише для 3D друку.
        self._print_rows = (self.weight_spin, self.price_spin, self.cost_label,
                            self.material_combo)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.manufacture_combo)
        layout.addWidget(self.details)

        self.manufacture_combo.currentIndexChanged.connect(self._on_manufacture_changed)
        self.weight_spin.valueChanged.connect(self._update_cost)
        self.price_spin.valueChanged.connect(self._update_cost)
        self._update_cost()
        self.choose_btn.clicked.connect(self._choose)
        self.remove_btn.clicked.connect(self._remove)
        self.open_btn.clicked.connect(self._open)
        self.viewer.view_changed.connect(self._on_view_changed)
        self._show_saved_model()
        self._on_manufacture_changed()

    # ---- стан ----

    def manufacture(self) -> str:
        """Код вибраного типу виготовлення; '' не виготовляється."""
        return self.manufacture_combo.currentData() or ""

    def is_print(self) -> bool:
        return self.manufacture() == MANUFACTURE_PRINT

    def _on_manufacture_changed(self, *_args) -> None:
        """Показує модель для будь-якого типу, а вагу, ціну й пластик лише для 3D друку."""
        self.details.setVisible(bool(self.manufacture()))
        for widget in self._print_rows:
            self._form.setRowVisible(widget, self.is_print())
        window = self.window()
        if window is not self:
            # Висота під показані чи сховані поля; ширину не зменшуємо, бо
            # adjustSize обрізав кнопку «Додати в каталог...» поруч з назвою.
            hint = window.sizeHint()
            window.resize(max(window.width(), hint.width()), hint.height())

    def _price_g_cents(self) -> int:
        return round(self.price_spin.value() * 100)

    def _update_cost(self, *_args) -> None:
        """Ціна деталі під полем ціни за грам: вага на ціну грама."""
        weight_mg = round(self.weight_spin.value() * 1000)
        price = self._price_g_cents()
        if weight_mg and price:
            self.cost_label.setText(f"{format_money(printed_price_cents(weight_mg, price))} грн")
        else:
            self.cost_label.setText("не рахується: потрібні вага і ціна за грам")

    def _has_model(self) -> bool:
        if self._change is not None:
            return self._change[0] is not None
        return bool(self.line and self.line.model_file_id)

    def _update_buttons(self) -> None:
        has = self._has_model()
        self.remove_btn.setEnabled(has)
        self.open_btn.setEnabled(has)

    def _on_view_changed(self) -> None:
        self._view_dirty = True

    def _set_preview(self, png: bytes | None, text: str = "") -> None:
        """Без розібраної моделі: готова мініатюра або текст у вікні перегляду."""
        self.view_panel.show_static(png, text)

    def _show_saved_model(self) -> None:
        """Модель, уже збережена в рядку: ім'я файлу і мініатюра з папки."""
        if not (self.line and self.line.model_file_id):
            self.file_label.setText("Файл моделі не вибрано")
            self._set_preview(None, "Немає моделі")
            self._update_buttons()
            return
        self._show_model_of(self.line, "")

    def _show_model_of(self, source: PrintedFields, note: str) -> None:
        """Ім'я файлу і мініатюра моделі source (рядка чи позиції) з папки."""
        models = self.session.services.print_models
        name = models.model_name(source)
        self.file_label.setText(name + note)
        self.file_label.setToolTip("")
        try:
            png = models.thumb_bytes(source)
        except USER_ERRORS as exc:
            # Диск не синхронізував мініатюру: діалог має відкритись усе одно.
            self._set_preview(None, "Мініатюра недоступна")
            self.file_label.setToolTip(str(exc))
        else:
            self._set_preview(png, "Без мініатюри")
        self._load_saved_model(source, Path(name).suffix)
        self._update_buttons()

    def _load_saved_model(self, source: PrintedFields, suffix: str) -> None:
        """Читає збережену модель з папки, щоб її можна було повертати.

        Не вдалося (Диск не віддав файл, геометрію не розібрано): лишається
        збережена мініатюра, форма працює як раніше.
        """
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            data = self.session.services.print_models.model_bytes(source)
            model = load_model(data, suffix)
        except (*USER_ERRORS, ModelError) as exc:
            self.file_label.setToolTip(str(exc))
            return
        finally:
            QApplication.restoreOverrideCursor()
        self._saved = (data, suffix.lower())
        self.view_panel.set_model(model)
        self._view_dirty = False

    # ---- дії ----

    def _ask_path(self) -> str:
        """Діалог вибору файлу; окремо, щоб тести могли підмінити."""
        path, _ = QFileDialog.getOpenFileName(self, "Файл 3D-моделі", "", MODEL_FILTER)
        return path

    def _choose(self) -> None:
        path = self._ask_path()
        if path:
            guarded(self, lambda: self.load_file(Path(path)))

    def load_file(self, path: Path) -> None:
        """Читає модель і показує її у вікні перегляду. MediaError, якщо формат
        чи розмір не той.

        Якщо геометрію не вдалося розібрати, модель усе одно прикріплюється,
        лише без мініатюри, а причина пишеться під полем.
        """
        data = read_checked(path, check_model)
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            model = load_model(data, path.suffix)
            note = ""
        except ModelError as exc:
            model, note = None, f"Мініатюру не вдалося зробити: {exc}"
        finally:
            QApplication.restoreOverrideCursor()
        self._change = (data, path.suffix.lower(), None)
        self._chosen_path = path
        self.file_label.setText(path.name + (f"\n{note}" if note else ""))
        if model is None:
            self._set_preview(None, "Без мініатюри")
        else:
            self.view_panel.set_model(model)
        self._update_buttons()

    def _remove(self) -> None:
        self._change = (None, "", None)
        self._chosen_path = None
        self._saved = None
        self.file_label.setText("Модель буде прибрано після збереження")
        self._set_preview(None, "Немає моделі")
        self._update_buttons()

    def _open(self) -> None:
        if self._chosen_path is not None:
            path = self._chosen_path
        else:
            ok, path = guarded(self, lambda: self.session.services.print_models.model_path(
                self.line))
            if not ok:
                return
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))

    # ---- результат ----

    def values(self) -> dict:
        """Поля виготовлення для SpecService чи PartsService (вага в міліграмах).

        Поля друку йдуть лише для 3D друку; для інших типів сервіс їх
        очищає сам (print_fields.py).
        """
        if not self.is_print():
            return {"manufacture": self.manufacture()}
        return {
            "manufacture": MANUFACTURE_PRINT,
            "print_weight_mg": round(self.weight_spin.value() * 1000),
            "print_material": self.material_combo.currentText().strip(),
            "print_price_g_cents": self._price_g_cents(),
        }

    def model_change(self) -> tuple[bytes | None, str, bytes | None] | None:
        """Що зробити з моделлю після збереження; None: нічого.

        (вміст, розширення, PNG або None): поставити модель з мініатюрою,
        намальованою зараз з ракурсом і виглядом вікна перегляду. (None, "",
        None): прибрати. Збережену модель, яку лише повернули, повертає
        знову з новою мініатюрою. Без типу виготовлення нічого: сервіс сам
        від'єднує модель від деталі, що не виготовляється.
        """
        if not self.manufacture():
            return None
        if self._change is not None:
            data, suffix, _thumb = self._change
            if data is None:
                return self._change
            return (data, suffix, self.viewer.thumbnail_png())
        if self._saved is not None and self._view_dirty:
            return (*self._saved, self.viewer.thumbnail_png())
        return None
