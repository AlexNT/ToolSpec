"""Копіювання рядків специфікації (контекстне меню) і унікальність назв номенклатури (v16)."""

import pytest

from toolspec.db import open_database
from toolspec.db.schema import SCHEMA_VERSION
from toolspec.models import PART_APPROVED, PART_PENDING, part_name_key
from toolspec.services.exchange_rate import UsdRate
from toolspec.services.guards import CatalogError
from toolspec.services.permissions import AccessDenied


def _item_rev(services, user, designation="ОС-1"):
    item = services.catalog.create_item(user, designation, "Стенд")
    return item, services.catalog.current_revision(item.id)


# ---- сервіс: copy_fields і paste_lines ----

def test_paste_lines_copies_fields_in_order(services, designer, part):
    _, src = _item_rev(services, designer, "ОС-1")
    _, dst = _item_rev(services, designer, "ОС-2")
    services.spec.add_line(designer, dst.id, part_id=part("Шайба"))  # уже є рядок
    services.spec.add_line(designer, src.id, part_id=part("Гвинт"), quantity=6, unit="шт",
                           price_usd_e4=354, url="https://example.com/m3",
                           note="нерж.", to_accounting=False)
    # Старий гривневий рядок: лишається гривневим, без курсу.
    services.spec.add_line(designer, src.id, part_id=part("Гайка"), quantity=2.5,
                           unit_price_cents=135)
    lines = [services.spec.copy_fields(line) for line in services.spec.list_lines(src.id)]

    added, skipped = services.spec.paste_lines(designer, dst.id, lines)
    assert (added, skipped) == (2, [])
    result = services.spec.list_lines(dst.id)
    assert [(l.position, l.name) for l in result] == [(1, "Шайба"), (2, "Гвинт"), (3, "Гайка")]
    screw, nut = result[1], result[2]
    assert (screw.quantity, screw.unit_price_usd_e4, screw.url, screw.note,
            screw.to_accounting, screw.part_id) == (6, 354, "https://example.com/m3",
                                                    "нерж.", False, part("Гвинт"))
    assert nut.unit_price_usd_e4 is None and nut.unit_price_cents == 135 and nut.quantity == 2.5
    # Джерело не змінилось.
    assert len(services.spec.list_lines(src.id)) == 2


def test_paste_into_same_item_appends(services, designer, part):
    _, rev = _item_rev(services, designer)
    services.spec.add_line(designer, rev.id, part_id=part("Гвинт"), quantity=3)
    lines = [services.spec.copy_fields(l) for l in services.spec.list_lines(rev.id)]
    assert services.spec.paste_lines(designer, rev.id, lines) == (1, [])
    assert [l.quantity for l in services.spec.list_lines(rev.id)] == [3, 3]


def test_paste_skips_lines_without_approved_part(services, admin, designer, part):
    _, src = _item_rev(services, admin, "ОС-1")
    _, dst = _item_rev(services, admin, "ОС-2")
    services.spec.add_line(admin, src.id, part_id=part("Гвинт"))
    lines = [services.spec.copy_fields(l) for l in services.spec.list_lines(src.id)]
    pending = services.parts.propose(designer, name="Гайка нова")
    lines.append({"part_id": pending.id, "name": "Гайка нова", "quantity": 1})
    lines.append({"part_id": None, "name": "Стара назва", "quantity": 1})
    lines.append({"part_id": 99999, "name": "Видалена", "quantity": 1})
    added, skipped = services.spec.paste_lines(admin, dst.id, lines)
    assert added == 1 and skipped == ["Гайка нова", "Стара назва", "Видалена"]


def test_paste_requires_edit_rights(services, admin, designer, viewer, part):
    item, rev = _item_rev(services, designer)
    services.spec.add_line(designer, rev.id, part_id=part("Гвинт"))
    lines = [services.spec.copy_fields(l) for l in services.spec.list_lines(rev.id)]
    with pytest.raises(AccessDenied):
        services.spec.paste_lines(viewer, rev.id, lines)
    services.catalog.set_edit_locked(admin, item.id, True)
    with pytest.raises((AccessDenied, CatalogError)):
        services.spec.paste_lines(designer, rev.id, lines)
    assert len(services.spec.list_lines(rev.id)) == 1


def test_paste_is_all_or_nothing(services, designer, part):
    _, rev = _item_rev(services, designer)
    good = {"part_id": part("Гвинт"), "name": "Гвинт", "quantity": 1}
    bad = {"part_id": part("Гайка"), "name": "Гайка", "quantity": 0}
    with pytest.raises(CatalogError, match="Кількість"):
        services.spec.paste_lines(designer, rev.id, [good, bad])
    assert services.spec.list_lines(rev.id) == []


