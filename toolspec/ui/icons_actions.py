"""Малюнки іконок загальних дій для кнопок діалогів (22.12.2026, прохання
Oleksii: іконки на кнопках у всіх вікнах).

Ті самі правила, що в icons.py: сітка 24x24 одиниці, лінія 2 одиниці,
лише контур без заливки, колір ставить icons._render з палітри. Тут лише
функції малювання; реєструє їх icons._PAINTERS, а яку іконку ставити на
яку кнопку, вирішує button_icons.py за текстом кнопки.
"""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF
from PySide6.QtGui import QPainter, QPainterPath


def close(p: QPainter) -> None:
    """Закрити, скасувати, ні: косий хрест."""
    p.drawLine(QPointF(6, 6), QPointF(18, 18))
    p.drawLine(QPointF(18, 6), QPointF(6, 18))


def check(p: QPainter) -> None:
    """Гаразд, схвалити, вибрати: галочка."""
    p.drawPolyline([QPointF(4.5, 12.5), QPointF(9.5, 17.5), QPointF(19.5, 6.5)])


def copy(p: QPainter) -> None:
    """Копіювати: два аркуші, задній видно лише кутом."""
    p.drawRoundedRect(QRectF(9, 9, 12, 12), 2, 2)
    p.drawPolyline([QPointF(5, 15), QPointF(4.5, 15), QPointF(3, 13.5), QPointF(3, 4.5),
                    QPointF(4.5, 3), QPointF(13.5, 3), QPointF(15, 4.5), QPointF(15, 5)])


def save(p: QPainter) -> None:
    """Зберегти: дискета (корпус зі зрізаним кутом, мітка і віконце)."""
    path = QPainterPath(QPointF(5, 3))
    path.lineTo(16.5, 3)
    path.lineTo(21, 7.5)
    path.lineTo(21, 19)
    path.quadTo(21, 21, 19, 21)
    path.lineTo(5, 21)
    path.quadTo(3, 21, 3, 19)
    path.lineTo(3, 5)
    path.quadTo(3, 3, 5, 3)
    p.drawPath(path)
    p.drawPolyline([QPointF(7, 3), QPointF(7, 8), QPointF(15, 8), QPointF(15, 3)])
    p.drawRect(QRectF(7, 13, 10, 8))


def open_external(p: QPainter) -> None:
    """Відкрити в іншій програмі: квадрат і стрілка з нього вгору праворуч."""
    p.drawPolyline([QPointF(11, 4), QPointF(6, 4), QPointF(4, 6), QPointF(4, 18),
                    QPointF(6, 20), QPointF(18, 20), QPointF(20, 18), QPointF(20, 13)])
    p.drawLine(QPointF(11, 13), QPointF(20, 4))
    p.drawPolyline([QPointF(14, 4), QPointF(20, 4), QPointF(20, 10)])


def _folder_outline(p: QPainter) -> None:
    """Тека: та сама форма, що в icons._folder_arrow."""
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


def folder_open(p: QPainter) -> None:
    """Вибрати файл, огляд: відкрита тека (передня стінка навскіс)."""
    path = QPainterPath(QPointF(3, 18))
    path.lineTo(3, 6)
    path.quadTo(3, 4, 5, 4)
    path.lineTo(9, 4)
    path.lineTo(11, 6)
    path.lineTo(17, 6)
    path.quadTo(19, 6, 19, 8)
    path.lineTo(19, 10)
    p.drawPath(path)
    p.drawPolygon([QPointF(3, 20), QPointF(6.5, 10), QPointF(22, 10), QPointF(18.5, 20)])


def folder_plus(p: QPainter) -> None:
    """Новий каталог, нова група, підгрупа: тека з плюсом."""
    _folder_outline(p)
    p.drawLine(QPointF(12, 10), QPointF(12, 16))
    p.drawLine(QPointF(9, 13), QPointF(15, 13))


def paste(p: QPainter) -> None:
    """Вставити з буфера: планшет із затискачем угорі."""
    p.drawRoundedRect(QRectF(5, 5, 14, 16), 2, 2)
    p.drawRoundedRect(QRectF(9, 3, 6, 4), 1, 1)
    p.drawLine(QPointF(9, 12), QPointF(15, 12))
    p.drawLine(QPointF(9, 16), QPointF(13, 16))


def remove(p: QPainter) -> None:
    """Прибрати (фото, модель, свою оцінку): мінус у колі. Не кошик, бо
    файл у папці лишається, прибирається лише прив'язка."""
    p.drawEllipse(QPointF(12, 12), 8.5, 8.5)
    p.drawLine(QPointF(8, 12), QPointF(16, 12))


def database(p: QPainter) -> None:
    """База даних, перевірка з'єднання: циліндр з двома поясами."""
    p.drawEllipse(QRectF(5, 3, 14, 5))
    p.drawLine(QPointF(5, 5.5), QPointF(5, 18.5))
    p.drawLine(QPointF(19, 5.5), QPointF(19, 18.5))
    for top in (9.5, 16):
        p.drawArc(QRectF(5, top, 14, 5), 180 * 16, 180 * 16)


