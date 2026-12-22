"""Іконки панелі дій головного вікна, кнопок вкладки «Специфікація» і
(з 22.12.2026) кнопок усіх діалогів, намальовані кодом під колір теми.

Чому не файли й не стандартні іконки Qt: стандартні (QStyle.SP_*) у Fusion
кольорові й світлі, на темній темі частина з них губиться, а набору для
«Користувачі» чи «Темна тема» там немає. Файли SVG потягнули б модуль QtSvg
і ще один пункт у datas ToolSpec.spec. Тут кожна іконка це кілька ліній
QPainter у сітці 24x24 (як у поширених лінійних наборах іконок), а колір
береться з поточної палітри: WindowText для звичайного стану і приглушений
колір вимкненого тексту для неактивних кнопок. Після перемикання теми іконки
треба створити заново (`MainWindow._apply_icons`), бо QIcon запам'ятовує
намальовані пікселі.

Використовує лише QtGui, тож у збірці exe нічого не змінюється.
"""

from __future__ import annotations

from typing import Callable

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPalette, QPen, QPixmap

from . import icons_actions as _act

# Розміри, для яких іконка малюється заздалегідь. 16 і 24 для звичайного
# екрана, 32 і 48 для масштабу 150-200 % у Windows, щоб не було розмиття.
_SIZES = (16, 24, 32, 48)

# Усі малюнки задані в сітці 24x24 одиниць; товщина лінії 2 одиниці дає
# на 16 px приблизно 1.3 px, тонше вже погано видно.
_GRID = 24.0
_STROKE = 2.0

Painter = Callable[[QPainter], None]


def _doc_plus(p: QPainter) -> None:
    """Новий виріб: аркуш із загнутим кутом і плюсом."""
    path = QPainterPath(QPointF(14, 3))
    path.lineTo(6, 3)
    path.quadTo(4, 3, 4, 5)
    path.lineTo(4, 19)
    path.quadTo(4, 21, 6, 21)
    path.lineTo(18, 21)
    path.quadTo(20, 21, 20, 19)
    path.lineTo(20, 9)
    path.closeSubpath()
    p.drawPath(path)
    p.drawPolyline([QPointF(14, 3), QPointF(14, 9), QPointF(20, 9)])
    p.drawLine(QPointF(12, 12), QPointF(12, 18))
    p.drawLine(QPointF(9, 15), QPointF(15, 15))


def _pencil(p: QPainter) -> None:
    """Змінити виріб: олівець навскіс."""
    path = QPainterPath(QPointF(16, 4))
    path.lineTo(20, 8)
    path.lineTo(9, 19)
    path.lineTo(4, 20)
    path.lineTo(5, 15)
    path.closeSubpath()
    p.drawPath(path)
    p.drawLine(QPointF(14, 6), QPointF(18, 10))


def _trash(p: QPainter) -> None:
    """Видалити виріб: кошик з кришкою і ручкою."""
    p.drawLine(QPointF(3, 6), QPointF(21, 6))
    p.drawPolyline([QPointF(9, 6), QPointF(9, 3), QPointF(15, 3), QPointF(15, 6)])
    path = QPainterPath(QPointF(5, 6))
    path.lineTo(6, 19)
    path.quadTo(6.2, 21, 8, 21)
    path.lineTo(16, 21)
    path.quadTo(17.8, 21, 18, 19)
    path.lineTo(19, 6)
    p.drawPath(path)
    p.drawLine(QPointF(10, 10), QPointF(10, 17))
    p.drawLine(QPointF(14, 10), QPointF(14, 17))


def _folder_arrow(p: QPainter) -> None:
    """Перемістити в каталог: тека зі стрілкою всередину."""
    path = QPainterPath(QPointF(3, 6))
    path.quadTo(3, 4, 5, 4)
    path.lineTo(9, 4)
    path.lineTo(11, 6)
    path.lineTo(19, 6)
    path.quadTo(21, 6, 21, 8)
    path.lineTo(21, 18)
    path.quadTo(21, 20, 19, 20)
    path.lineTo(5, 20)
    path.quadTo(3, 20, 3, 18)
    path.closeSubpath()
    p.drawPath(path)
    p.drawLine(QPointF(8, 13), QPointF(16, 13))
    p.drawPolyline([QPointF(13, 10), QPointF(16, 13), QPointF(13, 16)])


