"""Перегляд 3D-моделі з поворотом і вибором вигляду (21.12.2026, прохання Oleksii).

Вікно перегляду в блоці «Друкована деталь» форми позиції номенклатури:
поворот мишею, стандартні ракурси, стиль і колір. Збережена мініатюра
має показувати вибраний ракурс і вигляд.
"""

import math
from pathlib import Path

import pytest

pytest.importorskip("PySide6")

from PySide6.QtGui import QImage  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from toolspec.services.model3d import load_model  # noqa: E402
from toolspec.ui.common import Session  # noqa: E402
from toolspec.ui.model_thumb import (  # noqa: E402
    COLORS, STYLE_EDGES, STYLE_WIRE, ViewSettings, image_to_png, model_thumbnail_png,
    render_model,
)
from toolspec.ui.model_view import FAST_TRIANGLES, ModelViewer, thin_model  # noqa: E402

DATA = Path(__file__).parent / "data"
STL = (DATA / "plate_ascii.stl").read_bytes()
STEP = (DATA / "plate.step").read_bytes()


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def test_default_view_is_old_isometric():
    right, up, eye = ViewSettings().axes()
    k3, k2, k6 = 1 / math.sqrt(3), 1 / math.sqrt(2), 1 / math.sqrt(6)
    for got, want in ((eye, (k3, -k3, k3)), (right, (k2, k2, 0)), (up, (-k6, k6, 2 * k6))):
        assert all(abs(a - b) < 1e-9 for a, b in zip(got, want))


def test_pitch_is_clamped():
    view = ViewSettings().rotated(400, 500)
    assert view.pitch == 90 and 0 <= view.yaw < 360
    assert ViewSettings().rotated(0, -500).pitch == -90


def test_view_and_look_change_picture(qapp):
    model = load_model(STL, ".stl")
    base = image_to_png(render_model(model))
    assert image_to_png(render_model(model, view=ViewSettings().rotated(90, 0))) != base
    for view in (ViewSettings(style=STYLE_WIRE), ViewSettings(style=STYLE_EDGES),
                 ViewSettings(color=COLORS["Червоний"])):
        assert image_to_png(render_model(model, view=view)) != base
    # Мініатюра за замовчуванням не змінилась від появи ракурсів.
    assert model_thumbnail_png(STL, ".stl") == base


def test_thin_model_limit():
    model = load_model(STL, ".stl")
    assert thin_model(model, limit=10 ** 6) is model
    # З 21.12.2026 спрощення зливає вершини, а не викидає трикутники, і
    # межа 5 трикутників для пластини з отвором недосяжна; беремо третину.
    limit = model.triangle_count // 3
    thin = thin_model(model, limit=limit)
    assert 0 < thin.triangle_count <= limit
    assert FAST_TRIANGLES >= 1000


def test_viewer_drag(qapp):
    viewer = ModelViewer()
    changed = []
    viewer.view_changed.connect(lambda: changed.append(1))
    viewer.drag_by(10, 10, final=False)  # без моделі теж не падає
    viewer.set_model(load_model(STEP, ".step"))
    start = viewer.view
    viewer.drag_by(20, -10, final=False)
    viewer.grab()  # малювання під час повороту (проріджена модель)
    assert changed == []  # під час повороту власника не смикаємо
    viewer.drag_by(0, 0, final=True)
    assert changed == [1]
    assert viewer.view.yaw == pytest.approx((start.yaw - 10) % 360)
    assert viewer.view.pitch == pytest.approx(start.pitch - 5)
    png = viewer.thumbnail_png()
    assert QImage.fromData(png, "PNG").width() == 320


def test_viewer_without_model_shows_text(qapp):
    viewer = ModelViewer()
    viewer.show_static(None, "Немає моделі")
    assert viewer.thumbnail_png() is None
    viewer.grab()


# ---- блок у формі позиції ----

def _dialog(services, admin, part=None):
    from toolspec.ui.parts_dialog import PartEditDialog
    return PartEditDialog(part, session=Session(services, admin))


def test_new_model_thumb_uses_chosen_look(qapp, services, admin):
    dialog = _dialog(services, admin)
    box = dialog.print_box
    box.manufacture_combo.setCurrentIndex(box.manufacture_combo.findData("print3d"))
    assert not box.view_panel.style_combo.isEnabled()
    box.load_file(DATA / "plate_ascii.stl")
    assert box.view_panel.style_combo.isEnabled()
    box.view_panel.color_combo.setCurrentText("Червоний")
    box.view_panel.view_buttons["Зверху"].click()
    data, suffix, thumb = box.model_change()
    assert (data, suffix) == (STL, ".stl")
    assert thumb == box.viewer.thumbnail_png()
    assert thumb != model_thumbnail_png(STL, ".stl")
    assert box.viewer.view.pitch == 90


