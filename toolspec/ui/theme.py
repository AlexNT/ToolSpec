"""Кольорові схеми інтерфейсу: світла і темна.

Тема задається через стиль Fusion і QPalette, а не таблицею стилів (QSS):
палітру підхоплюють усі стандартні віджети, діалоги і таблиці, а QSS
довелося б писати окремо для кожного класу віджетів. Fusion потрібен тому,
що стандартний стиль Windows частину кольорів палітри ігнорує і темна
тема вийшла б наполовину світлою. Обидві палітри задані повністю, бо
системна темна схема Windows інакше просочується і в світлу тему.

Тема застосовується до всього QApplication, тому діє і на вікно входу, і
на вже відкриті вікна.
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication

LIGHT = "light"
DARK = "dark"
THEME_LABELS = {LIGHT: "Світла", DARK: "Темна"}

# Світла тема задана повністю, а не взята зі standardPalette(): з Qt 6.5
# стандартна палітра Fusion на Windows з темним режимом сама стає темною,
# тому «світла» тема виглядала темною. Кольори близькі до класичних
# світлих вікон Windows.
_LIGHT_COLORS = {
    QPalette.ColorRole.Window: "#f0f0f0",
    QPalette.ColorRole.WindowText: "#1e1e1e",
    QPalette.ColorRole.Base: "#ffffff",
    QPalette.ColorRole.AlternateBase: "#f5f5f5",
    QPalette.ColorRole.ToolTipBase: "#ffffdc",
    QPalette.ColorRole.ToolTipText: "#1e1e1e",
    QPalette.ColorRole.PlaceholderText: "#8a8a8a",
    QPalette.ColorRole.Text: "#1e1e1e",
    QPalette.ColorRole.Button: "#e6e6e6",
    QPalette.ColorRole.ButtonText: "#1e1e1e",
    QPalette.ColorRole.BrightText: "#c00000",
    QPalette.ColorRole.Light: "#ffffff",
    QPalette.ColorRole.Midlight: "#e3e3e3",
    QPalette.ColorRole.Mid: "#b4b4b4",
    QPalette.ColorRole.Dark: "#a0a0a0",
    QPalette.ColorRole.Shadow: "#696969",
    QPalette.ColorRole.Link: "#1a5fb4",
    QPalette.ColorRole.Highlight: "#3c6e9f",
    QPalette.ColorRole.HighlightedText: "#ffffff",
}

# Кольори темної теми: фон не чисто чорний (#2b2b2b), так текст менше
# «світиться» і рамки таблиць видно. Акцент той самий синій, що на іконці.
# Ролі Light...Shadow задані явно з тієї ж причини, що й у світлій: інакше
# Fusion бере рамки й тіні з системної палітри.
_DARK_COLORS = {
    QPalette.ColorRole.Window: "#2b2b2b",
    QPalette.ColorRole.WindowText: "#e6e6e6",
    QPalette.ColorRole.Base: "#1f1f1f",
    QPalette.ColorRole.AlternateBase: "#2f2f2f",
    QPalette.ColorRole.ToolTipBase: "#3a3a3a",
    QPalette.ColorRole.ToolTipText: "#e6e6e6",
    QPalette.ColorRole.PlaceholderText: "#8a8a8a",
    QPalette.ColorRole.Text: "#e6e6e6",
    QPalette.ColorRole.Button: "#353535",
    QPalette.ColorRole.ButtonText: "#e6e6e6",
    QPalette.ColorRole.BrightText: "#ff6060",
    QPalette.ColorRole.Light: "#4a4a4a",
    QPalette.ColorRole.Midlight: "#3e3e3e",
    QPalette.ColorRole.Mid: "#2e2e2e",
    QPalette.ColorRole.Dark: "#1a1a1a",
    QPalette.ColorRole.Shadow: "#0f0f0f",
    QPalette.ColorRole.Link: "#6fa8dc",
    QPalette.ColorRole.Highlight: "#3c6e9f",
    QPalette.ColorRole.HighlightedText: "#ffffff",
}

# Вимкнені кнопки і поля: приглушений сірий, щоб було видно, що вони неактивні.
_DISABLED = {
    LIGHT: {
        QPalette.ColorRole.WindowText: "#9a9a9a",
        QPalette.ColorRole.Text: "#9a9a9a",
        QPalette.ColorRole.ButtonText: "#9a9a9a",
    },
    DARK: {
        QPalette.ColorRole.WindowText: "#7a7a7a",
        QPalette.ColorRole.Text: "#7a7a7a",
        QPalette.ColorRole.ButtonText: "#7a7a7a",
    },
}


def normalize(name: str | None) -> str:
    """Невідома або порожня назва (зіпсований конфіг) дає світлу тему."""
    return name if name in THEME_LABELS else LIGHT


def build_palette(name: str) -> QPalette:
    """Повна палітра теми, жодна роль не береться з системи."""
    name = normalize(name)
    colors = _LIGHT_COLORS if name == LIGHT else _DARK_COLORS
    palette = QPalette()
    for role, color in colors.items():
        palette.setColor(role, QColor(color))
    for role, color in _DISABLED[name].items():
        palette.setColor(QPalette.ColorGroup.Disabled, role, QColor(color))
    return palette


def apply_theme(app: QApplication, name: str) -> str:
    """Застосовує тему до всієї програми і повертає її нормалізовану назву.

    Крім палітри, Qt повідомляється бажана схема (setColorScheme, Qt 6.8+):
    так стиль не перемикається назад на системну темну схему, коли Windows
    у темному режимі, і заголовки вікон теж беруть потрібну схему.
    """
    name = normalize(name)
    hints = app.styleHints()
    if hasattr(hints, "setColorScheme"):
        hints.setColorScheme(Qt.ColorScheme.Light if name == LIGHT else Qt.ColorScheme.Dark)
    app.setStyle("Fusion")
    app.setPalette(build_palette(name))
    return name