def _lock_body(p: QPainter) -> None:
    p.drawRoundedRect(QRectF(5, 11, 14, 10), 2, 2)
    p.drawPoint(QPointF(12, 16))


def _lock_closed(p: QPainter) -> None:
    """Закрити редагування: замкнений замок (дія, яку кнопка зробить)."""
    _lock_body(p)
    path = QPainterPath(QPointF(8, 11))
    path.lineTo(8, 7.5)
    path.arcTo(QRectF(8, 3, 8, 8), 180, -180)
    path.lineTo(16, 11)
    p.drawPath(path)


def _lock_open(p: QPainter) -> None:
    """Відкрити редагування: замок з піднятою дужкою, лівий кінець у повітрі.

    Дужка піднята на 2 одиниці, а лівий кінець не доходить до корпусу на
    6 одиниць: на 16 px це помітний проміжок, на відміну від зсуву на 1-2.
    """
    _lock_body(p)
    path = QPainterPath(QPointF(16, 11))
    path.lineTo(16, 5)
    path.arcTo(QRectF(8, 1, 8, 8), 0, 180)
    p.drawPath(path)


def _users(p: QPainter) -> None:
    """Користувачі: дві фігури, передня і задня."""
    p.drawEllipse(QPointF(9, 8), 3.5, 3.5)
    front = QPainterPath(QPointF(2.5, 20))
    front.lineTo(2.5, 18.5)
    front.quadTo(2.5, 14.5, 6.5, 14.5)
    front.lineTo(11.5, 14.5)
    front.quadTo(15.5, 14.5, 15.5, 18.5)
    front.lineTo(15.5, 20)
    p.drawPath(front)
    back = QPainterPath(QPointF(15, 4.6))
    back.arcTo(QRectF(13.5, 4.5, 7, 7), 120, -240)
    p.drawPath(back)
    p.drawPolyline([QPointF(18, 14.6), QPointF(21.5, 15.5), QPointF(21.5, 20)])


def _moon(p: QPainter) -> None:
    """Темна тема: півмісяць (коло мінус зсунуте коло)."""
    full = QPainterPath()
    full.addEllipse(QPointF(12, 12), 8.5, 8.5)
    cut = QPainterPath()
    cut.addEllipse(QPointF(16.5, 8), 7, 7)
    p.drawPath(full.subtracted(cut))


def _nut(p: QPainter) -> None:
    """Номенклатура: гайка (шестикутник з отвором), впізнавана покупна деталь.

    Вершини шестикутника на колі радіусом 9 навколо центру (12, 12), через
    кожні 60 градусів, починаючи з верхньої: 9*cos(30°) = 7.8.
    """
    p.drawPolygon([
        QPointF(12, 3), QPointF(19.8, 7.5), QPointF(19.8, 16.5),
        QPointF(12, 21), QPointF(4.2, 16.5), QPointF(4.2, 7.5),
    ])
    p.drawEllipse(QPointF(12, 12), 3.5, 3.5)


def _dollar(p: QPainter) -> None:
    """Переведення цін у долари: знак $ (S з двох дуг і вертикальна риска)."""
    s = QPainterPath()
    s.moveTo(17, 7.5)
    s.cubicTo(15.5, 5.5, 7, 5, 7, 9)
    s.cubicTo(7, 12.5, 17, 11.5, 17, 15.5)
    s.cubicTo(17, 19.5, 8.5, 19, 7, 16.5)
    p.drawPath(s)
    p.drawLine(QPointF(12, 3), QPointF(12, 21))


def _sheet(p: QPainter) -> None:
    """Аркуш звіту без загнутого кута: основа іконок звітів."""
    p.drawRoundedRect(QRectF(5, 3, 14, 18), 2, 2)


def _plus(p: QPainter) -> None:
    """Додати рядок специфікації: плюс у колі."""
    p.drawEllipse(QPointF(12, 12), 8.5, 8.5)
    p.drawLine(QPointF(12, 8), QPointF(12, 16))
    p.drawLine(QPointF(8, 12), QPointF(16, 12))


def _report_full(p: QPainter) -> None:
    """Повний звіт: аркуш з картинкою (рамка з горою) і рядком тексту під нею,
    бо в повному звіті є фото."""
    _sheet(p)
    p.drawRect(QRectF(8, 6, 8, 6))
    p.drawPolyline([QPointF(8.5, 11.5), QPointF(11, 9), QPointF(13, 11), QPointF(15.5, 8.5)])
    p.drawLine(QPointF(8, 15), QPointF(16, 15))
    p.drawLine(QPointF(8, 18), QPointF(13, 18))


