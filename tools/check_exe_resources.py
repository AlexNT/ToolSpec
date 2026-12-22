"""Перевірка, що в зібраному exe є файли входу Google.

Запускає build.ps1 після PyInstaller. Читає зміст onefile-архіву
(CArchiveReader з PyInstaller) і шукає в ньому resources/google_client.json
та resources/organization.json. Без них exe на іншому ПК при старті
каже «У цій збірці немає налаштувань входу Google».

Виклик: python tools/check_exe_resources.py dist/ToolSpec_1.0.0.exe
Код виходу 0, якщо все на місці, 1 якщо чогось бракує.
"""

from __future__ import annotations

import sys

# Імена всередині архіву PyInstaller пишуться з \\ на Windows, тому
# порівнюємо після заміни на прямі слеші.
REQUIRED = ("resources/google_client.json", "resources/organization.json")


def missing_in_exe(exe_path: str) -> list[str]:
    """Список обов'язкових файлів, яких немає в exe."""
    from PyInstaller.archive.readers import CArchiveReader

    names = {name.replace("\\", "/") for name in CArchiveReader(exe_path).toc}
    return [name for name in REQUIRED if name not in names]


def main(argv: list[str]) -> int:
    missing = missing_in_exe(argv[1])
    if missing:
        print("У exe немає: " + ", ".join(missing))
        return 1
    print("Файли входу Google вбудовано в exe")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
