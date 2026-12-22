"""Поверхня деталі зі STEP трикутниками, без геометричного ядра (21.12.2026).

Прохання Oleksii: деталь зі STEP має виглядати суцільною, а не каркасом.
Справжнє ядро (Open CASCADE) збільшило б exe більш ніж на 100 МБ, тому
грані розбиваються тут, простим способом, якого вистачає для картинки:

1. Межі грані (ADVANCED_FACE -> FACE_BOUND -> EDGE_LOOP -> ORIENTED_EDGE ->
   EDGE_CURVE) збираються в замкнені ламані з тих самих ламаних ребер, що й
   каркас (model3d._StepGeometry.edge).
2. Точки межі переводяться в координати (u, v) на поверхні. Для площини це
   просто координати в її площині; для циліндра і конуса кут навколо осі
   і висота; для сфери кут і широта; для тора кут навколо осі і кут навколо
   труби. Кути множаться на радіус, щоб u і v були в міліметрах і
   трикутники виходили не надто витягнутими. Кутова координата
   «розгортається» вздовж межі (без стрибка 360° -> 0°).
3. Багатокутник з дірками розбивається на трикутники відрізанням «вух»
   (ear clipping): дірки спершу з'єднуються з зовнішнім контуром розрізом.
4. Трикутник ділиться на чотири, поки середина його сторони на поверхні
   відходить від прямої більш як на CHORD_TOLERANCE від розміру деталі
   або сторона довша за MAX_EDGE (не глибше MAX_SPLIT разів); нові точки
   кладуться на поверхню.

Що не розбивається: B-сплайнові та інші поверхні, для яких формули немає,
розбиваються лише за точками межі через площину найкращого наближення
(без уточнення); якщо так не виходить (межа перекручена), грань лишається
показаною лише ребрами. Повний циліндр з двома колами без шва
розгортається в смугу між колами; сфера чи конус з однією межею
доповнюються полюсом чи вершиною. Інші незвичні випадки (повний тор
тощо) пропускаються.

5. Трикутники повертаються вершинами проти годинникової стрілки, якщо
   дивитись ззовні (_orient, за нормаллю поверхні і знаком грані), і рендер
   не малює повернуті спиною. Це прибирає плями на ребрах, які давав
   алгоритм художника.

Поверхні лежать у step_surfaces.py, розбиття плоского багатокутника в
polygon2d.py.
"""

from __future__ import annotations

import math
import re
from array import array

from .model3d import Vec, _REF, _StepGeometry, _add, _cross, _dot, _scale, _strip_label, _sub
from .polygon2d import Point2, area, triangulate
from .step_surfaces import _Plane, _Surface, make_surface

# Найбільше відхилення хорди від поверхні: 0,4 % розміру деталі. Менше
# дає помітно більше трикутників, а на картинці 400x300 різниці не видно.
CHORD_TOLERANCE = 0.004
# Скільки разів можна ділити один трикутник (4**4 = 256 частин).
MAX_SPLIT = 4
# Найдовша сторона трикутника, частка розміру деталі. Великі трикутники
# площин теж діляться: рендер сортує трикутники за глибиною центру
# (алгоритм художника), і великий трикутник верхньої грані інакше міг би
# опинитись під стінкою отвору, яку він мав закрити.
MAX_EDGE = 0.12
# Запас рамки для перевірки трикутників грані, частка розміру деталі.
BOX_MARGIN = 0.02


# ---- межі граней ----

def _loop_points(geometry: _StepGeometry, ref: int, edges: dict,
                 used: list[int]) -> list[Vec] | None:
    """Точки однієї межі (FACE_BOUND/FACE_OUTER_BOUND) по порядку обходу.

    edges: кеш ламаних ребер за id EDGE_CURVE (спільний з каркасом), used:
    сюди дописуються id ребер межі.
    """
    kind, args = geometry.entities.get(ref, ("", ""))
    if kind not in ("FACE_BOUND", "FACE_OUTER_BOUND"):
        return None
    body = _strip_label(args)
    loop_ref = _REF.search(body)
    if not loop_ref:
        return None
    loop_kind, loop_args = geometry.entities.get(int(loop_ref.group(1)), ("", ""))
    if loop_kind != "EDGE_LOOP":
        return None  # VERTEX_LOOP: точка (вершина конуса, полюс), площі не дає
    points: list[Vec] = []
    for oriented_ref in _REF.findall(_strip_label(loop_args)):
        o_kind, o_args = geometry.entities.get(int(oriented_ref), ("", ""))
        if o_kind != "ORIENTED_EDGE":
            return None
        o_body = _strip_label(o_args)
        edge_ref = _REF.search(o_body)
        if not edge_ref:
            return None
        edge_id = int(edge_ref.group(1))
        used.append(edge_id)
        if edge_id not in edges:
            e_kind, e_args = geometry.entities.get(edge_id, ("", ""))
            edges[edge_id] = geometry.edge(e_args) if e_kind == "EDGE_CURVE" else None
        polyline = edges[edge_id]
        if not polyline:
            return None
        if ".F." in o_body.rsplit(",", 1)[-1]:
            polyline = polyline[::-1]
        points.extend(polyline if not points else polyline[1:])
    if ".F." in body.rsplit(",", 1)[-1]:
        points.reverse()
    return _dedupe(points)