def _report_short(p: QPainter) -> None:
    """Скорочений звіт: аркуш лише з рядками тексту, без картинки."""
    _sheet(p)
    for y, right in ((8, 16), (12, 16), (16, 13)):
        p.drawLine(QPointF(8, y), QPointF(right, y))


def _zip_models(p: QPainter) -> None:
    """3D-моделі в zip: куб (три видимі грані) і стрілка вниз під ним.

    Куб у ізометрії: верхня грань ромбом з центром (12, 5.5), бічні ребра
    вниз на 6 одиниць.
    """
    p.drawPolygon([QPointF(12, 2), QPointF(18, 5.5), QPointF(12, 9), QPointF(6, 5.5)])
    p.drawPolyline([QPointF(6, 5.5), QPointF(6, 11.5), QPointF(12, 15), QPointF(18, 11.5),
                    QPointF(18, 5.5)])
    p.drawLine(QPointF(12, 9), QPointF(12, 15))
    p.drawLine(QPointF(12, 17), QPointF(12, 22))
    p.drawPolyline([QPointF(9, 19.5), QPointF(12, 22), QPointF(15, 19.5)])


# Назва іконки -> функція малювання. Назви використовують main_window.py,
# (з 21.12.2026) кнопки вкладки «Специфікація» в spec_tab.py і (з 22.12.2026)
# кнопки всіх діалогів через button_icons.py.
_PAINTERS: dict[str, Painter] = {
    "new": _doc_plus,
    "edit": _pencil,
    "delete": _trash,
    "move": _folder_arrow,
    "lock": _lock_closed,
    "unlock": _lock_open,
    "users": _users,
    "parts": _nut,
    "theme": _moon,
    "dollar": _dollar,
    "plus": _plus,
    "report_full": _report_full,
    "report_short": _report_short,
    "zip_models": _zip_models,
    # Загальні дії кнопок у діалогах (22.12.2026), малюнки в icons_actions.py,
    # а відповідність тексту кнопки й іконки в button_icons.py.
    "close": _act.close,
    "check": _act.check,
    "copy": _act.copy,
    "save": _act.save,
    "open": _act.open_external,
    "folder_open": _act.folder_open,
    "folder_plus": _act.folder_plus,
    "paste": _act.paste,
    "remove": _act.remove,
    "database": _act.database,
    "key": _act.key,
    "login": _act.login,
    "comment": _act.comment,
    "image_plus": _act.image_plus,
    "video_plus": _act.video_plus,
    "propose": _act.send_up,
    "view_iso": _act.view_iso,
    "view_front": _act.view_front,
    "view_side": _act.view_side,
    "view_top": _act.view_top,
}

ICON_NAMES = tuple(_PAINTERS)


def _render(painter_fn: Painter, size: int, color: QColor) -> QPixmap:
    """Малює одну іконку заданого розміру в пікселях на прозорому тлі."""
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)
    p = QPainter(pixmap)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.scale(size / _GRID, size / _GRID)
    pen = QPen(color, _STROKE)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.BrushStyle.NoBrush)
    painter_fn(p)
    p.end()
    return pixmap


def make_icon(name: str, palette: QPalette) -> QIcon:
    """Іконка за назвою з ICON_NAMES у кольорах палітри.

    Звичайний стан малюється кольором WindowText, вимкнений кольором
    вимкненого WindowText: Qt сам лише напівпрозоро затемнює іконку, і на
    темній темі вимкнена кнопка виглядала б майже як увімкнена.
    KeyError для невідомої назви: помилка в коді, а не в даних.
    """
    painter_fn = _PAINTERS[name]
    normal = palette.color(QPalette.ColorGroup.Active, QPalette.ColorRole.WindowText)
    disabled = palette.color(QPalette.ColorGroup.Disabled, QPalette.ColorRole.WindowText)
    icon = QIcon()
    for size in _SIZES:
        icon.addPixmap(_render(painter_fn, size, normal), QIcon.Mode.Normal)
        icon.addPixmap(_render(painter_fn, size, disabled), QIcon.Mode.Disabled)
    return icon