# ---- унікальність назв номенклатури (v16) ----

def test_part_name_key_ignores_case_and_spaces():
    assert part_name_key("  Гвинт   М3x20 ") == part_name_key("гвинт м3X20")
    assert part_name_key("Гвинт М3") != part_name_key("Гвинт М4")


def test_service_rejects_duplicate_names(services, admin, designer):
    first = services.parts.propose(admin, name="Гвинт М3x20 DIN 912")
    for name in ("гвинт м3x20 din 912", "  Гвинт  М3x20   DIN 912 "):
        with pytest.raises(CatalogError, match="уже є"):
            services.parts.propose(designer, name=name)
    other = services.parts.propose(admin, name="Гвинт М3x16 DIN 912")
    with pytest.raises(CatalogError, match="уже є"):
        services.parts.update(admin, other.id, name="ГВИНТ М3X20 DIN 912")
    # Своя назва з іншим регістром дозволена (виправлення регістру).
    services.parts.update(admin, first.id, name="Гвинт М3х20 DIN 912".upper())


def test_database_index_rejects_duplicate_key(services):
    """Навіть повз сервіс база не прийме другу таку саму назву."""
    from toolspec.db.database import is_unique_violation
    services.repos.parts.add(PART_APPROVED, None, name="Гвинт М3")
    with pytest.raises(Exception) as caught, services.repos.db.transaction():
        services.repos.parts.add(PART_PENDING, None, name="гвинт  м3")
    assert is_unique_violation(caught.value)
    assert [p.name for p in services.repos.parts.list()] == ["Гвинт М3"]


def test_race_converted_to_catalog_error(services, admin, monkeypatch):
    """Якщо дубль з'явився між перевіркою і записом, людина бачить звичайне повідомлення."""
    services.repos.parts.add(PART_APPROVED, None, name="Гайка М3")
    monkeypatch.setattr(services.repos.parts, "find_by_key", lambda key: None)
    with pytest.raises(CatalogError, match="уже є"):
        services.parts.propose(admin, name="ГАЙКА М3")
    assert len(services.repos.parts.list()) == 1


def test_migration_v16_renames_duplicates(tmp_path):
    """Стара база v15 з дублями: нічого не видалено, дублі перейменовано разом з рядками."""
    url = f"sqlite:///{(tmp_path / 'v15.db').as_posix()}"
    repos = open_database(url)
    db = repos.db
    db.execute("DROP INDEX ux_parts_name_key")
    db.execute("ALTER TABLE catalog_parts DROP COLUMN name_key")
    db.execute("UPDATE schema_info SET version = 15")
    for name in ("Гвинт", "гвинт", "Гайка", "ГВИНТ ", "Гвинт (дубль 2)"):
        db.execute("INSERT INTO catalog_parts (name) VALUES (?)", (name,))
    # Ревізія для рядка не потрібна: перевірку зовнішніх ключів вимкнено,
    # тест дивиться лише, чи назва рядка пішла за назвою позиції.
    db.execute("PRAGMA foreign_keys = OFF")
    rev = 77
    db.execute("INSERT INTO spec_lines (revision_id, position, name, part_id)"
               " VALUES (?, 1, 'гвинт', 2)", (rev,))
    db.close()

    repos = open_database(url)
    assert repos.db.query_one("SELECT version FROM schema_info")["version"] == SCHEMA_VERSION
    names = {p.id: p.name for p in repos.parts.list()}
    assert names == {1: "Гвинт", 2: "гвинт (дубль 3)", 3: "Гайка",
                     4: "ГВИНТ (дубль 4)", 5: "Гвинт (дубль 2)"}
    keys = [r["name_key"] for r in repos.db.query_all("SELECT name_key FROM catalog_parts")]
    assert len(set(keys)) == 5 and "" not in keys
    assert repos.spec.list_lines(rev)[0].name == "гвинт (дубль 3)"
    repos.db.close()


# ---- інтерфейс: контекстне меню таблиці специфікації ----

@pytest.fixture(scope="module")
def qapp():
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


def _tab(services, user, rev_id, editable=True):
    from toolspec.ui.common import Session
    from toolspec.ui.spec_tab import SpecTab
    tab = SpecTab(Session(services, user))
    tab.show_revision(rev_id, editable)
    return tab


