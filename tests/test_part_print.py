"""КТ і друкована деталь у позиції номенклатури (v18, прохання Oleksii 21.12.2026).

Позиція отримала поле «КТ» (внутрішній номер) і ті самі поля друку, що
рядок специфікації (v17): галочку, вагу, пластик і модель STL/STEP з
мініатюрою. Рядок, де вибрали друковану позицію, переймає її значення і
посилається на ті самі файли моделі.
"""

from pathlib import Path

import pytest

from toolspec.db.schema import SCHEMA_VERSION
from toolspec.services.guards import CatalogError
from toolspec.services.media_limits import MediaError
from toolspec.services.parts_service import PARTS_PHOTO_DIR
from toolspec.services.permissions import AccessDenied

DATA = Path(__file__).parent / "data"
STEP = (DATA / "plate.step").read_bytes()


def test_schema_version():
    # v19 (ціна за грам) лише додала колонку, усе з v18 лишилось; див. test_print_price.py.
    assert SCHEMA_VERSION >= 18


# ---- сервіс ----

def test_kt_and_print_fields_saved(services, admin):
    part = services.parts.propose(admin, name="Кронштейн", kt="  КТ-0012  ",
                                  is_printed=True, print_weight_mg=7500,
                                  print_material=" PETG ")
    assert part.kt == "КТ-0012"
    assert (part.is_printed, part.print_weight_mg, part.print_summary) == (
        True, 7500, "PETG, 7,5 г")
    plain = services.parts.propose(admin, name="Гвинт")
    assert (plain.kt, plain.is_printed, plain.print_summary) == ("", False, "")


@pytest.mark.parametrize("fields, message", [
    ({"kt": "1" * 61}, "КТ довший"),
    ({"is_printed": True, "print_weight_mg": -5}, "від'ємною"),
    ({"is_printed": True, "print_material": "x" * 101}, "100 символів"),
])
def test_bad_fields_rejected(services, admin, fields, message):
    with pytest.raises(CatalogError, match=message):
        services.parts.propose(admin, name="Кронштейн", **fields)


def test_part_model_in_parts_folder(services, admin, tmp_path):
    part = services.parts.propose(admin, name="Кронштейн", is_printed=True)
    services.parts.set_model(admin, part.id, STEP, ".STEP", b"png")
    part = services.parts.get(part.id)
    assert part.model_file_id and part.model_thumb_file_id
    assert services.print_models.model_name(part) == "Кронштейн_1.step"
    path = services.print_models.model_path(part)
    assert path == tmp_path / "store" / PARTS_PHOTO_DIR / "Кронштейн_1.step"
    assert services.print_models.thumb_bytes(part) == b"png"
    # Файл моделі позиції не вважається сиротою.
    assert services.repos.files.delete_orphans() == 0


def test_part_model_refused(services, admin, designer):
    plain = services.parts.propose(admin, name="Гвинт")
    with pytest.raises(CatalogError, match="тип виготовлення"):
        services.parts.set_model(admin, plain.id, STEP, ".step")
    printed = services.parts.propose(admin, name="Кронштейн", is_printed=True)
    with pytest.raises(MediaError):
        services.parts.set_model(admin, printed.id, b"x", ".obj")
    # Схвалену позицію конструктор не править, свою пропозицію може.
    with pytest.raises(AccessDenied):
        services.parts.set_model(designer, printed.id, STEP, ".step")
    own = services.parts.propose(designer, name="Тримач", is_printed=True)
    services.parts.set_model(designer, own.id, STEP, ".step")
    assert services.parts.get(own.id).model_file_id


def test_unchecking_clears_model(services, admin):
    part = services.parts.propose(admin, name="Кронштейн", is_printed=True,
                                  print_weight_mg=1000, print_material="PLA")
    services.parts.set_model(admin, part.id, STEP, ".step", b"png")
    services.parts.update(admin, part.id, is_printed=False, kt="17")
    part = services.parts.get(part.id)
    assert (part.is_printed, part.print_weight_mg, part.print_material) == (False, 0, "")
    assert part.model_file_id is None and part.model_thumb_file_id is None
    assert part.kt == "17"
    assert services.repos.files.count() == 0


def test_copy_takes_print_and_model_but_not_kt(services, admin):
    part = services.parts.propose(admin, name="Кронштейн", kt="5", is_printed=True,
                                  print_weight_mg=2000, print_material="ABS")
    services.parts.set_model(admin, part.id, STEP, ".step", b"png")
    source = services.parts.get(part.id)
    copy = services.parts.copy(admin, part.id)
    assert copy.kt == ""
    assert (copy.is_printed, copy.print_weight_mg, copy.print_material) == (True, 2000, "ABS")
    assert (copy.model_file_id, copy.model_thumb_file_id) == (
        source.model_file_id, source.model_thumb_file_id)


