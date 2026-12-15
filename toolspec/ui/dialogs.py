"""Діалоги введення даних: виріб, рядок специфікації, пароль.

Діалоги лише збирають значення у values(). Зберігає їх викликач через
сервіс, тож перевірка правил одна, у сервісі.
"""

from __future__ import annotations

from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFormLayout, QLabel, QLineEdit,
    QPlainTextEdit, QVBoxLayout,
)

from ..models import (
    LINE_TYPE_LABELS, Item, SpecLine,
    format_money, parse_money,
)


def _combo(labels: dict[str, str], current: str | None = None) -> QComboBox:
    """Випадний список: показує людську назву, у data зберігає код."""
    combo = QComboBox()
    for code, label in labels.items():
        combo.addItem(label, code)
    if current is not None:
        combo.setCurrentIndex(max(0, combo.findData(current)))
    return combo


class _FormDialog(QDialog):
    """Каркас: форма і кнопки Зберегти/Скасувати."""

    def __init__(self, title: str, parent=None):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.form = QFormLayout()
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText("Зберегти")
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("Скасувати")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addLayout(self.form)
        layout.addWidget(buttons)


class ItemDialog(_FormDialog):
    """Створення або правка виробу: позначення, назва, опис.

    folder_text: у який каталог потрапить новий виріб, лише для показу.
    """

    def __init__(self, item: Item | None = None, folder_text: str = "", parent=None):
        super().__init__("Виріб", parent)
        self.code_edit = QLineEdit(item.code if item else "")
        self.name_edit = QLineEdit(item.name if item else "")
        self.description_edit = QPlainTextEdit(item.description if item else "")
        if item is None:
            self.form.addRow("Каталог", QLabel(folder_text or "поза каталогами"))
        self.form.addRow("Позначення", self.code_edit)
        self.form.addRow("Назва", self.name_edit)
        self.form.addRow("Опис", self.description_edit)
        self.resize(450, 320)

    def values(self) -> dict:
        return {
            "code": self.code_edit.text(),
            "name": self.name_edit.text(),
            "description": self.description_edit.toPlainText(),
        }


class SpecLineDialog(_FormDialog):
    def __init__(self, line: SpecLine | None = None, parent=None):
        super().__init__("Рядок специфікації", parent)
        self.designation_edit = QLineEdit(line.designation if line else "")
        self.name_edit = QLineEdit(line.name if line else "")
        self.type_combo = _combo(LINE_TYPE_LABELS, line.line_type if line else None)
        self.quantity_spin = QDoubleSpinBox()
        self.quantity_spin.setDecimals(3)
        self.quantity_spin.setRange(0.001, 1_000_000)
        self.quantity_spin.setValue(line.quantity if line else 1)
        self.unit_edit = QLineEdit(line.unit if line else "шт")
        # Ціна текстом, а не QDoubleSpinBox: так зручно вводити «1 234,50» і
        # немає похибки float при перетворенні в копійки.
        self.price_edit = QLineEdit(format_money(line.unit_price_cents) if line else "0,00")
        self.url_edit = QLineEdit(line.url if line else "")
        self.url_edit.setPlaceholderText("https://...")
        self.note_edit = QLineEdit(line.note if line else "")
        # Для нового рядка галочка стоїть: більшість комплектуючих закуповується
        # і має потрапити в облік; зняти її треба лише для винятків.
        self.accounting_check = QCheckBox("Переносити у звіт для бухгалтерії")
        self.accounting_check.setChecked(line.to_accounting if line else True)
        self.form.addRow("Позначення", self.designation_edit)
        self.form.addRow("Назва", self.name_edit)
        self.form.addRow("Тип", self.type_combo)
        self.form.addRow("Кількість", self.quantity_spin)
        self.form.addRow("Одиниця", self.unit_edit)
        self.form.addRow("Ціна за од., грн", self.price_edit)
        self.form.addRow("Посилання", self.url_edit)
        self.form.addRow("Примітка", self.note_edit)
        self.form.addRow("Бухгалтерія", self.accounting_check)
        self.resize(480, 320)

    def values(self) -> dict:
        """ValueError, якщо ціна не число (викликач показує через guarded)."""
        try:
            price = parse_money(self.price_edit.text())
        except ValueError:
            raise ValueError("Ціна має бути числом, наприклад 12,50") from None
        return {
            "designation": self.designation_edit.text().strip(),
            "name": self.name_edit.text(),
            "line_type": self.type_combo.currentData(),
            "quantity": self.quantity_spin.value(),
            "unit": self.unit_edit.text().strip() or "шт",
            "unit_price_cents": price,
            "url": self.url_edit.text(),
            "note": self.note_edit.text().strip(),
            "to_accounting": self.accounting_check.isChecked(),
        }


class PasswordDialog(_FormDialog):
    def __init__(self, title: str = "Зміна пароля", parent=None):
        super().__init__(title, parent)
        self.password_edit = QLineEdit()
        self.password_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.repeat_edit = QLineEdit()
        self.repeat_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.form.addRow("Новий пароль", self.password_edit)
        self.form.addRow("Ще раз", self.repeat_edit)

    def password(self) -> str:
        if self.password_edit.text() != self.repeat_edit.text():
            raise ValueError("Паролі не збігаються")
        return self.password_edit.text()
