"""Збільшення мініатюр і велика 3D-модель за подвійним кліком (zoom_view.py)
у специфікації, вікні «Каталог...» і «Номенклатурі», без дисплея."""

from pathlib import Path

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import QBuffer, QByteArray, QIODevice  # noqa: E402
from PySide6.QtGui import QColor, QImage  # noqa: E402
from PySide6.QtWidgets import QApplication, QDialog  # noqa: E402

from toolspec.ui.common import Session  # noqa: E402
from toolspec.ui.model_view import VIEW_H, VIEW_W, ModelViewer  # noqa: E402
from toolspec.ui.part_picker import PartPickerDialog  # noqa: E402
from toolspec.ui.parts_dialog import _PHOTO_COL as PARTS_PHOTO_COL  # noqa: E402
from toolspec.ui.parts_dialog import PartsDialog  # noqa: E402
from toolspec.ui.photo_viewer import PhotoViewer  # noqa: E402
from toolspec.ui.spec_tab import _NAME_COL, _PHOTO_COL, SpecTab  # noqa: E402
from toolspec.ui.zoom_view import ModelZoomDialog, open_zoom  # noqa: E402

STL = (Path(__file__).parent / "data" / "plate_ascii.stl").read_bytes()


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture(autouse=True)
def close_windows(qapp):
    yield
    for widget in QApplication.topLevelWidgets():
        if isinstance(widget, QDialog):
            widget.close()


def _png(color: str = "blue") -> bytes:
    image = QImage(80, 60, QImage.Format.Format_RGB32)
    image.fill(QColor(color))
    data = QByteArray()
    buffer = QBuffer(data)
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    image.save(buffer, "PNG")
    return bytes(data)


@pytest.fixture
def printed(services, admin):
    """Друкована позиція з моделлю STL і мініатюрою, без фото."""
    part = services.parts.propose(admin, name="Кронштейн", is_printed=True,
                                  print_weight_mg=3000, print_material="PLA")
    services.parts.set_model(admin, part.id, STL, ".stl", _png())
    return services.parts.get(part.id)


@pytest.fixture
def photo_part(services, admin):
    part = services.parts.propose(admin, name="Гвинт М3")
    services.parts.set_photo(admin, part.id, _png(), ".png")
    return services.parts.get(part.id)


def test_model_zoom_is_big_and_rotatable(qapp, services, admin, printed):
    dialog = open_zoom(Session(services, admin), None, printed.name,
                       printed.model_thumb_file_id, printed)
    assert isinstance(dialog, ModelZoomDialog)
    viewer = dialog.panel.viewer
    assert viewer.model is not None and not viewer.model.is_empty()
    # Мініатюра моделі не стає окремою вкладкою «Фото».
    assert dialog.tabs.count() == 1 and dialog.photo_label is None
    assert dialog.width() > VIEW_W and viewer.minimumWidth() == VIEW_W
    before = viewer.view
    viewer.drag_by(40, 10, final=True)
    assert viewer.view != before
    assert all(btn.isEnabled() for btn in dialog.panel.view_buttons.values())


def test_model_zoom_with_photo_has_photo_tab(qapp, services, admin, printed):
    # Інший колір: однаковий вміст став би тим самим файлом, що й мініатюра.
    services.parts.set_photo(admin, printed.id, _png("red"), ".png")
    part = services.parts.get(printed.id)
    dialog = open_zoom(Session(services, admin), None, part.name, part.photo_file_id, part)
    assert [dialog.tabs.tabText(i) for i in range(dialog.tabs.count())] == ["3D-модель", "Фото"]


def test_photo_zoom_uses_photo_viewer(qapp, services, admin, photo_part):
    dialog = open_zoom(Session(services, admin), None, photo_part.name,
                       photo_part.photo_file_id, photo_part)
    assert isinstance(dialog, PhotoViewer)
    assert not dialog.pages[0][0].isNull()


