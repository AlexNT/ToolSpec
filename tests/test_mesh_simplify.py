"""Спрощення сітки для повороту моделі (21.12.2026, скарга Oleksii: під час
повороту деталь розсипалась на окремі трикутники)."""

import math
from array import array

import pytest

from toolspec.services.mesh_simplify import cluster_triangles


def _sphere(rings: int = 100, sectors: int = 100, r: float = 20.0) -> array:
    """Куля з 2 * rings * sectors трикутників, обхід проти годинникової ззовні."""
    def point(i, j):
        lat = math.pi * i / rings - math.pi / 2
        lon = 2 * math.pi * j / sectors
        return (r * math.cos(lat) * math.cos(lon), r * math.cos(lat) * math.sin(lon),
                r * math.sin(lat))
    tri = array("f")
    for i in range(rings):
        for j in range(sectors):
            a, b, c, d = point(i, j), point(i, j + 1), point(i + 1, j + 1), point(i + 1, j)
            tri.extend((*a, *b, *c))
            tri.extend((*a, *c, *d))
    return tri


def _volume(tri: array) -> float:
    total = 0.0
    for i in range(0, len(tri), 9):
        ax, ay, az, bx, by, bz, cx, cy, cz = tri[i:i + 9]
        total += (ax * (by * cz - bz * cy) - ay * (bx * cz - bz * cx)
                  + az * (bx * cy - by * cx)) / 6
    return total


def test_small_mesh_untouched():
    tri = _sphere(4, 4)
    assert cluster_triangles(tri, 10 ** 6) is tri


def test_sphere_stays_whole_and_outward():
    tri = _sphere()  # 20 тис. трикутників
    thin = cluster_triangles(tri, 2000)
    count = len(thin) // 9
    assert 200 < count <= 2000
    # Об'єм додатний (обхід назовні не зламався) і близький до кулі: якби
    # трикутники просто викидались, як раніше, об'єм упав би в рази.
    sphere_volume = 4 / 3 * math.pi * 20 ** 3
    assert _volume(thin) == pytest.approx(sphere_volume, rel=0.1)


def test_thin_render_has_no_holes():
    """Картинка спрощеної кулі залита так само, як повної (без дірок)."""
    pytest.importorskip("PySide6")
    from PySide6.QtGui import QColor
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])
    from toolspec.services.model3d import Model3D
    from toolspec.ui.model_thumb import render_model

    def filled(tri) -> int:
        image = render_model(Model3D(triangles=tri, solid=True), supersample=1)
        white = QColor("#ffffff")
        return sum(image.pixelColor(x, y) != white
                   for x in range(0, image.width(), 2) for y in range(0, image.height(), 2))

    full = _sphere()
    assert filled(cluster_triangles(full, 2000)) >= 0.97 * filled(full)
