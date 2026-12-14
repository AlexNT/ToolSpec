"""Кольорові схеми інтерфейсу: світла і темна.

Тема задається через стиль Fusion і QPalette, а не таблицею стилів (QSS):
палітру підхоплюють усі стандартні віджети, діалоги і таблиці, а QSS
довелося б писати окремо для кожного класу віджетів. Fusion потрібен тому,
що стандартний стиль Windows частину кольорів палітри ігнорує і темна
тема вийшла б наполовину світлою.

Тема застосовується до всього QApplication, тому діє і на вікно входу, і
на вже відкриті вікна.
"""

from __future__ import annotations

from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication

LIGHT = "light"
DARK = "dark"
THEME_LABELS = {LIGHT: "Світла", DARK: "Темна"}

# Кольори темної теми: фон не чисто чорний (#2b2b2b), так текст менше
# «світиться» і рамки таблиць видно. Акцент той самий синій, що на іконці.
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
    QPalette.ColorRole.Link: "#6fa8dc",
    QPalette.ColorRole.Highlight: "#3c6e9f",
    QPalette.ColorRole.HighlightedText: "#ffffff",
}

# Вимкнені кнопки і поля: приглушений сірий, щоб було видно, що вони неактивні.
_DARK_DISABLED = {
    QPalette.ColorRole.WindowText: "#7a7a7a",
    QPalette.ColorRole.Text: "#7a7a7a",
    QPalette.ColorRole.ButtonText: "#7a7a7a",
}


def normalize(name: str | None) -> str:
    """Невідома або порожня назва (зіпсований конфіг) дає світлу тему."""
    return name if name in THEME_LABELS else LIGHT


def build_palette(name: str) -> QPalette:
    if normalize(name) == LIGHT:
        # Стандартна палітра Fusion і є світлою схемою.
        return QApplication.style().standardPalette()
    palette = QPalette()
    for role, color in _DARK_COLORS.items():
        palette.setColor(role, QColor(color))
    for role, color in _DARK_DISABLED.items():
        palette.setColor(QPalette.ColorGroup.Disabled, role, QColor(color))
    return palette


def apply_theme(app: QApplication, name: str) -> str:
    """Застосовує тему до всієї програми і повертає її нормалізовану назву."""
    name = normalize(name)
    app.setStyle("Fusion")
    app.setPalette(build_palette(name))
    return name
