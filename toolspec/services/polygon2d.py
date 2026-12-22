"""Розбиття плоского багатокутника з дірками на трикутники (21.12.2026).

Частина step_faces.py, винесена окремо: тут лише 2D-геометрія без STEP.
Спосіб: дірки з'єднуються з контуром розрізом, потім відрізаються «вуха»
(ear clipping).
"""

from __future__ import annotations

import math


Point2 = tuple[float, float]


def area(poly: list[Point2]) -> float:
    return sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(poly, poly[1:] + poly[:1])) / 2


def _cross2(o: Point2, a: Point2, b: Point2) -> float:
    return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])


def _segments_cross(a: Point2, b: Point2, c: Point2, d: Point2) -> bool:
    """Чи перетинаються відрізки ab і cd усередині (спільні кінці не рахуються)."""
    d1, d2 = _cross2(c, d, a), _cross2(c, d, b)
    d3, d4 = _cross2(a, b, c), _cross2(a, b, d)
    return d1 * d2 < 0 and d3 * d4 < 0


def _bridge(outer: list[Point2], hole: list[Point2]) -> list[Point2]:
    """Зливає дірку з контуром розрізом від найправішої точки дірки до
    найближчої точки контуру, з якої розріз нічого не перетинає."""
    h_index = max(range(len(hole)), key=lambda i: hole[i][0])
    h = hole[h_index]
    edges = list(zip(outer, outer[1:] + outer[:1])) + list(zip(hole, hole[1:] + hole[:1]))
    order = sorted(range(len(outer)),
                   key=lambda i: (outer[i][0] - h[0]) ** 2 + (outer[i][1] - h[1]) ** 2)
    for o_index in order:
        o = outer[o_index]
        if not any(_segments_cross(h, o, a, b) for a, b in edges):
            break
    else:
        o_index = order[0]
    hole_walk = hole[h_index:] + hole[:h_index + 1]
    return outer[:o_index + 1] + hole_walk + outer[o_index:]


def triangulate(outer: list[Point2], holes: list[list[Point2]] = (),
                best: bool = False) -> list[tuple[Point2, ...]]:
    """Трикутники багатокутника з дірками (ear clipping).

    Напрям обходу виправляється тут: контур проти годинникової стрілки,
    дірки за нею. Вухо: опуклий кут, у трикутнику якого немає інших
    увігнутих вершин (опуклі туди потрапити не можуть). Спершу точки на
    межі трикутника теж забороняють вухо, а якщо так вух не лишилось (точки
    розрізу дірки збігаються), дозволяються. Якщо вух немає зовсім
    (перекручений контур), повертається те, що встигло відрізатись.

    best: брати вухо з найкоротшою найдовшою стороною, а не перше знайдене.
    Для кривих поверхонь так виходить рівна смужка, а не віяло довгих
    трикутників через усю грань (на отворі 16 мм у пластині віяло дало
    близько 9,7 тис. трикутників після уточнення, смужка в рази менше).
    Коштує зайвого перебору, тому для площин вимкнено.
    """
    outer = _drop_collinear(outer)
    holes = [h for h in (_drop_collinear(h) for h in holes) if len(h) >= 3]
    if len(outer) < 3:
        return []
    poly = outer if area(outer) > 0 else outer[::-1]
    for hole in sorted(holes, key=lambda h: -max(p[0] for p in h)):
        poly = _bridge(poly, hole if area(hole) < 0 else hole[::-1])
    points = list(poly)
    triangles = []
    while len(points) > 3:
        ear = _find_ear(points, strict=True, best=best)
        if ear is None:
            ear = _find_ear(points, strict=False, best=best)
        if ear is None:
            break
        n = len(points)
        triangles.append((points[ear - 1], points[ear], points[(ear + 1) % n]))
        del points[ear]
    if len(points) == 3 and _cross2(*points) > 1e-12:
        triangles.append(tuple(points))
    return triangles


def _drop_collinear(poly: list[Point2]) -> list[Point2]:
    """Без точок, що лежать на прямій між сусідніми (і без повторів).

    Прямі ребра, записані B-сплайнами, дають ряди точок на одній прямій.
    Такі точки не бувають вухами і заважають знайти вуха поруч: на нижній
    грані тестової деталі в NURBS (22.12.2026) розбиття зупинялось, і
    чверть грані лишалась порожньою. Уточнення на кривій поверхні
    (step_faces._refine) потрібні точки потім додасть само.
    """
    points = list(poly)
    changed = True
    while changed and len(points) > 3:
        changed = False
        for i in range(len(points)):
            a, b, c = points[i - 1], points[i], points[(i + 1) % len(points)]
            ab = math.hypot(b[0] - a[0], b[1] - a[1])
            bc = math.hypot(c[0] - b[0], c[1] - b[1])
            if ab == 0 or abs(_cross2(a, b, c)) <= 1e-9 * ab * bc:
                del points[i]
                changed = True
                break
    return points


def _find_ear(points: list[Point2], strict: bool, best: bool = False) -> int | None:
    n = len(points)
    reflex = [p for i, p in enumerate(points)
              if _cross2(points[i - 1], p, points[(i + 1) % n]) <= 0]
    # Опуклі кути-кандидати; у режимі best спершу ті, що лишають найкоротшу
    # сторону ac. Перевірка на вершини всередині дорога, тому вона йде вже
    # за відсортованим списком і зупиняється на першому придатному вусі
    # (раніше перевірялись усі, і розбиття витків різьби тривало секунди).
    candidates = [i for i in range(n)
                  if _cross2(points[i - 1], points[i], points[(i + 1) % n]) > 1e-12]
    if best:
        def side(i: int) -> float:
            a, c = points[i - 1], points[(i + 1) % n]
            return (c[0] - a[0]) ** 2 + (c[1] - a[1]) ** 2
        candidates.sort(key=side)
    for i in candidates:
        a, b, c = points[i - 1], points[i], points[(i + 1) % n]
        if any(p not in (a, b, c) and _inside(p, a, b, c, strict) for p in reflex):
            continue
        return i
    return None


def _inside(p: Point2, a: Point2, b: Point2, c: Point2, strict: bool = True) -> bool:
    """Чи лежить p у трикутнику abc; strict: межа теж рахується як усередині."""
    d1, d2, d3 = _cross2(a, b, p), _cross2(b, c, p), _cross2(c, a, p)
    if strict:
        return d1 >= 0 and d2 >= 0 and d3 >= 0
    return d1 > 1e-12 and d2 > 1e-12 and d3 > 1e-12
