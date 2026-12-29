"""Іконки на кнопках усіх вікон і діалогів (22.12.2026, прохання Oleksii).

Кнопок у програмі кілька десятків у різних файлах, і ставити іконку кожній
руками означало б пропустити якусь у новому діалозі. Тому іконку вибирає
одне місце за текстом кнопки: таблиця BUTTON_ICONS нижче. Однаковий текст
означає однакову дію, і скрізь виходить однакова іконка («Видалити» завжди
кошик, «Закрити» і «Скасувати» завжди хрест).

Як це працює. install(app) ставить на QApplication фільтр подій. Коли
будь-яка QPushButton показується (подія Show) або міняє палітру (зміна
теми), фільтр бере її текст і ставить іконку з icons.make_icon у кольорах
поточної палітри. Стандартні кнопки QDialogButtonBox і QMessageBox без
перекладу Qt мають англійський текст, тому для них іконка береться за
роллю кнопки (STANDARD_ICONS).

Кнопки, яким іконку вже поставив свій код (вкладка «Специфікація»,
spec_tab._apply_icons), фільтр не чіпає: він бачить іконку без своєї мітки.
QToolButton (панель головного вікна, зірки оцінки) теж не чіпає.

decorate_tree(widget) робить те саме для всіх кнопок вікна без фільтра:
для тестів і для вікон, створених до install.
"""

from __future__ import annotations

import re

from PySide6.QtCore import QEvent, QObject
from PySide6.QtGui import QIcon, QPalette
from PySide6.QtWidgets import QApplication, QDialogButtonBox, QMessageBox, QPushButton, QWidget

from .icons import make_icon

# Текст кнопки (після normalize) -> назва іконки з icons.ICON_NAMES.
BUTTON_ICONS: dict[str, str] = {
    # Додати й створити.
    "додати": "plus",
    "додати в каталог": "plus",
    "запропонувати нову": "propose",
    "додати фото": "image_plus",
    "додати відео": "video_plus",
    "додати коментар": "comment",
    "новий": "folder_plus",
    "нова група": "folder_plus",
    "підгрупа": "folder_plus",
    # Змінити.
    "змінити": "edit",
    "змінити / схвалити": "edit",
    "перейменувати": "edit",
    # Видалити (з бази) і прибрати (лише прив'язку, файл лишається).
    "видалити": "delete",
    "видалити фото": "delete",
    "видалити відео": "delete",
    "прибрати": "remove",
    "прибрати фото": "remove",
    "прибрати мою оцінку": "remove",
    # Підтвердити, відмовитись, закрити.
    "схвалити": "check",
    "вибрати": "check",
    "гаразд": "check",
    "так": "check",
    "закрити": "close",
    "скасувати": "close",
    "ні": "close",
    "зберегти": "save",
    "зберегти примітки": "save",
    # Файли й буфер.
    "копіювати": "copy",
    "вставити": "paste",
    "вставити з буфера": "paste",
    "відкрити": "open",
    "вибрати файл": "folder_open",
    "огляд": "folder_open",
    # Окремі вікна.
    "оцінка і відгуки": "comment",
    "каталог": "parts",
    "номенклатура": "parts",
    "база даних": "database",
    "перевірити з'єднання": "database",
    "оновити доступ клієнтів": "key",
    "увійти через google": "login",
    "звіт повний": "report_full",
    "звіт скорочений": "report_short",
    "3d-моделі (zip)": "zip_models",
    # Ракурси 3D-моделі (model_view.STANDARD_VIEWS).
    "ізометрія": "view_iso",
    "спереду": "view_front",
    "збоку": "view_side",
    "зверху": "view_top",
}

# Стандартні кнопки без перекладу Qt: «OK», «Cancel», «&Yes»...
STANDARD_ICONS: dict[QDialogButtonBox.StandardButton, str] = {
    QDialogButtonBox.StandardButton.Ok: "check",
    QDialogButtonBox.StandardButton.Yes: "check",
    QDialogButtonBox.StandardButton.YesToAll: "check",
    QDialogButtonBox.StandardButton.Apply: "check",
    QDialogButtonBox.StandardButton.Save: "save",
    QDialogButtonBox.StandardButton.Open: "folder_open",
    QDialogButtonBox.StandardButton.Cancel: "close",
    QDialogButtonBox.StandardButton.Close: "close",
    QDialogButtonBox.StandardButton.No: "close",
    QDialogButtonBox.StandardButton.NoToAll: "close",
    QDialogButtonBox.StandardButton.Abort: "close",
    QDialogButtonBox.StandardButton.Discard: "delete",
}

