"""Розбір файлів 3D-моделей STL і STEP для мініатюри (v17, 21.12.2026).

Без Qt і без сторонніх бібліотек: модуль лише дістає з файлу геометрію,
а малює її ui/model_thumb.py.

STL дає сітку трикутників, і мініатюра виходить затіненою поверхнею.
Читаються обидва варіанти формату:
- двійковий: 80 байт заголовка, 4 байти кількості трикутників, далі по
  50 байт на трикутник (нормаль 3 float, три вершини по 3 float, 2 байти
  атрибутів). Нормаль з файлу не беремо, бо слайсери й CAD часто пишуть
  туди нулі; її рахує рендер з вершин;
- текстовий: рядки «vertex x y z».

STEP (ISO 10303-21) зберігає точну геометрію: поверхні й ребра, а не
трикутники. Геометричне ядро (Open CASCADE, понад 100 МБ) в exe не беремо;
з 21.12.2026 грані розбиває на трикутники спрощений step_faces.py, а з
ребер EDGE_CURVE між вершинами будується каркас. Прямі (LINE)
малюються відрізком, кола (CIRCLE) і еліпси (ELLIPSE) дугою за їхньою
площиною, B-сплайни (з 22.12.2026) точками самої кривої з урахуванням
ваг (bspline.py), а не ламаною через контрольні точки, решта кривих
відрізком між вершинами. Складені записи виду «#5=( ... )» читаються лише
для B-сплайнів (_entities), решта пропускається. Відоме обмеження: збірки
з кількох деталей можуть показатись купою, бо розміщення деталей
(ITEM_DEFINED_TRANSFORMATION) не враховується.
"""

from __future__ import annotations

import math
import re
import struct
from array import array
from dataclasses import dataclass, field

from .bspline import evaluate, full_knots

Vec = tuple[float, float, float]

# Скільки трикутників іде в мініатюру. Малювання в Python повільне (близько
# 1 с на 100 тис. трикутників), тому більша сітка проріджується: береться
# кожен k-й трикутник. На мініатюрі 320x240 це майже не видно.
MAX_TRIANGLES = 300_000

# Крок дуги кола при розбитті на відрізки: 10 градусів.
_ARC_STEP = math.radians(10)


class ModelError(Exception):
    """Файл не вдалося прочитати як модель: пошкоджений або без геометрії."""


@dataclass
class Model3D:
    """Геометрія для мініатюри.

    triangles: плоский масив float, по 9 чисел на трикутник (три вершини).
    polylines: ламані каркаса (STEP), кожна зі списку точок.
    Для STEP з 21.12.2026 є і трикутники граней (step_faces.py), і ребра.
    """

    triangles: array = field(default_factory=lambda: array("f"))
    polylines: list[list[Vec]] = field(default_factory=list)
    # Ребра STEP, що не лежать на розбитих на трикутники гранях (step_faces.py):
    # у затіненому вигляді їх малюємо лініями, бо поверхні під ними немає.
    loose_polylines: list[list[Vec]] = field(default_factory=list)
    # Трикутники обходять вершини проти годинникової стрілки, якщо дивитись
    # ззовні (STEP, step_faces._orient): рендер може не малювати звернені
    # спиною. У STL порядок вершин не гарантований, там False.
    solid: bool = False

    @property
    def triangle_count(self) -> int:
        return len(self.triangles) // 9

    def is_empty(self) -> bool:
        return not self.triangles and not self.polylines


def load_model(data: bytes, suffix: str) -> Model3D:
    """Розбирає вміст файлу за розширенням (.stl, .step, .stp). ModelError при збої."""
    suffix = suffix.lower()
    if suffix == ".stl":
        model = parse_stl(data)
    elif suffix in (".step", ".stp"):
        model = parse_step(data)
    else:
        raise ModelError(f"Невідомий формат моделі: {suffix or 'без розширення'}")
    if model.is_empty():
        raise ModelError("У файлі не знайдено геометрії")
    return model


# ---- STL ----

def _is_binary_stl(data: bytes) -> bool:
    """Двійковий, якщо розмір точно збігається з кількістю трикутників у заголовку.

    Перевірка за словом «solid» на початку не годиться: багато програм пишуть
    його і в заголовок двійкового файлу.
    """
    if len(data) < 84:
        return False
    count = struct.unpack_from("<I", data, 80)[0]
    return len(data) == 84 + 50 * count


