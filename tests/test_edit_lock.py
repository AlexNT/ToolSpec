"""Права на правку виробу: автор-конструктор, замок адміністратора, міграції схеми."""

import pytest

from toolspec.db import open_database
from toolspec.db.schema import SCHEMA_VERSION
from toolspec.models import KIND_MODULE, KIND_TOOL, ROLE_DESIGNER
from toolspec.services.guards import CatalogError
from toolspec.services.permissions import AccessDenied


def first_rev(services, item):
    return services.catalog.current_revision(item.id)


def test_designer_edits_only_own_items(services, admin, designer, part):
    other = services.auth.add_user(admin, "petro", "Петро", "secret3", ROLE_DESIGNER)
    mine = services.catalog.create_item(designer, "ОС-1", "Моя")
    rev = first_rev(services, mine)
    services.spec.add_line(designer, rev.id, part_id=part("Гвинт"))
    with pytest.raises(AccessDenied):
        services.spec.add_line(other, rev.id, part_id=part("Шайба"))
    with pytest.raises(AccessDenied):
        services.catalog.update_item(other, mine.id, "ОС-1", "Чужа", "")
    # Адміністратор править будь-який виріб.
    services.spec.add_line(admin, rev.id, part_id=part("Шайба"))
    assert services.catalog.can_edit_item(designer, mine.id)
    assert not services.catalog.can_edit_item(other, mine.id)


def test_admin_lock_blocks_author(services, admin, designer, photo_file, part):
    item = services.catalog.create_item(designer, "М-1", "Модуль")
    rev = first_rev(services, item)
    with pytest.raises(AccessDenied):
        services.catalog.set_edit_locked(designer, item.id, True)
    services.catalog.set_edit_locked(admin, item.id, True)
    assert services.catalog.get_item(item.id).edit_locked
    for action in (
        lambda: services.spec.add_line(designer, rev.id, part_id=part("Гвинт")),
        lambda: services.media.add_photo(designer, rev.id, photo_file),
        lambda: services.catalog.update_notes(designer, item.id, "Примітка"),
        lambda: services.catalog.delete_item(designer, item.id),
    ):
        with pytest.raises(AccessDenied, match="закрито"):
            action()
    services.spec.add_line(admin, rev.id, part_id=part("Гвинт"))  # адміну можна
    services.catalog.set_edit_locked(admin, item.id, False)
    services.spec.add_line(designer, rev.id, part_id=part("Шайба"))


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
    repos.db.execute("ALTER TABLE files DROP COLUMN rel_path")  # з'явилась у версії 6
    repos.db.execute("DROP INDEX ux_users_email")  # email і pending з'явились у версії 7
    repos.db.execute("ALTER TABLE users DROP COLUMN email")
    repos.db.execute("ALTER TABLE users DROP COLUMN pending")
    repos.db.execute("UPDATE schema_info SET version = 1")
    repos.db.execute(
        "INSERT INTO items (kind, code, name, discipline, created_at) "
        "VALUES ('tool', 'ОС-1', 'Стара', 'mechanical', '2026-01-01')"
    )
    repos.db.close()

    repos = open_database(url)
    assert repos.db.query_one("SELECT version FROM schema_info")["version"] == SCHEMA_VERSION
    assert "rel_path" in repos.db.column_names("files")
    item = repos.items.list()[0]
    assert item.code == "ОС-1" and item.edit_locked is False and item.folder_id is None
    assert repos.media.list_photos(1) == []  # колонка file_id є, запит працює
    repos.db.close()


def test_migration_skips_column_of_freshly_created_table(tmp_path):
    """Таблиця files, створена вже в новому вигляді, не ламає міграцію v6."""
    url = f"sqlite:///{(tmp_path / 'old.db').as_posix()}"
    repos = open_database(url)
    repos.db.execute("UPDATE schema_info SET version = 5")
    repos.db.close()
    repos = open_database(url)  # без перевірки впало б «duplicate column rel_path»
    assert repos.db.query_one("SELECT version FROM schema_info")["version"] == SCHEMA_VERSION
    repos.db.close()