def _dedupe(points: list[Vec]) -> list[Vec]:
    """Без точок, що повторюють попередню, і без останньої, якщо вона дорівнює першій."""
    result: list[Vec] = []
    for p in points:
        if not result or _dot(d := _sub(p, result[-1]), d) > 1e-14:
            result.append(p)
    while len(result) > 1 and _dot(d := _sub(result[0], result[-1]), d) <= 1e-14:
        result.pop()
    return result


def _unwrap(values: list[float], period: float | None) -> list[float]:
    """Кутова координата без стрибків на період уздовж ламаної."""
    if period is None or not values:
        return values
    result = [values[0]]
    for value in values[1:]:
        value += round((result[-1] - value) / period) * period
        result.append(value)
    return result


def _to_uv(surface: _Surface, loop: list[Vec]) -> list[Point2]:
    raw = [surface.uv(p) for p in loop]
    us = _unwrap([u for u, _ in raw], surface.period_u)
    vs = _unwrap([v for _, v in raw], surface.period_v)
    return list(zip(us, vs))


def _wraps(loop: list[Point2], surface: _Surface) -> bool:
    """Межа обходить вісь (після розгортання кінець відстоїть від початку на період)."""
    if surface.period_u is None or len(loop) < 2:
        return False
    # Відстань від останньої точки до першої замикає контур; для межі
    # навколо осі після розгортання вона близька до цілого періоду. Поріг
    # три чверті періоду, а не половина: межа половини циліндра (жолоб
    # різьби) з неточно прочитаним ребром давала розрив рівно в пів
    # періоду і вважалась обхідною.
    gap = loop[0][0] - loop[-1][0]
    return abs(gap) > surface.period_u * 0.75


def _remove_spikes(loop: list[Point2]) -> tuple[list[Point2], float | None]:
    """Прибирає «шпильки»: ділянки, де межа йде шляхом і вертається ним же.

    Так у STEP виглядає шов сфери: ребро від екватора до полюса і назад.
    Повертає межу без шпильок і v найдальшої прибраної точки (полюс), щоб
    знати, до якого полюса закривати шапку.
    """
    points = list(loop)
    tip: float | None = None
    changed = True
    while changed and len(points) > 2:
        changed = False
        for i in range(len(points)):
            before, after = points[i - 1], points[(i + 1) % len(points)]
            if abs(before[0] - after[0]) < 1e-9 and abs(before[1] - after[1]) < 1e-9:
                if tip is None or abs(points[i][1]) > abs(tip):
                    tip = points[i][1]
                # Прибираємо вершину шпильки і одну з двох однакових сусідніх.
                for index in sorted((i, (i + 1) % len(points)), reverse=True):
                    del points[index]
                changed = True
                break
    return points, tip


def _face_polygons(surface: _Surface, loops: list[list[Point2]]
                   ) -> tuple[list[Point2], list[list[Point2]]] | None:
    """Зовнішній контур і дірки в (u, v); None, якщо випадок не підтримано."""
    tips = []
    cleaned = []
    for loop in loops:
        loop, tip = _remove_spikes(loop)
        if tip is not None:
            tips.append(tip)
        if len(loop) >= 2:
            cleaned.append(loop)
    loops = cleaned
    wrapping = [loop for loop in loops if _wraps(loop, surface)]
    closed = [loop for loop in loops if not _wraps(loop, surface)]
    period = surface.period_u
    if len(wrapping) == 2:
        # Смуга між двома колами (циліндр без шва): обидва кола по зростанню u,
        # друге зсунуте на ціле число періодів до першого.
        first, second = (sorted(loop) for loop in wrapping)
        second = [(u + round((first[0][0] - second[0][0]) / period) * period, v)
                  for u, v in second]
        first = first + [(first[0][0] + period, first[0][1])]
        second = second + [(second[0][0] + period, second[0][1])]
        return first + second[::-1], closed
    if len(wrapping) == 1:
        # Одна межа навколо осі: шапка сфери чи конус до вершини.
        loop = sorted(wrapping[0])
        mean_v = sum(v for _, v in loop) / len(loop)
        # Бік полюса: куди йшов шов (шпилька), інакше куди зміщена межа.
        pole = surface.pole_v(tips[0] if tips else mean_v)
        if pole is None:
            return None
        loop = loop + [(loop[0][0] + period, loop[0][1])]
        return loop + [(loop[-1][0], pole), (loop[0][0], pole)], closed
    if wrapping:
        return None
    if not closed:
        return None
    # Зовнішній контур той, що має найбільшу площу; решта дірки.
    closed.sort(key=lambda loop: abs(area(loop)), reverse=True)
    return closed[0], closed[1:]


