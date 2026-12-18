"""Автор виробу і той, хто його вніс.

З 18.12.2026 (прохання Oleksii) це два різні поля, бо це можуть бути різні
люди. «Автор» (items.author, схема v14) вписують у формі виробу довільним
текстом. «Додав» це користувач, що створив запис (items.created_by), лише
для читання; показується ім'ям і поштою, а не службовим логіном.
"""

import pytest

from toolspec.db import open_database
from toolspec.db.schema import SCHEMA_VERSION
from toolspec.models import Item
from toolspec.services.guards import CatalogError
from toolspec.services.permissions import AccessDenied


def _item(**fields) -> Item:
    return Item(id=1, kind="module", code="ОС-1", name="Стенд",
                discipline="mixed", description="", **fields)


def test_added_by_display_prefers_name_then_email_then_login():
    assert _item(author_login="kostya", author_name="Костя",
                 author_email="k@taf-ua.com").author_display == "Костя"
    assert _item(author_login="kostya", author_email="k@taf-ua.com").author_display == "k@taf-ua.com"
    assert _item(author_login="kostya").author_display == "kostya"
    assert _item().author_display == ""


def test_added_by_full_adds_email_once():
    assert _item(author_name="Костя", author_email="k@taf-ua.com").author_full == "Костя (k@taf-ua.com)"
    # Без імені пошта вже стоїть як ім'я, вдруге в дужках її не дублюємо.
    assert _item(author_email="k@taf-ua.com").author_full == "k@taf-ua.com"
    assert _item().author_full == ""


def test_author_differs_from_who_added(services, admin, designer):
    services.auth.set_email(admin, designer.id, "kostya@taf-ua.com")
    item = services.catalog.create_item(designer, "ОС-1", "Стенд", author="  Петренко  І. ")
    got = services.catalog.get_item(item.id)
    assert got.author == "Петренко І."  # зайві пробіли прибрано
    assert got.author_full == "Конструктор (kostya@taf-ua.com)"
    services.catalog.update_item(designer, item.id, "ОС-1", "Стенд", "", author="Сидоренко")
    assert services.catalog.get_item(item.id).author == "Сидоренко"
    # Старий виклик без author автора не стирає.
    services.catalog.update_item(designer, item.id, "ОС-1", "Стенд", "опис")
    assert services.catalog.get_item(item.id).author == "Сидоренко"
    services.catalog.update_item(designer, item.id, "ОС-1", "Стенд", "", author="")
    assert services.catalog.get_item(item.id).author == ""


def test_author_rules(services, admin, designer, viewer):
    item = services.catalog.create_item(designer, "ОС-1", "Стенд")
    with pytest.raises(CatalogError, match="Автор задовгий"):
        services.catalog.update_item(designer, item.id, "ОС-1", "Стенд", "", author="я" * 201)
    with pytest.raises(AccessDenied):
        services.catalog.update_item(viewer, item.id, "ОС-1", "Стенд", "", author="Хтось")
    services.catalog.set_edit_locked(admin, item.id, True)
    with pytest.raises(AccessDenied):
        services.catalog.update_item(designer, item.id, "ОС-1", "Стенд", "", author="Хтось")
    assert services.catalog.get_item(item.id).author == ""


def test_migration_v14_adds_author(tmp_path):
    """Стара база v13: вироби на місці, автор порожній, а не вгаданий з created_by."""
    url = f"sqlite:///{(tmp_path / 'v13.db').as_posix()}"
    repos = open_database(url)
    repos.db.execute("ALTER TABLE items DROP COLUMN author")
    repos.db.execute("UPDATE schema_info SET version = 13")
    repos.db.execute(
        "INSERT INTO items (kind, code, name, discipline, created_at)"
        " VALUES ('module', 'ОС-1', 'Стенд', 'mixed', 'x')")
    repos.db.close()
    repos = open_database(url)
    assert repos.db.query_one("SELECT version FROM schema_info")["version"] == SCHEMA_VERSION
    assert [(i.code, i.author) for i in repos.items.list()] == [("ОС-1", "")]
    repos.db.close()


def test_card_table_and_dialog(services, admin, designer):
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication

    from toolspec.ui.common import Session
    from toolspec.ui.dialogs import ItemDialog
    from toolspec.ui.items_panel import COL_ADDED_BY, COL_AUTHOR
    from toolspec.ui.main_window import MainWindow

    QApplication.instance() or QApplication([])
    services.auth.set_email(admin, designer.id, "kostya@taf-ua.com")
    item = services.catalog.create_item(designer, "ОС-1", "Стенд", author="Петренко")
    window = MainWindow(Session(services, admin))
    window.items.reload(item.id)
    window.card.show_item(item.id)
    labels = window.card.overview.labels
    assert labels["author"].text() == "Петренко"
    assert labels["added_by"].text() == "Конструктор (kostya@taf-ua.com)"
    assert window.items.list.topLevelItem(0).text(COL_AUTHOR) == "Петренко"
    assert window.items.list.topLevelItem(0).text(COL_ADDED_BY) == "Конструктор"
    # Без виробу рядки порожні, а не лишаються від попереднього.
    window.card.show_item(0)
    assert labels["author"].text() == "" and labels["added_by"].text() == ""
    window.close()

    # Форма: новий виріб отримує автора за замовчуванням, правка бере наявного.
    assert ItemDialog(default_author="Адмін").values()["author"] == "Адмін"
    got = services.catalog.get_item(item.id)
    assert ItemDialog(got, default_author="Адмін").values()["author"] == "Петренко"
