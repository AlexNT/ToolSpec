"""Вікна парольної фрази до файлу підключення.

PassphraseDialog: людина вводить фразу, яку дав адміністратор (перший
запуск або фраза змінилась). ClientAccessDialog: адміністратор задає фразу
і оновлює доступ клієнтів (services/shared_connection.update_client_access).
Фраза ніде не показується і не пишеться у файли відкритим текстом.
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QApplication, QDialog, QDialogButtonBox, QFormLayout, QLabel, QLineEdit, QMessageBox,
    QVBoxLayout,
)

from ..services.connection_crypto import MIN_PASSPHRASE
from ..services.shared_connection import DatabaseError, update_client_access


def _password_edit() -> QLineEdit:
    edit = QLineEdit()
    edit.setEchoMode(QLineEdit.EchoMode.Password)
    return edit


class PassphraseDialog(QDialog):
    """Запит фрази. Після accept() фраза в self.passphrase."""

    def __init__(self, message: str, parent=None):
        super().__init__(parent)
        self.setWindowTitle("ToolSpec: фраза доступу")
        self.passphrase = ""
        self.edit = _password_edit()
        label = QLabel(message + "\nПрограма запам'ятає її для вашого користувача Windows.")
        label.setWordWrap(True)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("Скасувати")
        buttons.accepted.connect(self._accept)
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addWidget(label)
        layout.addWidget(self.edit)
        layout.addWidget(buttons)

    def _accept(self) -> None:
        if not self.edit.text():
            return
        self.passphrase = self.edit.text()
        self.accept()


class ClientAccessDialog(QDialog):
    """Адміністратор: новий пароль бази для клієнтів і файл, зашифрований його фразою."""

    def __init__(self, owner_url: str, files_root: Path, parent=None):
        super().__init__(parent)
        self.setWindowTitle("ToolSpec: доступ клієнтів")
        self.owner_url = owner_url
        self.files_root = files_root
        self.phrase = _password_edit()
        self.repeat = _password_edit()
        info = QLabel(
            "Програма задасть новий випадковий пароль користувачу бази toolspec_app і"
            " запише файл підключення в папку на Диску, зашифрований цією фразою. Старий"
            " пароль перестане діяти. Повідомте фразу людям окремо (не через Диск). Хто"
            " вже вводив стару фразу, при наступному запуску введе нову.\n"
            f"Фраза: не коротша за {MIN_PASSPHRASE} символів, краще кілька слів."
        )
        info.setWordWrap(True)
        form = QFormLayout()
        form.addRow("Фраза", self.phrase)
        form.addRow("Ще раз", self.repeat)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText("Оновити доступ")
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("Скасувати")
        buttons.accepted.connect(self._apply)
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addWidget(info)
        layout.addLayout(form)
        layout.addWidget(buttons)

    def _apply(self) -> None:
        if self.phrase.text() != self.repeat.text():
            QMessageBox.warning(self, "Доступ клієнтів", "Фрази не збігаються")
            return
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            path = update_client_access(self.owner_url, self.files_root, self.phrase.text())
        except (DatabaseError, ValueError, OSError) as exc:
            QApplication.restoreOverrideCursor()
            QMessageBox.warning(self, "Доступ клієнтів", str(exc))
            return
        QApplication.restoreOverrideCursor()
        QMessageBox.information(self, "Доступ клієнтів", f"Готово, файл: {path}")
        self.accept()
