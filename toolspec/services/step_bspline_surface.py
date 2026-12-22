"""B-сплайнова поверхня STEP для розбиття граней (22.12.2026).

На корпусі з різьбою (Oleksii, 22.12.2026) боки витків різьби записані
як B_SPLINE_SURFACE_WITH_KNOTS. Раніше такі грані розбивались через
площину наближення, і напівкруглий жолоб різьби виходив пласким, а площа
поверхні вдвічі завищеною (трикутники в обидва боки). Тут поверхня
рахується точно: S(u, v) = сума N_i(u) N_j(v) w_ij P_ij / сума N_i N_j w_ij
(N: базисні функції B-сплайна степеня deg_u і deg_v, P: контрольні точки,
w: ваги, для нераціональної поверхні 1).

Точки межі грані дані в 3D, а розбиття йде в (u, v), тому для кожної
точки шукаються параметри: спершу найближчий вузол сітки GRID x GRID,
потім кілька кроків Ньютона (Гаусса-Ньютона) за частинними похідними,
порахованими різницями. Замкнений напрям (поверхня обертання, переведена
в NURBS) отримує період, як кут у циліндра; вироджений край дає полюс.
"""

from __future__ import annotations

import heapq
import math
from bisect import bisect_right

from .model3d import _FLOAT, _REF, Vec, _cross, _dot, _strip_label, _sub
from .step_surfaces import Point2, _Surface

# Кроки Ньютона від початкового наближення. Різьба корпусу 22.12.2026
# записана гвинтовими смугами з 325 проміжків на всю довжину, і грубе
# початкове наближення (сітка 12x12) давало точку на сусідньому витку, звідки
# Ньютон уже не виходив; тому старти беруться з контрольних точок.
NEWTON_STEPS = 6
# Скільки найближчих контрольних точок пробувати як старт Ньютона.
STARTS = 6


def parse_args(text: str) -> list:
    """Аргументи запису STEP у вкладені списки: «1, (#2, #3), 'a'» -> ['1', ['#2', '#3'], "'a'"]."""
    stack: list[list] = [[]]
    token = ""
    in_string = False
    for ch in text:
        if in_string:
            token += ch
            if ch == "'":
                in_string = False
            continue
        if ch == "'":
            in_string = True
            token += ch
        elif ch == "(":
            stack.append([])
        elif ch == ")":
            if token.strip():
                stack[-1].append(token.strip())
            token = ""
            inner = stack.pop()
            stack[-1].append(inner)
        elif ch == ",":
            if token.strip():
                stack[-1].append(token.strip())
            token = ""
        else:
            token += ch
    if token.strip():
        stack[-1].append(token.strip())
    return stack[0]


def _basis(degree: int, knots: list[float], t: float) -> tuple[int, list[float]]:
    """Ненульові базисні функції в точці t: (номер першої, значення degree + 1 функцій).

    Алгоритм A2.2 з «The NURBS Book» (Piegl, Tiller): проміжок span такий,
    що knots[span] <= t < knots[span + 1], і рекурсія Кокса-де Бура без
    ділення на нуль.
    """
    n = len(knots) - degree - 2  # номер останньої контрольної точки
    # Двійковий пошук: у витка різьби сотні вузлів, і перебір підряд займав
    # більшу частину часу розбору (28 с з 40 на корпусі 22.12.2026).
    span = min(max(bisect_right(knots, t) - 1, degree), n)
    values = [1.0] + [0.0] * degree
    left = [0.0] * (degree + 1)
    right = [0.0] * (degree + 1)
    for j in range(1, degree + 1):
        left[j] = t - knots[span + 1 - j]
        right[j] = knots[span + j] - t
        saved = 0.0
        for r in range(j):
            denom = right[r + 1] + left[j - r]
            temp = values[r] / denom if denom else 0.0
            values[r] = saved + right[r + 1] * temp
            saved = left[j - r] * temp
        values[j] = saved
    return span - degree, values


