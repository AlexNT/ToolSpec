"""Мініатюра 3D-моделі друкованої деталі (v17, 21.12.2026).

Геометрію дає services/model3d.py, тут вона малюється QPainter у QImage
і кодується в PNG, який PrintModelService кладе поруч з моделлю.

Вид ізометричний, з точки (1, -1, 1) відносно центру, вісь Z угору:
так зазвичай орієнтують деталь у слайсері. Модель вписується в кадр з
полями 6%, тому одиниці файлу (мм, дюйми) значення не мають.

Трикутники STL малюються від дальніх до ближніх (алгоритм художника) і
затінюються за кутом між нормаллю і напрямком світла: 0,3 + 0,7 * |cos|.
Світло падає згори і трохи спереду (_LIGHT для ізометрії; при повороті
воно крутиться разом з камерою), а не з точки погляду: інакше
три видимі грані бруска мали б однаковий кут і злились би. Модуль косинуса, бо в багатьох STL вершини обходяться то за, то проти
годинникової стрілки, і нормаль «назовні» визначити не можна.

STEP з 21.12.2026 теж має трикутники граней (services/step_faces.py), і
вони орієнтовані назовні (Model3D.solid), тож повернуті спиною не
малюються. У вигляді «Затінена з ребрами» справжні ребра STEP малюються
разом з трикутниками в порядку глибини, трохи ближче до глядача
(_EDGE_BIAS); у «Каркасі» лише ребра. Малюємо вдвічі більшим і
зменшуємо, щоб краї були рівні.

Кольори тут сталі, не з палітри: мініатюра це картинка-файл, однакова в
обох темах і у звіті PDF, як фото.

Ракурс і зовнішній вигляд (21.12.2026, прохання Oleksii): ViewSettings
задає поворот камери (азимут навколо осі Z і кут над горизонтом),
стиль (затінена, затінена з ребрами, каркас) і колір пластику. За
замовчуванням це та сама ізометрія з (1, -1, 1) і синій колір, що й
раніше. Вікно перегляду з поворотом мишею лежить у model_view.py, воно
малює цим самим render_model, тож збережена мініатюра збігається з тим,
що людина бачила.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, replace

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QPointF, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPen, QPolygonF

from ..services.model3d import Model3D, load_model

# Розмір готової мініатюри, 4:3 як фото виробу.
THUMB_WIDTH = 320
THUMB_HEIGHT = 240
_SUPERSAMPLE = 2
_MARGIN = 0.06

# Ізометрія за замовчуванням: глядач у напрямку (1, -1, 1), тобто азимут
# -45° від осі X і кут над горизонтом arcsin(1/sqrt(3)) = 35,26°.
DEFAULT_YAW = -45.0
DEFAULT_PITCH = math.degrees(math.asin(1 / math.sqrt(3)))

# Стилі показу: код -> підпис у списку.
STYLE_SHADED = "shaded"
STYLE_EDGES = "edges"
STYLE_WIRE = "wire"
STYLE_LABELS = {STYLE_SHADED: "Затінена", STYLE_EDGES: "Затінена з ребрами",
                STYLE_WIRE: "Каркас"}

# Кольори пластику для показу: підпис -> колір. Перший за замовчуванням,
# синювато-сірий, як пластик на рендерах слайсерів.
COLORS = {
    "Синій": "#4a7fb5", "Сірий": "#9aa3ab", "Білий": "#e8e8e8", "Чорний": "#3a3a3a",
    "Червоний": "#c0392b", "Помаранчевий": "#e67e22", "Жовтий": "#e6c229",
    "Зелений": "#3c9a5f",
}


@dataclass(frozen=True)
class ViewSettings:
    """Ракурс і вигляд моделі.

    yaw: азимут глядача в градусах, від осі X проти годинникової стрілки,
    якщо дивитись згори. pitch: кут глядача над площиною XY у градусах,
    обмежується до ±90. style: один з STYLE_LABELS. color: «#rrggbb».
    zoom: None (мініатюра за замовчуванням) вписує проєкцію в кадр щільно,
    тож розмір залежить від ракурсу. Число (вікно перегляду, з 21.12.2026,
    прохання Oleksii прибрати автозум) вписує в кадр сферу навколо деталі,
    яка однакова з будь-якого боку, і множить масштаб на zoom: при
    повороті розмір не стрибає, змінює його лише колесико.
    """

    yaw: float = DEFAULT_YAW
    pitch: float = DEFAULT_PITCH
    style: str = STYLE_SHADED
    color: str = COLORS["Синій"]
    zoom: float | None = None

    def rotated(self, d_yaw: float, d_pitch: float) -> "ViewSettings":
        """Новий ракурс після повороту; кут над горизонтом не виходить за ±90°."""
        pitch = max(-90.0, min(90.0, self.pitch + d_pitch))
        return replace(self, yaw=(self.yaw + d_yaw) % 360, pitch=pitch)

    def axes(self):
        """(вправо, угору, до глядача): одиничні вектори екрана у світових осях.

        До глядача: (cos p cos y, cos p sin y, sin p). Вправо лежить у
        площині XY перпендикулярно до азимута: (-sin y, cos y, 0). Угору це
        векторний добуток «до глядача» на «вправо», (-sin p cos y,
        -sin p sin y, cos p). Для азимута -45° і 35,26° виходять ті самі
        осі ізометрії, що були сталими до 21.12.2026.
        """
        y, p = math.radians(self.yaw), math.radians(self.pitch)
        eye = (math.cos(p) * math.cos(y), math.cos(p) * math.sin(y), math.sin(p))
        right = (-math.sin(y), math.cos(y), 0.0)
        up = (-math.sin(p) * math.cos(y), -math.sin(p) * math.sin(y), math.cos(p))
        return right, up, eye


# Напрямок на джерело світла, одиничний: (0,3; -0,5; 0,8) / 0,99.
_LIGHT_RAW = (0.3, -0.5, 0.8)
_LIGHT = tuple(v / math.sqrt(sum(c * c for c in _LIGHT_RAW)) for v in _LIGHT_RAW)

# Те саме світло в осях камери ізометрії за замовчуванням (вправо, угору, до
# глядача). При повороті світло крутиться разом з камерою: інакше деталь,
# повернута низом до глядача, була б темною.
_LIGHT_CAMERA = tuple(sum(a * b for a, b in zip(axis, _LIGHT))
                      for axis in ViewSettings().axes())

# Зсув ребер STEP до глядача в стилі «Затінена з ребрами», частка розміру
# картинки в одиницях моделі (див. _paint_triangles).
_EDGE_BIAS = 0.02

_BACKGROUND = QColor("#ffffff")
_WIRE = QColor("#2b3a4a")


def model_thumbnail_png(data: bytes, suffix: str, view: ViewSettings | None = None) -> bytes:
    """PNG мініатюри для файлу моделі. ModelError, якщо геометрію не прочитано."""
    return image_to_png(render_model(load_model(data, suffix), view=view))


def image_to_png(image: QImage) -> bytes:
    buffer_data = QByteArray()
    buffer = QBuffer(buffer_data)
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    image.save(buffer, "PNG")
    return bytes(buffer_data)


def render_model(model: Model3D, width: int = THUMB_WIDTH, height: int = THUMB_HEIGHT,
                 view: ViewSettings | None = None, supersample: int = _SUPERSAMPLE) -> QImage:
    """Малює модель у картинку width x height з ракурсом і виглядом view.

    supersample: у скільки разів більшою малювати перед зменшенням; вікно
    перегляду під час повороту мишею ставить 1, щоб встигати.
    """
    view = view or ViewSettings()
    right, up, eye = view.axes()

    def project(x: float, y: float, z: float) -> tuple[float, float, float]:
        # (екранний x, екранний y угору, глибина: більша ближче до глядача)
        return (x * right[0] + y * right[1] + z * right[2],
                x * up[0] + y * up[1] + z * up[2],
                x * eye[0] + y * eye[1] + z * eye[2])

    w, h = width * supersample, height * supersample
    image = QImage(w, h, QImage.Format.Format_RGB32)
    image.fill(_BACKGROUND)

    tri = model.triangles
    projected = [project(tri[i], tri[i + 1], tri[i + 2]) for i in range(0, len(tri), 3)]
    lines = [[project(*p) for p in poly] for poly in model.polylines]
    points = projected + [p for poly in lines for p in poly]
    if not points:
        return image.scaled(width, height)
    min_x = min(p[0] for p in points)
    max_x = max(p[0] for p in points)
    min_y = min(p[1] for p in points)
    max_y = max(p[1] for p in points)
    if view.zoom is None:
        # Щільно за проєкцією: деталь займає весь кадр (мініатюра за замовчуванням).
        span = max(max_x - min_x, (max_y - min_y) * w / h, 1e-9)
        scale = w * (1 - 2 * _MARGIN) / span
        cx, cy = (min_x + max_x) / 2, (min_y + max_y) / 2
    else:
        # Сфера навколо рамки деталі: центр і радіус не залежать від ракурсу,
        # тому при повороті масштаб сталий. Діаметр сфери вписується в
        # меншу сторону кадру, далі множиться на zoom.
        center, radius = _bounding_sphere(model)
        cx, cy, _cz = project(*center)
        scale = min(w, h) * (1 - 2 * _MARGIN) / (2 * max(radius, 1e-9)) * view.zoom

    def screen(p) -> QPointF:
        # Екранний y у Qt росте вниз, тому знак мінус.
        return QPointF(w / 2 + (p[0] - cx) * scale, h / 2 - (p[1] - cy) * scale)

    surface = QColor(view.color)
    painter = QPainter(image)
    try:
        if view.style == STYLE_WIRE or not projected:
            # Каркас: ребра STEP, а для STL (ребер немає) сторони трикутників.
            if lines:
                _paint_lines(painter, lines, screen, surface.darker(160), supersample)
            elif projected:
                _paint_mesh_edges(painter, projected, screen, surface.darker(160), supersample)
        else:
            # Світло з осей камери назад у світові: lr*вправо + lu*угору + le*до глядача.
            light = tuple(_LIGHT_CAMERA[0] * right[i] + _LIGHT_CAMERA[1] * up[i]
                          + _LIGHT_CAMERA[2] * eye[i] for i in range(3))
            # «З ребрами»: у STEP справжні ребра деталі, сортовані з
            # трикутниками; у STL ребер немає, обводяться самі трикутники.
            step_edges = lines if view.style == STYLE_EDGES else []
            _paint_triangles(painter, model, projected, screen, surface,
                             view.style == STYLE_EDGES and not lines, supersample, light,
                             step_edges, (max_x - min_x + max_y - min_y) * _EDGE_BIAS, eye)
            if view.style == STYLE_SHADED and model.loose_polylines:
                # Ребра граней, які не вдалося розбити: інакше їх не видно зовсім.
                _paint_lines(painter, [[project(*p) for p in poly]
                                       for poly in model.loose_polylines],
                             screen, _WIRE, supersample)
    finally:
        painter.end()
    if supersample == 1:
        return image
    return image.scaled(width, height, Qt.AspectRatioMode.IgnoreAspectRatio,
                        Qt.TransformationMode.SmoothTransformation)


def _bounding_sphere(model: Model3D) -> tuple[tuple[float, float, float], float]:
    """Центр рамки деталі і половина її діагоналі (за трикутниками і ребрами)."""
    tri = model.triangles
    coords = [list(tri[k::3]) for k in range(3)]
    for poly in model.polylines:
        for p in poly:
            for k in range(3):
                coords[k].append(p[k])
    low = [min(c) for c in coords]
    high = [max(c) for c in coords]
    center = tuple((a + b) / 2 for a, b in zip(low, high))
    return center, math.dist(low, high) / 2


def _paint_lines(painter: QPainter, lines: list, screen, color: QColor,
                supersample: int) -> None:
    """Ламані поверх усього (каркас STEP)."""
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    pen = QPen(color, 1.4 * supersample)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    painter.setPen(pen)
    for poly in lines:
        painter.drawPolyline(QPolygonF([screen(p) for p in poly]))


def _paint_mesh_edges(painter: QPainter, projected: list, screen, color: QColor,
                      supersample: int) -> None:
    """Стиль «Каркас» для STL: сторони всіх трикутників тонкими лініями."""
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(QPen(color, 0.6 * supersample))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    for n in range(len(projected) // 3):
        a, b, c = projected[3 * n:3 * n + 3]
        painter.drawPolygon(QPolygonF([screen(a), screen(b), screen(c)]))


def _paint_triangles(painter: QPainter, model: Model3D, projected: list, screen,
                     surface: QColor, edges: bool, supersample: int,
                     light: tuple[float, float, float], lines: list = (),
                     bias: float = 0.0, eye: tuple = (0.0, 0.0, 1.0)) -> None:
    """Затінені трикутники від дальніх до ближніх.

    edges: обводити кожен трикутник темнішою лінією (стиль «Затінена з
    ребрами» для STL), інакше обведення кольором самої грані, щоб не було
    швів. lines: спроєктовані ребра STEP, які малюються разом з
    трикутниками в порядку глибини; bias зсуває їх ближче до глядача, щоб
    ребро на краю грані не ховалось під її ж трикутниками, а ребра на
    задньому боці деталі лишались закритими.
    """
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
        if model.solid and nx * eye[0] + ny * eye[1] + nz * eye[2] < 0:
            continue  # STEP: трикутник повернутий від глядача, його закриває деталь
        cos = abs(nx * light[0] + ny * light[1] + nz * light[2]) / length
        faces.append(((a[2] + b[2] + c[2]) / 3, 0.3 + 0.7 * cos, a, b, c))
    for poly in lines:
        for a, b in zip(poly, poly[1:]):
            # Світло None позначає відрізок ребра, а не трикутник.
            faces.append(((a[2] + b[2]) / 2 + bias, None, a, b, None))
    faces.sort(key=lambda f: f[0])
    # Без згладжування: швидше, а шви між сусідніми трикутниками закриває
    # обведення тим самим кольором.
    edge_pen = QPen(surface.darker(220), 0.5 * supersample)
    line_pen = QPen(_WIRE, 1.4 * supersample)
    line_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    for _depth, light, a, b, c in faces:
        if light is None:
            painter.setPen(line_pen)
            painter.drawLine(screen(a), screen(b))
            continue
        color = QColor.fromRgbF(surface.redF() * light, surface.greenF() * light,
                                surface.blueF() * light)
        painter.setPen(edge_pen if edges else color)
        painter.setBrush(color)
        painter.drawPolygon(QPolygonF([screen(a), screen(b), screen(c)]))
