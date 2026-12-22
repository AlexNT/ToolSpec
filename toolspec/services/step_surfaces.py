"""Поверхні STEP для розбиття граней на трикутники (21.12.2026).

Частина step_faces.py, винесена окремо, щоб файли лишались у межах
300-500 рядків. Кожна поверхня переводить точку в координати (u, v) на
собі і назад, дає нормаль для орієнтації трикутників і, для сфери й
конуса, координату полюса чи вершини. Кутові координати помножені на
радіус, тож u і v у міліметрах. Підтримано PLANE, CYLINDRICAL_SURFACE,
CONICAL_SURFACE, SPHERICAL_SURFACE, TOROIDAL_SURFACE і (з 22.12.2026)
незамкнений B_SPLINE_SURFACE_WITH_KNOTS (step_bspline_surface.py); решта
отримує площину найкращого наближення до точок межі.
"""

from __future__ import annotations

import math

from .model3d import Vec, _REF, _FLOAT, _StepGeometry, _add, _cross, _dot, _scale, _strip_label
from .model3d import _sub, _unit

_TWO_PI = 2 * math.pi

Point2 = tuple[float, float]


class _Surface:
    """Перетворення точки поверхні в (u, v) і назад.

    period_u, period_v: період координати в тих самих одиницях (для кутових
    координат, помножених на радіус) або None. exact: чи xyz дає точку на
    поверхні (тоді трикутники можна уточнювати).
    """

    period_u: float | None = None
    period_v: float | None = None
    exact = True

    def uv(self, p: Vec) -> Point2:
        raise NotImplementedError

    def xyz(self, u: float, v: float) -> Vec:
        raise NotImplementedError

    def normal(self, p: Vec) -> Vec | None:
        """Нормаль поверхні в точці p за її власним напрямком (без знака грані);
        None, якщо невідома."""
        return None

    def pole_v(self, near: float) -> float | None:
        """v полюса чи вершини, до якої закривається грань з однією межею навколо осі."""
        return None


class _Plane(_Surface):
    def __init__(self, origin: Vec, z: Vec, x: Vec):
        self.o, self.z, self.x, self.y = origin, z, x, _cross(z, x)

    def normal(self, p: Vec) -> Vec | None:
        return self.z

    def uv(self, p: Vec) -> Point2:
        d = _sub(p, self.o)
        return _dot(d, self.x), _dot(d, self.y)

    def xyz(self, u: float, v: float) -> Vec:
        return _add(self.o, _add(_scale(self.x, u), _scale(self.y, v)))


class _Revolution(_Surface):
    """Циліндр і конус: радіус лінійно залежить від висоти, rho(h) = a + b * h.

    Для конуса a і b підбираються за точками межі методом найменших
    квадратів, а не беруться з запису STEP: так не треба знати, в градусах
    чи радіанах файл пише кут конуса. Циліндр бере радіус з запису (b = 0).
    u = кут * радіус, v = висота.
    """

    def __init__(self, origin: Vec, z: Vec, x: Vec, points: list[Vec],
                 radius: float | None = None):
        """radius: точний радіус циліндра з запису STEP; тоді нахилу немає.

        Для циліндра радіус з запису обов'язковий: підгонка за точками межі
        при межі заввишки менше міліметра (виток різьби) давала помітний
        нахил, і циліндр ставав конусом з вершиною за 30 см від деталі
        (корпус з різьбою, 22.12.2026).
        """
        self.o, self.z, self.x, self.y = origin, z, x, _cross(z, x)
        if radius is not None:
            self.a, self.b = radius, 0.0
            self.scale = radius
            self.period_u = _TWO_PI * radius
            return
        heights, radii = [], []
        for p in points:
            d = _sub(p, origin)
            h = _dot(d, z)
            heights.append(h)
            radii.append(math.hypot(_dot(d, x), _dot(d, self.y)))
        n = len(points)
        mean_h, mean_r = sum(heights) / n, sum(radii) / n
        spread = sum((h - mean_h) ** 2 for h in heights)
        self.b = (sum((h - mean_h) * (r - mean_r) for h, r in zip(heights, radii)) / spread
                  if spread > 1e-12 else 0.0)
        self.a = mean_r - self.b * mean_h
        self.scale = max(mean_r, 1e-6)
        self.period_u = _TWO_PI * self.scale

    def uv(self, p: Vec) -> Point2:
        d = _sub(p, self.o)
        return math.atan2(_dot(d, self.y), _dot(d, self.x)) * self.scale, _dot(d, self.z)

    def xyz(self, u: float, v: float) -> Vec:
        angle = u / self.scale
        rho = self.a + self.b * v
        ring = _add(_scale(self.x, rho * math.cos(angle)), _scale(self.y, rho * math.sin(angle)))
        return _add(self.o, _add(ring, _scale(self.z, v)))

    def normal(self, p: Vec) -> Vec | None:
        # Радіальний напрямок від осі: для знака нормалі конуса цього досить.
        d = _sub(p, self.o)
        return _sub(d, _scale(self.z, _dot(d, self.z)))

    def pole_v(self, near: float) -> float | None:
        # Вершина конуса, де радіус нуль; у циліндра її немає.
        return -self.a / self.b if abs(self.b) > 1e-9 else None


