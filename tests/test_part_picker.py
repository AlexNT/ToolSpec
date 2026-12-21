"""Вікно вибору позиції номенклатури з деревом груп (part_picker.py) і
кнопка «Каталог...» у діалозі рядка специфікації, без дисплея."""

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, Qt  # noqa: E402
from PySide6.QtGui import QColor, QImage  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from toolspec.ui import part_picker  # noqa: E402
from toolspec.ui.common import Session  # noqa: E402
from toolspec.ui.part_picker import PartPickerDialog  # noqa: E402
from toolspec.ui.spec_line_dialog import SpecLineDialog  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def _png() -> bytes:
    image = QImage(80, 60, QImage.Format.Format_RGB32)
    image.fill(QColor("red"))
    data = QByteArray()
    buffer = QBuffer(data)
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    image.save(buffer, "PNG")
    return bytes(data)


@pytest.fixture
def catalog(services, admin, designer):
    """Групи «Кріплення» / «Гвинти» і «Електроніка», схвалені позиції в них,
    позиція без групи і непогоджена пропозиція конструктора."""
    groups = services.part_groups
    fasteners = groups.create(admin, "Кріплення", None)
    screws = groups.create(admin, "Гвинти", fasteners)
    electronics = groups.create(admin, "Електроніка", None)
    parts = services.parts
    ids = {
        "screw": parts.propose(admin, name="Гвинт М3", group_id=screws, kt="КТ-17").id,
        "nut": parts.propose(admin, name="Гайка М3", group_id=fasteners).id,
        "board": parts.propose(admin, name="Плата Arduino", group_id=electronics).id,
        "loose": parts.propose(admin, name="Стяжка").id,
    }
    parts.propose(designer, name="Шайба М3", group_id=fasteners)  # чекає схвалення
    return {"fasteners": fasteners, "screws": screws, "electronics": electronics, **ids}


def test_picker_lists_only_approved(qapp, services, designer, catalog):
    dialog = PartPickerDialog(Session(services, designer))
    assert sorted(dialog.visible_names()) == ["Гайка М3", "Гвинт М3", "Плата Arduino", "Стяжка"]
    # Вікно вибору не керує групами навіть в адміністратора.
    assert not dialog.groups_panel.new_btn.isVisibleTo(dialog)


def test_picker_admin_has_no_group_buttons(qapp, services, admin, catalog):
    dialog = PartPickerDialog(Session(services, admin))
    for btn in (dialog.groups_panel.new_btn, dialog.groups_panel.delete_btn):
        assert not btn.isVisibleTo(dialog)


def test_picker_filters_by_group_with_subgroups(qapp, services, designer, catalog):
    dialog = PartPickerDialog(Session(services, designer))
    dialog.groups_panel.select(catalog["fasteners"])
    assert sorted(dialog.visible_names()) == ["Гайка М3", "Гвинт М3"]
    dialog.groups_panel.select(catalog["screws"])
    assert dialog.visible_names() == ["Гвинт М3"]
    # Прихована фільтром позиція не лишається вибраною: вибрано першу видиму.
    assert dialog.selected_part().name == "Гвинт М3"
    from toolspec.ui.part_groups_panel import NO_GROUP
    dialog.groups_panel.select(NO_GROUP)
    assert dialog.visible_names() == ["Стяжка"]


def test_picker_search_by_name_and_kt(qapp, services, designer, catalog):
    dialog = PartPickerDialog(Session(services, designer))
    dialog.filter_edit.setText("ардуіно")
    assert dialog.visible_names() == []
    assert dialog.selected_part() is None and not dialog.ok_btn.isEnabled()
    dialog.filter_edit.setText("arduino")
    assert dialog.visible_names() == ["Плата Arduino"]
    dialog.filter_edit.setText("кт-17")
    assert dialog.visible_names() == ["Гвинт М3"]
    assert dialog.ok_btn.isEnabled()


def test_picker_preselects_and_rejects_empty_accept(qapp, services, designer, catalog):
    dialog = PartPickerDialog(Session(services, designer), selected_id=catalog["board"])
    assert dialog.selected_part().id == catalog["board"]
    dialog.filter_edit.setText("немає такої")
    dialog.accept()  # без вибору вікно не закривається
    assert dialog.result() == 0


def test_picker_shows_thumbnail(qapp, services, admin, designer, catalog):
    services.parts.set_photo(admin, catalog["nut"], _png(), ".png")
    dialog = PartPickerDialog(Session(services, designer))
    row = [p.id for p in dialog.parts].index(catalog["nut"])
    pixmap = dialog.table.item(row, part_picker._PHOTO_COL).data(Qt.ItemDataRole.DecorationRole)
    assert pixmap is not None and not pixmap.isNull()
    dialog.select(catalog["nut"])
    assert dialog.preview.pixmap() is not None and not dialog.preview.pixmap().isNull()


def test_spec_line_pick_button_sets_part(qapp, services, designer, catalog, monkeypatch):
    seen = {}

    def fake_pick(session, parent, selected_id=None):
        seen["selected"] = selected_id
        return services.parts.get(catalog["board"])

    monkeypatch.setattr(part_picker, "pick_part", fake_pick)
    dialog = SpecLineDialog(Session(services, designer))
    assert dialog.pick_btn.text() == "Каталог..."
    dialog.pick_btn.click()
    assert seen["selected"] is None  # новий рядок: нічого не вибрано
    assert dialog.name_combo.currentText() == "Плата Arduino"
    assert dialog.values()["part_id"] == catalog["board"]

    dialog.pick_btn.click()  # повторно вікно відкривається з поточною позицією
    assert seen["selected"] == catalog["board"]


def test_spec_line_pick_cancel_keeps_name(qapp, services, designer, catalog, monkeypatch):
    monkeypatch.setattr(part_picker, "pick_part", lambda *a, **k: None)
    dialog = SpecLineDialog(Session(services, designer))
    dialog.select_part(catalog["nut"])
    dialog.pick_btn.click()
    assert dialog.values()["part_id"] == catalog["nut"]


def test_spec_line_pick_reloads_newly_approved(qapp, services, admin, designer, catalog,
                                               monkeypatch):
    """Позиція, схвалена вже після відкриття діалогу, теж ставиться в поле."""
    dialog = SpecLineDialog(Session(services, designer))
    late = services.parts.propose(admin, name="Роз'єм XT60").id
    monkeypatch.setattr(part_picker, "pick_part",
                        lambda *a, **k: services.parts.get(late))
    dialog.pick_btn.click()
    assert dialog.values()["part_id"] == late
    assert dialog.name_combo.currentText() == "Роз'єм XT60"