class BSplineSurface(_Surface):
    """Поверхня за записом B_SPLINE_SURFACE_WITH_KNOTS (простим чи складеним)."""

    def __init__(self, deg_u: int, deg_v: int, grid: list[list[Vec]], knots_u: list[float],
                 knots_v: list[float], weights: list[list[float]] | None,
                 closed_u: bool = False, closed_v: bool = False):
        """closed_u, closed_v: напрям замкнений (поверхня обертання: циліндр,
        сфера, тор після переведення в NURBS). Тоді параметр стає кутовою
        координатою з періодом, як у _Revolution, і межа розгортається."""
        self.du, self.dv = deg_u, deg_v
        self.grid = grid
        self.ku, self.kv = knots_u, knots_v
        self.w = weights or [[1.0] * len(row) for row in grid]
        self.u0, self.u1 = knots_u[deg_u], knots_u[len(grid)]
        self.v0, self.v1 = knots_v[deg_v], knots_v[len(grid[0])]
        # Масштаби напрямів: середня довжина ламаної контрольних точок уздовж
        # напряму, поділена на довжину області параметра. Так (u, v) для
        # розбиття виходять приблизно в міліметрах: у гвинтовій смузі різьби
        # сирий v (вся довжина різьби в [0, 1]) у сотні разів «довший», ніж
        # u, і без масштабу трикутники виходили голками, які потім ділились
        # до межі.
        self.scale_u = _direction_scale(grid, self.u1 - self.u0)
        self.scale_v = _direction_scale([list(col) for col in zip(*grid)], self.v1 - self.v0)
        # Замкненість також за геометрією: перший і останній ряд контрольних
        # точок збігаються, навіть якщо прапорець у файлі .F.
        closed_u = closed_u or _same_rows(grid[0], grid[-1])
        closed_v = closed_v or _same_rows([row[0] for row in grid], [row[-1] for row in grid])
        self.period_u = (self.u1 - self.u0) * self.scale_u if closed_u else None
        self.period_v = (self.v1 - self.v0) * self.scale_v if closed_v else None
        # Вироджені краї по v (полюс сфери після переведення в NURBS): усі
        # контрольні точки краю в одній точці. Потрібні для шапки (pole_v).
        self._poles = [v * self.scale_v for v, column in ((self.v0, 0), (self.v1, -1))
                       if _same_point([row[column] for row in grid])]
        # Початкові наближення параметрів: контрольні точки з абсцисами
        # Гревіля (середнє deg вузлів після номера точки). Поверхня проходить
        # поблизу своїх контрольних точок саме при цих параметрах, і це не
        # коштує жодного обчислення поверхні (раніше сітка 12 x 651 точок на
        # кожну з 64 поверхонь різьби займала більшу частину розбору).
        greville_u = _greville(knots_u, deg_u, len(grid))
        greville_v = _greville(knots_v, deg_v, len(grid[0]))
        self.samples = [(gu, gv, point) for gu, row in zip(greville_u, grid)
                        for gv, point in zip(greville_v, row)]
        flat = [q for row in grid for q in row]
        low = [min(q[k] for q in flat) for k in range(3)]
        high = [max(q[k] for q in flat) for k in range(3)]
        # Точки межі лежать на поверхні з точністю розрахунку ребер, тож
        # «збіглось» означає відстань до 0,1 % розміру поверхні.
        self._near = max(math.dist(low, high) * 1e-3, 1e-9)
        # Параметри попередньої точки: точки межі йдуть підряд, і Ньютон від
        # попередньої збігається швидше і без перебору сітки.
        self._last: Point2 | None = None

    def _point(self, u: float, v: float) -> Vec:
        """Точка поверхні за сирими параметрами B-сплайна."""
        u = min(max(u, self.u0), self.u1)
        v = min(max(v, self.v0), self.v1)
        iu, bu = _basis(self.du, self.ku, u)
        iv, bv = _basis(self.dv, self.kv, v)
        x = y = z = wsum = 0.0
        for a, nu in enumerate(bu):
            if not nu:
                continue
            row, wrow = self.grid[iu + a], self.w[iu + a]
            for b, nv in enumerate(bv):
                k = nu * nv * wrow[iv + b]
                p = row[iv + b]
                x += k * p[0]
                y += k * p[1]
                z += k * p[2]
                wsum += k
        if not wsum:
            raise ZeroDivisionError("сума ваг B-сплайна нуль")
        return (x / wsum, y / wsum, z / wsum)

    def _partials(self, u: float, v: float) -> tuple[Vec, Vec, Vec]:
        """Точка і частинні похідні різницями (крок 0,1 % області параметрів)."""
        hu = (self.u1 - self.u0) * 1e-3 or 1e-6
        hv = (self.v1 - self.v0) * 1e-3 or 1e-6
        p = self._point(u, v)
        su = _sub(self._point(u + hu, v), p) if u + hu <= self.u1 else _sub(p, self._point(u - hu, v))
        sv = _sub(self._point(u, v + hv), p) if v + hv <= self.v1 else _sub(p, self._point(u, v - hv))
        return p, tuple(c / hu for c in su), tuple(c / hv for c in sv)

    def _uv_raw(self, p: Vec) -> Point2:
        """Сирі параметри найближчої до p точки поверхні.

        Спершу пробується старт від попередньої знайденої точки; якщо після
        Ньютона точка поверхні далека від p (більше 1 % розміру сітки),
        старт береться з найближчого вузла сітки.
        """
        limit = self._near * self._near
        best, best_error = None, math.inf

        def attempt(u0: float, v0: float) -> bool:
            nonlocal best, best_error
            u, v = self._newton(p, u0, v0)
            error = _dot(d := _sub(self._point(u, v), p), d)
            if error < best_error:
                best, best_error = (u, v), error
            return error <= limit

        if self._last is not None and attempt(*self._last):
            self._last = best
            return best

        # Далі кілька найближчих контрольних точок: на гвинтовій смузі
        # найближча може належати сусідньому витку. Перебір усіх точок
        # дорогий, тому лише коли старт від попередньої точки не спрацював.
        def distance(sample: tuple) -> float:
            d = _sub(sample[2], p)
            return _dot(d, d)

        for u0, v0, _q in heapq.nsmallest(STARTS, self.samples, key=distance):
            if attempt(u0, v0):
                break
        self._last = best
        return best

    def _newton(self, p: Vec, u: float, v: float) -> Point2:
        """Кроки Гаусса-Ньютона від (u, v) до точки поверхні, найближчої до p."""
        for _ in range(NEWTON_STEPS):
            q, su, sv = self._partials(u, v)
            r = _sub(p, q)
            # Найменші квадрати: [su su, su sv; su sv, sv sv] [du dv] = [su r, sv r].
            a, b, c = _dot(su, su), _dot(su, sv), _dot(sv, sv)
            det = a * c - b * b
            if abs(det) < 1e-18:
                break
            e, f = _dot(su, r), _dot(sv, r)
            du, dv = (c * e - b * f) / det, (a * f - b * e) / det
            u = min(max(u + du, self.u0), self.u1)
            v = min(max(v + dv, self.v0), self.v1)
            if abs(du) < 1e-9 * (self.u1 - self.u0 or 1) and abs(dv) < 1e-9 * (self.v1 - self.v0 or 1):
                break
        return u, v

    def pole_v(self, near: float) -> float | None:
        """Вироджений край по v, найближчий до near (полюс шапки)."""
        return min(self._poles, key=lambda v: abs(v - near)) if self._poles else None

    def uv(self, p: Vec) -> Point2:
        """(u, v) у міліметрах: сирі параметри, помножені на масштаби напрямів."""
        u, v = self._uv_raw(p)
        return u * self.scale_u, v * self.scale_v

    def xyz(self, u: float, v: float) -> Vec:
        u, v = u / self.scale_u, v / self.scale_v
        # Розгорнута межа замкненого напряму виходить за [u0, u1]: повертаємо
        # параметр в область по модулю періоду, інакше точки злипались би на
        # краю (грані з нульовою площею).
        if self.period_u is not None:
            u = self.u0 + (u - self.u0) % (self.u1 - self.u0)
        if self.period_v is not None:
            v = self.v0 + (v - self.v0) % (self.v1 - self.v0)
        return self._point(u, v)

    def normal(self, p: Vec) -> Vec | None:
        u, v = self._uv_raw(p)
        _q, su, sv = self._partials(u, v)
        n = _cross(su, sv)
        return n if _dot(n, n) > 1e-24 else None


