"""Де лежать дані користувача (toolspec.json, база).

Дані живуть в окремій папці, а не поруч з exe: папка dist\\ належить
збірці, і все, що там лежить, може бути видалене або перезаписане при
перезбірці. Саме так раніше губилась база.

Порядок вибору папки даних:
1. змінна середовища TOOLSPEC_DATA_DIR (тести, перевірка exe, кілька баз);
2. %APPDATA%\\ToolSpec, однакова для запуску з кодів і з exe, тож exe
   можна перезбирати й копіювати куди завгодно, база лишається на місці.

При першому запуску з новою папкою дані зі старого місця (папка програми:
toolspec.json і data\\) копіюються, а не переносяться: старі файли
лишаються як резервна копія.
"""

from __future__ import annotations

import os
import shutil
from pathlib import Path

ENV_DATA_DIR = "TOOLSPEC_DATA_DIR"
APP_FOLDER = "ToolSpec"


def resolve_data_dir(environ: dict | None = None) -> Path:
    env = os.environ if environ is None else environ
    override = env.get(ENV_DATA_DIR)
    if override:
        return Path(override).resolve()
    appdata = env.get("APPDATA")
    base = Path(appdata) if appdata else Path.home() / "AppData" / "Roaming"
    return base / APP_FOLDER


def _has_data(folder: Path) -> bool:
    return (folder / "toolspec.json").is_file() or (folder / "data" / "toolspec.db").is_file()


def migrate_old_location(old_dir: Path, new_dir: Path) -> bool:
    """Копіює toolspec.json і data\\ зі старого місця, якщо в новому даних ще немає.

    Повертає True, якщо щось скопійовано. Нічого не перезаписує: якщо в
    новій папці вже є дані, стара папка ігнорується.
    """
    old_dir, new_dir = Path(old_dir).resolve(), Path(new_dir).resolve()
    if old_dir == new_dir or _has_data(new_dir) or not _has_data(old_dir):
        return False
    new_dir.mkdir(parents=True, exist_ok=True)
    if (old_dir / "toolspec.json").is_file():
        shutil.copy2(old_dir / "toolspec.json", new_dir / "toolspec.json")
    if (old_dir / "data").is_dir():
        shutil.copytree(old_dir / "data", new_dir / "data", dirs_exist_ok=False)
    return True


def prepare_data_dir(app_dir: Path, environ: dict | None = None) -> Path:
    """Папка даних, готова до роботи (створена, старі дані скопійовані)."""
    data_dir = resolve_data_dir(environ)
    migrate_old_location(app_dir, data_dir)
    data_dir.mkdir(parents=True, exist_ok=True)
    return data_dir
