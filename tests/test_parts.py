"""Номенклатура з передмодерацією і назви рядків специфікації з неї."""

import pytest

from toolspec.db import open_database
from toolspec.db.schema import SCHEMA_VERSION
from toolspec.services.guards import CatalogError
from toolspec.services.permissions import AccessDenied


def working_rev(services, user, code="ОС-1"):
    item = services.catalog.create_item(user, code, f"Виріб {code}")
    return services.catalog.current_revision(item.id)


def test_admin_adds_approved_designer_proposes_pending(services, admin, designer):
    bolt = services.parts.propose(admin, name="Гвинт М3х25", unit_price_cents=120)
    nut = services.parts.propose(designer, name="Гайка М3")
    assert not bolt.is_pending and nut.is_pending
    assert [p.name for p in services.parts.list_approved()] == ["Гвинт М3х25"]
    assert services.parts.pending_count() == 1
    # Вікно каталогу: спершу ті, що чекають.
    assert [p.name for p in services.parts.list_all()] == ["Гайка М3", "Гвинт М3х25"]
    assert services.parts.list_all()[0].proposer_login == "kostya"

    services.parts.approve(admin, nut.id)
    assert services.parts.pending_count() == 0
    assert {p.name for p in services.parts.list_approved()} == {"Гвинт М3х25", "Гайка М3"}


def test_only_admin_moderates(services, admin, designer, viewer):
    pending = services.parts.propose(designer, name="Шайба 3")
    with pytest.raises(AccessDenied):
        services.parts.approve(designer, pending.id)
    with pytest.raises(AccessDenied):
        services.parts.update(designer, pending.id, name="Шайба М3")
    with pytest.raises(AccessDenied):
        services.parts.propose(viewer, name="Пружина")
    approved = services.parts.propose(admin, name="Пружина")
    with pytest.raises(AccessDenied):
        services.parts.delete(designer, approved.id)  # схвалену видаляє лише адміністратор
    with pytest.raises(AccessDenied):
        services.parts.delete(viewer, pending.id)


def test_designer_withdraws_own_pending(services, admin, designer):
    own = services.parts.propose(designer, name="Стійка М3х10")
    services.parts.delete(designer, own.id)
    assert services.parts.list_all() == []


def test_name_unique_case_insensitive_including_pending(services, admin, designer):
    services.parts.propose(designer, name="Роз'єм XT60")
    with pytest.raises(CatalogError, match="чекає схвалення"):
        services.parts.propose(admin, name="роз'єм  xt60")  # регістр і подвійний пробіл
    with pytest.raises(CatalogError):
        services.parts.propose(admin, name="   ")
    with pytest.raises(CatalogError):
        services.parts.propose(admin, name="Кабель", url="ftp://x")


def test_spec_line_takes_name_from_approved_part(services, admin, designer):
    rev = working_rev(services, designer)
    bolt = services.parts.propose(admin, name="Гвинт М3х25")
    line_id = services.spec.add_line(designer, rev.id, part_id=bolt.id,
                                     name="Хтось підмінив назву", designation="ГОСТ")
    line = services.repos.spec.get_line(line_id)
    assert (line.name, line.part_id, line.designation) == ("Гвинт М3х25", bolt.id, "")

    pending = services.parts.propose(designer, name="Гайка М3")
    with pytest.raises(CatalogError, match="чекає схвалення"):
        services.spec.add_line(designer, rev.id, part_id=pending.id)
    with pytest.raises(CatalogError, match="з номенклатури"):
        services.spec.add_line(designer, rev.id)
    with pytest.raises(CatalogError, match="з номенклатури"):
        services.spec.add_line(designer, rev.id, part_id=999)


def test_update_line_cannot_set_free_name(services, admin, designer):
    rev = working_rev(services, designer)
    bolt = services.parts.propose(admin, name="Гвинт")
    nut = services.parts.propose(admin, name="Гайка")
    line_id = services.spec.add_line(designer, rev.id, part_id=bolt.id)
    services.spec.update_line(designer, line_id, name="Довільна", quantity=2)
    assert services.repos.spec.get_line(line_id).name == "Гвинт"
    services.spec.update_line(designer, line_id, part_id=nut.id)
    assert services.repos.spec.get_line(line_id).name == "Гайка"


