"""Блок «Друкована деталь» у формі позиції номенклатури.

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

Знята галочка ховає поля; після збереження сервіс очищає вагу, пластик і
посилання на модель (services/print_fields.py).
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QUrl, Qt
from PySide6.QtGui import QDesktopServices, QPixmap
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QDoubleSpinBox, QFileDialog, QFormLayout, QHBoxLayout,
    QLabel, QPushButton, QVBoxLayout, QWidget,
)

from ..models import MAX_PRINT_WEIGHT_MG, PRINT_MATERIALS, PrintedFields
from ..services.media_limits import check_model, read_checked
from ..services.model3d import ModelError
from .common import USER_ERRORS, Session, guarded
from .model_thumb import model_thumbnail_png

# Розмір попереднього перегляду мініатюри в діалозі, половина збереженої 320x240.
PREVIEW_W = 160
PREVIEW_H = 120

MODEL_FILTER = "3D-моделі (*.stl *.step *.stp);;Усі файли (*)"


class PrintPartBox(QWidget):
    """Галочка і поля друкованої деталі.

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

        self.check = QCheckBox("Друкована деталь")
        self.check.setChecked(bool(line and line.is_printed))

        self.weight_spin = QDoubleSpinBox()
        self.weight_spin.setDecimals(1)
        self.weight_spin.setRange(0, MAX_PRINT_WEIGHT_MG / 1000)
        self.weight_spin.setSuffix(" г")
        self.weight_spin.setValue((line.print_weight_mg / 1000) if line else 0)

        self.material_combo = QComboBox()
        self.material_combo.setEditable(True)
        self.material_combo.addItems(PRINT_MATERIALS)
        self.material_combo.setEditText(line.print_material if line else "")
        self.material_combo.lineEdit().setPlaceholderText("Наприклад, PETG")

        self.preview = QLabel()
        self.preview.setFixedSize(PREVIEW_W, PREVIEW_H)
        self.preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.preview.setFrameShape(QLabel.Shape.StyledPanel)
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
        model_layout.addWidget(self.preview)
        model_layout.addLayout(model_buttons, 1)

        self.details = QWidget()
        form = QFormLayout(self.details)
        form.setContentsMargins(0, 0, 0, 0)
        form.addRow("Вага деталі", self.weight_spin)
        form.addRow("Пластик", self.material_combo)
        form.addRow("Модель STL/STEP", model_row)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.check)
        layout.addWidget(self.details)

        self.check.toggled.connect(self._on_toggled)
        self.choose_btn.clicked.connect(self._choose)
        self.remove_btn.clicked.connect(self._remove)
        self.open_btn.clicked.connect(self._open)
        self._show_saved_model()
        self._on_toggled(self.check.isChecked())

    # ---- стан ----

    def _on_toggled(self, checked: bool) -> None:
        self.details.setVisible(checked)
        window = self.window()
        if window is not self:
            # Висота під показані чи сховані поля; ширину не зменшуємо, бо
            # adjustSize обрізав кнопку «Додати в каталог...» поруч з назвою.
            hint = window.sizeHint()
            window.resize(max(window.width(), hint.width()), hint.height())

    def _has_model(self) -> bool:
        if self._change is not None:
            return self._change[0] is not None
        return bool(self.line and self.line.model_file_id)

    def _update_buttons(self) -> None:
        has = self._has_model()
        self.remove_btn.setEnabled(has)
        self.open_btn.setEnabled(has)

    def _set_preview(self, png: bytes | None, text: str = "") -> None:
        pixmap = QPixmap()
        if png and pixmap.loadFromData(png):
            self.preview.setPixmap(pixmap.scaled(
                PREVIEW_W, PREVIEW_H, Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation))
        else:
            self.preview.setPixmap(QPixmap())
            self.preview.setText(text)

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
        self.file_label.setText(models.model_name(source) + note)
        self.preview.setToolTip("")
        try:
            png = models.thumb_bytes(source)
        except USER_ERRORS as exc:
            # Диск не синхронізував мініатюру: діалог має відкритись усе одно.
            self._set_preview(None, "Мініатюра недоступна")
            self.preview.setToolTip(str(exc))
        else:
            self._set_preview(png, "Без мініатюри")
        self._update_buttons()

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
        """Читає модель і малює мініатюру. MediaError, якщо формат чи розмір не той.

        Якщо геометрію не вдалося розібрати, модель усе одно прикріплюється,
        лише без мініатюри, а причина пишеться під полем.
        """
        data = read_checked(path, check_model)
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            thumb = model_thumbnail_png(data, path.suffix)
            note = ""
        except ModelError as exc:
            thumb, note = None, f"Мініатюру не вдалося зробити: {exc}"
        finally:
            QApplication.restoreOverrideCursor()
        self._change = (data, path.suffix.lower(), thumb)
        self._chosen_path = path
        self.file_label.setText(path.name + (f"\n{note}" if note else ""))
        self._set_preview(thumb, "Без мініатюри")
        self._update_buttons()

    def _remove(self) -> None:
        self._change = (None, "", None)
        self._chosen_path = None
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
        """Поля друкованої деталі для SpecService чи PartsService (вага в міліграмах)."""
        if not self.check.isChecked():
            return {"is_printed": False}
        return {
            "is_printed": True,
            "print_weight_mg": round(self.weight_spin.value() * 1000),
            "print_material": self.material_combo.currentText().strip(),
        }

    def model_change(self) -> tuple[bytes | None, str, bytes | None] | None:
        """Що зробити з моделлю після збереження рядка; None: нічого.

        Без галочки нічого: сервіс сам від'єднує модель від недрукованого рядка.
        """
        if not self.check.isChecked():
            return None
        return self._change
