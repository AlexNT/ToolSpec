"""Вікна друкованої деталі (v17): блок у діалозі рядка, мініатюра, колонка «Друк»."""

from pathlib import Path

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtGui import QImage  # noqa: E402
from PySide6.QtWidgets import QApplication, QMessageBox  # noqa: E402

from toolspec.ui.common import Session  # noqa: E402
from toolspec.ui.model_thumb import THUMB_HEIGHT, THUMB_WIDTH, model_thumbnail_png  # noqa: E402
from toolspec.ui.spec_line_dialog import SpecLineDialog  # noqa: E402
from toolspec.ui.spec_tab import _HEADERS, _PHOTO_COL, SpecTab  # noqa: E402

DATA = Path(__file__).parent / "data"


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def no_boxes(monkeypatch):
    shown = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *a, **k: shown.append(a[2]))
    return shown


@pytest.mark.parametrize("name", ["plate.step", "plate_ascii.stl"])
def test_thumbnail_is_png_with_model(qapp, name):
    path = DATA / name
    png = model_thumbnail_png(path.read_bytes(), path.suffix)
    image = QImage.fromData(png, "PNG")
    assert (image.width(), image.height()) == (THUMB_WIDTH, THUMB_HEIGHT)
    # Кути порожні (білі), а в центрі намальовано модель.
    assert image.pixelColor(2, 2).name() == "#ffffff"
    colors = {image.pixelColor(x, y).name() for x in range(0, THUMB_WIDTH, 8)
              for y in range(0, THUMB_HEIGHT, 8)}
    assert len(colors) > 2


def test_dialog_hides_fields_until_checked(qapp, services, designer):
    dialog = SpecLineDialog(Session(services, designer))
    box = dialog.print_box
    assert not box.check.isChecked() and box.details.isHidden()
    assert box.values() == {"is_printed": False}
    box.check.setChecked(True)
    assert not box.details.isHidden()
    box.weight_spin.setValue(12.5)
    box.material_combo.setEditText("PETG")
    assert box.values() == {"is_printed": True, "print_weight_mg": 12500,
                            "print_material": "PETG"}
    assert dialog.model_change() is None


def test_dialog_load_bad_model_keeps_file_without_thumb(qapp, services, designer, tmp_path):
    bad = tmp_path / "broken.stl"
    bad.write_bytes(b"this is not an stl")
    dialog = SpecLineDialog(Session(services, designer))
    box = dialog.print_box
    box.check.setChecked(True)
    box.load_file(bad)
    data, suffix, thumb = box.model_change()
    assert (data, suffix, thumb) == (b"this is not an stl", ".stl", None)
    assert "Мініатюру не вдалося зробити" in box.file_label.text()


def test_add_printed_line_with_model_through_tab(qapp, services, designer, part, no_boxes,
                                                 monkeypatch):
    item = services.catalog.create_item(designer, "ОС-1", "Стенд")
    rev = services.catalog.current_revision(item.id)
    part("Кронштейн")
    tab = SpecTab(Session(services, designer))
    tab.show_revision(rev.id, True)
    assert tab.table.isColumnHidden(_HEADERS.index("Друк"))

    def fill(dialog):
        dialog.name_combo.setCurrentIndex(0)
        box = dialog.print_box
        box.check.setChecked(True)
        box.weight_spin.setValue(3)
        box.material_combo.setEditText("PLA")
        box.load_file(DATA / "plate.step")
        return True

    monkeypatch.setattr(SpecLineDialog, "exec", fill)
    tab._add()
    assert no_boxes == []
    [line] = services.spec.list_lines(rev.id)
    assert line.model_file_id and line.model_thumb_file_id
    assert services.print_models.model_name(line) == "Кронштейн_1.step"
    print_col = _HEADERS.index("Друк")
    assert not tab.table.isColumnHidden(print_col)
    assert tab.table.item(0, print_col).text() == "PLA, 3 г"
    # Мініатюра моделі в колонці «Фото», бо іншого фото в рядку немає.
    assert tab.table.item(0, _PHOTO_COL).data(Qt.ItemDataRole.DecorationRole) is not None

    # Повторне відкриття показує збережену модель і дає її прибрати.
    tab.table.selectRow(0)

    def remove(dialog):
        assert dialog.print_box.file_label.text() == "Кронштейн_1.step"
        assert dialog.print_box.remove_btn.isEnabled()
        dialog.print_box._remove()
        return True

    monkeypatch.setattr(SpecLineDialog, "exec", remove)
    tab._edit()
    [line] = services.spec.list_lines(rev.id)
    assert line.is_printed and line.model_file_id is None
