"""Вікно вибору позиції відкривається в групі минулого вибору (29.12.2026):
Session.picker_group, ключ picker_group у toolspec.json (config.py)."""

import json

import pytest

pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication  # noqa: E402

from toolspec.config import load_config, save_picker_group, save_theme  # noqa: E402
from toolspec.ui.common import Session  # noqa: E402
from toolspec.ui.part_groups_panel import ALL_GROUPS, NO_GROUP  # noqa: E402
from toolspec.ui.part_picker import PartPickerDialog  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def catalog(services, admin):
    """«Кріплення» з підгрупою «Гвинти», «Електроніка» і позиція без групи."""
    groups, parts = services.part_groups, services.parts
    fasteners = groups.create(admin, "Кріплення", None)
    screws = groups.create(admin, "Гвинти", fasteners)
    electronics = groups.create(admin, "Електроніка", None)
    return {
        "fasteners": fasteners, "screws": screws, "electronics": electronics,
        "screw": parts.propose(admin, name="Гвинт М3", group_id=screws).id,
        "nut": parts.propose(admin, name="Гайка М3", group_id=fasteners).id,
        "board": parts.propose(admin, name="Плата Arduino", group_id=electronics).id,
        "loose": parts.propose(admin, name="Стяжка").id,
    }


def test_first_open_shows_all(qapp, services, designer, catalog):
    dialog = PartPickerDialog(Session(services, designer))
    assert dialog.groups_panel.current_value() == ALL_GROUPS
    assert len(dialog.visible_names()) == 4


def test_next_open_uses_group_of_last_choice(qapp, services, designer, catalog):
    saved = []
    session = Session(services, designer, on_picker_group=saved.append)
    dialog = PartPickerDialog(session)
    dialog.groups_panel.select(catalog["fasteners"])
    dialog.accept()
    assert saved == [catalog["fasteners"]]
    again = PartPickerDialog(session)
    assert again.groups_panel.current_value() == catalog["fasteners"]
    assert again.visible_names() == ["Гайка М3", "Гвинт М3"]


@pytest.mark.parametrize("value", [ALL_GROUPS, NO_GROUP])
def test_service_items_are_remembered(qapp, services, designer, catalog, value):
    session = Session(services, designer, picker_group=catalog["screws"])
    dialog = PartPickerDialog(session)
    dialog.groups_panel.select(value)
    dialog.accept()
    assert PartPickerDialog(session).groups_panel.current_value() == value


def test_cancel_and_empty_accept_do_not_remember(qapp, services, admin, designer, catalog):
    empty = services.part_groups.create(admin, "Порожня", None)
    session = Session(services, designer, picker_group=catalog["screws"])
    dialog = PartPickerDialog(session)
    dialog.groups_panel.select(catalog["electronics"])
    dialog.reject()
    assert session.picker_group == catalog["screws"]
    dialog = PartPickerDialog(session)
    dialog.groups_panel.select(empty)
    dialog.accept()  # вибирати нічого
    assert session.picker_group == catalog["screws"]


def test_deleted_group_falls_back_to_all(qapp, services, admin, designer, catalog):
    gone = services.part_groups.create(admin, "Тимчасова", None)
    services.part_groups.delete(admin, gone)
    dialog = PartPickerDialog(Session(services, designer, picker_group=gone))
    assert dialog.groups_panel.current_value() == ALL_GROUPS
    assert len(dialog.visible_names()) == 4


@pytest.mark.parametrize("part, expected", [
    ("screw", "fasteners"),    # видна в запам'ятованій групі через підгрупу
    ("board", "electronics"),  # інша група: відкривається група позиції
    ("loose", None),           # позиція без групи
])
def test_part_of_line_stays_visible(qapp, services, designer, catalog, part, expected):
    session = Session(services, designer, picker_group=catalog["fasteners"])
    dialog = PartPickerDialog(session, selected_id=catalog[part])
    assert dialog.selected_part().id == catalog[part]
    assert dialog.groups_panel.current_value() == (
        catalog[expected] if expected else NO_GROUP)


def test_save_failure_does_not_block_choice(qapp, services, designer, catalog):
    def broken(_group):
        raise OSError("диск лише для читання")

    session = Session(services, designer, on_picker_group=broken)
    dialog = PartPickerDialog(session)
    dialog.groups_panel.select(catalog["electronics"])
    dialog.accept()
    assert dialog.result() == 1
    assert session.picker_group == catalog["electronics"]


def test_group_in_config(tmp_path):
    assert load_config(tmp_path).picker_group is None
    save_picker_group(tmp_path, 7)
    save_theme(tmp_path, "dark")  # інший ключ групу не стирає
    assert load_config(tmp_path).picker_group == 7


def test_broken_group_in_config_is_ignored(tmp_path):
    (tmp_path / "toolspec.json").write_text(
        json.dumps({"picker_group": "щось"}), encoding="utf-8")
    assert load_config(tmp_path).picker_group is None
