"""Права на правку виробу: автор-конструктор, замок адміністратора, міграція схеми v1 -> v5."""

import pytest

from toolspec.db import open_database
from toolspec.models import KIND_MODULE, KIND_TOOL, ROLE_DESIGNER
from toolspec.services.guards import CatalogError
from toolspec.services.permissions import AccessDenied


def first_rev(services, item):
    return services.catalog.list_revisions(item.id)[0]


def test_designer_edits_only_own_items(services, admin, designer):
    other = services.auth.add_user(admin, "petro", "Петро", "secret3", ROLE_DESIGNER)
    mine = services.catalog.create_item(designer, "ОС-1", "Моя", revision_name="А")
    rev = first_rev(services, mine)
    services.composition.add_line(designer, rev.id, name="Гвинт")
    with pytest.raises(AccessDenied):
        services.composition.add_line(other, rev.id, name="Шайба")
    with pytest.raises(AccessDenied):
        services.catalog.update_item(other, mine.id, "ОС-1", "Чужа", "")
    # Адміністратор править будь-який виріб.
    services.composition.add_line(admin, rev.id, name="Шайба")
    assert services.catalog.can_edit_item(designer, mine.id)
    assert not services.catalog.can_edit_item(other, mine.id)


def test_designer_may_use_foreign_module_in_own_tool(services, admin, designer):
    other = services.auth.add_user(admin, "petro", "Петро", "secret3", ROLE_DESIGNER)
    module = services.catalog.create_item(other, "М-1", "Чужий", revision_name="А")
    tool = services.catalog.create_item(designer, "ОС-1", "Моя", revision_name="А")
    services.composition.add_component(designer, first_rev(services, tool).id,
                                       first_rev(services, module).id)


def test_admin_lock_blocks_author(services, admin, designer, photo_file):
    item = services.catalog.create_item(designer, "М-1", "Модуль", revision_name="А")
    rev = first_rev(services, item)
    with pytest.raises(AccessDenied):
        services.catalog.set_edit_locked(designer, item.id, True)
    services.catalog.set_edit_locked(admin, item.id, True)
    assert services.catalog.get_item(item.id).edit_locked
    for action in (
        lambda: services.composition.add_line(designer, rev.id, name="Гвинт"),
        lambda: services.media.add_photo(designer, rev.id, photo_file),
        lambda: services.catalog.new_revision(designer, item.id, "Б"),
        lambda: services.catalog.release_revision(designer, rev.id),
        lambda: services.catalog.delete_item(designer, item.id),
    ):
        with pytest.raises(AccessDenied, match="закрито"):
            action()
    services.composition.add_line(admin, rev.id, name="Гвинт")  # адміну можна
    services.catalog.set_edit_locked(admin, item.id, False)
    services.composition.add_line(designer, rev.id, name="Шайба")


def test_migration_from_v1_keeps_data(tmp_path):
    url = f"sqlite:///{(tmp_path / 'old.db').as_posix()}"
    repos = open_database(url)
    # Імітуємо базу версії 1: колонки edit_locked ще немає.
    repos.db.execute("ALTER TABLE items DROP COLUMN edit_locked")
    repos.db.execute("DROP INDEX ix_items_folder")  # folder_id з'явився у версії 4
    repos.db.execute("ALTER TABLE items DROP COLUMN folder_id")
    repos.db.execute("ALTER TABLE item_revisions DROP COLUMN name")  # з'явилась у версії 5
    # ... і фото ще без file_id (з'явився у версії 3).
    repos.db.execute("DROP INDEX ix_photos_file")
    repos.db.execute("ALTER TABLE photos DROP COLUMN file_id")
    repos.db.execute("UPDATE schema_info SET version = 1")
    repos.db.execute(
        "INSERT INTO items (kind, code, name, discipline, created_at) "
        "VALUES ('tool', 'ОС-1', 'Стара', 'mechanical', '2026-01-01')"
    )
    repos.db.close()

    repos = open_database(url)
    assert repos.db.query_one("SELECT version FROM schema_info")["version"] == 5
    item = repos.items.list()[0]
    assert item.code == "ОС-1" and item.edit_locked is False and item.folder_id is None
    assert repos.media.list_photos(1) == []  # колонка file_id є, запит працює
    repos.db.close()