# ---- уточнення на кривій поверхні ----

def _refine(surface: _Surface, tri: tuple[Point2, ...], tolerance: float, max_edge: float,
            depth: int, out: array, cache: dict | None = None) -> None:
    """Кладе в out трикутник (у 3D), за потреби поділений на чотири:
    якщо середина якоїсь сторони на поверхні відходить від хорди більш як на
    tolerance або сторона довша за max_edge.

    cache: точки поверхні за (u, v). Сусідні трикутники мають спільні
    вершини й середини сторін, а точка B-сплайна коштує дорого: без кешу
    корпус з різьбою (22.12.2026) рахував 900 тис. точок.
    """
    if cache is None:
        cache = {}

    def xyz(p: Point2) -> Vec:
        q = cache.get(p)
        if q is None:
            q = cache[p] = surface.xyz(*p)
        return q

    pts = [xyz(p) for p in tri]
    if depth < MAX_SPLIT and surface.exact:
        for i in range(3):
            a, b = tri[i], tri[(i + 1) % 3]
            mid = xyz(((a[0] + b[0]) / 2, (a[1] + b[1]) / 2))
            chord = _scale(_add(pts[i], pts[(i + 1) % 3]), 0.5)
            if _dot(d := _sub(mid, chord), d) > tolerance * tolerance:
                break
            if _dot(d := _sub(pts[i], pts[(i + 1) % 3]), d) > max_edge * max_edge:
                break
        else:
            i = -1
        if i >= 0:
            a, b, c = tri
            ab = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
            bc = ((b[0] + c[0]) / 2, (b[1] + c[1]) / 2)
            ca = ((c[0] + a[0]) / 2, (c[1] + a[1]) / 2)
            for part in ((a, ab, ca), (ab, b, bc), (ca, bc, c), (ab, bc, ca)):
                _refine(surface, part, tolerance, max_edge, depth + 1, out, cache)
            return
    for p in pts:
        out.extend(p)


def face_triangles(entities: dict, geometry: _StepGeometry, size: float,
                   edges: dict) -> tuple[array, set[int]]:
    """Трикутники всіх граней ADVANCED_FACE/FACE_SURFACE моделі.

    size: розмір деталі (діагональ рамки) для допуску хорди. edges: ламані
    ребер за id EDGE_CURVE, ті самі, що в каркасі. Повертає трикутники і
    id ребер, що лежать на розбитих гранях: решту ребер (грані, які не
    вдалося розбити) рендер малює лініями й у затіненому вигляді.
    """
    tolerance = max(size * CHORD_TOLERANCE, 1e-9)
    max_edge = max(size * MAX_EDGE, 1e-9)
    # Рамка всіх ребер з запасом BOX_MARGIN розміру: справжня поверхня
    # деталі з неї не виходить (_inside_box).
    points = [p for line in edges.values() if line for p in line]
    margin = size * BOX_MARGIN
    box = ([min(p[k] for p in points) - margin for k in range(3)],
           [max(p[k] for p in points) + margin for k in range(3)]) if points else (
        [-math.inf] * 3, [math.inf] * 3)
    out = array("f")
    covered: set[int] = set()
    for kind, args in entities.values():
        if kind not in ("ADVANCED_FACE", "FACE_SURFACE"):
            continue
        body = _strip_label(args)
        group = re.match(r"\s*,?\s*\(([^()]*)\)\s*,\s*#(\d+)", body)
        if not group:
            continue
        used: list[int] = []
        loops = [loop for r in _REF.findall(group.group(1))
                 if (loop := _loop_points(geometry, int(r), edges, used)) and len(loop) >= 2]
        if not loops:
            continue
        before = len(out)
        try:
            surface = _face(geometry, int(group.group(2)), loops, tolerance, max_edge, out)
            # Останній аргумент грані: .T., якщо нормаль грані збігається з
            # нормаллю поверхні, .F., якщо протилежна.
            sense = -1.0 if ".F." in body.rsplit(",", 1)[-1] else 1.0
            _orient(out, before, surface, sense)
        except (ValueError, ZeroDivisionError, IndexError, KeyError):
            # Незвична геометрія однієї грані не має зупиняти всю модель.
            del out[before:]
        if len(out) > before and not _inside_box(out, before, box):
            # Трикутники вилізли за рамку ребер деталі: грань розбито
            # неправильно (так з'являвся хибний конус). Краще показати її
            # лише ребрами, ніж спотворити всю картинку.
            del out[before:]
        if len(out) > before:
            covered.update(used)
    return out, covered


