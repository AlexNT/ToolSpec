"""Суцільна поверхня деталі зі STEP (21.12.2026, прохання Oleksii).

Грані STEP розбиваються на трикутники без геометричного ядра
(services/step_faces.py). Еталонні об'єм і площу tests/data/plate.step і
bracket.step пораховано Open CASCADE (BRepGProp) на Ganymede 21.12.2026;
bracket.step зроблено там же (брусок із заокругленими кутами, бобишка із
заокругленням і отвором з фаскою, півсфера), щоб у тестах були площини,
циліндри, конус, сфера і тор.
"""

import math
from pathlib import Path

import pytest

from toolspec.services.model3d import load_model
from toolspec.services.polygon2d import area, triangulate

DATA = Path(__file__).parent / "data"

# Файл: (об'єм мм³, площа поверхні мм²) за Open CASCADE.
REFERENCE = {
    "plate.step": (9989.38, 3900.53),
    "bracket.step": (31673.70, 8582.23),
}


def _volume_and_area(triangles) -> tuple[float, float]:
    """Об'єм через теорему про дивергенцію (сума мішаних добутків / 6) і площа.

    Об'єм додатний, лише якщо всі трикутники обходять вершини проти
    годинникової стрілки, якщо дивитись ззовні: так перевіряється орієнтація.
    """
    volume = surface = 0.0
    for i in range(0, len(triangles), 9):
        ax, ay, az, bx, by, bz, cx, cy, cz = triangles[i:i + 9]
        volume += (ax * (by * cz - bz * cy) - ay * (bx * cz - bz * cx)
                   + az * (bx * cy - by * cx)) / 6
        ux, uy, uz, vx, vy, vz = bx - ax, by - ay, bz - az, cx - ax, cy - ay, cz - az
        surface += math.sqrt((uy * vz - uz * vy) ** 2 + (uz * vx - ux * vz) ** 2
                             + (ux * vy - uy * vx) ** 2) / 2
    return volume, surface


@pytest.mark.parametrize("name", sorted(REFERENCE))
def test_step_surface_matches_cad(name):
    model = load_model((DATA / name).read_bytes(), ".step")
    assert model.solid and model.triangle_count > 0
    assert model.loose_polylines == []  # усі грані розбито, голих ребер немає
    volume, surface = _volume_and_area(model.triangles)
    ref_volume, ref_area = REFERENCE[name]
    assert volume == pytest.approx(ref_volume, rel=0.01)
    assert surface == pytest.approx(ref_area, rel=0.01)


def test_unknown_surface_falls_back_to_best_plane():
    """Поверхня без формули (тут площини, перейменовані в невідомий тип)
    розбивається за точками межі і показується з обох боків."""
    text = (DATA / "plate.step").read_bytes().replace(b"PLANE(", b"XPLANE(")
    model = load_model(text, ".step")
    assert model.triangle_count > 0
    # Циліндр отвору лишився справжнім, площини стали площинами наближення.
    volume, _ = _volume_and_area(model.triangles)
    assert abs(volume) < REFERENCE["plate.step"][0]


def test_triangulate_square_with_hole():
    outer = [(0, 0), (10, 0), (10, 10), (0, 10)]
    hole = [(3, 3), (3, 6), (6, 6), (6, 3)]
    triangles = triangulate(outer, [hole])
    assert sum(abs(area(list(t))) for t in triangles) == pytest.approx(100 - 9)


def test_triangulate_concave_and_clockwise():
    # Літера «Г» за годинниковою стрілкою: напрям виправляється сам.
    poly = [(0, 0), (0, 10), (6, 10), (6, 8), (2, 8), (2, 0)]
    triangles = triangulate(poly)
    assert len(triangles) == 4
    assert sum(abs(area(list(t))) for t in triangles) == pytest.approx(28)


def test_triangulate_degenerate_returns_nothing():
    assert triangulate([(0, 0), (1, 1), (2, 2)]) == []


def test_step_renders_solid():
    """Мініатюра STEP тепер залита поверхнею, а не лише лінії каркаса."""
    pytest.importorskip("PySide6")
    from PySide6.QtGui import QColor
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])
    from toolspec.ui.model_thumb import STYLE_WIRE, ViewSettings, render_model

    model = load_model((DATA / "bracket.step").read_bytes(), ".step")

    def filled(view) -> float:
        image = render_model(model, view=view)
        white = QColor("#ffffff")
        cells = [(x, y) for x in range(0, image.width(), 4) for y in range(0, image.height(), 4)]
        return sum(image.pixelColor(x, y) != white for x, y in cells) / len(cells)

    assert filled(ViewSettings()) > 0.3
    assert filled(ViewSettings(style=STYLE_WIRE)) < 0.15
