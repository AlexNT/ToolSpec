"""Тип виготовлення замість галочки «Друкована деталь» (v20, прохання Oleksii 24.12.2026).

Типи: не виготовляється, 3D друк, фрезування, точіння, лазерна різка. Вага,
пластик і ціна грама лишаються лише в 3D друку, модель можна прикріпити до
будь-якого типу.
"""

from pathlib import Path

import pytest

from toolspec.db import open_database
from toolspec.db.schema import SCHEMA_VERSION
from toolspec.models import MANUFACTURE_LABELS, CatalogPart
from toolspec.services.guards import CatalogError

DATA = Path(__file__).parent / "data"
STEP = (DATA / "plate.step").read_bytes()


def test_labels_from_request():
    assert list(MANUFACTURE_LABELS.values()) == [
        "Не виготовляється", "3D друк", "Фрезування", "Точіння", "Лазерна різка"]


def test_migration_v20_turns_printed_into_print3d(tmp_path):
    """Позиції й рядки з галочкою v19 стають «3D друк», без галочки лишаються порожніми."""
    url = f"sqlite:///{(tmp_path / 'v19.db').as_posix()}"
    repos = open_database(url)
    repos.db.execute("DROP INDEX IF EXISTS ux_parts_name_key")
    repos.db.execute("ALTER TABLE catalog_parts DROP COLUMN manufacture")
    repos.db.execute("ALTER TABLE spec_lines DROP COLUMN manufacture")
    repos.db.execute("UPDATE schema_info SET version = 19")
    repos.db.execute("INSERT INTO catalog_parts (name, name_key, is_printed, print_weight_mg)"
                     " VALUES ('Кронштейн', 'кронштейн', 1, 5000)")
    repos.db.execute("INSERT INTO catalog_parts (name, name_key) VALUES ('Гвинт', 'гвинт')")
    repos.db.close()
    repos = open_database(url)
    assert repos.db.query_one("SELECT version FROM schema_info")["version"] == SCHEMA_VERSION
    parts = {p.name: p for p in repos.parts.list()}
    assert parts["Кронштейн"].manufacture == "print3d"
    assert parts["Кронштейн"].print_weight_mg == 5000
    assert parts["Гвинт"].manufacture == ""
    repos.db.close()


def test_unknown_type_rejected(services, admin):
    with pytest.raises(CatalogError, match="Невідомий тип"):
        services.parts.propose(admin, name="Вал", manufacture="casting")


def test_milling_keeps_model_but_not_print_fields(services, admin):
    part = services.parts.propose(admin, name="Кронштейн", manufacture="print3d",
                                  print_weight_mg=3000, print_material="PLA",
                                  print_price_g_cents=250)
    services.parts.set_model(admin, part.id, STEP, ".step", b"png")
    services.parts.update(admin, part.id, manufacture="milling")
    part = services.parts.get(part.id)
    assert (part.manufacture, part.is_printed) == ("milling", False)
    assert (part.print_weight_mg, part.print_material, part.print_price_g_cents) == (0, "", 0)
    assert part.model_file_id is not None  # модель лишилась
    assert part.manufacture_summary == "Фрезування"


def test_model_allowed_for_turning(services, admin):
    part = services.parts.propose(admin, name="Вал", manufacture="turning")
    services.parts.set_model(admin, part.id, STEP, ".step")
    assert services.parts.get(part.id).model_file_id is not None


def test_no_manufacture_drops_model(services, admin):
    part = services.parts.propose(admin, name="Пластина", manufacture="laser")
    services.parts.set_model(admin, part.id, STEP, ".step")
    services.parts.update(admin, part.id, manufacture="")
    part = services.parts.get(part.id)
    assert part.manufacture == "" and part.model_file_id is None


def test_spec_line_takes_type_from_part(services, admin):
    part = services.parts.propose(admin, name="Вал", manufacture="turning")
    services.parts.set_model(admin, part.id, STEP, ".step")
    item = services.catalog.create_item(admin, "ОС-1", "Стенд")
    rev = services.catalog.current_revision(item.id)
    line_id = services.spec.add_line(admin, rev.id, part_id=part.id)
    line = services.spec.get_line(line_id)
    assert (line.manufacture, line.is_printed) == ("turning", False)
    assert line.model_file_id == services.parts.get(part.id).model_file_id
    report = services.reports.build(item.id, full=False)
    assert report.lines[0].note == "Виготовлення: Точіння"


def test_summary_for_print():
    part = CatalogPart(1, "Корпус", "part", "шт", 0, "", "", "approved",
                       manufacture="print3d", is_printed=True)
    assert part.manufacture_summary == "3D друк"
    part.print_material = "PETG"
    assert part.manufacture_summary == "3D друк, PETG"


# ---- вікна ----

@pytest.fixture
def qapp():
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


def test_box_shows_print_fields_only_for_print(qapp, services, admin):
    from toolspec.ui.common import Session
    from toolspec.ui.parts_dialog import PartEditDialog

    dialog = PartEditDialog(session=Session(services, admin))
    box = dialog.print_box
    assert box.manufacture() == "" and box.details.isHidden()
    assert box.values() == {"manufacture": ""} and box.model_change() is None

    box.manufacture_combo.setCurrentIndex(box.manufacture_combo.findData("milling"))
    assert not box.details.isHidden()
    assert not box._form.isRowVisible(box.weight_spin)
    assert not box._form.isRowVisible(box.material_combo)
    assert box.values() == {"manufacture": "milling"}
    box.load_file(DATA / "plate.step")
    data, suffix, thumb = box.model_change()
    assert suffix == ".step" and thumb  # модель і мініатюра й без друку

    box.manufacture_combo.setCurrentIndex(box.manufacture_combo.findData("print3d"))
    assert box._form.isRowVisible(box.weight_spin)
    assert box.values()["manufacture"] == "print3d"
