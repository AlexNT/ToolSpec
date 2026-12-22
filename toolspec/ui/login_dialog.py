"""Вікно входу: лише через Google-акаунт організації.

Вхід логіном і паролем ToolSpec прибрано (рішення Oleksii, 15.12.2026):
усі, включно з адміністратором, входять робочою поштою Google. Саму
перевірку робить services/google_auth.py, це вікно лише запускає вхід і
показує, що відбувається. Перший вхід відкриває браузер; далі програма
входить сама за збереженим токеном і це вікно не показує.
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QApplication, QDialog, QHBoxLayout, QLabel, QMessageBox, QPushButton, QVBoxLayout,
)

from ..services.google_auth import GoogleAuth, GoogleAuthError, GoogleIdentity
from ..version import version_label


class GoogleSignInDialog(QDialog):
    """Кнопка «Увійти через Google». Після accept() людина в self.identity.

    wants_db_settings=True: людина натиснула «База даних...», app.py
    відкриває вікно налаштувань і потім показує вхід знову.
    """

    wants_db_settings = False

    def __init__(self, google: GoogleAuth, message: str = "", parent=None):
        super().__init__(parent)
        self.google = google
        self.identity: GoogleIdentity | None = None
        self.setWindowTitle(f"ToolSpec {version_label()}: вхід")
        text = message or (
            f"Увійдіть робочим акаунтом Google @{google.org.domain}. Відкриється браузер;"
            " після входу поверніться в ToolSpec."
        )
        self.label = QLabel(text)
        self.label.setWordWrap(True)
        self.sign_in_button = QPushButton("Увійти через Google")
        self.sign_in_button.setDefault(True)
        self.sign_in_button.clicked.connect(self._sign_in)
        settings_button = QPushButton("База даних...")
        settings_button.clicked.connect(self._open_db_settings)
        cancel_button = QPushButton("Скасувати")
        cancel_button.clicked.connect(self.reject)
        row = QHBoxLayout()
        row.addWidget(self.sign_in_button)
        row.addStretch(1)
        row.addWidget(settings_button)
        row.addWidget(cancel_button)
        layout = QVBoxLayout(self)
        layout.addWidget(self.label)
        layout.addLayout(row)
        self.setMinimumWidth(480)

    def _sign_in(self) -> None:
        self.label.setText("Завершіть вхід у браузері (до 5 хвилин)...")
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        QApplication.processEvents()
        try:
            self.identity = self.google.sign_in(interactive=True)
        except GoogleAuthError as exc:
            QApplication.restoreOverrideCursor()
            self.label.setText(str(exc))
            QMessageBox.warning(self, "Вхід", str(exc))
            return
        QApplication.restoreOverrideCursor()
        self.accept()

    def _open_db_settings(self) -> None:
        # Метод, а не замикання: інакше вікно жило б до кінця роботи Python і Qt падав би при виході.
        self.wants_db_settings = True
        self.reject()
