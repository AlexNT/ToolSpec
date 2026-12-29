"""Запуск інтерфейсу: вхід через Google, підключення до бази, головне вікно.

Порядок при старті (run):
1. Вхід через Google (services/google_auth.py). Збережений токен дає вхід
   без браузера; інакше вікно GoogleSignInDialog.
2. Рядок підключення: власний з toolspec.json (адміністратор з правами
   власника бази) або файл налаштувань з Google Диска за правами людини,
   зашифрований фразою (services/shared_connection.py). Фраза питається
   один раз і зберігається в DPAPI.
   Папка фото і відео: та, де лежить цей файл, у локальному Google Диску
   (services/drive_folder.py), або вказана вручну в toolspec.json. Немає
   локальної копії: та сама папка через Drive API (services/drive_store.py).
3. База і користувач за поштою Google (AuthService.login_google). Невідома
   пошта стає запитом на доступ, який схвалює адміністратор.
Будь-яка проблема з базою показує вікно «База даних» з поясненням.
"""

from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtWidgets import QApplication, QMessageBox

from ..config import (
    load_config, save_column_width, save_database_url, save_files_root, save_picker_group,
    save_theme, save_usd_rate,
)
from ..services import build_services
from ..services.exchange_rate import rate_from_settings
from ..services.auth_service import AuthError
from ..services.db_setup import DatabaseError, is_postgres_url
from ..services.drive_api import DriveApi
from ..services.drive_folder import locate_files_root
from ..services.drive_store import DriveStore
from ..services.google_auth import (
    GoogleAuth, GoogleAuthError, GoogleIdentity, load_org_settings,
)
from ..services.secret_store import forget_passphrase, load_passphrase, save_passphrase
from ..services.shared_connection import PassphraseRequired, parse_shared_text
from . import button_icons
from .common import Session
from .db_settings_dialog import DbSettingsDialog
from .drive_progress import run_with_progress
from .login_dialog import GoogleSignInDialog
from .main_window import MainWindow
from .rate_updater import RateUpdater
from .passphrase_dialog import PassphraseDialog
from .resources import app_icon, resources_dir
from .theme import LIGHT, apply_theme


def open_main_window(session: Session, theme: str = LIGHT,
                     on_theme_changed=None, rate_updater=None) -> MainWindow:
    """Створює головне вікно після входу і показує його розгорнутим.

    Розгорнуте з рамкою і панеллю задач, а не повноекранний режим: трьом
    панелям потрібна вся ширина екрана, але кнопки вікна мають лишатись.
    """
    window = MainWindow(session, theme, on_theme_changed, rate_updater=rate_updater)
    window.showMaximized()
    return window


def choose_database(base_dir: Path, error: str = "") -> bool:
    """Показує вікно вибору бази і зберігає вибір. False, якщо скасовано."""
    config = load_config(base_dir)
    dialog = DbSettingsDialog(config.database_url, error, files_root=config.files_root,
                              passphrase=load_passphrase(base_dir))
    if not dialog.exec():
        return False
    if dialog.database_url != config.database_url:
        save_database_url(base_dir, dialog.database_url)
    if dialog.files_root != config.files_root:
        save_files_root(base_dir, dialog.files_root)
    return True


def ask_passphrase(base_dir: Path, text: str, exc: PassphraseRequired) -> str | None:
    """Питає фразу до файлу налаштувань, доки вона не підійде, і запам'ятовує її.

    text: вміст файлу. Повертає рядок підключення або None, якщо людина
    скасувала. Неправильну збережену фразу (адміністратор змінив) прибирає.
    """
    if exc.wrong:
        forget_passphrase(base_dir)
    message = str(exc)
    while True:
        dialog = PassphraseDialog(message)
        if not dialog.exec():
            return None
        try:
            url = parse_shared_text(text, dialog.passphrase, "налаштувань")
        except PassphraseRequired as again:
            message = str(again)
            continue
        save_passphrase(base_dir, dialog.passphrase)
        return url


def open_drive(google: GoogleAuth, identity: GoogleIdentity) -> DriveStore | None:
    """Папка ToolSpec на Диску за правами людини; None, якщо її id не задано в збірці."""
    if not google.org.files_folder_id:
        return None
    drive = DriveStore(DriveApi(google, identity), google.org.files_folder_id)
    drive.runner = run_with_progress
    return drive


