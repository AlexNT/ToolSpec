"""Малює іконку програми (шестерня з гайковим ключем) і зберігає resources/toolspec.ico.

Запуск з кореня проєкту: python tools/make_icon.py
Скрипт потрібен лише щоб перемалювати іконку; програма і збірка беруть
готовий .ico з resources/.

Іконка малюється QPainter окремо для кожного розміру, а не масштабується з
256 px: так на 16 px зуби шестерні лишаються чіткими. ICO збирається
вручну: заголовок 6 байт, по 16 байт на кожен розмір, далі PNG-дані.
Windows Vista і новіші читають PNG усередині ICO для всіх розмірів.
"""

from __future__ import annotations

import math
import struct
import sys
from pathlib import Path

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QPointF, Qt
from PySide6.QtGui import QBrush, QColor, QGuiApplication, QImage, QPainter, QPainterPath, QPen

SIZES = [16, 24, 32, 48, 64, 128, 256]
TEETH = 8
GEAR_COLOR = QColor("#3c6e9f")   # сталево-синій
KEY_COLOR = QColor("#e0a030")    # жовтий ключ, щоб іконку було видно на темній панелі


def gear_path(cx: float, cy: float, r_out: float, r_in: float, r_hole: float) -> QPainterPath:
    """Контур шестерні: TEETH зубів трапецією, отвір посередині (заливка OddEven)."""
    path = QPainterPath()
    step = 2 * math.pi / TEETH
    points = []
    for i in range(TEETH):
        a = i * step
        # Зуб займає ~40% кроку зовні і ~60% біля основи, тому має форму трапеції.
        for angle, r in ((a - step * 0.30, r_in), (a - step * 0.18, r_out),
                         (a + step * 0.18, r_out), (a + step * 0.30, r_in)):
            points.append(QPointF(cx + r * math.cos(angle), cy + r * math.sin(angle)))
    path.moveTo(points[0])
    for p in points[1:]:
        path.lineTo(p)
    path.closeSubpath()
    path.addEllipse(QPointF(cx, cy), r_hole, r_hole)
    path.setFillRule(Qt.FillRule.OddEvenFill)
    return path


def render(size: int) -> QImage:
    img = QImage(size, size, QImage.Format.Format_ARGB32)
    img.fill(Qt.GlobalColor.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    s = size / 256  # усі розміри нижче задані для полотна 256 px

    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QBrush(GEAR_COLOR))
    p.drawPath(gear_path(128 * s, 128 * s, 122 * s, 96 * s, 42 * s))

    # Гайковий ключ по діагоналі через центр: ручка і зів на кінці.
    p.translate(128 * s, 128 * s)
    p.rotate(-45)
    pen = QPen(KEY_COLOR, max(2.0, 30 * s), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
    p.setPen(pen)
    p.drawLine(QPointF(-70 * s, 0), QPointF(50 * s, 0))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QBrush(KEY_COLOR))
    jaw = QPainterPath()
    jaw.addEllipse(QPointF(70 * s, 0), 38 * s, 38 * s)
    notch = QPainterPath()
    notch.addRect(70 * s, -14 * s, 50 * s, 28 * s)
    p.drawPath(jaw.subtracted(notch))
    p.end()
    return img


def png_bytes(img: QImage) -> bytes:
    data = QByteArray()
    buf = QBuffer(data)
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    img.save(buf, "PNG")
    return bytes(data)


def build_ico(images: list[tuple[int, bytes]]) -> bytes:
    header = struct.pack("<HHH", 0, 1, len(images))  # резерв, тип 1 = іконка, кількість
    offset = 6 + 16 * len(images)
    entries, blobs = b"", b""
    for size, data in images:
        # Розмір 256 записується як 0, бо поле однобайтове.
        dim = 0 if size >= 256 else size
        entries += struct.pack("<BBBBHHII", dim, dim, 0, 0, 1, 32, len(data), offset)
        blobs += data
        offset += len(data)
    return header + entries + blobs


def main() -> None:
    _app = QGuiApplication(sys.argv)
    out = Path(__file__).resolve().parent.parent / "resources" / "toolspec.ico"
    out.parent.mkdir(exist_ok=True)
    out.write_bytes(build_ico([(s, png_bytes(render(s))) for s in SIZES]))
    render(256).save(str(out.with_suffix(".png")))
    print(out)


if __name__ == "__main__":
    main()