def test_saved_model_can_be_rotated_and_resaved(qapp, services, admin):
    part = services.parts.propose(admin, name="Кронштейн", is_printed=True)
    services.parts.set_model(admin, part.id, STEP, ".step", model_thumbnail_png(STEP, ".step"))
    part = services.parts.get(part.id)
    dialog = _dialog(services, admin, part)
    box = dialog.print_box
    assert box.viewer.model is not None
    assert box.model_change() is None  # нічого не крутили, нічого не пишемо
    box.viewer.drag_by(60, 0, final=True)
    data, suffix, thumb = box.model_change()
    assert (data, suffix) == (STEP, ".step")
    services.parts.set_model(admin, part.id, data, suffix, thumb)
    new = services.parts.get(part.id)
    assert new.model_file_id == part.model_file_id  # той самий файл моделі
    assert new.model_thumb_file_id != part.model_thumb_file_id
    assert services.print_models.thumb_bytes(new) == thumb


def test_saved_model_missing_file_keeps_thumb(qapp, services, admin):
    part = services.parts.propose(admin, name="Кронштейн", is_printed=True)
    services.parts.set_model(admin, part.id, STEP, ".step", model_thumbnail_png(STEP, ".step"))
    part = services.parts.get(part.id)
    services.print_models.model_path(part).unlink()
    dialog = _dialog(services, admin, part)
    box = dialog.print_box
    assert box.viewer.model is None
    assert box.viewer._static is not None  # збережена мініатюра
    assert box.file_label.toolTip()  # причина в підказці
    assert box.model_change() is None


# ---- масштаб без автозуму (21.12.2026, прохання Oleksii) ----

def _bar():
    """Брусок 100x10x10 уздовж X: з торця маленький, збоку довгий."""
    from array import array
    from toolspec.services.model3d import Model3D
    x0, x1, y0, y1, z0, z1 = 0, 100, 0, 10, 0, 10
    corners = [(x, y, z) for x in (x0, x1) for y in (y0, y1) for z in (z0, z1)]
    quads = [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)]
    tri = array("f")
    for a, b, c, d in quads:
        tri.extend((*corners[a], *corners[b], *corners[c], *corners[a], *corners[c], *corners[d]))
    return Model3D(triangles=tri)


def _ink_width(image) -> int:
    """Ширина зафарбованої частини картинки в пікселях."""
    cols = [x for x in range(image.width())
            if any(image.pixelColor(x, y).name() != "#ffffff" for y in range(0, image.height(), 3))]
    return (max(cols) - min(cols) + 1) if cols else 0


def test_fixed_zoom_keeps_scale_when_rotating(qapp):
    bar = _bar()
    end_on, side = ViewSettings(0.0, 0.0, zoom=1.0), ViewSettings(-90.0, 0.0, zoom=1.0)
    # Сталий масштаб: з торця брусок у 10 разів вужчий, ніж збоку.
    assert _ink_width(render_model(bar, view=end_on)) * 5 < _ink_width(
        render_model(bar, view=side))
    # Автозум мініатюри (zoom=None) розтягує квадратний торець на всю
    # висоту кадру 240 пікселів (без полів 6 %).
    auto = _ink_width(render_model(bar, view=ViewSettings(0.0, 0.0)))
    assert auto > 0.8 * 240
    # Удвічі більший zoom дає удвічі ширшу картинку торця.
    double = _ink_width(render_model(bar, view=ViewSettings(0.0, 0.0, zoom=2.0)))
    assert double == pytest.approx(2 * _ink_width(render_model(bar, view=end_on)), rel=0.15)


def test_viewer_wheel_zoom(qapp):
    viewer = ModelViewer()
    viewer.zoom_by(1)  # без моделі нічого не робить
    assert viewer.view.zoom == 1.0
    viewer.set_model(load_model(STEP, ".step"))
    changed = []
    viewer.view_changed.connect(lambda: changed.append(1))
    viewer.zoom_by(2)
    assert viewer.view.zoom == pytest.approx(1.15 ** 2)
    viewer.zoom_by(-100)
    assert viewer.view.zoom == pytest.approx(0.2)  # нижня межа
    viewer._finish_zoom()  # те, що робить таймер після останнього кроку
    assert changed == [1]
    # Поворот масштаб не змінює.
    viewer.drag_by(40, 10, final=True)
    assert viewer.view.zoom == pytest.approx(0.2)