def test_line_takes_print_from_part(services, admin):
    part = services.parts.propose(admin, name="Кронштейн", is_printed=True,
                                  print_weight_mg=3000, print_material="PLA")
    services.parts.set_model(admin, part.id, STEP, ".step", b"png")
    part = services.parts.get(part.id)
    plain = services.parts.propose(admin, name="Гвинт")
    item = services.catalog.create_item(admin, "ОС-1", "Стенд")
    rev = services.catalog.current_revision(item.id)
    line_id = services.spec.add_line(admin, rev.id, part_id=part.id)
    line = services.spec.get_line(line_id)
    assert line.print_summary == "PLA, 3 г"
    assert (line.model_file_id, line.model_thumb_file_id) == (
        part.model_file_id, part.model_thumb_file_id)
    # Позиція прибрала модель, рядок посилання зберіг до наступного збереження.
    services.parts.set_model(admin, part.id, None)
    assert services.print_models.model_bytes(services.spec.get_line(line_id)) == STEP
    services.spec.update_line(admin, line_id, part_id=part.id, quantity=2)
    assert services.spec.get_line(line_id).model_file_id is None
    assert services.repos.files.count() == 0
    # Недрукована позиція друк рядка не чіпає (рядки з v17, позначені вручну).
    own = services.spec.add_line(admin, rev.id, part_id=plain.id, is_printed=True,
                                 print_material="ABS")
    services.spec.update_line(admin, own, part_id=plain.id, quantity=3)
    assert services.spec.get_line(own).print_summary == "ABS"


# ---- вікна ----

@pytest.fixture
def qapp():
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


@pytest.fixture
def no_boxes(monkeypatch, qapp):
    from PySide6.QtWidgets import QMessageBox
    shown = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *a, **k: shown.append(a[2]))
    monkeypatch.setattr(QMessageBox, "information", lambda *a, **k: shown.append(a[2]))
    return shown


def test_part_dialog_with_print_block(qapp, services, admin, no_boxes, monkeypatch):
    from toolspec.ui.common import Session
    from toolspec.ui.parts_dialog import PartEditDialog, PartsDialog

    session = Session(services, admin)

    def fill(dialog):
        labels = [dialog.form.itemAt(i, dialog.form.ItemRole.LabelRole).widget().text()
                  for i in range(dialog.form.rowCount())]
        # «Одиниця виміру» у формі з 28.12.2026 (прохання Oleksii).
        assert labels == ["Назва", "КТ", "Одиниця виміру", "Група", "Фото", "Виготовлення"]
        dialog.name_edit.setText("Кронштейн")
        dialog.kt_edit.setText("КТ-77")
        box = dialog.print_box
        box.manufacture_combo.setCurrentIndex(box.manufacture_combo.findData("print3d"))
        box.weight_spin.setValue(4.5)
        box.material_combo.setEditText("PETG")
        box.load_file(DATA / "plate.step")
        return True

    monkeypatch.setattr(PartEditDialog, "exec", fill)
    window = PartsDialog(session)
    window._add()
    assert no_boxes == []
    [part] = services.parts.list_all()
    assert (part.kt, part.print_summary) == ("КТ-77", "PETG, 4,5 г")
    assert part.model_file_id and part.model_thumb_file_id
    headers = [window.table.horizontalHeaderItem(c).text()
               for c in range(window.table.columnCount())]
    assert window.table.item(0, headers.index("КТ")).text() == "КТ-77"
    assert window.table.item(0, headers.index("Виготовлення")).text() == "3D друк, PETG, 4,5 г"
    # Пошук знаходить позицію і за КТ.
    services.parts.propose(admin, name="Гвинт")
    window._fill()
    window.filter_edit.setText("кт-77")
    assert window.visible_names() == ["Кронштейн"]

    # Правка показує збережену модель і дає зняти галочку.
    window.filter_edit.setText("")
    window.table.selectRow(window.visible_names().index("Кронштейн"))

    def uncheck(dialog):
        assert dialog.print_box.file_label.text() == "Кронштейн_1.step"
        dialog.print_box.manufacture_combo.setCurrentIndex(0)  # «Не виготовляється»
        return True

    monkeypatch.setattr(PartEditDialog, "exec", uncheck)
    window._edit()
    part = services.parts.get(part.id)
    assert not part.is_printed and part.model_file_id is None
