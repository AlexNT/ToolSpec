"""Запуск інтерфейсу: конфігурація, база, вхід, головне вікно."""

from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtWidgets import QApplication

from ..config import load_config, save_last_login, save_theme
from ..services import build_services
from .common import Session
from .login_dialog import FirstAdminDialog, LoginDialog
from .main_window import MainWindow
from .resources import app_icon
from .theme import LIGHT, apply_theme


def open_main_window(session: Session, theme: str = LIGHT,
                     on_theme_changed=None) -> MainWindow:
    """Створює головне вікно після входу і показує його розгорнутим.

    Розгорнуте з рамкою і панеллю задач, а не повноекранний режим: трьом
    панелям потрібна вся ширина екрана, але кнопки вікна мають лишатись.
    """
    window = MainWindow(session, theme, on_theme_changed)
    window.showMaximized()
    return window


def run(base_dir: Path) -> int:
    """base_dir: папка даних (toolspec/paths.py), де toolspec.json і база.

    Повертає код завершення процесу. 0 також тоді, коли вхід скасовано.
    """
    app = QApplication(sys.argv)
    app.setApplicationName("ToolSpec")
    # Іконка застосунку діє на всі вікна, включно з діалогом входу.
    app.setWindowIcon(app_icon())
    config = load_config(base_dir)
    # Тема до вікна входу, щоб воно вже було в обраній схемі.
    theme = apply_theme(app, config.theme)
    # files_dir потрібен лише щоб перенести в базу фото, збережені версією 1.
    services = build_services(config.database_url, config.files_dir)
    try:
        if services.auth.has_users():
            dialog = LoginDialog(services.auth, last_login=config.last_login)
        else:
            dialog = FirstAdminDialog(services.auth)
        if not dialog.exec() or dialog.user is None:
            return 0
        # Лише логін, пароль ніде не зберігається.
        save_last_login(base_dir, dialog.user.login)
        window = open_main_window(  # noqa: F841 (тримає вікно живим)
            Session(services, dialog.user), theme,
            lambda name: save_theme(base_dir, name),
        )
        return app.exec()
    finally:
        services.close()