def key(p: QPainter) -> None:
    """Оновити доступ клієнтів (пароль ролі бази): ключ навскіс."""
    p.drawEllipse(QPointF(7.5, 16.5), 4, 4)
    p.drawLine(QPointF(10.5, 13.5), QPointF(20, 4))
    p.drawLine(QPointF(17, 7), QPointF(19.5, 9.5))
    p.drawLine(QPointF(14.5, 9.5), QPointF(16.5, 11.5))


def login(p: QPainter) -> None:
    """Увійти: стрілка в двері (рамка праворуч відкрита зліва)."""
    p.drawPolyline([QPointF(14, 4), QPointF(18, 4), QPointF(20, 6), QPointF(20, 18),
                    QPointF(18, 20), QPointF(14, 20)])
    p.drawLine(QPointF(3, 12), QPointF(14, 12))
    p.drawPolyline([QPointF(10, 8), QPointF(14, 12), QPointF(10, 16)])


def comment(p: QPainter) -> None:
    """Додати коментар: хмаринка репліки з хвостиком унизу ліворуч."""
    path = QPainterPath(QPointF(6, 4))
    path.lineTo(18, 4)
    path.quadTo(21, 4, 21, 7)
    path.lineTo(21, 14)
    path.quadTo(21, 17, 18, 17)
    path.lineTo(11, 17)
    path.lineTo(6, 21)
    path.lineTo(6, 17)
    path.quadTo(3, 17, 3, 14)
    path.lineTo(3, 7)
    path.quadTo(3, 4, 6, 4)
    p.drawPath(path)
    p.drawLine(QPointF(8, 10.5), QPointF(16, 10.5))


def image_plus(p: QPainter) -> None:
    """Додати фото: рамка з горою і плюс у правому верхньому куті."""
    p.drawPolyline([QPointF(13, 4), QPointF(5, 4), QPointF(3, 6), QPointF(3, 18),
                    QPointF(5, 20), QPointF(19, 20), QPointF(21, 18), QPointF(21, 12)])
    p.drawPolyline([QPointF(4, 18), QPointF(9, 12), QPointF(13, 16), QPointF(16, 13.5),
                    QPointF(20.5, 18)])
    p.drawLine(QPointF(18, 2.5), QPointF(18, 9.5))
    p.drawLine(QPointF(14.5, 6), QPointF(21.5, 6))


def video_plus(p: QPainter) -> None:
    """Додати відео: кадр з трикутником «грати» і плюс у куті."""
    p.drawPolyline([QPointF(13, 4), QPointF(5, 4), QPointF(3, 6), QPointF(3, 18),
                    QPointF(5, 20), QPointF(19, 20), QPointF(21, 18), QPointF(21, 12)])
    p.drawPolygon([QPointF(9, 9), QPointF(15, 13), QPointF(9, 17)])
    p.drawLine(QPointF(18, 2.5), QPointF(18, 9.5))
    p.drawLine(QPointF(14.5, 6), QPointF(21.5, 6))


def send_up(p: QPainter) -> None:
    """Запропонувати нову позицію: аркуш зі стрілкою вгору (на схвалення)."""
    p.drawPolyline([QPointF(8, 9), QPointF(6, 9), QPointF(4, 11), QPointF(4, 19),
                    QPointF(6, 21), QPointF(18, 21), QPointF(20, 19), QPointF(20, 11),
                    QPointF(18, 9), QPointF(16, 9)])
    p.drawLine(QPointF(12, 3), QPointF(12, 15))
    p.drawPolyline([QPointF(8.5, 6.5), QPointF(12, 3), QPointF(15.5, 6.5)])


def _cube(p: QPainter) -> None:
    """Куб в ізометрії: верхня грань ромбом з центром (12, 7.5), бічні ребра
    вниз на 9 одиниць."""
    p.drawPolygon([QPointF(12, 3), QPointF(20, 7.5), QPointF(12, 12), QPointF(4, 7.5)])
    p.drawPolyline([QPointF(4, 7.5), QPointF(4, 16.5), QPointF(12, 21), QPointF(20, 16.5),
                    QPointF(20, 7.5)])
    p.drawLine(QPointF(12, 12), QPointF(12, 21))


def view_iso(p: QPainter) -> None:
    """Ракурс «Ізометрія»: сам куб."""
    _cube(p)


def _face_mark(p: QPainter, x: float, y: float) -> None:
    """Позначка грані, з якої дивимось: кружечок у її центрі."""
    p.drawEllipse(QPointF(x, y), 1.6, 1.6)


def view_front(p: QPainter) -> None:
    """Ракурс «Спереду»: куб з позначкою на лівій бічній грані."""
    _cube(p)
    _face_mark(p, 8, 14.25)


def view_side(p: QPainter) -> None:
    """Ракурс «Збоку»: куб з позначкою на правій бічній грані."""
    _cube(p)
    _face_mark(p, 16, 14.25)


def view_top(p: QPainter) -> None:
    """Ракурс «Зверху»: куб з позначкою на верхній грані."""
    _cube(p)
    _face_mark(p, 12, 7.5)