def test_nothing_to_zoom(qapp, services, admin):
    part = services.parts.propose(admin, name="Стяжка")
    assert open_zoom(Session(services, admin), None, part.name, None, part) is None


def test_missing_model_file_shows_reason(qapp, services, admin, printed, monkeypatch):
    from toolspec.services.guards import CatalogError

    def broken(_source):
        raise CatalogError("Диск ще не синхронізував файл")

    monkeypatch.setattr(services.print_models, "model_bytes", broken)
    dialog = open_zoom(Session(services, admin), None, printed.name, None, printed)
    assert dialog.panel.viewer.model is None
    assert "синхронізував" in dialog.hint.text()


def test_resizable_viewer_renders_window_size(qapp):
    from toolspec.services.model3d import load_model
    viewer = ModelViewer(resizable=True)
    viewer.set_model(load_model(STL, ".stl"))
    viewer.resize(VIEW_W * 2, VIEW_H * 2)
    assert viewer._render().size() == viewer.size()
    fixed = ModelViewer()
    assert (fixed.width(), fixed.height()) == (VIEW_W, VIEW_H)


def _spec_tab(services, user, part_id):
    item = services.catalog.create_item(user, "ОС-1", "Стенд")
    rev = services.catalog.current_revision(item.id)
    services.spec.add_line(user, rev.id, part_id=part_id)
    tab = SpecTab(Session(services, user))
    tab.show_revision(rev.id, True)
    return tab


def test_spec_double_click_on_thumbnail_zooms_model(qapp, services, admin, printed,
                                                    monkeypatch):
    tab = _spec_tab(services, admin, printed.id)
    edited = []
    monkeypatch.setattr(tab, "_edit", lambda *a: edited.append(True))
    tab._on_double_click(0, _PHOTO_COL)
    assert not edited
    assert any(isinstance(w, ModelZoomDialog) and w.isVisible()
               for w in QApplication.topLevelWidgets())
    tab._on_double_click(0, _NAME_COL)  # решта колонок: правка, як раніше
    assert edited == [True]


def test_spec_double_click_without_picture_edits(qapp, services, admin, monkeypatch):
    plain = services.parts.propose(admin, name="Стяжка")
    tab = _spec_tab(services, admin, plain.id)
    edited = []
    monkeypatch.setattr(tab, "_edit", lambda *a: edited.append(True))
    tab._on_double_click(0, _PHOTO_COL)
    assert edited == [True]


def test_picker_double_click_on_photo_zooms_not_selects(qapp, services, designer, photo_part):
    dialog = PartPickerDialog(Session(services, designer), selected_id=photo_part.id)
    index = dialog.table.model().index(dialog.table.currentRow(), 0)
    dialog._on_double_click(index)
    assert dialog.result() == 0  # вікно вибору не закрилось
    assert any(isinstance(w, PhotoViewer) and w.isVisible()
               for w in QApplication.topLevelWidgets())
    name_index = dialog.table.model().index(dialog.table.currentRow(), 1)
    dialog._on_double_click(name_index)
    assert dialog.result() == QDialog.DialogCode.Accepted


def test_picker_preview_double_click(qapp, services, designer, printed):
    dialog = PartPickerDialog(Session(services, designer), selected_id=printed.id)
    assert isinstance(dialog.zoom_selected(), ModelZoomDialog)


def test_parts_dialog_zoom_for_viewer_role(qapp, services, admin, viewer, printed):
    """Перегляд моделі доступний і ролі «Перегляд», яка позицій не править."""
    dialog = PartsDialog(Session(services, viewer))
    row = [p.id for p in dialog.parts].index(printed.id)
    dialog.table.selectRow(row)
    dialog._on_double_click(dialog.table.model().index(row, PARTS_PHOTO_COL))
    assert any(isinstance(w, ModelZoomDialog) and w.isVisible()
               for w in QApplication.topLevelWidgets())