# Мітка в властивості кнопки: яку іконку і для яких кольорів поставив
# фільтр. Без мітки, але з іконкою, кнопку оформив свій код.
_PROP = "toolspecIconKey"
# Хвіст «(3)» у «Номенклатура (3)» і «Вставити рядки (2)»: лічильник, не дія.
_COUNT_TAIL = re.compile(r"\s*\(\d+\)$")
# Готові іконки за (назва, колір, колір вимкненої), щоб не малювати ту саму
# іконку для кожної кнопки «Закрити» заново.
_cache: dict[tuple[str, int, int], QIcon] = {}


def normalize(text: str) -> str:
    """Текст кнопки для пошуку в BUTTON_ICONS: без «&» гарячої клавіші,
    без «...» і лічильника в дужках, без регістру."""
    text = text.replace("&", "").strip()
    text = _COUNT_TAIL.sub("", text)
    text = text.rstrip(".…").strip()
    return text.casefold()


def icon_name_for(button: QPushButton) -> str | None:
    """Назва іконки для кнопки: за текстом, а для стандартних кнопок за роллю.
    None, якщо для цього тексту іконки немає."""
    name = BUTTON_ICONS.get(normalize(button.text()))
    if name is not None:
        return name
    parent = button.parent()
    standard = None
    if isinstance(parent, QDialogButtonBox):
        standard = parent.standardButton(button)
    else:
        box = parent
        while box is not None and not isinstance(box, QMessageBox):
            box = box.parent()
        if box is not None:
            standard = box.standardButton(button)
    if standard is None:
        return None
    return STANDARD_ICONS.get(QDialogButtonBox.StandardButton(standard.value))


def _palette_key(palette: QPalette) -> tuple[int, int]:
    normal = palette.color(QPalette.ColorGroup.Active, QPalette.ColorRole.WindowText)
    disabled = palette.color(QPalette.ColorGroup.Disabled, QPalette.ColorRole.WindowText)
    return normal.rgba(), disabled.rgba()


def decorate(button: QPushButton) -> None:
    """Ставить або оновлює іконку однієї кнопки.

    Кнопку з іконкою від свого коду лишає як є. Іконку, поставлену раніше
    тут, перемальовує, якщо змінилась тема або текст кнопки.
    """
    mark = button.property(_PROP)
    if not mark and not button.icon().isNull():
        return
    name = icon_name_for(button)
    if name is None:
        if mark:
            # Текст змінився на такий, для якого іконки немає.
            button.setIcon(QIcon())
            button.setProperty(_PROP, "")
        return
    palette = QApplication.palette()
    colors = _palette_key(palette)
    key = f"{name}:{colors[0]}:{colors[1]}"
    if mark == key:
        return
    cache_key = (name, *colors)
    icon = _cache.get(cache_key)
    if icon is None:
        icon = _cache[cache_key] = make_icon(name, palette)
    button.setIcon(icon)
    button.setProperty(_PROP, key)


def decorate_tree(widget: QWidget) -> None:
    """Іконки всім QPushButton усередині widget (і йому самому)."""
    if isinstance(widget, QPushButton):
        decorate(widget)
    for button in widget.findChildren(QPushButton):
        decorate(button)


class ButtonIconFilter(QObject):
    """Фільтр подій застосунку: іконка кнопці при показі й після зміни теми.

    Фільтр бачить усі події всіх об'єктів, тому перевірка на початку
    найдешевша: тип події, і лише потім тип об'єкта.
    """

    _TYPES = (QEvent.Type.Show, QEvent.Type.PaletteChange, QEvent.Type.ApplicationPaletteChange)

    def eventFilter(self, obj, event) -> bool:  # noqa: N802 (ім'я з Qt)
        if event.type() in self._TYPES and isinstance(obj, QPushButton):
            decorate(obj)
        return False


def install(app: QApplication) -> ButtonIconFilter:
    """Ставить фільтр на застосунок. Повертає його: Python має тримати
    посилання, інакше збирач сміття прибере фільтр."""
    icon_filter = ButtonIconFilter(app)
    app.installEventFilter(icon_filter)
    return icon_filter
