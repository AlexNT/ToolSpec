"""Номер версії програми, єдине місце, де він записаний.

Звідси його беруть заголовки вікон (ui/main_window.py, ui/login_dialog.py)
і назва та властивості exe (ToolSpec.spec, build.ps1). Номер змінюється лише за
командою Oleksii, збірка і коміт його не чіпають. З версією схеми бази
(SCHEMA_VERSION у db/schema.py) він не пов'язаний.

Модуль без залежностей: його імпортує ToolSpec.spec під час збірки.
"""

from __future__ import annotations

import re

VERSION = "1.0"


def version_label(version: str = VERSION) -> str:
    """Версія так, як її бачить людина: «v1.0»."""
    return f"v{version}"


def exe_name(version: str = VERSION) -> str:
    """Назва зібраного файлу: «ToolSpec_v1.0.exe».

    Розширення тут потрібне, бо крапка в номері інакше сама виглядає як
    розширення («.0»). Назву читають ToolSpec.spec і build.ps1.
    """
    return f"ToolSpec_{version_label(version)}.exe"


def windows_version(version: str = VERSION) -> tuple[int, int, int, int]:
    """Чотири числа для властивостей exe: «1.0» дає (1, 0, 0, 0).

    Windows зберігає версію файлу як чотири 16-бітні числа, тому решта
    доповнюється нулями. ValueError, якщо номер не у форматі «число.число»:
    так збірка зупиниться на описці, а не запише у exe щось інше.
    """
    if not re.fullmatch(r"[0-9]+\.[0-9]+", version):
        raise ValueError(f"Версія має бути у форматі 1.0, а не «{version}»")
    major, minor = (int(part) for part in version.split("."))
    if max(major, minor) > 0xFFFF:
        raise ValueError(f"Завелике число у версії «{version}»")
    return (major, minor, 0, 0)