def test_rename_part_renames_spec_lines_and_used_part_not_deleted(services, admin, designer):
    rev = working_rev(services, designer)
    bolt = services.parts.propose(admin, name="Гвинт М3", unit_price_cents=100)
    line_id = services.spec.add_line(designer, rev.id, part_id=bolt.id, unit_price_cents=100)
    services.parts.update(admin, bolt.id, name="Гвинт М3х25 DIN 912", unit_price_cents=150)
    line = services.repos.spec.get_line(line_id)
    assert line.name == "Гвинт М3х25 DIN 912"
    assert line.unit_price_cents == 100  # ціна рядка лишилась на момент внесення
    with pytest.raises(CatalogError, match="використано"):
        services.parts.delete(admin, bolt.id)
    services.spec.delete_line(designer, line_id)
    services.parts.delete(admin, bolt.id)
    assert services.parts.list_all() == []


def _make_v10_db(url):
    """База v10: spec_lines без part_id і без таблиці catalog_parts.

    SQLite не прибирає колонку з REFERENCES через DROP COLUMN, тому порожня
    таблиця spec_lines створюється заново в тому вигляді, який був у v10.
    """
    repos = open_database(url)
    db = repos.db
    db.execute("DROP INDEX ix_spec_part")
    db.execute("DROP TABLE spec_lines")
    db.execute("DROP TABLE catalog_parts")
    db.execute("""
        CREATE TABLE spec_lines (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            revision_id INTEGER NOT NULL REFERENCES item_revisions(id) ON DELETE CASCADE,
            position INTEGER NOT NULL DEFAULT 0,
            designation VARCHAR(120) NOT NULL DEFAULT '',
            name VARCHAR(300) NOT NULL,
            line_type VARCHAR(16) NOT NULL DEFAULT 'part',
            quantity REAL NOT NULL DEFAULT 1,
            unit VARCHAR(16) NOT NULL DEFAULT 'шт',
            unit_price_cents INTEGER NOT NULL DEFAULT 0,
            url VARCHAR(1000) NOT NULL DEFAULT '',
            note TEXT NOT NULL DEFAULT '',
            to_accounting INTEGER NOT NULL DEFAULT 1
        )""")
    db.execute("UPDATE schema_info SET version = 10")
    db.execute("INSERT INTO items (kind, code, name, discipline, created_at)"
               " VALUES ('module', 'М-1', 'x', 'mixed', 'x')")
    db.execute("INSERT INTO item_revisions (item_id, rev_number, created_at) VALUES (1, 1, 'x')")
    for designation, name, price in (("М3х25", "Гвинт", 100), ("", "Гвинт", 150),
                                     ("", "Плата", 900)):
        db.execute("INSERT INTO spec_lines (revision_id, designation, name, unit_price_cents)"
                   " VALUES (1, ?, ?, ?)", (designation, name, price))
    db.close()


def test_migration_v11_fills_catalog_from_spec_lines(tmp_path):
    url = f"sqlite:///{(tmp_path / 'v10.db').as_posix()}"
    _make_v10_db(url)
    repos = open_database(url)
    assert repos.db.query_one("SELECT version FROM schema_info")["version"] == SCHEMA_VERSION
    parts = {p.name: p for p in repos.parts.list()}
    assert set(parts) == {"Гвинт", "Плата"}  # однакові назви злились в одну позицію
    assert all(not p.is_pending for p in parts.values())
    assert parts["Гвинт"].unit_price_cents == 150
    lines = repos.spec.list_lines(1)
    assert [line.part_id for line in lines] == [parts["Гвинт"].id, parts["Гвинт"].id,
                                                parts["Плата"].id]
    # Рядки не змінились: ціни й позначення на місці.
    assert [(line.designation, line.unit_price_cents) for line in lines] == [
        ("М3х25", 100), ("", 150), ("", 900)]
    repos.db.close()


# ---- фото позиції (v12) ----

def test_part_photo_set_read_replace_and_clear(services, admin, photo_file):
    part = services.parts.propose(admin, name="Датчик струму")
    data = photo_file.read_bytes()
    services.parts.set_photo(admin, part.id, data, ".png")
    part = services.parts.get(part.id)
    assert part.photo_file_id is not None
    assert services.parts.photo_bytes(part) == data
    # Файл лежить в окремій підпапці спільної папки, під назвою позиції.
    rel_path = services.repos.files.meta(part.photo_file_id)["rel_path"]
    assert rel_path == "_комплектація/Датчик струму_1.png"
    # Прибирання посилань на фото виробів не чіпає фото позиції.
    assert services.repos.files.delete_orphans() == 0
    services.parts.set_photo(admin, part.id, None)
    part = services.parts.get(part.id)
    assert part.photo_file_id is None and services.parts.photo_bytes(part) == b""
    assert services.repos.files.count() == 0  # запис файлу без посилань прибрано


