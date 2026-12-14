"""Керування користувачами (лише для адміністратора)."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView, QCheckBox, QDialog, QHBoxLayout, QLineEdit,
    QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout,
)

from ..models import ROLE_LABELS, ROLE_VIEWER, User
from .common import Session, guarded
from .dialogs import PasswordDialog, _FormDialog, _combo


class UserEditDialog(_FormDialog):
    """Новий користувач (user=None, з паролем) або правка існуючого (без пароля)."""

    def __init__(self, user: User | None = None, parent=None):
        super().__init__("Користувач", parent)
        self.login_edit = QLineEdit(user.login if user else "")
        self.login_edit.setEnabled(user is None)
        self.name_edit = QLineEdit(user.full_name if user else "")
        self.role_combo = _combo(ROLE_LABELS, user.role if user else ROLE_VIEWER)
        self.active_check = QCheckBox("Може входити")
        self.active_check.setChecked(user.is_active if user else True)
        self.form.addRow("Логін", self.login_edit)
        self.form.addRow("Ім'я", self.name_edit)
        self.form.addRow("Роль", self.role_combo)
        self.form.addRow("", self.active_check)
        self.password_edit = None
        if user is None:
            self.password_edit = QLineEdit()
            self.password_edit.setEchoMode(QLineEdit.EchoMode.Password)
            self.form.addRow("Пароль", self.password_edit)


class UsersDialog(QDialog):
    def __init__(self, session: Session, parent=None):
        super().__init__(parent)
        self.session = session
        self.setWindowTitle("Користувачі")
        self.users: list[User] = []
        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["Логін", "Ім'я", "Роль", "Активний"])
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        add_btn = QPushButton("Додати")
        edit_btn = QPushButton("Змінити")
        password_btn = QPushButton("Скинути пароль")
        close_btn = QPushButton("Закрити")
        buttons = QHBoxLayout()
        for btn in (add_btn, edit_btn, password_btn):
            buttons.addWidget(btn)
        buttons.addStretch(1)
        buttons.addWidget(close_btn)
        layout = QVBoxLayout(self)
        layout.addWidget(self.table)
        layout.addLayout(buttons)
        add_btn.clicked.connect(self._add)
        edit_btn.clicked.connect(self._edit)
        password_btn.clicked.connect(self._reset_password)
        close_btn.clicked.connect(self.accept)
        self.table.doubleClicked.connect(self._edit)
        self.resize(560, 360)
        self._fill()

    def _fill(self) -> None:
        ok, users = guarded(self, lambda: self.session.services.auth.list_users(self.session.user))
        self.users = users if ok else []
        self.table.setRowCount(len(self.users))
        for row, user in enumerate(self.users):
            for col, text in enumerate((
                user.login, user.full_name, ROLE_LABELS[user.role], "так" if user.is_active else "ні",
            )):
                cell = QTableWidgetItem(text)
                cell.setData(Qt.ItemDataRole.UserRole, user.id)
                self.table.setItem(row, col, cell)
        self.table.resizeColumnsToContents()

    def _current(self) -> User | None:
        row = self.table.currentRow()
        return self.users[row] if 0 <= row < len(self.users) else None

    def _add(self) -> None:
        dialog = UserEditDialog(parent=self)
        if dialog.exec():
            ok, _ = guarded(self, lambda: self.session.services.auth.add_user(
                self.session.user, dialog.login_edit.text(), dialog.name_edit.text().strip(),
                dialog.password_edit.text(), dialog.role_combo.currentData()))
            if ok:
                self._fill()

    def _edit(self, *_args) -> None:
        user = self._current()
        if user is None:
            return
        dialog = UserEditDialog(user, parent=self)
        if dialog.exec():
            ok, _ = guarded(self, lambda: self.session.services.auth.update_user(
                self.session.user, user.id, dialog.name_edit.text().strip(),
                dialog.role_combo.currentData(), dialog.active_check.isChecked()))
            if ok:
                self._fill()

    def _reset_password(self) -> None:
        user = self._current()
        if user is None:
            return
        dialog = PasswordDialog(f"Новий пароль для {user.login}", self)
        if dialog.exec():
            guarded(self, lambda: self.session.services.auth.set_password(
                self.session.user, user.id, dialog.password()))
