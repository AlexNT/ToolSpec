"""Позначка «рядок іде у звіт для бухгалтерії» в таблиці специфікації.

До 29.12.2026 колонка «Бухг.» показувала «так» або «-» звичайним текстом, і
побачити її серед чисел було важко (прохання Oleksii). Тепер у клітинці
значок і слово: зелений кружок з галочкою і «Так» або сірий кружок з рискою
і «Ні». Слово потрібне, щоб значення читалось і без розрізнення кольорів.

Значення бере SpecLine.to_accounting, його ставлять галочкою «Переносити у
звіт для бухгалтерії» в діалозі рядка. Самого звіту в програмі ще немає,
а повний і скорочений PDF цю позначку не враховують (report_service.py).

Значки залиті своїм кольором, а не кольором палітри, як в icons.py: білий
малюнок на зеленому чи сірому кружку видно на світлому, темному й
виділеному рядку, тому після зміни теми їх не треба перемальовувати.
Використовує spec_tab.py.
"""

from __future__ import annotations

from functools import lru_cache

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QTableWidgetItem

HEADER = "Бухзвіт"
HEADER_TIP = ("Чи переносити рядок у звіт для бухгалтерії.\n"
              "Змінюється галочкою «Бухгалтерія» у вікні рядка.")

YES_COLOR = "#2e9e4f"
NO_COLOR = "#808080"
# Сторона значка в таблиці, пікселі: трохи вища за рядок тексту.
ICON_SIZE = 20
# 40 px для масштабу Windows 200 %, інакше значок був би розмитий.
_SIZES = (ICON_SIZE, 2 * ICON_SIZE)


@lru_cache(maxsize=2)
def mark_icon(included: bool) -> QIcon:
    """Кружок з галочкою (included) або з рискою. Малюється один раз.

    Малюнок у сітці 20x20 одиниць. Той самий вигляд заданий і для виділеного
    рядка: без цього Qt підфарбував би значок кольором виділення.
    """
    icon = QIcon()
    for size in _SIZES:
        pixmap = QPixmap(size, size)
        pixmap.fill(Qt.GlobalColor.transparent)
        p = QPainter(pixmap)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.scale(size / 20, size / 20)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(YES_COLOR if included else NO_COLOR))
        p.drawEllipse(QPointF(10, 10), 9, 9)
        pen = QPen(QColor("white"), 2.4)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        if included:
            p.drawPolyline([QPointF(5.8, 10.4), QPointF(8.8, 13.4), QPointF(14.2, 7)])
        else:
            p.drawLine(QPointF(6.2, 10), QPointF(13.8, 10))
        p.end()
        icon.addPixmap(pixmap, QIcon.Mode.Normal)
        icon.addPixmap(pixmap, QIcon.Mode.Selected)
    return icon


def mark_cell(included: bool) -> QTableWidgetItem:
    """Клітинка таблиці зі значком, словом і повним поясненням у підказці."""
    cell = QTableWidgetItem(mark_icon(bool(included)), "Так" if included else "Ні")
    cell.setToolTip("Іде у звіт для бухгалтерії" if included
                    else "Не йде у звіт для бухгалтерії")
    return cell
