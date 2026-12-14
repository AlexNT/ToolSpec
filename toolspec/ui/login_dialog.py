"""Вікна входу і створення першого адміністратора."""

from __future__ import annotations

from PySide6.QtWidgets import (
    QDialog, QDialogButtonBox, QFormLayout, QLabel, QLineEdit, QMessageBox, QVBoxLayout,
)

from ..models import User
from ..services.auth_service import AuthError, AuthService


class LoginDialog(QDialog):
    """Запитує логін і пароль. Після accept() користувач у self.user."""

    def __init__(self, auth: AuthService, last_login: str = "", parent=None):
        """last_login: логін з попереднього успішного входу, підставляється в поле."""
        super().__init__(parent)
        self.auth = auth
        self.user: User | None = None
        self.setWindowTitle("ToolSpec: вхід")

        self.login_edit = QLineEdit(last_login)
        self.password_edit = QLineEdit()
        self.password_edit.setEchoMode(QLineEdit.EchoMode.Password)

        form = QFormLayout()
        form.addRow("Логін", self.login_edit)
        form.addRow("Пароль", self.password_edit)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText("Увійти")
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("Скасувати")
        buttons.accepted.connect(self._try_login)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(buttons)
        # Якщо логін уже підставлено, курсор одразу в поле пароля.
        (self.password_edit if last_login else self.login_edit).setFocus()

    def _try_login(self) -> None:
        try:
            self.user = self.auth.login(self.login_edit.text(), self.password_edit.text())
        except AuthError as exc:
            QMessageBox.warning(self, "Вхід", str(exc))
            self.password_edit.clear()
            self.password_edit.setFocus()
            return
        self.accept()


class FirstAdminDialog(QDialog):
    """Показується, коли в базі ще немає жодного користувача."""

    def __init__(self, auth: AuthService, parent=None):
        super().__init__(parent)
        self.auth = auth
        self.user: User | None = None
        self.setWindowTitle("ToolSpec: перший запуск")

        self.login_edit = QLineEdit("admin")
        self.name_edit = QLineEdit()
        self.password_edit = QLineEdit()
        self.password_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.repeat_edit = QLineEdit()
        self.repeat_edit.setEchoMode(QLineEdit.EchoMode.Password)

        form = QFormLayout()
        form.addRow("Логін", self.login_edit)
        form.addRow("Ім'я", self.name_edit)
        form.addRow("Пароль", self.password_edit)
        form.addRow("Ще раз", self.repeat_edit)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText("Створити")
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("Скасувати")
        buttons.accepted.connect(self._create)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("Користувачів ще немає. Створіть обліковий запис адміністратора."))
        layout.addLayout(form)
        layout.addWidget(buttons)

    def _create(self) -> None:
        if self.password_edit.text() != self.repeat_edit.text():
            QMessageBox.warning(self, "Перший запуск", "Паролі не збігаються")
            return
        try:
            self.user = self.auth.create_first_admin(
                self.login_edit.text(), self.name_edit.text().strip(), self.password_edit.text()
            )
        except AuthError as exc:
            QMessageBox.warning(self, "Перший запуск", str(exc))
            return
        self.accept()
