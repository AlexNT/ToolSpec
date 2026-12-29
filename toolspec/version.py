"""Номер версії програми, єдине місце, де він записаний.

Звідси його беруть заголовки вікон (ui/main_window.py, ui/login_dialog.py)
і назва та властивості exe (ToolSpec.spec, build.ps1). Праве
число збільшують після кожної зміни коду, до збірки; середнє і перше лише за
командою Oleksii. Сама збірка номер не змінює. З версією схеми бази
(SCHEMA_VERSION у db/schema.py) він не пов'язаний.

Модуль без залежностей: його імпортує ToolSpec.spec під час збірки.
"""

from __future__ import annotations

import re

VERSION = "1.0.11"


def exe_name(version: str = VERSION) -> str:
    """Назва зібраного файлу: «ToolSpec_1.0.0.exe».

    Розширення тут потрібне, бо крапка в номері інакше сама виглядає як
    розширення («.0»). Назву читають ToolSpec.spec і build.ps1.
    """
    return f"ToolSpec_{version}.exe"


def windows_version(version: str = VERSION) -> tuple[int, int, int, int]:
    """Чотири числа для властивостей exe: «1.0.7» дає (1, 0, 7, 0).

    Windows зберігає версію файлу як чотири 16-бітні числа, тому останнє
    завжди нуль. ValueError, якщо номер не з трьох чисел через крапку:
    так збірка зупиниться на описці, а не запише у exe щось інше.
    """
    if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", version):
        raise ValueError(f"Версія має бути у форматі 1.0.0, а не «{version}»")
    major, minor, patch = (int(part) for part in version.split("."))
    if max(major, minor, patch) > 0xFFFF:
        raise ValueError(f"Завелике число у версії «{version}»")
    return (major, minor, patch, 0)