class _Sphere(_Surface):
    """u = довгота * R, v = широта * R."""

    def __init__(self, origin: Vec, z: Vec, x: Vec, radius: float):
        self.o, self.z, self.x, self.y, self.r = origin, z, x, _cross(z, x), radius
        self.period_u = _TWO_PI * radius

    def uv(self, p: Vec) -> Point2:
        d = _sub(p, self.o)
        length = math.sqrt(_dot(d, d)) or 1.0
        lat = math.asin(max(-1.0, min(1.0, _dot(d, self.z) / length)))
        return math.atan2(_dot(d, self.y), _dot(d, self.x)) * self.r, lat * self.r

    def xyz(self, u: float, v: float) -> Vec:
        lon, lat = u / self.r, v / self.r
        flat = _add(_scale(self.x, math.cos(lon)), _scale(self.y, math.sin(lon)))
        direction = _add(_scale(flat, math.cos(lat)), _scale(self.z, math.sin(lat)))
        return _add(self.o, _scale(direction, self.r))

    def normal(self, p: Vec) -> Vec | None:
        return _sub(p, self.o)

    def pole_v(self, near: float) -> float | None:
        return math.copysign(math.pi / 2 * self.r, near)


class _Torus(_Surface):
    """u = кут навколо осі * R, v = кут навколо труби * r (R великий, r малий радіус)."""

    def __init__(self, origin: Vec, z: Vec, x: Vec, major: float, minor: float):
        self.o, self.z, self.x, self.y = origin, z, x, _cross(z, x)
        self.big, self.small = major, minor
        self.period_u = _TWO_PI * major
        self.period_v = _TWO_PI * minor

    def uv(self, p: Vec) -> Point2:
        d = _sub(p, self.o)
        px, py = _dot(d, self.x), _dot(d, self.y)
        tube = math.atan2(_dot(d, self.z), math.hypot(px, py) - self.big)
        return math.atan2(py, px) * self.big, tube * self.small

    def xyz(self, u: float, v: float) -> Vec:
        around, tube = u / self.big, v / self.small
        rho = self.big + self.small * math.cos(tube)
        ring = _add(_scale(self.x, rho * math.cos(around)), _scale(self.y, rho * math.sin(around)))
        return _add(self.o, _add(ring, _scale(self.z, self.small * math.sin(tube))))

    def normal(self, p: Vec) -> Vec | None:
        # Від центру перерізу труби (точка на великому колі) до p.
        d = _sub(p, self.o)
        flat = _unit(_sub(d, _scale(self.z, _dot(d, self.z))))
        return _sub(d, _scale(flat, self.big)) if flat else None


class _BestPlane(_Plane):
    """Поверхня без формули: площина найкращого наближення до точок межі.

    Нормаль за Ньюеллом (сума векторних добутків сусідніх точок), тому
    працює і для неопуклих меж. Нових точок на поверхні не дає (exact=False).
    """

    exact = False

    def normal(self, p: Vec) -> Vec | None:
        return None  # площина наближення не знає, куди назовні

    def __init__(self, loops: list[list[Vec]]):
        nx = ny = nz = 0.0
        points = [p for loop in loops for p in loop]
        for loop in loops:
            for a, b in zip(loop, loop[1:] + loop[:1]):
                nx += (a[1] - b[1]) * (a[2] + b[2])
                ny += (a[2] - b[2]) * (a[0] + b[0])
                nz += (a[0] - b[0]) * (a[1] + b[1])
        z = _unit((nx, ny, nz)) or (0.0, 0.0, 1.0)
        helper = (1.0, 0.0, 0.0) if abs(z[0]) < 0.9 else (0.0, 1.0, 0.0)
        x = _unit(_cross(helper, z))
        center = _scale(points[0], 0.0)
        for p in points:
            center = _add(center, p)
        super().__init__(_scale(center, 1 / len(points)), z, x)


def make_surface(geometry: _StepGeometry, ref: int, loops: list[list[Vec]]) -> _Surface:
    kind, args = geometry.entities.get(ref, ("", ""))
    body = _strip_label(args)
    place_ref = _REF.search(body)
    place = geometry.placement(int(place_ref.group(1))) if place_ref else None
    numbers = [float(v) for v in _FLOAT.findall(body[place_ref.end():])] if place_ref else []
    if place is not None:
        origin, z, x = place
        if kind == "PLANE":
            return _Plane(origin, z, x)
        if kind == "CYLINDRICAL_SURFACE" and numbers and numbers[0] > 0:
            return _Revolution(origin, z, x, [], radius=numbers[0])
        if kind in ("CYLINDRICAL_SURFACE", "CONICAL_SURFACE"):
            return _Revolution(origin, z, x, [p for loop in loops for p in loop])
        if kind == "SPHERICAL_SURFACE" and numbers and numbers[0] > 0:
            return _Sphere(origin, z, x, numbers[0])
        if kind == "TOROIDAL_SURFACE" and len(numbers) >= 2 and min(numbers[:2]) > 0:
            return _Torus(origin, z, x, numbers[0], numbers[1])
    if kind == "B_SPLINE_SURFACE_WITH_KNOTS":
        # Імпорт тут: step_bspline_surface сам бере _Surface з цього модуля.
        from .step_bspline_surface import make_bspline_surface
        try:
            surface = make_bspline_surface(geometry, args)
        except (ValueError, ZeroDivisionError, IndexError):
            surface = None
        if surface is not None:
            return surface
    return _BestPlane(loops)