def check_migration_v8(url, search_path=None):
    """Склад зі старими ревізіями переходить на робочі, зафіксований виріб закривається.

    Спільна перевірка для SQLite і PostgreSQL (tests/test_postgres.py).
    """
    repos = open_database(url, search_path)
    db = repos.db
    db.execute("DROP TABLE item_comments")  # таблиць відгуків у v7 ще не було
    db.execute("DROP TABLE item_ratings")
    db.execute("UPDATE schema_info SET version = 7")
    ids = {}
    for code in ("М-1", "ОС-1"):
        ids[code] = db.insert("INSERT INTO items (kind, code, name, discipline, created_at)"
                              " VALUES ('module', ?, 'x', 'mixed', '2026-01-01') RETURNING id",
                              (code,))
    # М-1: ревізії 1 (зафіксована) і 2 (чернетка); ОС-1: одна зафіксована ревізія,
    # у складі якої стоїть М-1 ревізії 1.
    revs = {}
    for code, number, status in (("М-1", 1, "released"), ("М-1", 2, "draft"),
                                 ("ОС-1", 1, "released")):
        revs[code, number] = db.insert(
            "INSERT INTO item_revisions (item_id, rev_number, status, created_at)"
            " VALUES (?, ?, ?, 'x') RETURNING id", (ids[code], number, status))
    db.execute("INSERT INTO spec_lines (revision_id, name) VALUES (?, 'Гвинт')",
               (revs["М-1", 2],))
    db.execute("INSERT INTO revision_components (revision_id, child_revision_id, quantity)"
               " VALUES (?, ?, 2)", (revs["ОС-1", 1], revs["М-1", 1]))
    db.close()

    repos = open_database(url, search_path)
    assert repos.db.query_one("SELECT version FROM schema_info")["version"] == SCHEMA_VERSION
    assert [c.child_revision_id for c in repos.revisions.list_components(revs["ОС-1", 1])] \
        == [revs["М-1", 2]]
    assert repos.items.get(ids["ОС-1"]).edit_locked is True  # робоча ревізія була зафіксована
    assert repos.items.get(ids["М-1"]).edit_locked is False  # робоча ревізія М-1 чернетка
    assert len(repos.revisions.list_for_item(ids["М-1"])) == 2  # стару ревізію не видалено
    assert [line.name for line in repos.spec.list_lines(revs["М-1", 2])] == ["Гвинт"]
    assert repos.comments.list_for_item(ids["М-1"]) == []  # нові таблиці створено
    repos.db.close()


def test_migration_v8_moves_components_to_working_revisions(tmp_path):
    check_migration_v8(f"sqlite:///{(tmp_path / 'v7.db').as_posix()}")


def test_migration_v9_marks_existing_lines_for_accounting(tmp_path):
    """Рядки специфікації, що були до v9, за замовчуванням ідуть у звіт для бухгалтерії."""
    url = f"sqlite:///{(tmp_path / 'v8.db').as_posix()}"
    repos = open_database(url)
    db = repos.db
    db.execute("ALTER TABLE spec_lines DROP COLUMN to_accounting")
    db.execute("UPDATE schema_info SET version = 8")
    db.execute("INSERT INTO items (kind, code, name, discipline, created_at)"
               " VALUES ('module', 'М-1', 'x', 'mixed', 'x')")
    db.execute("INSERT INTO item_revisions (item_id, rev_number, created_at) VALUES (1, 1, 'x')")
    db.execute("INSERT INTO spec_lines (revision_id, name) VALUES (1, 'Гвинт')")
    db.close()
    repos = open_database(url)
    assert repos.db.query_one("SELECT version FROM schema_info")["version"] == SCHEMA_VERSION
    assert repos.spec.list_lines(1)[0].to_accounting is True
    repos.db.close()


def test_migration_v10_adds_empty_last_login(tmp_path):
    """Наявні користувачі після v10 мають порожню дату входу, решта полів на місці."""
    url = f"sqlite:///{(tmp_path / 'v9.db').as_posix()}"
    repos = open_database(url)
    db = repos.db
    db.execute("ALTER TABLE users DROP COLUMN last_login_at")
    db.execute("UPDATE schema_info SET version = 9")
    db.execute("INSERT INTO users (login, full_name, password_hash, role, created_at, email)"
               " VALUES ('a@taf-ua.com', 'А', '', 'admin', 'x', 'a@taf-ua.com')")
    db.close()
    repos = open_database(url)
    assert repos.db.query_one("SELECT version FROM schema_info")["version"] == SCHEMA_VERSION
    user = repos.users.get_by_email("a@taf-ua.com")
    assert user.last_login_at == "" and user.full_name == "А" and user.role == "admin"
    repos.users.touch_last_login(user.id)
    assert repos.users.get(user.id).last_login_at != ""
    repos.db.close()