def test_part_photo_rights_and_bad_file(services, admin, designer, viewer, photo_file):
    data = photo_file.read_bytes()
    own = services.parts.propose(designer, name="Гайка М3")
    services.parts.set_photo(designer, own.id, data, ".png")  # своя пропозиція
    services.parts.approve(admin, own.id)
    with pytest.raises(AccessDenied):
        services.parts.set_photo(designer, own.id, None)  # схвалену лише адміністратор
    with pytest.raises(AccessDenied):
        services.parts.set_photo(viewer, own.id, None)
    from toolspec.services.media_limits import MediaError
    with pytest.raises(MediaError):
        services.parts.set_photo(admin, own.id, b"not an image", ".txt")
    assert services.parts.get(own.id).photo_file_id is not None  # відмова нічого не зламала


def test_delete_part_drops_photo_record(services, admin, photo_file):
    part = services.parts.propose(admin, name="Гвинт")
    services.parts.set_photo(admin, part.id, photo_file.read_bytes(), ".png")
    services.parts.delete(admin, part.id)
    assert services.repos.files.count() == 0


def test_migration_v12_adds_photo_column(tmp_path):
    url = f"sqlite:///{(tmp_path / 'v11.db').as_posix()}"
    repos = open_database(url)
    repos.db.execute("ALTER TABLE catalog_parts DROP COLUMN photo_file_id")
    repos.db.execute("UPDATE schema_info SET version = 11")
    repos.db.close()
    repos = open_database(url)
    assert repos.db.query_one("SELECT version FROM schema_info")["version"] == SCHEMA_VERSION
    assert "photo_file_id" in repos.db.column_names("catalog_parts")
    repos.db.close()


# ---- групи і підгрупи (v13) ----

def test_groups_tree_and_paths(services, admin):
    groups = services.part_groups
    fasteners = groups.create(admin, "Кріплення")
    screws = groups.create(admin, "Гвинти", fasteners)
    groups.create(admin, "Гайки", fasteners)
    sensors = groups.create(admin, "Датчики")
    tree = groups.tree()
    assert [n.group.name for n in tree] == ["Датчики", "Кріплення"]
    assert [n.group.name for n in tree[1].children] == ["Гайки", "Гвинти"]
    assert groups.paths()[screws] == "Кріплення / Гвинти"
    assert set(groups.descendant_ids(fasteners)) == {fasteners, screws, tree[1].children[0].group.id}
    assert groups.descendant_ids(sensors) == [sensors]
    assert [path for _, path in groups.choices()][:2] == ["Датчики", "Кріплення"]


def test_group_names_unique_within_parent(services, admin):
    groups = services.part_groups
    top = groups.create(admin, "Кріплення")
    groups.create(admin, "Гвинти", top)
    with pytest.raises(CatalogError, match="уже є"):
        groups.create(admin, "  кріплення ")
    with pytest.raises(CatalogError, match="уже є"):
        groups.create(admin, "ГВИНТИ", top)
    groups.create(admin, "Гвинти")  # на іншому рівні можна
    with pytest.raises(CatalogError, match="порожньою"):
        groups.create(admin, "   ")
    with pytest.raises(CatalogError, match="не знайдено"):
        groups.create(admin, "Підгрупа", 9999)


def test_only_admin_manages_groups(services, admin, designer, viewer):
    top = services.part_groups.create(admin, "Кріплення")
    for user in (designer, viewer):
        with pytest.raises(AccessDenied):
            services.part_groups.create(user, "Інше")
        with pytest.raises(AccessDenied):
            services.part_groups.rename(user, top, "Інше")
        with pytest.raises(AccessDenied):
            services.part_groups.delete(user, top)
    services.part_groups.rename(admin, top, "Кріпильні вироби")
    assert services.part_groups.get(top).name == "Кріпильні вироби"


