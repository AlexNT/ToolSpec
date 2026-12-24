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


def test_spec_line_dialog_has_no_print_block(qapp, services, designer):
    # Прохання Oleksii 21.12.2026: друк задається лише в номенклатурі, у
    # діалозі рядка галочки «Друкована деталь» немає.
    dialog = SpecLineDialog(Session(services, designer))
    labels = [dialog.form.itemAt(i, dialog.form.ItemRole.LabelRole).widget().text()
              for i in range(dialog.form.rowCount())]
    assert "Друк" not in labels
    assert not hasattr(dialog, "print_box")


def test_box_load_bad_model_keeps_file_without_thumb(qapp, services, admin, tmp_path):
    from toolspec.ui.parts_dialog import PartEditDialog
    bad = tmp_path / "broken.stl"
    bad.write_bytes(b"this is not an stl")
    dialog = PartEditDialog(session=Session(services, admin))  # тримаємо, інакше Qt видалить блок
    box = dialog.print_box
    box.manufacture_combo.setCurrentIndex(box.manufacture_combo.findData("print3d"))
    box.load_file(bad)
    data, suffix, thumb = box.model_change()
    assert (data, suffix, thumb) == (b"this is not an stl", ".stl", None)
    assert "Мініатюру не вдалося зробити" in box.file_label.text()


def test_printed_part_line_through_tab(qapp, services, admin, no_boxes, monkeypatch):
    """Рядок з друкованою позицією показує друк і мініатюру моделі в таблиці."""
    printed = services.parts.propose(admin, name="Кронштейн", is_printed=True,
                                     print_weight_mg=3000, print_material="PLA")
    path = DATA / "plate.step"
    services.parts.set_model(admin, printed.id, path.read_bytes(), path.suffix,
                             model_thumbnail_png(path.read_bytes(), path.suffix))
    item = services.catalog.create_item(admin, "ОС-1", "Стенд")
    rev = services.catalog.current_revision(item.id)
    tab = SpecTab(Session(services, admin))
    tab.show_revision(rev.id, True)
    assert tab.table.isColumnHidden(_HEADERS.index("Виготовлення"))

    def fill(dialog):
        dialog.name_combo.setCurrentIndex(0)
        return True

    monkeypatch.setattr(SpecLineDialog, "exec", fill)
    tab._add()
    assert no_boxes == []
    [line] = services.spec.list_lines(rev.id)
    assert line.model_file_id == services.parts.get(printed.id).model_file_id
    print_col = _HEADERS.index("Виготовлення")
    assert not tab.table.isColumnHidden(print_col)
    assert tab.table.item(0, print_col).text() == "3D друк, PLA, 3 г"
    # Мініатюра моделі в колонці «Фото»: фото позиції немає, а модель є.
    assert tab.table.item(0, _PHOTO_COL).data(Qt.ItemDataRole.DecorationRole) is not None
