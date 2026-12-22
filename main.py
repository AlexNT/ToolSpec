"""Точка входу ToolSpec. Лише запускає інтерфейс; уся логіка в пакеті toolspec.

Дві різні папки:
- папка програми (app_dir): де лежить main.py або зібраний exe. Звідти
  лише копіюються дані старих версій, які тримали базу поруч з exe;
- папка даних (toolspec/paths.py): %APPDATA%\\ToolSpec або TOOLSPEC_DATA_DIR.
  Там toolspec.json і база. Перезбірка exe цю папку не чіпає.

У зібраному exe __file__ вказує в тимчасову папку, куди PyInstaller
розпаковує програму, тому папка exe береться з sys.executable.
"""

import sys
from pathlib import Path

from toolspec.paths import prepare_data_dir
from toolspec.ui.app import run


def app_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


if __name__ == "__main__":
    sys.exit(run(prepare_data_dir(app_dir())))