def test_context_menu_copy_and_paste(qapp, services, designer, part, monkeypatch):
    from PySide6.QtCore import QItemSelectionModel
    from PySide6.QtWidgets import QApplication, QMessageBox
    from toolspec.ui.spec_clipboard import MIME_TYPE, clipboard_lines
    shown = []
    monkeypatch.setattr(QMessageBox, "information", lambda *a, **k: shown.append(a[2]))
    services.rates.set(UsdRate(41.0, "18.12.2026"))
    _, src = _item_rev(services, designer, "ОС-1")
    _, dst = _item_rev(services, designer, "ОС-2")
    for name, qty in (("Гвинт М3x20", 6), ("Гвинт М3x16", 2), ("Гвинт М3x12", 2)):
        services.spec.add_line(designer, src.id, part_id=part(name), quantity=qty,
                               price_usd_e4=354)
    QApplication.clipboard().clear()

    tab = _tab(services, designer, src.id)
    actions = tab.copy_actions
    assert actions.update_actions() == 0
    assert not actions.copy_selected.isEnabled()
    assert not hasattr(actions, "copy_all")  # «Копіювати всі рядки» прибрано 18.12.2026
    assert not actions.paste.isEnabled()

    # Вибрано рядки 1 і 3: копіюються вони, у порядку таблиці.
    sel = tab.table.selectionModel()
    flags = QItemSelectionModel.SelectionFlag.Select | QItemSelectionModel.SelectionFlag.Rows
    sel.select(tab.table.model().index(2, 0), flags)
    sel.select(tab.table.model().index(0, 0), flags)
    actions.update_actions()
    assert actions.copy_selected.isEnabled()
    assert not actions.copy_row.isEnabled()  # діалог копії лише для одного рядка
    assert actions.copy() == 2
    mime = QApplication.clipboard().mimeData()
    assert mime.hasFormat(MIME_TYPE)
    text = mime.text().splitlines()
    assert text[0].startswith("Назва\tК-сть") and text[1].startswith("Гвинт М3x20\t6")
    assert [l["name"] for l in clipboard_lines()] == ["Гвинт М3x20", "Гвинт М3x12"]

    target = _tab(services, designer, dst.id)
    assert target.copy_actions.update_actions() == 2
    assert target.copy_actions.paste.isEnabled()
    assert target.copy_actions.paste.text() == "Вставити рядки (2)"
    changed = []
    target.changed.connect(lambda: changed.append(True))
    assert target.copy_actions.paste_lines() == 2
    assert changed and target.table.rowCount() == 2 and not shown


def test_paste_disabled_without_rights(qapp, services, admin, viewer, part):
    from PySide6.QtWidgets import QApplication
    _, rev = _item_rev(services, admin)
    services.spec.add_line(admin, rev.id, part_id=part("Гвинт"))
    tab = _tab(services, viewer, rev.id, editable=False)
    tab.table.selectRow(0)
    assert tab.copy_actions.copy() == 1  # копіювати може й перегляд
    tab.copy_actions.update_actions()
    assert not tab.copy_actions.paste.isEnabled()
    assert tab.copy_actions.paste_lines() == 0
    assert len(services.spec.list_lines(rev.id)) == 1
    QApplication.clipboard().clear()


def test_foreign_clipboard_is_ignored(qapp):
    from PySide6.QtCore import QMimeData
    from toolspec.ui.spec_clipboard import MIME_TYPE, lines_from_mime
    mime = QMimeData()
    mime.setText("просто текст")
    assert lines_from_mime(mime) == []
    mime.setData(MIME_TYPE, b"{not json")
    assert lines_from_mime(mime) == []
    assert lines_from_mime(None) == []


def test_keyboard_shortcuts_in_table(qapp, services, designer, part):
    """Ctrl+C у таблиці кладе в буфер наші рядки, а не текст однієї клітинки."""
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication
    from toolspec.ui.spec_clipboard import clipboard_lines
    _, rev = _item_rev(services, designer)
    services.spec.add_line(designer, rev.id, part_id=part("Гвинт"))
    services.spec.add_line(designer, rev.id, part_id=part("Гайка"))
    QApplication.clipboard().clear()
    tab = _tab(services, designer, rev.id)
    tab.show()
    tab.table.setFocus()
    # Через selectionModel, а не selectRow: selectRow враховує стан
    # модифікаторів клавіатури, що лишається від попередніх тестів.
    from PySide6.QtCore import QItemSelectionModel
    tab.table.selectionModel().select(
        tab.table.model().index(1, 0),
        QItemSelectionModel.SelectionFlag.ClearAndSelect | QItemSelectionModel.SelectionFlag.Rows)
    QTest.keyClick(tab.table, Qt.Key.Key_C, Qt.KeyboardModifier.ControlModifier)
    assert [l["name"] for l in clipboard_lines()] == ["Гайка"]
    QTest.keyClick(tab.table, Qt.Key.Key_V, Qt.KeyboardModifier.ControlModifier)
    assert tab.table.rowCount() == 3
    tab.close()
    QApplication.clipboard().clear()


