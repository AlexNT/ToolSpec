"""Керування користувачами (лише для адміністратора).

Усі входять через Google, тому людина в списку це пошта, ім'я, роль і стан.
Запити на доступ (перший вхід невідомої пошти) стоять угорі зі станом
«очікує»: адміністратор відкриває запис, ставить роль і «Може входити».
Збереження запису і є схвалення (UsersRepo.update скидає pending).
"""

from __future__ import annotations

from datetime import datetime

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView, QCheckBox, QDialog, QHBoxLayout, QLineEdit,
    QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout,
)

from ..models import ROLE_ADMIN, ROLE_LABELS, ROLE_VIEWER, User
from .column_widths import ColumnWidths
from .common import Session, guarded
from .dialogs import _FormDialog, _combo
from .table_fit import fit_columns, grow_after_show


def user_state(user: User) -> str:
    if user.pending:
        return "очікує схвалення"
    return "активний" if user.is_active else "вимкнений"


def last_login_text(iso: str) -> str:
    """Час останнього входу в місцевому часі ПК; у базі він в UTC.

    Порожній рядок буває в тих, хто не входив після появи цієї колонки
    (міграція v10), і в тих, кого адміністратор додав, а вони ще не заходили.
    """
    if not iso:
        return "не входив"
    try:
        return datetime.fromisoformat(iso).astimezone().strftime("%Y-%m-%d %H:%M")
    except ValueError:
        return iso  # незнайомий формат показуємо як є, ніж ховати


class UserEditDialog(_FormDialog):
    """Нова людина за поштою (user=None) або правка наявного запису чи запиту."""

    def __init__(self, user: User | None = None, parent=None):
        super().__init__("Користувач", parent)
        self.email_edit = QLineEdit(user.email if user else "")
        self.email_edit.setPlaceholderText("ім'я@taf-ua.com")
        self.name_edit = QLineEdit(user.full_name if user else "")
        self.role_combo = _combo(ROLE_LABELS, user.role if user else ROLE_VIEWER)
        self.active_check = QCheckBox("Може входити")
        # Запит відкривається з уже поставленою галкою: зазвичай його відкривають, щоб схвалити.
        self.active_check.setChecked(True if user is None or user.pending else user.is_active)
        self.form.addRow("Пошта Google", self.email_edit)
        self.form.addRow("Ім'я", self.name_edit)
        self.form.addRow("Роль", self.role_combo)
        self.form.addRow("", self.active_check)
        # Стан галки, який людина бачила до вибору ролі адміністратора:
        # повертаємо його, коли роль міняють назад, щоб вибір не губився.
        self._active_before_admin = self.active_check.isChecked()
        self.role_combo.currentIndexChanged.connect(self._sync_active_check)
        self._sync_active_check()

    def _sync_active_check(self, *_args) -> None:
        """Адміністратор завжди може входити: галку ставимо і вимикаємо.

        Це лише підказка в інтерфейсі; саму заборону тримає
        AuthService.update_user, а UsersRepo.update не запише вимкненого
        адміністратора навіть при прямому виклику.
        """
        is_admin = self.role_combo.currentData() == ROLE_ADMIN
        if is_admin and self.active_check.isEnabled():
            self._active_before_admin = self.active_check.isChecked()
            self.active_check.setChecked(True)
            self.active_check.setEnabled(False)
            self.active_check.setToolTip("Адміністратор завжди може входити")
        elif not is_admin and not self.active_check.isEnabled():
            self.active_check.setEnabled(True)
            self.active_check.setChecked(self._active_before_admin)
            self.active_check.setToolTip("")


class UsersDialog(QDialog):
    def __init__(self, session: Session, parent=None):
        super().__init__(parent)
        self.session = session
        self.setWindowTitle("Користувачі")
        self.users: list[User] = []
        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(["Пошта", "Ім'я", "Роль", "Стан", "Останній вхід"])
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.widths = ColumnWidths(self.table, "users", session)
        add_btn = QPushButton("Додати")
        edit_btn = QPushButton("Змінити / схвалити")
        close_btn = QPushButton("Закрити")
        buttons = QHBoxLayout()
        buttons.addWidget(add_btn)
        buttons.addWidget(edit_btn)
        buttons.addStretch(1)
        buttons.addWidget(close_btn)
        layout = QVBoxLayout(self)
        layout.addWidget(self.table)
        layout.addLayout(buttons)
        add_btn.clicked.connect(self._add)
        edit_btn.clicked.connect(self._edit)
        close_btn.clicked.connect(self.accept)
        self.table.doubleClicked.connect(self._edit)
        self.resize(760, 360)
        self._grown = False
        self._fill()

    def showEvent(self, event) -> None:  # noqa: N802 (ім'я з Qt)
        """Після першого показу вікно ширшає під таблицю (table_fit.py)."""
        super().showEvent(event)
        if not self._grown:
            self._grown = True
            grow_after_show(self.table)

    def _fill(self) -> None:
        ok, users = guarded(self, lambda: self.session.services.auth.list_users(self.session.user))
        # Запити першими: саме їх адміністратор шукає, відкриваючи вікно.
        self.users = sorted(users, key=lambda u: (not u.pending, u.email or u.login)) if ok else []
        self.table.setRowCount(len(self.users))
        for row, user in enumerate(self.users):
            for col, text in enumerate((
                user.email or f"({user.login}, без пошти)", user.full_name,
                ROLE_LABELS[user.role], user_state(user), last_login_text(user.last_login_at),
            )):
                cell = QTableWidgetItem(text)
                cell.setData(Qt.ItemDataRole.UserRole, user.id)
                self.table.setItem(row, col, cell)
        fit_columns(self.table)
        self.widths.apply()  # виставлені мишею важливіші за вміст

    def _current(self) -> User | None:
        row = self.table.currentRow()
        return self.users[row] if 0 <= row < len(self.users) else None

    def _add(self) -> None:
        dialog = UserEditDialog(parent=self)
        if dialog.exec():
            ok, _ = guarded(self, lambda: self.session.services.auth.add_user_by_email(
                self.session.user, dialog.email_edit.text(), dialog.name_edit.text(),
                dialog.role_combo.currentData()))
            if ok:
                self._fill()

    def _edit(self, *_args) -> None:
        user = self._current()
        if user is None:
            return
        dialog = UserEditDialog(user, parent=self)
        if dialog.exec():
            auth, actor = self.session.services.auth, self.session.user

            def save() -> None:
                if dialog.email_edit.text().strip().lower() != user.email:
                    auth.set_email(actor, user.id, dialog.email_edit.text())
                auth.update_user(actor, user.id, dialog.name_edit.text().strip(),
                                 dialog.role_combo.currentData(), dialog.active_check.isChecked())

            ok, _ = guarded(self, save)
            if ok:
                self._fill()
