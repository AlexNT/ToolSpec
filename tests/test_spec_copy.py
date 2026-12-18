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
    assert not actions.copy_part.isEnabled()  # вікно нової позиції лише для одного рядка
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


# ---- «Копіювати позицію...»: вікно нової позиції номенклатури ----

def _fake_dialog(monkeypatch, name=None, accept=True):
    """Підміняє exec форми позиції: без дисплея модальне вікно зависло б.

    Записує, з чим форма відкрилась, і за потреби міняє назву перед «OK».
    """
    from toolspec.ui.parts_dialog import PartEditDialog
    seen = {}

    def fake_exec(dialog):
        seen["name"] = dialog.name_edit.text()
        seen["group"] = dialog.group_combo.currentData()
        # Кнопка «Прибрати фото» активна, лише коли форма отримала байти фото.
        seen["has_photo"] = dialog.photo_box.clear_btn.isEnabled()
        seen["title"] = dialog.windowTitle()
        if name is not None:
            dialog.name_edit.setText(name)
        return accept

    monkeypatch.setattr(PartEditDialog, "exec", fake_exec)
    return seen


def test_copy_position_opens_prefilled_part_dialog(qapp, services, admin, photo_file,
                                                   monkeypatch):
    from PySide6.QtWidgets import QMessageBox
    monkeypatch.setattr(QMessageBox, "information", lambda *a, **k: None)
    group = services.part_groups.create(admin, "Кріплення")
    source = services.parts.propose(admin, name="Гвинт М3x10 DIN 912", group_id=group)
    services.parts.set_photo(admin, source.id, photo_file.read_bytes(), ".png")
    _, rev = _item_rev(services, admin)
    services.spec.add_line(admin, rev.id, part_id=source.id, quantity=10, price_usd_e4=305,
                           note="нерж.", url="https://example.com/m3x10")
    services.parts.update(admin, source.id, url="https://example.com/p", unit_price_cents=150)
    seen = _fake_dialog(monkeypatch, name="Гвинт М3x8 DIN 912")

    tab = _tab(services, admin, rev.id)
    tab.table.selectRow(0)
    tab.copy_actions.update_actions()
    assert tab.copy_actions.copy_part.isEnabled()
    new = tab.copy_actions.copy_as_new_part()

    assert seen["name"] == "Гвинт М3x10 DIN 912 (копія)" and seen["group"] == group
    assert seen["has_photo"] and "Гвинт М3x10 DIN 912" in seen["title"]
    assert new.name == "Гвинт М3x8 DIN 912" and new.group_id == group
    assert new.photo_file_id == services.parts.get(source.id).photo_file_id
    # Посилання і ціна не переносяться (уточнення Oleksii 18.12.2026).
    assert (new.url, new.unit_price_cents) == ("", 0)
    # Рядок з новою позицією в кінці: кількість і примітка з вихідного, ціна 0, без посилання.
    lines = services.spec.list_lines(rev.id)
    assert [l.name for l in lines] == ["Гвинт М3x10 DIN 912", "Гвинт М3x8 DIN 912"]
    assert (lines[1].quantity, lines[1].unit_price_usd_e4, lines[1].note, lines[1].url) == (
        10, 0, "нерж.", "")
    assert lines[0].url == "https://example.com/m3x10"  # вихідний рядок не чіпали
    assert tab.table.rowCount() == 2


def test_copy_position_cancel_and_pending(qapp, services, admin, designer, part, monkeypatch):
    from PySide6.QtWidgets import QMessageBox
    infos = []
    monkeypatch.setattr(QMessageBox, "information", lambda *a, **k: infos.append(a[2]))
    item, rev = _item_rev(services, designer)
    services.spec.add_line(designer, rev.id, part_id=part("Гайка М3"))
    tab = _tab(services, designer, rev.id)
    tab.table.selectRow(0)

    _fake_dialog(monkeypatch, accept=False)  # «Скасувати»: нічого не створено
    assert tab.copy_actions.copy_as_new_part() is None
    assert len(services.parts.list_all()) == 1

    # Конструктор: позиція чекає схвалення, у специфікацію її ще не взяти.
    _fake_dialog(monkeypatch, name="Гайка М4")
    new = tab.copy_actions.copy_as_new_part()
    assert new.is_pending and len(services.spec.list_lines(rev.id)) == 1
    assert infos and "схвалення" in infos[-1]


def test_copy_position_disabled_for_viewer(qapp, services, admin, viewer, part):
    _, rev = _item_rev(services, admin)
    services.spec.add_line(admin, rev.id, part_id=part("Гвинт"))
    tab = _tab(services, viewer, rev.id, editable=False)
    tab.table.selectRow(0)
    tab.copy_actions.update_actions()
    assert not tab.copy_actions.copy_part.isEnabled()