def test_mouse_selected_row_is_copied(qapp, services, designer, part):
    """Регресія 18.12.2026: клік мишею по рядку, «Копіювати позицію», а буфер порожній.

    Колонка «Позначення» схована, QTableView не виділяє її при кліку, і
    selectedRows() повертав порожньо. Тепер рядок береться з selectedIndexes.
    Після копіювання рядок стану головного вікна каже, скільки скопійовано.
    """
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication, QMainWindow
    from toolspec.ui.spec_clipboard import clipboard_lines
    _, rev = _item_rev(services, designer)
    for name in ("Гвинт М3x20", "Гвинт М3x16", "Гвинт М3x12"):
        services.spec.add_line(designer, rev.id, part_id=part(name))
    QApplication.clipboard().clear()
    window = QMainWindow()
    tab = _tab(services, designer, rev.id)
    window.setCentralWidget(tab)
    window.show()
    from toolspec.ui.spec_tab import _DESIGNATION_COL, _NAME_COL
    assert tab.table.isColumnHidden(_DESIGNATION_COL)  # «Позначення» схована, як у Oleksii
    rect = tab.table.visualRect(tab.table.model().index(1, _NAME_COL))
    QTest.mouseClick(tab.table.viewport(), Qt.MouseButton.LeftButton,
                     Qt.KeyboardModifier.NoModifier, rect.center())
    # Права кнопка по іншому рядку перевибирає його, як перед контекстним меню.
    rect = tab.table.visualRect(tab.table.model().index(2, _NAME_COL))
    QTest.mouseClick(tab.table.viewport(), Qt.MouseButton.RightButton,
                     Qt.KeyboardModifier.NoModifier, rect.center())
    actions = tab.copy_actions
    actions.update_actions()
    assert actions.copy_selected.isEnabled()
    actions.copy_selected.trigger()
    assert [l["name"] for l in clipboard_lines()] == ["Гвинт М3x12"]
    assert window.statusBar().currentMessage() == "Скопійовано рядків специфікації: 1"
    assert actions.update_actions() == 1
    assert actions.paste.text() == "Вставити рядки (1)"
    window.close()
    QApplication.clipboard().clear()


# ---- «Копіювати позицію...»: діалог рядка, заповнений даними вибраного (28.12.2026) ----

def _fake_dialog(monkeypatch, change=None, accept=True):
    """Підміняє exec діалогу рядка: без дисплея модальне вікно зависло б.

    Записує, з чим діалог відкрився; change(dialog) править поля перед «Зберегти».
    """
    from toolspec.ui.spec_line_dialog import SpecLineDialog
    seen = {}

    def fake_exec(dialog):
        seen.update(dialog.values(), title=dialog.windowTitle(),
                    name=dialog.name_combo.currentText())
        if change is not None:
            change(dialog)
        return accept

    monkeypatch.setattr(SpecLineDialog, "exec", fake_exec)
    return seen


def test_copy_position_opens_prefilled_line_dialog(qapp, services, designer, part, monkeypatch):
    services.rates.set(UsdRate(41.0, "18.12.2026"))
    _, rev = _item_rev(services, designer)
    services.spec.add_line(designer, rev.id, part_id=part("Гвинт М6х40"), quantity=2,
                           price_usd_e4=1078, url="https://example.com/m6", note="нерж.",
                           to_accounting=False)
    services.spec.add_line(designer, rev.id, part_id=part("Шуруп"))
    parts_before = len(services.parts.list_all())

    def change(dialog):
        dialog.quantity_spin.setValue(5)
        dialog.note_edit.setText("цинк")

    seen = _fake_dialog(monkeypatch, change)
    tab = _tab(services, designer, rev.id)
    changed = []
    tab.changed.connect(lambda: changed.append(True))
    tab.table.selectRow(0)
    tab.copy_actions.update_actions()
    assert tab.copy_actions.copy_row.isEnabled()
    source = services.spec.list_lines(rev.id)[0]
    tab.copy_actions.copy_row.trigger()

    assert seen["name"] == "Гвинт М6х40" and seen["title"] == "Копія рядка специфікації"
    assert (seen["quantity"], seen["price_usd_e4"], seen["url"], seen["note"],
            seen["to_accounting"]) == (2, 1078, "https://example.com/m6", "нерж.", False)
    lines = services.spec.list_lines(rev.id)
    assert [l.name for l in lines] == ["Гвинт М6х40", "Шуруп", "Гвинт М6х40"]
    new = lines[2]
    assert (new.quantity, new.unit_price_usd_e4, new.url, new.note, new.to_accounting) == (
        5, 1078, "https://example.com/m6", "цинк", False)
    assert lines[0] == source  # вихідний рядок не змінився
    assert len(services.parts.list_all()) == parts_before  # номенклатуру не чіпали
    assert changed and tab.table.rowCount() == 3 and tab.table.currentRow() == 2


