"""Поле «КТ» виробу (схема v21, прохання Oleksii 28.12.2026).

Внутрішній номер, вільний текст до 60 символів, за зразком КТ позиції
номенклатури (test_part_print.py): необов'язковий і не унікальний.
"""

import pytest

from toolspec.db import open_database
from toolspec.db.schema import SCHEMA_VERSION
from toolspec.services.guards import CatalogError
from toolspec.services.permissions import AccessDenied


def test_kt_saved_changed_and_cleared(services, designer):
    catalog = services.catalog
    item = catalog.create_item(designer, "ОС-1", "Стенд", kt="  КТ-0012   а ")
    assert item.kt == "КТ-0012 а"  # зайві пробіли прибрано
    catalog.update_item(designer, item.id, "ОС-1", "Стенд", "", kt="КТ-13")
    assert catalog.get_item(item.id).kt == "КТ-13"
    # Виклик без kt поля не стирає, порожній рядок стирає.
    catalog.update_item(designer, item.id, "ОС-1", "Стенд", "опис")
    assert catalog.get_item(item.id).kt == "КТ-13"
    catalog.update_item(designer, item.id, "ОС-1", "Стенд", "", kt="")
    assert catalog.get_item(item.id).kt == ""


def test_kt_optional_and_not_unique(services, designer):
    assert services.catalog.create_item(designer, "ОС-1", "Стенд").kt == ""
    for code in ("ОС-2", "ОС-3"):
        assert services.catalog.create_item(designer, code, "Стенд", kt="КТ-1").kt == "КТ-1"


def test_kt_rules(services, admin, designer, viewer):
    catalog = services.catalog
    with pytest.raises(CatalogError, match="КТ довший"):
        catalog.create_item(designer, "ОС-1", "Стенд", kt="1" * 61)
    item = catalog.create_item(designer, "ОС-1", "Стенд", kt="1" * 60)
    with pytest.raises(CatalogError, match="КТ довший"):
        catalog.update_item(designer, item.id, "ОС-1", "Стенд", "", kt="1" * 61)
    with pytest.raises(AccessDenied):
        catalog.update_item(viewer, item.id, "ОС-1", "Стенд", "", kt="2")
    catalog.set_edit_locked(admin, item.id, True)
    with pytest.raises(AccessDenied):
        catalog.update_item(designer, item.id, "ОС-1", "Стенд", "", kt="2")
    assert catalog.get_item(item.id).kt == "1" * 60


def test_search_by_kt(services, designer):
    services.catalog.create_item(designer, "ОС-1", "Стенд", kt="КТ-77")
    services.catalog.create_item(designer, "ОС-2", "Прилад")
    assert [i.code for i in services.catalog.list_items("кт-77")] == ["ОС-1"]
    assert services.catalog.list_items("кт-78") == []


def test_migration_v21_adds_kt(tmp_path):
    """База v20: виріб на місці, КТ порожній."""
    url = f"sqlite:///{(tmp_path / 'v20.db').as_posix()}"
    repos = open_database(url)
    repos.db.execute("ALTER TABLE items DROP COLUMN kt")
    repos.db.execute("UPDATE schema_info SET version = 20")
    repos.db.execute(
        "INSERT INTO items (kind, code, name, discipline, created_at, author)"
        " VALUES ('module', 'ОС-1', 'Стенд', 'mixed', 'x', 'Петренко')")
    repos.db.close()
    repos = open_database(url)
    assert repos.db.query_one("SELECT version FROM schema_info")["version"] == SCHEMA_VERSION
    assert [(i.code, i.author, i.kt) for i in repos.items.list()] == [("ОС-1", "Петренко", "")]
    repos.db.close()


def test_new_and_edit_actions_card_and_table(services, designer, monkeypatch):
    """Кнопки «Новий виріб» і правка зберігають КТ; його видно в таблиці й картці."""
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication, QFormLayout

    from toolspec.ui.common import Session
    from toolspec.ui.dialogs import ItemDialog
    from toolspec.ui.items_panel import COL_KT, HEADERS
    from toolspec.ui.main_window import MainWindow

    QApplication.instance() or QApplication([])
    window = MainWindow(Session(services, designer))
    seen = []

    def fill(dialog):
        """Замість модального вікна: запам'ятати КТ у полі і вписати новий."""
        labels = [dialog.form.itemAt(row, QFormLayout.ItemRole.LabelRole).widget().text()
                  for row in range(dialog.form.rowCount())]
        assert "КТ" in labels
        seen.append(dialog.kt_edit.text())
        dialog.code_edit.setText("ОС-1")
        dialog.name_edit.setText("Стенд")
        dialog.kt_edit.setText(f"КТ-{len(seen)}")
        return 1

    monkeypatch.setattr(ItemDialog, "exec", fill)
    window._new_item()
    row = window.items.list.topLevelItem(0)
    assert HEADERS[COL_KT] == "КТ" and row.text(COL_KT) == "КТ-1"
    window._edit_item()
    assert seen == ["", "КТ-1"]  # правка відкрилась із збереженим значенням
    assert window.items.list.topLevelItem(0).text(COL_KT) == "КТ-2"
    item_id = window.items.current_item_id()
    window.card.show_item(item_id)
    assert window.card.overview.labels["kt"].text() == "КТ-2"
    window.close()
