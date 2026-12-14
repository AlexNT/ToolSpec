"""Точка входу ToolSpec. Лише запускає інтерфейс; уся логіка в пакеті toolspec.

Робоча папка програми (де лежать toolspec.json, база і фото):
- при запуску з вихідних кодів це папка цього файлу;
- у зібраному exe це папка, де лежить сам ToolSpec.exe. __file__ там
  вказує в тимчасову папку, куди PyInstaller розпаковує програму, і дані
  зникли б після закриття, тому береться sys.executable.
"""

import sys
from pathlib import Path

from toolspec.ui.app import run


def app_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


if __name__ == "__main__":
    sys.exit(run(app_dir()))