def test_copy_position_cancel(qapp, services, designer, part, monkeypatch):
    _, rev = _item_rev(services, designer)
    services.spec.add_line(designer, rev.id, part_id=part("Гайка М3"))
    tab = _tab(services, designer, rev.id)
    tab.table.selectRow(0)
    _fake_dialog(monkeypatch, accept=False)
    assert tab.copy_actions.copy_line() is None
    assert len(services.spec.list_lines(rev.id)) == 1


def test_copy_position_disabled_without_rights(qapp, services, admin, designer, viewer, part,
                                               monkeypatch):
    """«Перегляд» і закритий виріб: пункт вимкнений, сервіс теж відмовляє."""
    item, rev = _item_rev(services, designer)
    line_id = services.spec.add_line(designer, rev.id, part_id=part("Гвинт"))
    services.catalog.set_edit_locked(admin, item.id, True)
    _fake_dialog(monkeypatch)
    for user in (viewer, designer):
        tab = _tab(services, user, rev.id, editable=False)
        tab.table.selectRow(0)
        tab.copy_actions.update_actions()
        assert not tab.copy_actions.copy_row.isEnabled()
        assert tab.copy_actions.copy_line() is None
        with pytest.raises((AccessDenied, CatalogError)):
            services.spec.copy_line(user, line_id, part_id=part("Гвинт"), quantity=1)
    assert len(services.spec.list_lines(rev.id)) == 1


def test_copy_position_keeps_legacy_uah_price(qapp, services, designer, part, monkeypatch):
    """Стара гривнева ціна в діалозі не передається, але в копії не губиться."""
    _, rev = _item_rev(services, designer)
    services.spec.add_line(designer, rev.id, part_id=part("Гайка"), unit_price_cents=135)
    _fake_dialog(monkeypatch)
    tab = _tab(services, designer, rev.id)
    tab.table.selectRow(0)
    assert tab.copy_actions.copy_line()
    new = services.spec.list_lines(rev.id)[1]
    assert new.unit_price_usd_e4 is None and new.unit_price_cents == 135


def test_copy_position_outside_catalog_needs_part(qapp, services, designer, part, monkeypatch):
    """Рядок без позиції: діалог копії не закривається, поки її не вибрано."""
    from PySide6.QtWidgets import QMessageBox
    from toolspec.ui.common import Session
    from toolspec.ui.spec_line_dialog import SpecLineDialog
    warnings = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *a, **k: warnings.append(a[2]))
    part_id = part("Гвинт")
    _, rev = _item_rev(services, designer)
    line_id = services.repos.spec.add_line(rev.id, name="Старий дріт", unit="бухта")
    dialog = SpecLineDialog(Session(services, designer), services.spec.get_line(line_id),
                            copy=True)
    assert dialog.name_combo.currentText() == "Старий дріт"
    dialog.accept()
    assert warnings and "Старий дріт" in warnings[0] and not dialog.result()
    dialog.select_part(part_id)
    dialog.accept()
    assert dialog.result() and dialog.values()["part_id"] == part_id


def test_copy_line_manual_print_only_for_same_part(services, designer, part):
    """Ручний друк з v17 діалог не показує: копія тієї самої позиції його лишає,
    а з іншою позицією він не переходить."""
    _, rev = _item_rev(services, designer)
    line_id = services.spec.add_line(designer, rev.id, part_id=part("Корпус"),
                                     manufacture="print3d", print_weight_mg=12500,
                                     print_material="PETG")
    services.spec.copy_line(designer, line_id, part_id=part("Корпус"), quantity=1)
    services.spec.copy_line(designer, line_id, part_id=part("Гвинт"), quantity=1)
    _, same, other = services.spec.list_lines(rev.id)
    assert (same.manufacture, same.is_printed, same.print_weight_mg, same.print_material) == (
        "print3d", True, 12500, "PETG")
    assert (other.manufacture, other.print_weight_mg) == ("", 0)
