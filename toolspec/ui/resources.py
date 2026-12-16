"""Шляхи до файлів, що йдуть разом з програмою (іконка, назва відділу).

З вихідних кодів файли лежать у resources/ в корені проєкту. У зібраному
exe PyInstaller розпаковує їх у тимчасову папку sys._MEIPASS (див. datas
у ToolSpec.spec), тому корінь визначається по-різному.
"""

from __future__ import annotations

import json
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


def department_name(resources: Path | None = None) -> str:
    """Назва відділу для заголовка й напису вгорі головного вікна.

    Береться з поля department у resources/organization.json (той самий
    файл, що дає домен для входу Google, і він уже вбудовується в exe).
    Порожній рядок, якщо файлу чи поля немає або файл зіпсований: вікно
    тоді просто без напису, на запуск це не впливає.
    """
    path = (resources or resources_dir()) / "organization.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return ""
    value = data.get("department") if isinstance(data, dict) else None
    return value.strip() if isinstance(value, str) else ""
