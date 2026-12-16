"""Вікно «База даних»: папка ToolSpec на Google Диску для фото і відео і, для
адміністратора, власний рядок підключення до бази PostgreSQL (Neon).

Звичайному користувачу тут нічого задавати не треба: підключення до бази
програма бере з файлу налаштувань на Google Диску після входу через Google
(app.py, services/shared_connection.py), а папку фото і відео знаходить сама
там, де лежить цей файл (services/drive_folder.py). Поле папки лише
перекриває знайдене, якщо пошук не впорався. Поле рядка і кнопка «Оновити доступ
клієнтів» потрібні лише адміністратору з підключенням власника бази.

Відкривається з вікна входу кнопкою «База даних...» і саме, коли базу не
вдалось відкрити при старті або підключення ще не задано (перший запуск на
новому комп'ютері). Після «Зберегти» app.py перевідкриває базу. Уся робота
з базою йде через services/db_setup.py.
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout, QHBoxLayout,
    QLabel, QLineEdit, QMessageBox, QPushButton, QVBoxLayout,
)

from ..services import db_setup
from ..services.db_setup import is_postgres_url
from ..services.drive_folder import locate_files_root
from ..services.shared_connection import PassphraseRequired, resolve_database_url
from .passphrase_dialog import ClientAccessDialog, PassphraseDialog


class DbSettingsDialog(QDialog):
    """Підключення і папка файлів. Після accept() вибір у self.database_url і self.files_root.

    current_url: поточний рядок (порожній на новому комп'ютері); files_root:
    поточна папка для фото і відео; error: чому базу не вдалось відкрити;
    passphrase: збережена фраза до файлу підключення (для перевірки з'єднання).
    """

    def __init__(self, current_url: str, error: str = "", parent=None,
                 files_root: Path | None = None, passphrase: str | None = None,
                 find_root=None):
        super().__init__(parent)
        self.passphrase = passphrase
        self.setWindowTitle("ToolSpec: база даних")
        self.setMinimumWidth(620)
        self.database_url = current_url
        self.files_root = files_root
        # Пошук папки на дисках; параметр для тестів, щоб не перебирати
        # справжні диски. Результат запам'ятовується в _found.
        self._find_root = find_root or (lambda: locate_files_root(None))
        self._found: Path | None = None
        self._searched = False

        self.url_edit = QLineEdit(current_url if is_postgres_url(current_url) else "")
        self.url_edit.setPlaceholderText("Порожньо: підключення з папки на Диску")
        # Рядок містить пароль, тому за замовчуванням прихований.
        self.url_edit.setEchoMode(QLineEdit.EchoMode.Password)
        show_box = QCheckBox("Показати")
        # Метод, а не lambda: замикання на self не дає Qt вчасно прибрати вікно.
        show_box.toggled.connect(self._show_url)
        check_button = QPushButton("Перевірити з'єднання")
        check_button.clicked.connect(self._check)

        self.root_edit = QLineEdit(str(files_root) if files_root else "")
        if files_root is None:
            found = self._found_root()
            self.root_edit.setPlaceholderText(
                f"Знайдено автоматично: {found}" if found
                else "Не знайдено в Google Диску цього комп'ютера, вкажіть вручну"
            )
        browse = QPushButton("Огляд...")
        browse.clicked.connect(self._browse_root)

        url_row = QHBoxLayout()
        url_row.addWidget(self.url_edit, 1)
        url_row.addWidget(show_box)
        url_row.addWidget(check_button)
        # Лише для адміністратора з власним рядком власника бази.
        self.access_button = QPushButton("Оновити доступ клієнтів...")
        self.access_button.clicked.connect(self._client_access)
        root_row = QHBoxLayout()
        root_row.addWidget(self.root_edit, 1)
        root_row.addWidget(browse)
        form = QFormLayout()
        form.addRow("Папка ToolSpec на Google Диску", root_row)
        form.addRow("Власне підключення (адміністратор)", url_row)
        form.addRow("", self.access_button)

        hint = QLabel(
            "Папку ToolSpec з фото і відео програма шукає сама в Google Диску цього"
            " комп'ютера (там, де лежить _налаштування\\підключення.json); поле папки"
            " заповнюйте, лише якщо пошук її не знайшов. Підключення до бази програма"
            " бере сама після входу через Google. Поле власного підключення лишайте порожнім, воно для адміністратора (рядок власника бази з консолі"
            " Neon, зберігається лише в %APPDATA%\\ToolSpec\\toolspec.json цього комп'ютера)."
        )
        hint.setWordWrap(True)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.button(QDialogButtonBox.StandardButton.Save).setText("Зберегти")
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("Скасувати")
        buttons.accepted.connect(self._save)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        if error:
            error_label = QLabel(error)
            error_label.setWordWrap(True)
            error_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            layout.addWidget(error_label)
        layout.addLayout(form)
        layout.addWidget(hint)
        layout.addWidget(buttons)

    def _show_url(self, on: bool) -> None:
        self.url_edit.setEchoMode(QLineEdit.EchoMode.Normal if on else QLineEdit.EchoMode.Password)

    def _browse_root(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Папка для фото і відео",
                                                  self.root_edit.text())
        if folder:
            self.root_edit.setText(str(Path(folder)))

    def _root(self) -> Path | None:
        """Папка з поля або None, якщо поле порожнє. ValueError, якщо такої папки немає."""
        text = self.root_edit.text().strip()
        if not text:
            return None
        folder = Path(text)
        if not folder.is_dir():
            QMessageBox.warning(self, "База даних", f"Папки {folder} немає або вона недоступна")
            raise ValueError(text)
        return folder

    def _found_root(self) -> Path | None:
        """Папка, знайдена автоматично (шукається один раз на вікно)."""
        if not self._searched:
            self._found = self._find_root()
            self._searched = True
        return self._found

    def _root_or_found(self) -> Path | None:
        """Папка з поля, а якщо воно порожнє, знайдена автоматично. ValueError як у _root."""
        return self._root() or self._found_root()

    def _own_url(self) -> str | None:
        """Власний рядок: "" якщо поле порожнє, None (з попередженням) якщо він не той."""
        url = self.url_edit.text().strip()
        if url and not is_postgres_url(url):
            QMessageBox.warning(self, "База даних",
                                "Рядок має починатись з postgresql:// або postgres://")
            return None
        return url

    def _effective_url(self, ask_passphrase: bool) -> str | None:
        """Рядок, з яким програма під'єднається, або None з поясненням людині.

        ask_passphrase: питати фразу, якщо файл зашифрований, а збереженої
        немає (перевірка з'єднання). При збереженні не питаємо: фразу
        попросить app.py при старті й одразу запам'ятає.
        """
        own = self._own_url()
        if own is None:
            return None
        try:
            root = self._root_or_found()
        except ValueError:
            return None
        while True:
            try:
                return resolve_database_url(own, root, self.passphrase)
            except PassphraseRequired as exc:
                if not ask_passphrase:
                    return ""
                dialog = PassphraseDialog(str(exc), self)
                if not dialog.exec():
                    return None
                self.passphrase = dialog.passphrase
            except db_setup.DatabaseError as exc:
                QMessageBox.warning(self, "База даних", str(exc))
                return None

    def _client_access(self) -> None:
        own = self._own_url()
        if not own:
            QMessageBox.warning(self, "Доступ клієнтів",
                                "Потрібне власне підключення власника бази (поле вище).")
            return
        try:
            root = self._root_or_found()
        except ValueError:
            return
        if root is None:
            QMessageBox.warning(self, "Доступ клієнтів", "Спершу вкажіть папку ToolSpec на Диску.")
            return
        ClientAccessDialog(own, root, self).exec()

    def _check(self) -> None:
        url = self._effective_url(ask_passphrase=True)
        if not url:
            return
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            info = db_setup.check_connection(url)
        except db_setup.DatabaseError as exc:
            QApplication.restoreOverrideCursor()
            QMessageBox.warning(self, "База даних", str(exc))
            return
        QApplication.restoreOverrideCursor()
        QMessageBox.information(self, "База даних", f"З'єднання є.\n{info}")

    def _save(self) -> None:
        own = self._own_url()
        if own is None:
            return
        try:
            self.files_root = self._root()
        except ValueError:
            return
        self.database_url = own
        self.accept()
