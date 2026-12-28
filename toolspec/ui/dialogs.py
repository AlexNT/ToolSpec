"""Діалоги введення даних: виріб, пароль, і каркас форми для інших.

Рядок специфікації живе в spec_line_dialog.py, позиція
номенклатури в parts_dialog.py: обидва беруть _FormDialog і _combo звідси.

Діалоги лише збирають значення у values(). Зберігає їх викликач через
сервіс, тож перевірка правил одна, у сервісі.
"""

from __future__ import annotations

from PySide6.QtWidgets import (
    QComboBox, QDialog, QDialogButtonBox, QFormLayout, QLabel, QLineEdit, QPlainTextEdit,
    QVBoxLayout,
)

from ..models import MAX_ITEM_KT, Item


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
    """Створення або правка виробу: позначення, назва, КТ, автор, опис.

    folder_text: у який каталог потрапить новий виріб, лише для показу.
    default_author: автор для нового виробу (ім'я того, хто вносить). Автор
    і той, хто вніс виріб, можуть бути різними людьми, тому поле можна
    змінити або очистити.
    """

    def __init__(self, item: Item | None = None, folder_text: str = "",
                 default_author: str = "", parent=None):
        super().__init__("Виріб", parent)
        self.code_edit = QLineEdit(item.code if item else "")
        self.name_edit = QLineEdit(item.name if item else "")
        # «КТ» виробу (v21, прохання Oleksii 28.12.2026): необов'язковий.
        self.kt_edit = QLineEdit(item.kt if item else "")
        self.kt_edit.setMaxLength(MAX_ITEM_KT)
        self.kt_edit.setPlaceholderText("Внутрішній номер, якщо є")
        self.author_edit = QLineEdit(item.author if item else default_author)
        self.author_edit.setMaxLength(200)  # як колонка items.author
        self.author_edit.setPlaceholderText("Конструктор виробу")
        self.description_edit = QPlainTextEdit(item.description if item else "")
        if item is None:
            self.form.addRow("Каталог", QLabel(folder_text or "поза каталогами"))
        self.form.addRow("Позначення", self.code_edit)
        self.form.addRow("Назва", self.name_edit)
        self.form.addRow("КТ", self.kt_edit)
        self.form.addRow("Автор", self.author_edit)
        self.form.addRow("Опис", self.description_edit)
        self.resize(450, 320)

    def values(self) -> dict:
        return {
            "code": self.code_edit.text(),
            "name": self.name_edit.text(),
            "kt": self.kt_edit.text(),
            "author": self.author_edit.text(),
            "description": self.description_edit.toPlainText(),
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
