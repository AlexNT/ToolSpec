"""Шляхи до файлів, що йдуть разом з програмою (іконка).

З вихідних кодів файли лежать у resources/ в корені проєкту. У зібраному
exe PyInstaller розпаковує їх у тимчасову папку sys._MEIPASS (див. datas
у ToolSpec.spec), тому корінь визначається по-різному.
"""

from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtGui import QIcon


def resources_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(getattr(sys, "_MEIPASS")) / "resources"
    return Path(__file__).resolve().parent.parent.parent / "resources"


def app_icon() -> QIcon:
    """Іконка програми; порожня QIcon, якщо файлу немає (вікно все одно відкриється)."""
    path = resources_dir() / "toolspec.ico"
    return QIcon(str(path)) if path.is_file() else QIcon()