def _direction_scale(rows: list[list[Vec]], span: float) -> float:
    """Середня довжина ламаної по стовпцях сітки (уздовж першого індексу) / span."""
    if span <= 0:
        return 1.0
    columns = list(zip(*rows))
    lengths = [sum(math.dist(a, b) for a, b in zip(col, col[1:])) for col in columns]
    mean = sum(lengths) / len(lengths) if lengths else 0.0
    return mean / span if mean > 1e-12 else 1.0


def _same_point(points: list[Vec]) -> bool:
    """Чи всі точки збігаються (з точністю 1e-6 від їхньої відстані до нуля)."""
    first = points[0]
    tolerance = 1e-6 * max(1.0, max(abs(c) for c in first))
    return all(math.dist(first, q) <= tolerance for q in points[1:])


def _same_rows(a: list[Vec], b: list[Vec]) -> bool:
    """Чи два ряди контрольних точок однакові поточково."""
    return len(a) == len(b) and all(_same_point([p, q]) for p, q in zip(a, b))


def _greville(knots: list[float], degree: int, count: int) -> list[float]:
    """Абсциси Гревіля: для точки i середнє вузлів knots[i+1..i+degree]."""
    return [sum(knots[i + 1:i + degree + 1]) / degree for i in range(count)]


def make_bspline_surface(geometry, args: str) -> BSplineSurface | None:
    """Поверхня за аргументами запису; None, якщо дані неповні.

    Порядок аргументів: '', deg_u, deg_v, ((точки)...), форма, u замкнена,
    v замкнена, самоперетин, (кратності u), (кратності v), (вузли u),
    (вузли v), вид вузлів[, ((ваги)...)].
    """
    items = parse_args(_strip_label(args))
    if len(items) < 12 or not isinstance(items[2], list):
        return None
    try:
        deg_u, deg_v = int(float(items[0])), int(float(items[1]))
    except ValueError:
        return None
    grid = []
    for row in items[2]:
        points = [geometry.point(int(r)) for r in _REF.findall(" ".join(row))]
        if not points or any(p is None for p in points):
            return None
        grid.append(points)
    mults_u, mults_v, knots_u, knots_v = (
        [float(v) for v in _FLOAT.findall(" ".join(x))] if isinstance(x, list) else []
        for x in items[7:11])
    full_u = [k for k, m in zip(knots_u, mults_u) for _ in range(int(m))]
    full_v = [k for k, m in zip(knots_v, mults_v) for _ in range(int(m))]
    if (len(full_u) != len(grid) + deg_u + 1 or len({len(row) for row in grid}) != 1
            or len(full_v) != len(grid[0]) + deg_v + 1):
        return None
    weights = None
    if len(items) > 12 and isinstance(items[12], list):
        weights = [[float(v) for v in row] for row in items[12] if isinstance(row, list)]
        if len(weights) != len(grid) or any(len(w) != len(g) for w, g in zip(weights, grid)):
            weights = None
    if not all(math.isfinite(k) for k in full_u + full_v):
        return None
    return BSplineSurface(deg_u, deg_v, grid, full_u, full_v, weights,
                          closed_u=items[4] == ".T.", closed_v=items[5] == ".T.")