def test_delete_only_empty_group(services, admin):
    groups = services.part_groups
    top = groups.create(admin, "Кріплення")
    sub = groups.create(admin, "Гвинти", top)
    part = services.parts.propose(admin, name="Гвинт М3", group_id=sub)
    with pytest.raises(CatalogError, match="підгрупи"):
        groups.delete(admin, top)
    with pytest.raises(CatalogError, match="1 позицій"):
        groups.delete(admin, sub)
    assert not groups.is_empty(sub)
    services.parts.update(admin, part.id, group_id=None)
    groups.delete(admin, sub)
    groups.delete(admin, top)
    assert groups.tree() == []
    assert services.parts.get(part.id).group_id is None


def test_part_group_set_by_proposer_and_checked(services, admin, designer):
    sensors = services.part_groups.create(admin, "Датчики")
    proposed = services.parts.propose(designer, name="Датчик струму", group_id=sensors)
    assert proposed.group_id == sensors and proposed.is_pending
    with pytest.raises(CatalogError, match="Групу номенклатури не знайдено"):
        services.parts.propose(designer, name="Датчик тиску", group_id=9999)
    with pytest.raises(AccessDenied):  # змінити групу після подання лише адміністратор
        services.parts.update(designer, proposed.id, group_id=None)
    assert services.parts.propose(admin, name="Клей").group_id is None


def test_migration_v13_adds_groups(tmp_path):
    """Стара база v12: позиції лишаються на місці без групи, таблиця груп порожня."""
    url = f"sqlite:///{(tmp_path / 'v12.db').as_posix()}"
    repos = open_database(url)
    repos.db.execute("DROP INDEX ix_parts_group")
    repos.db.execute("DROP INDEX ix_part_groups_parent")
    repos.db.execute("ALTER TABLE catalog_parts DROP COLUMN group_id")
    repos.db.execute("DROP TABLE part_groups")
    repos.db.execute("UPDATE schema_info SET version = 12")
    repos.db.execute("INSERT INTO catalog_parts (name, created_at) VALUES ('Гвинт', 'x')")
    repos.db.close()
    repos = open_database(url)
    assert repos.db.query_one("SELECT version FROM schema_info")["version"] == SCHEMA_VERSION
    assert "group_id" in repos.db.column_names("catalog_parts")
    assert repos.part_groups.list_all() == []
    assert [(p.name, p.group_id) for p in repos.parts.list()] == [("Гвинт", None)]
    repos.db.close()


# ---- копіювання позиції (18.12.2026) ----

def test_copy_part_keeps_fields_and_shares_photo(services, admin, photo_file):
    services.part_groups.create(admin, "Кріплення")
    group_id = services.part_groups.choices()[0][0]
    source = services.parts.propose(admin, name="Гвинт М3х25", unit="шт",
                                    unit_price_cents=120, url="https://example.com/m3",
                                    note="нерж.", group_id=group_id)
    services.parts.set_photo(admin, source.id, photo_file.read_bytes(), ".png")
    source = services.parts.get(source.id)

    assert services.parts.copy_name(source.id) == "Гвинт М3х25 (копія)"
    copy = services.parts.copy(admin, source.id)
    assert copy.name == "Гвинт М3х25 (копія)" and not copy.is_pending
    assert (copy.unit_price_cents, copy.url, copy.note, copy.group_id) == (
        120, "https://example.com/m3", "нерж.", group_id)
    assert copy.photo_file_id == source.photo_file_id  # той самий файл, без другого запису
    assert services.parts.copy_name(source.id) == "Гвинт М3х25 (копія 2)"
    assert services.parts.copy(admin, source.id, name="Гвинт М3х30").name == "Гвинт М3х30"

    # Прибрати фото в копії: у джерела воно лишається, запис файлу теж.
    services.parts.set_photo(admin, copy.id, None)
    assert services.parts.photo_bytes(services.parts.get(source.id)) == photo_file.read_bytes()
    services.parts.delete(admin, copy.id)
    assert services.repos.files.count() == 1


def test_copy_part_rights_and_unique_name(services, admin, designer, viewer):
    source = services.parts.propose(admin, name="Гайка М3")
    copy = services.parts.copy(designer, source.id, name="Гайка М4")
    assert copy.is_pending and copy.proposed_by == designer.id  # як пропозиція
    with pytest.raises(AccessDenied):
        services.parts.copy(viewer, source.id)
    with pytest.raises(CatalogError, match="уже є"):
        services.parts.copy(admin, source.id, name="гайка м3")
    with pytest.raises(CatalogError):
        services.parts.copy(admin, 999)