def parse_stl(data: bytes) -> Model3D:
    model = Model3D()
    if _is_binary_stl(data):
        count = struct.unpack_from("<I", data, 80)[0]
        step = max(1, math.ceil(count / MAX_TRIANGLES))
        unpack = struct.Struct("<9f").unpack_from
        # Зміщення 84 (заголовок) + 12 (нормаль трикутника, її пропускаємо).
        for index in range(0, count, step):
            model.triangles.extend(unpack(data, 84 + 50 * index + 12))
        return model
    text = data.decode("latin-1")
    if "facet" not in text:
        raise ModelError("Файл не схожий на STL: немає ні двійкового заголовка, ні «facet»")
    number = r"([-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?)"
    coords = [float(v) for m in re.finditer(
        r"vertex\s+" + r"\s+".join([number] * 3), text) for v in m.groups()]
    usable = len(coords) - len(coords) % 9
    count = usable // 9
    step = max(1, math.ceil(count / MAX_TRIANGLES))
    for index in range(0, count, step):
        model.triangles.extend(coords[index * 9:index * 9 + 9])
    return model


# ---- STEP ----

_ENTITY = re.compile(r"#(\d+)\s*=\s*([A-Z_][A-Z0-9_]*)\s*\((.*?)\)\s*;", re.S)
# Складений запис «#5 = ( BOUNDED_CURVE() B_SPLINE_CURVE(...) ... );»: так
# CAD пишуть раціональні B-сплайни (дуги, гвинтові лінії різьби).
_COMPLEX = re.compile(r"#(\d+)\s*=\s*\((.*?)\)\s*;", re.S)
_SUB_NAME = re.compile(r"([A-Z_][A-Z0-9_]*)\s*\(")
_BRACKET = re.compile(r"[()]")
_REF = re.compile(r"#(\d+)")
_FLOAT = re.compile(r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?")


def _entities(text: str) -> dict[int, tuple[str, str]]:
    """id -> (тип, аргументи текстом) для записів секції DATA.

    Складені записи B-сплайнів (22.12.2026) зводяться до простого вигляду
    з тим самим порядком аргументів: B_SPLINE_CURVE(...) і
    B_SPLINE_CURVE_WITH_KNOTS(...) склеюються, а ваги RATIONAL_B_SPLINE_*
    дописуються останньою групою. Інші складені записи пропускаються.
    """
    start = text.find("DATA;")
    body = text[start:] if start >= 0 else text
    result = {int(m.group(1)): (m.group(2), m.group(3)) for m in _ENTITY.finditer(body)}
    for m in _COMPLEX.finditer(body):
        parts = _sub_entities(m.group(2))
        for kind in ("CURVE", "SURFACE"):
            main, knots = parts.get(f"B_SPLINE_{kind}"), parts.get(f"B_SPLINE_{kind}_WITH_KNOTS")
            if main is None or knots is None:
                continue
            args = f"'', {main}, {knots}"
            weights = parts.get(f"RATIONAL_B_SPLINE_{kind}")
            if weights is not None:
                args += f", {weights}"
            result[int(m.group(1))] = (f"B_SPLINE_{kind}_WITH_KNOTS", args)
    return result


def _sub_entities(text: str) -> dict[str, str]:
    """Частини складеного запису: ім'я -> аргументи (дужки рахуються з вкладеністю)."""
    parts: dict[str, str] = {}
    pos = 0
    while (m := _SUB_NAME.search(text, pos)) is not None:
        # Дужки шукаються регулярним виразом, а не посимвольно: у записах
        # поверхонь різьби тисячі посилань, і цикл по символах був помітно
        # повільним.
        depth, end = 1, len(text)
        for bracket in _BRACKET.finditer(text, m.end()):
            depth += 1 if bracket.group() == "(" else -1
            if not depth:
                end = bracket.start()
                break
        parts[m.group(1)] = text[m.end():end]
        pos = end + 1
    return parts


def _strip_label(args: str) -> str:
    """Аргументи без першого, рядкового (назва в лапках): у ній можуть бути «#» і цифри."""
    args = args.lstrip()
    if args.startswith("'"):
        end = args.find("'", 1)
        while end >= 0 and args[end + 1:end + 2] == "'":  # '' усередині рядка
            end = args.find("'", end + 2)
        return args[end + 1:] if end >= 0 else ""
    return args


class _StepGeometry:
    """Обчислення точок і кривих за записами STEP."""

    def __init__(self, entities: dict[int, tuple[str, str]]):
        self.entities = entities

    def _get(self, ref: int) -> tuple[str, str]:
        return self.entities.get(ref, ("", ""))

    def point(self, ref: int) -> Vec | None:
        kind, args = self._get(ref)
        if kind == "VERTEX_POINT":
            refs = _REF.findall(_strip_label(args))
            return self.point(int(refs[0])) if refs else None
        if kind not in ("CARTESIAN_POINT", "DIRECTION"):
            return None
        values = [float(v) for v in _FLOAT.findall(_strip_label(args))]
        if not values:
            return None
        values += [0.0] * (3 - len(values))  # 2D-точки бувають у кривих на площині
        return (values[0], values[1], values[2])

    def placement(self, ref: int) -> tuple[Vec, Vec, Vec] | None:
        """AXIS2_PLACEMENT_3D: (центр, вісь z, вісь x), осі одиничні й перпендикулярні."""
        kind, args = self._get(ref)
        if kind != "AXIS2_PLACEMENT_3D":
            return None
        parts = _strip_label(args).split(",")
        refs = [int(r.group(1)) if (r := _REF.search(p)) else None for p in parts[1:4]]
        refs += [None] * (3 - len(refs))
        origin = self.point(refs[0]) if refs[0] else None
        if origin is None:
            return None
        z = _unit(self.point(refs[1]) if refs[1] else None) or (0.0, 0.0, 1.0)
        x = self.point(refs[2]) if refs[2] else None
        # Вісь x уточнюємо, щоб була перпендикулярна z; якщо її не задано
        # («$») або вона паралельна z, беремо будь-яку перпендикулярну.
        if x is not None:
            x = _unit(_sub(x, _scale(z, _dot(x, z))))
        if x is None:
            helper = (1.0, 0.0, 0.0) if abs(z[0]) < 0.9 else (0.0, 1.0, 0.0)
            x = _unit(_cross(helper, z))
        return origin, z, x

    def curve(self, ref: int) -> tuple[str, str]:
        """Сама крива ребра; обгортки SURFACE_CURVE і SEAM_CURVE розгортаються."""
        kind, args = self._get(ref)
        if kind in ("SURFACE_CURVE", "SEAM_CURVE"):
            refs = _REF.findall(_strip_label(args))
            return self._get(int(refs[0])) if refs else ("", "")
        return kind, args

    def edge(self, args: str) -> list[Vec] | None:
        """Ламана одного ребра EDGE_CURVE('', #v1, #v2, #крива, .T.)."""
        body = _strip_label(args)
        refs = [int(r) for r in _REF.findall(body)]
        if len(refs) < 3:
            return None
        start, end = self.point(refs[0]), self.point(refs[1])
        if start is None or end is None:
            return None
        same_sense = ".F." not in body.rsplit(",", 1)[-1]
        kind, curve_args = self.curve(refs[2])
        if kind in ("CIRCLE", "ELLIPSE"):
            arc = self._conic(kind, curve_args, start, end, same_sense)
            if arc:
                return arc
        if kind == "B_SPLINE_CURVE_WITH_KNOTS":
            curve = self._bspline(curve_args)
            if curve and len(curve) >= 2:
                curve = _trim(curve, start, end) if same_sense else _trim(curve, end, start)
                return curve if same_sense else curve[::-1]
        return [start, end]

    def _bspline(self, args: str) -> list[Vec] | None:
        """Точки B-сплайна (bspline.py), а якщо вузли не прочитано, контрольні точки.

        Аргументи: '', степінь, (контрольні точки), форма, замкнена,
        самоперетин, (кратності), (вузли), вид вузлів[, (ваги)].
        """
        body = _strip_label(args)
        groups = re.findall(r"\(([^()]*)\)", body)
        if not groups:
            return None
        points = [p for r in _REF.findall(groups[0]) if (p := self.point(int(r))) is not None]
        degree_match = _FLOAT.search(body)
        if len(groups) >= 3 and degree_match:
            mults = [int(float(v)) for v in _FLOAT.findall(groups[1])]
            knots = [float(v) for v in _FLOAT.findall(groups[2])]
            weights = [float(v) for v in _FLOAT.findall(groups[3])] if len(groups) > 3 else None
            curve = evaluate(int(float(degree_match.group(0))), points,
                             full_knots(knots, mults), weights)
            if curve:
                return curve
        return points

    def _conic(self, kind: str, args: str, start: Vec, end: Vec,
               same_sense: bool) -> list[Vec] | None:
        """Дуга кола чи еліпса від start до end.

        Параметр кривої зростає проти годинникової стрілки навколо осі z.
        Ребро з .T. іде за параметром від start до end, з .F. навпаки, тому
        в обох випадках дуга рахується від a0 до a1 у бік зростання кута.
        Однакові start і end означають повне коло.
        """
        body = _strip_label(args)
        ref = _REF.search(body)
        place = self.placement(int(ref.group(1))) if ref else None
        radii = [float(v) for v in _FLOAT.findall(body[ref.end():])] if ref else []
        if place is None or not radii:
            return None
        center, z, x = place
        y = _cross(z, x)
        rx = radii[0]
        ry = radii[1] if kind == "ELLIPSE" and len(radii) > 1 else rx
        if rx <= 0 or ry <= 0:
            return None

        def angle(p: Vec) -> float:
            d = _sub(p, center)
            return math.atan2(_dot(d, y) / ry, _dot(d, x) / rx)

        a0, a1 = (angle(start), angle(end)) if same_sense else (angle(end), angle(start))
        span = (a1 - a0) % (2 * math.pi)
        if span < 1e-9:
            span = 2 * math.pi
        steps = max(2, math.ceil(span / _ARC_STEP))
        points = []
        for i in range(steps + 1):
            a = a0 + span * i / steps
            points.append(_add(center, _add(_scale(x, rx * math.cos(a)),
                                            _scale(y, ry * math.sin(a)))))
        return points if same_sense else points[::-1]


def _trim(curve: list[Vec], start: Vec, end: Vec) -> list[Vec]:
    """Частина кривої між найближчими до вершин ребра точками.

    Ребро може займати лише частину кривої. Якщо найближча до кінця точка
    стоїть раніше за найближчу до початку (замкнена крива), крива лишається
    цілою, а кінці замінюються точними вершинами.
    """
    def nearest(p: Vec) -> int:
        return min(range(len(curve)), key=lambda i: _dot(d := _sub(curve[i], p), d))

    i, j = nearest(start), nearest(end)
    part = curve[i:j + 1] if i < j else list(curve)
    return [start, *part[1:-1], end] if len(part) >= 2 else [start, end]


def parse_step(data: bytes) -> Model3D:
    text = data.decode("latin-1")
    if "ISO-10303-21" not in text[:200]:
        raise ModelError("Файл не схожий на STEP: немає заголовка ISO-10303-21")
    entities = _entities(text)
    geometry = _StepGeometry(entities)
    model = Model3D()
    edges: dict[int, list[Vec] | None] = {}
    for entity_id, (kind, args) in entities.items():
        if kind == "EDGE_CURVE":
            edges[entity_id] = geometry.edge(args)
    model.polylines = [line for line in edges.values() if line]
    if not model.polylines:
        raise ModelError("У файлі STEP немає ребер (EDGE_CURVE), каркас намалювати нічим")
    # Поверхня граней трикутниками (21.12.2026); імпорт тут, бо step_faces
    # сам бере з цього модуля розбір кривих.
    from .step_faces import face_triangles
    points = [p for line in model.polylines for p in line]
    size = math.dist([min(p[i] for p in points) for i in range(3)],
                     [max(p[i] for p in points) for i in range(3)])
    model.triangles, covered = face_triangles(entities, geometry, size, edges)
    model.solid = True
    model.loose_polylines = [line for edge_id, line in edges.items()
                             if line and edge_id not in covered]
    return model


# ---- векторна арифметика на кортежах (без numpy, щоб не збільшувати exe) ----

def _add(a: Vec, b: Vec) -> Vec:
    return (a[0] + b[0], a[1] + b[1], a[2] + b[2])


def _sub(a: Vec, b: Vec) -> Vec:
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def _scale(a: Vec, k: float) -> Vec:
    return (a[0] * k, a[1] * k, a[2] * k)


def _dot(a: Vec, b: Vec) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _cross(a: Vec, b: Vec) -> Vec:
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def _unit(a: Vec | None) -> Vec | None:
    if a is None:
        return None
    length = math.sqrt(_dot(a, a))
    return _scale(a, 1 / length) if length > 1e-12 else None
