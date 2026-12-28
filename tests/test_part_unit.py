"""Одиниця виміру позиції номенклатури (прохання Oleksii 28.12.2026).

Поле «Одиниця виміру» у формі позиції, підстановка в рядок специфікації,
коли позицію вибирають (у самому рядку поле лише для читання), і
незмінність уже збережених рядків.
"""

import pytest

pytest.importorskip("PySide6")

from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QMessageBox  # noqa: E402

from toolspec.models import MAX_UNIT  # noqa: E402
from toolspec.services.guards import CatalogError  # noqa: E402
from toolspec.ui.common import Session  # noqa: E402
from toolspec.ui.parts_dialog import PartEditDialog, PartsDialog, copy_part  # noqa: E402
from toolspec.ui.spec_line_dialog import SpecLineDialog  # noqa: E402
from toolspec.ui.spec_tab import SpecTab  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def _fake_exec(monkeypatch, **texts):
    """Форма позиції «підтверджується» без показу; texts: name і unit для полів."""
    seen = {}

    def fake_exec(dialog):
        seen["unit"] = dialog.unit_combo.currentText()
        if "name" in texts:
            dialog.name_edit.setText(texts["name"])
        if "unit" in texts:
            dialog.unit_combo.setCurrentText(texts["unit"])
        return True

    monkeypatch.setattr(PartEditDialog, "exec", fake_exec)
    return seen


def _revision(services, user):
    item = services.catalog.create_item(user, "ОС-1", "Стенд")
    return services.catalog.current_revision(item.id)


def test_service_normalizes_unit(services, admin):
    assert services.parts.propose(admin, name="Кабель", unit="  пог.  м ").unit == "пог. м"
    assert services.parts.propose(admin, name="Гвинт", unit="  ").unit == "шт"
    assert services.parts.propose(admin, name="Клей", unit="я" * MAX_UNIT).unit == "я" * MAX_UNIT


def test_service_rejects_long_unit(services, admin):
    with pytest.raises(CatalogError, match="Одиниця виміру"):
        services.parts.propose(admin, name="Кабель", unit="я" * (MAX_UNIT + 1))
    assert services.parts.list_all() == []


def test_form_default_and_custom_unit(qapp, services, admin):
    dialog = PartEditDialog(name="Кабель")
    assert dialog.values()["unit"] == "шт"
    dialog.unit_combo.setCurrentText("бухта")  # своєї одиниці в списку немає
    assert dialog.values()["unit"] == "бухта"
    part = services.parts.propose(admin, **dialog.values())
    assert PartEditDialog(part).unit_combo.currentText() == "бухта"


def test_edit_part_keeps_saved_lines(qapp, services, admin, monkeypatch):
    """Нова одиниця йде в позицію, а збережений рядок лишається у своїй."""
    part = services.parts.propose(admin, name="Кабель")
    rev = _revision(services, admin)
    line_id = services.spec.add_line(admin, rev.id, part_id=part.id, quantity=2, unit="шт")
    window = PartsDialog(Session(services, admin))
    window.table.selectRow(0)
    seen = _fake_exec(monkeypatch, unit="м")
    window._edit()
    assert seen["unit"] == "шт"
    assert services.parts.get(part.id).unit == "м"
    line = services.spec.get_line(line_id)
    assert line.unit == "шт"
    # Відкриття старого рядка саме по собі одиницю теж не міняє, лише підказує.
    dialog = SpecLineDialog(Session(services, admin), line)
    assert dialog.values()["unit"] == "шт"
    assert not dialog.unit_hint.isHidden() and "«м»" in dialog.unit_hint.text()
    # Повторний вибір тієї самої позиції бере її одиницю.
    dialog.select_part(part.id)
    assert dialog.values()["unit"] == "м" and dialog.unit_hint.isHidden()


def test_choosing_part_fills_unit(qapp, services, admin):
    cable = services.parts.propose(admin, name="Кабель", unit="м")
    screw = services.parts.propose(admin, name="Гвинт")
    dialog = SpecLineDialog(Session(services, admin))
    dialog.select_part(cable.id)
    assert dialog.values()["unit"] == "м"
    dialog.select_part(screw.id)
    assert dialog.values()["unit"] == "шт"
    # Назву набрано руками, пункт списку не вибрано: одиниця все одно з позиції.
    dialog.name_combo.setEditText("кабель")
    assert dialog.values()["unit"] == "м"


def test_unit_is_read_only(qapp, services, admin):
    """Одиницю рядка не вписати з клавіатури (прохання Oleksii 28.12.2026)."""
    part = services.parts.propose(admin, name="Кабель", unit="м")
    dialog = SpecLineDialog(Session(services, admin))
    dialog.select_part(part.id)
    # Латиницею: keyClicks з кирилицею аварійно завершує процес (PySide6 6.12).
    QTest.keyClicks(dialog.unit_edit, "cm")
    assert dialog.unit_edit.isReadOnly() and dialog.values()["unit"] == "м"


def test_line_outside_catalog_keeps_unit(qapp, services, admin):
    part = services.parts.propose(admin, name="Кабель", unit="м")
    rev = _revision(services, admin)
    line_id = services.repos.spec.add_line(rev.id, name="Старий дріт", unit="бухта")
    dialog = SpecLineDialog(Session(services, admin), services.spec.get_line(line_id))
    assert dialog.values()["unit"] == "бухта" and dialog.unit_hint.isHidden()
    dialog.select_part(part.id)
    assert dialog.values()["unit"] == "м"
    dialog.name_combo.setCurrentIndex(0)  # назад до старої назви
    assert dialog.values()["unit"] == "бухта"


def test_copy_part_shows_source_unit(qapp, services, admin, monkeypatch):
    source = services.parts.propose(admin, name="Кабель", unit="м")
    seen = _fake_exec(monkeypatch)
    new = copy_part(Session(services, admin), None, source)
    assert seen["unit"] == "м" and new.unit == "м"


def test_copy_line_unit(qapp, services, admin, monkeypatch):
    """Копія рядка лишає його одиницю, бо кількість введена саме в ній;
    інша позиція дає свою."""
    monkeypatch.setattr(QMessageBox, "warning", lambda *a, **k: pytest.fail(a[2]))
    cable = services.parts.propose(admin, name="Кабель", unit="м")
    clamp = services.parts.propose(admin, name="Хомут", unit="уп")
    rev = _revision(services, admin)
    services.spec.add_line(admin, rev.id, part_id=cable.id, quantity=150, unit="см")
    tab = SpecTab(Session(services, admin))
    tab.show_revision(rev.id, True)
    tab.table.selectRow(0)
    monkeypatch.setattr(SpecLineDialog, "exec", lambda dialog: True)
    assert tab.copy_actions.copy_line()
    monkeypatch.setattr(SpecLineDialog, "exec",
                        lambda dialog: dialog.select_part(clamp.id) or True)
    assert tab.copy_actions.copy_line()
    assert [l.unit for l in services.spec.list_lines(rev.id)] == ["см", "см", "уп"]