def run(base_dir: Path) -> int:
    """base_dir: папка даних (toolspec/paths.py), де toolspec.json і збережені секрети.

    Повертає код завершення процесу. 0 також тоді, коли вхід скасовано.
    """
    app = QApplication(sys.argv)
    app.setApplicationName("ToolSpec")
    # Іконка застосунку діє на всі вікна, включно з вікном входу.
    app.setWindowIcon(app_icon())
    config = load_config(base_dir)
    # Тема до вікна входу, щоб воно вже було в обраній схемі.
    theme = apply_theme(app, config.theme)
    # Іконки на кнопках усіх вікон за текстом кнопки (button_icons.py);
    # змінна тримає фільтр, щоб його не прибрав збирач сміття.
    icon_filter = button_icons.install(app)  # noqa: F841
    try:
        org = load_org_settings(resources_dir())
    except GoogleAuthError as exc:
        org, org_error = None, str(exc)
    else:
        org_error = "У цій збірці немає налаштувань входу Google (resources/google_client.json)."
    if org is None:
        QMessageBox.critical(None, "ToolSpec", org_error)
        return 1
    google = GoogleAuth(org, base_dir)

    identity = None
    message = ""
    # Цикл, бо після зміни налаштувань усе відкривається наново.
    while True:
        config = load_config(base_dir)
        if identity is None:
            try:
                identity = google.sign_in(interactive=False)
            except GoogleAuthError as exc:
                message = str(exc)
        if identity is None:
            dialog = GoogleSignInDialog(google, message)
            accepted = dialog.exec()
            if dialog.wants_db_settings:
                choose_database(base_dir)
                continue
            if not accepted or dialog.identity is None:
                return 0
            identity = dialog.identity

        try:
            text = None
            if is_postgres_url(config.database_url):
                url = config.database_url
            else:
                text = google.download(identity, org.connection_file_id).decode("utf-8")
                try:
                    url = parse_shared_text(text, load_passphrase(base_dir), "налаштувань")
                except PassphraseRequired as exc:
                    url = ask_passphrase(base_dir, text, exc)
                    if url is None:
                        return 0
            # Фото і відео лежать у тій самій папці на Диску, що й файл
            # налаштувань; шукаємо її локальну копію (services/drive_folder.py).
            # Не знайдено: файли йдуть прямо з Диска за id папки (drive_store.py).
            files_root = locate_files_root(config.files_root, text)
            drive = open_drive(google, identity)
            # files_dir потрібен лише щоб перенести в базу фото, збережені версією 1.
            services = build_services(url, config.files_dir, files_root=files_root,
                                      drive=drive)
        except GoogleAuthError as exc:
            # Немає доступу до файлу налаштувань, вимкнено Drive API в Google Cloud
            # або не дано дозволу на Диск; текст з кодом Google дає GoogleAuth.download.
            QMessageBox.warning(None, "ToolSpec", str(exc))
            return 1
        except (DatabaseError, UnicodeDecodeError) as exc:
            if not choose_database(base_dir, f"Базу не вдалось відкрити: {exc}"):
                return 1
            continue

        try:
            try:
                user = services.auth.login_google(identity.email, identity.full_name)
            except AuthError as exc:
                QMessageBox.information(None, "ToolSpec", str(exc))
                return 0
            # Курс долара: спершу останній збережений, щоб ціни в гривнях були
            # видні одразу й без мережі; свіжий курс НБУ приходить у фоні.
            services.rates.set(rate_from_settings(config.usd_rate, config.usd_rate_date))
            updater = RateUpdater(services.rates, on_saved=lambda r: save_usd_rate(
                base_dir, r.rate, r.date))
            if drive is not None and services.media.store is drive:
                # Локальної копії немає: картинки таблиць качаємо наперед у фоні.
                drive.start_prefetch()
            window = open_main_window(  # noqa: F841 (тримає вікно живим)
                Session(services, user, picker_group=config.picker_group,
                        on_picker_group=lambda group: save_picker_group(base_dir, group),
                        column_widths=config.column_widths,
                        on_column_width=lambda table, column, width: save_column_width(
                            base_dir, table, column, width)),
                theme,
                lambda name: save_theme(base_dir, name),
                rate_updater=updater,
            )
            return app.exec()
        finally:
            services.close()
