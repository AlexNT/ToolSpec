"""Спрощення сітки трикутників злиттям близьких вершин (21.12.2026).

Потрібне вікну перегляду моделі (ui/model_view.py): під час повороту мишею
велика сітка малюється спрощеною, щоб встигати. Раніше бралась кожна k-та
грань, і деталь «розсипалась» на окремі трикутники (скарга Oleksii
21.12.2026). Тут простір ділиться на однакові кубики, усі вершини в
одному кубику зливаються в одну (їхнє середнє), а трикутники, у
яких дві вершини злились, зникають. Поверхня лишається суцільною, лише
грубішою, бо кожен лишений трикутник з'єднує сусідні кубики.

Порядок вершин трикутника зберігається, тож орієнтація назовні (STEP,
Model3D.solid) не ламається. Без Qt і без numpy.
"""

from __future__ import annotations

import math
from array import array

# Скільки разів пробувати грубішу сітку кубиків, якщо трикутників забагато.
_ATTEMPTS = 4


def cluster_triangles(triangles: array, limit: int) -> array:
    """Сітка з не більш ніж limit трикутників (якщо вдалось за _ATTEMPTS спроб).

    triangles: плоский масив float, по 9 чисел на трикутник. Повертає
    новий масив; якщо трикутників і так не більше limit, повертає вхідний.
    Кількість кубиків по найдовшій стороні рамки спершу sqrt(limit / 2)
    (на гладкій поверхні виходить приблизно стільки трикутників, скільки
    треба), потім зменшується пропорційно надлишку.
    """
    count = len(triangles) // 9
    if count <= limit or count == 0:
        return triangles
    xs, ys, zs = triangles[0::3], triangles[1::3], triangles[2::3]
    low = (min(xs), min(ys), min(zs))
    span = max(max(xs) - low[0], max(ys) - low[1], max(zs) - low[2], 1e-9)
    cells = max(4, int(math.sqrt(limit / 2)))
    result = triangles
    for _ in range(_ATTEMPTS):
        result = _cluster(triangles, low, span / cells)
        produced = len(result) // 9
        if produced <= limit:
            return result
        cells = max(2, int(cells * math.sqrt(limit / produced) * 0.95))
    return result


def _cluster(triangles: array, low: tuple, size: float) -> array:
    """Одне злиття з кубиком розміру size. Однакові трикутники лишаються один раз.

    Злита вершина стає середнім усіх вершин кубика, а не його серединою:
    так спрощена деталь не виглядає складеною з кубиків.
    """
    lx, ly, lz = low
    inv = 1.0 / size
    sums: dict = {}
    keyed = []
    for i in range(0, len(triangles), 9):
        keys = []
        for j in (i, i + 3, i + 6):
            x, y, z = triangles[j], triangles[j + 1], triangles[j + 2]
            key = (int((x - lx) * inv), int((y - ly) * inv), int((z - lz) * inv))
            acc = sums.get(key)
            if acc is None:
                sums[key] = [x, y, z, 1]
            else:
                acc[0] += x
                acc[1] += y
                acc[2] += z
                acc[3] += 1
            keys.append(key)
        keyed.append(keys)
    out = array("f")
    seen: set = set()
    for keys in keyed:
        a, b, c = keys
        if a == b or b == c or a == c:
            continue  # трикутник стягнувся в лінію
        # Той самий трикутник з будь-якого стартового кута, але з тим самим
        # обходом: обернений (інший бік поверхні) не вважається дублем.
        start = keys.index(min(keys))
        canon = tuple(keys[start:] + keys[:start])
        if canon in seen:
            continue
        seen.add(canon)
        for key in keys:
            x, y, z, n = sums[key]
            out.extend((x / n, y / n, z / n))
    return out