def _inside_box(out: array, start: int, box: tuple[list[float], list[float]]) -> bool:
    """Чи всі вершини трикутників від start лежать у рамці box (з запасом)."""
    low, high = box
    for i in range(start, len(out), 3):
        for k in range(3):
            if not low[k] <= out[i + k] <= high[k]:
                return False
    return True


def _orient(out: array, start: int, surface: _Surface | None, sense: float) -> None:
    """Повертає трикутники грані (від start) вершинами проти годинникової
    стрілки, якщо дивитись ззовні деталі.

    Тоді рендер може не малювати трикутники, повернуті до глядача спиною
    (вони все одно закриті), і алгоритм художника не плутається на ребрах.
    Зовнішній бік: нормаль поверхні, помножена на sense грані. Усі
    трикутники грані мають однаковий обхід у (u, v) (ear clipping і поділ
    на чотири його зберігають), тому рішення приймається за одним, найбільшим
    трикутником: так нормаль B-сплайна, для якої треба шукати параметри
    точки, рахується раз на грань, а не на кожен трикутник. Якщо поверхня
    не знає нормалі (площина наближення), кожен трикутник додається вдруге
    з протилежним обходом, щоб його було видно з обох боків.
    """
    end = len(out)
    if end <= start:
        return

    def corners(base: int) -> tuple[Vec, Vec, Vec]:
        return ((out[base], out[base + 1], out[base + 2]),
                (out[base + 3], out[base + 4], out[base + 5]),
                (out[base + 6], out[base + 7], out[base + 8]))

    def doubled_area(base: int) -> float:
        a, b, c = corners(base)
        n = _cross(_sub(b, a), _sub(c, a))
        return _dot(n, n)

    probe = max(range(start, end, 9), key=doubled_area)
    a, b, c = corners(probe)
    normal = surface.normal(_scale(_add(_add(a, b), c), 1 / 3)) if surface else None
    if normal is None:
        for base in range(start, end, 9):
            a, b, c = corners(base)
            out.extend((*a, *c, *b))
        return
    if _dot(_cross(_sub(b, a), _sub(c, a)), normal) * sense < 0:
        for base in range(start, end, 9):
            out[base + 3:base + 9] = array("f", (*out[base + 6:base + 9], *out[base + 3:base + 6]))


def _face(geometry: _StepGeometry, surface_ref: int, loops: list[list[Vec]],
          tolerance: float, max_edge: float, out: array) -> _Surface:
    """Дописує в out трикутники однієї грані і повертає її поверхню."""
    surface = make_surface(geometry, surface_ref, loops)
    uv_loops = [_to_uv(surface, loop) for loop in loops]
    if not surface.exact:
        # Без формули поверхні беремо точки межі як є: xyz площини дає
        # лише точки на ній, тому трикутники будуємо з 3D-точок межі.
        _plain_triangles(loops, uv_loops, out)
        return surface
    polygons = _face_polygons(surface, uv_loops)
    if polygons is None:
        return surface
    outer, holes = polygons
    if len(outer) < 3:
        return surface
    cache: dict = {}
    for tri in triangulate(outer, holes, best=not isinstance(surface, _Plane)):
        _refine(surface, tri, tolerance, max_edge, 0, out, cache)
    return surface


def _plain_triangles(loops: list[list[Vec]], uv_loops: list[list[Point2]], out: array) -> None:
    """Трикутники з точок межі для поверхні без формули (через площину наближення)."""
    lookup = {}
    for loop, uv in zip(loops, uv_loops):
        for p, q in zip(loop, uv):
            lookup[q] = p
    uv_loops = sorted(uv_loops, key=lambda loop: abs(area(loop)), reverse=True)
    if len(uv_loops[0]) < 3:
        return
    for tri in triangulate(uv_loops[0], uv_loops[1:]):
        for q in tri:
            out.extend(lookup[q])
