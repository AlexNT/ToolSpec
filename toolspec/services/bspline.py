"""Обчислення точок B-сплайнової кривої STEP (22.12.2026).

До цього ребро-B-сплайн малювалось ламаною через контрольні точки. Для
дуг і гвинтових ліній різьби (раціональні B-сплайни з вагами) контрольні
точки лежать далеко від самої кривої, і поверхня, побудована на такій
межі, виходила кривою: на корпусі з різьбою Oleksii 22.12.2026 це дало
довгий хибний конус. Тут крива рахується за алгоритмом де Бура в
однорідних координатах (x*w, y*w, z*w, w), тож ваги враховано.

Вузловий вектор у STEP записаний стисло: різні значення вузлів (knots)
і їхні кратності (mults); тут він розгортається в повний.
"""

from __future__ import annotations

Vec = tuple[float, float, float]

# Скільки точок брати на один проміжок між вузлами. Дуга в 90° (типовий
# проміжок раціонального кола) виходить з 8 відрізків, як _ARC_STEP 10°.
SAMPLES_PER_SPAN = 8
# Найбільше точок на всю криву. Гвинтова лінія різьби має десятки
# проміжків, і по 8 точок на кожен давало сотні точок межі: розбиття
# граней на трикутники сповільнювалось у рази, а на картинці різниці немає.
MAX_SAMPLES = 64


def full_knots(knots: list[float], mults: list[int]) -> list[float]:
    """Повний вузловий вектор: кожен вузол повторено mults разів."""
    result: list[float] = []
    for knot, mult in zip(knots, mults):
        result.extend([knot] * int(mult))
    return result


def evaluate(degree: int, points: list[Vec], knots: list[float],
             weights: list[float] | None = None) -> list[Vec] | None:
    """Точки кривої від початку до кінця параметра; None, якщо дані не сходяться.

    knots: повний вузловий вектор, має бути len(points) + degree + 1
    значень. weights: ваги раціональної кривої або None.
    """
    n = len(points)
    if degree < 1 or n <= degree or len(knots) != n + degree + 1:
        return None
    if weights is None or len(weights) != n:
        weights = [1.0] * n
    homo = [(p[0] * w, p[1] * w, p[2] * w, w) for p, w in zip(points, weights)]
    start, end = knots[degree], knots[n]
    if end <= start:
        return None
    # Параметри: межі всіх ненульових проміжків і проміжні точки в них.
    spans = [(knots[i], knots[i + 1]) for i in range(degree, n) if knots[i + 1] > knots[i]]
    per_span = max(1, min(SAMPLES_PER_SPAN, MAX_SAMPLES // max(len(spans), 1)))
    params: list[float] = []
    for a, b in spans:
        for k in range(per_span):
            params.append(a + (b - a) * k / per_span)
    params.append(end)
    result = []
    for t in params:
        p = _de_boor(degree, homo, knots, t)
        if p is None or abs(p[3]) < 1e-15:
            return None
        result.append((p[0] / p[3], p[1] / p[3], p[2] / p[3]))
    return result


def _de_boor(degree: int, homo: list, knots: list[float], t: float):
    """Точка кривої в однорідних координатах для параметра t."""
    n = len(homo)
    # Проміжок k: knots[k] <= t < knots[k + 1]; для кінця беремо останній
    # ненульовий проміжок, інакше крайня точка випала б.
    k = degree
    while k < n - 1 and t >= knots[k + 1]:
        k += 1
    d = [list(homo[j + k - degree]) for j in range(degree + 1)]
    for r in range(1, degree + 1):
        for j in range(degree, r - 1, -1):
            left = knots[j + k - degree]
            right = knots[j + 1 + k - r]
            alpha = 0.0 if right == left else (t - left) / (right - left)
            d[j] = [(1 - alpha) * a + alpha * b for a, b in zip(d[j - 1], d[j])]
    return d[degree]
