"""Мініатюра 3D-моделі друкованої деталі (v17, 21.12.2026).

Геометрію дає services/model3d.py, тут вона малюється QPainter у QImage
і кодується в PNG, який PrintModelService кладе поруч з моделлю.

Вид ізометричний, з точки (1, -1, 1) відносно центру, вісь Z угору:
так зазвичай орієнтують деталь у слайсері. Модель вписується в кадр з
полями 6%, тому одиниці файлу (мм, дюйми) значення не мають.

Трикутники STL малюються від дальніх до ближніх (алгоритм художника) і
затінюються за кутом між нормаллю і напрямком світла: 0,3 + 0,7 * |cos|.
Світло падає згори і трохи спереду (_LIGHT), а не з точки погляду: інакше
три видимі грані бруска мали б однаковий кут і злились би. Модуль косинуса, бо в багатьох STL вершини обходяться то за, то проти
годинникової стрілки, і нормаль «назовні» визначити не можна. Каркас STEP
малюється лініями зі згладжуванням. Малюємо вдвічі більшим і зменшуємо,
щоб краї були рівні.

Кольори тут сталі, не з палітри: мініатюра це картинка-файл, однакова в
обох темах і у звіті PDF, як фото.
"""

from __future__ import annotations

import math

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QPointF, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPen, QPolygonF

from ..services.model3d import Model3D, load_model

# Розмір готової мініатюри, 4:3 як фото виробу.
THUMB_WIDTH = 320
THUMB_HEIGHT = 240
_SUPERSAMPLE = 2
_MARGIN = 0.06

# Напрямок до глядача і екранні осі ізометрії (див. опис модуля).
_EYE = (1 / math.sqrt(3), -1 / math.sqrt(3), 1 / math.sqrt(3))
_RIGHT = (1 / math.sqrt(2), 1 / math.sqrt(2), 0.0)
_UP = (-1 / math.sqrt(6), 1 / math.sqrt(6), 2 / math.sqrt(6))

# Напрямок на джерело світла, одиничний: (0,3; -0,5; 0,8) / 0,99.
_LIGHT_RAW = (0.3, -0.5, 0.8)
_LIGHT = tuple(v / math.sqrt(sum(c * c for c in _LIGHT_RAW)) for v in _LIGHT_RAW)

_BACKGROUND = QColor("#ffffff")
_SURFACE = QColor("#4a7fb5")  # синювато-сірий, як пластик на рендерах слайсерів
_WIRE = QColor("#2b3a4a")


def model_thumbnail_png(data: bytes, suffix: str) -> bytes:
    """PNG мініатюри для файлу моделі. ModelError, якщо геометрію не прочитано."""
    return image_to_png(render_model(load_model(data, suffix)))


def image_to_png(image: QImage) -> bytes:
    buffer_data = QByteArray()
    buffer = QBuffer(buffer_data)
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    image.save(buffer, "PNG")
    return bytes(buffer_data)


def _project(x: float, y: float, z: float) -> tuple[float, float, float]:
    """(екранний x, екранний y угору, глибина: більша ближче до глядача)."""
    return (x * _RIGHT[0] + y * _RIGHT[1] + z * _RIGHT[2],
            x * _UP[0] + y * _UP[1] + z * _UP[2],
            x * _EYE[0] + y * _EYE[1] + z * _EYE[2])


def render_model(model: Model3D, width: int = THUMB_WIDTH,
                 height: int = THUMB_HEIGHT) -> QImage:
    """Малює модель у картинку width x height."""
    w, h = width * _SUPERSAMPLE, height * _SUPERSAMPLE
    image = QImage(w, h, QImage.Format.Format_RGB32)
    image.fill(_BACKGROUND)

    tri = model.triangles
    projected = [_project(tri[i], tri[i + 1], tri[i + 2]) for i in range(0, len(tri), 3)]
    lines = [[_project(*p) for p in poly] for poly in model.polylines]
    points = projected + [p for poly in lines for p in poly]
    if not points:
        return image.scaled(width, height)
    min_x = min(p[0] for p in points)
    max_x = max(p[0] for p in points)
    min_y = min(p[1] for p in points)
    max_y = max(p[1] for p in points)
    span = max(max_x - min_x, (max_y - min_y) * w / h, 1e-9)
    scale = w * (1 - 2 * _MARGIN) / span
    cx, cy = (min_x + max_x) / 2, (min_y + max_y) / 2

    def screen(p) -> QPointF:
        # Екранний y у Qt росте вниз, тому знак мінус.
        return QPointF(w / 2 + (p[0] - cx) * scale, h / 2 - (p[1] - cy) * scale)

    painter = QPainter(image)
    try:
        if projected:
            _paint_triangles(painter, model, projected, screen)
        if lines:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            pen = QPen(_WIRE, 1.4 * _SUPERSAMPLE)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            painter.setPen(pen)
            for poly in lines:
                painter.drawPolyline(QPolygonF([screen(p) for p in poly]))
    finally:
        painter.end()
    return image.scaled(width, height, Qt.AspectRatioMode.IgnoreAspectRatio,
                        Qt.TransformationMode.SmoothTransformation)


def _paint_triangles(painter: QPainter, model: Model3D, projected: list, screen) -> None:
    """Затінені трикутники від дальніх до ближніх."""
    tri = model.triangles
    faces = []
    for n in range(len(projected) // 3):
        a, b, c = projected[3 * n:3 * n + 3]
        base = 9 * n
        # Нормаль у світових координатах: векторний добуток двох сторін.
        ux, uy, uz = (tri[base + 3] - tri[base], tri[base + 4] - tri[base + 1],
                      tri[base + 5] - tri[base + 2])
        vx, vy, vz = (tri[base + 6] - tri[base], tri[base + 7] - tri[base + 1],
                      tri[base + 8] - tri[base + 2])
        nx, ny, nz = uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx
        length = math.sqrt(nx * nx + ny * ny + nz * nz)
        if length == 0:
            continue  # вироджений трикутник, площі немає
        cos = abs(nx * _LIGHT[0] + ny * _LIGHT[1] + nz * _LIGHT[2]) / length
        faces.append(((a[2] + b[2] + c[2]) / 3, 0.3 + 0.7 * cos, a, b, c))
    faces.sort(key=lambda f: f[0])
    # Без згладжування: швидше, а шви між сусідніми трикутниками закриває
    # обведення тим самим кольором.
    for _depth, light, a, b, c in faces:
        color = QColor.fromRgbF(_SURFACE.redF() * light, _SURFACE.greenF() * light,
                                _SURFACE.blueF() * light)
        painter.setPen(color)
        painter.setBrush(color)
        painter.drawPolygon(QPolygonF([screen(a), screen(b), screen(c)]))
