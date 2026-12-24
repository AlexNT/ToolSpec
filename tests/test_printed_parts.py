"""Друкована деталь у рядку специфікації (v17, прохання Oleksii 21.12.2026).

Галочка «Друкована деталь», вага, пластик, файл 3D-моделі STL чи STEP і
мініатюра, яку програма малює сама. Файли tests/data/plate.step і
plate_ascii.stl: пластина 40x30x10 мм з отвором 16 мм, зроблені Open
CASCADE (той самий STEP, що дають CAD), щоб розбір перевірявся на
справжньому файлі, а не на вигаданому.
"""

import struct
from pathlib import Path

import pytest

from toolspec.db import open_database
from toolspec.db.schema import SCHEMA_VERSION
from toolspec.models import SpecLine
from toolspec.services.file_store import item_dir_parts
from toolspec.services.guards import CatalogError
from toolspec.services.media_limits import MediaError
from toolspec.services.model3d import ModelError, load_model, parse_step, parse_stl
from toolspec.services.permissions import AccessDenied

DATA = Path(__file__).parent / "data"


def _binary_stl(triangles) -> bytes:
    """Двійковий STL з трикутників ((x,y,z), (x,y,z), (x,y,z)); нормалі нулі, як у слайсерів."""
    body = b"".join(struct.pack("<12fH", 0, 0, 0, *a, *b, *c, 0) for a, b, c in triangles)
    return b"solid but binary".ljust(80, b" ") + struct.pack("<I", len(triangles)) + body


TETRA = _binary_stl([
    ((0, 0, 0), (10, 0, 0), (0, 10, 0)),
    ((0, 0, 0), (10, 0, 0), (0, 0, 10)),
    ((0, 0, 0), (0, 10, 0), (0, 0, 10)),
    ((10, 0, 0), (0, 10, 0), (0, 0, 10)),
])


# ---- розбір файлів ----

def test_binary_stl_with_solid_in_header():
    """Слово «solid» у заголовку двійкового файлу не робить його текстовим."""
    model = parse_stl(TETRA)
    assert model.triangle_count == 4
    assert list(model.triangles[9:12]) == [0.0, 0.0, 0.0]


def test_ascii_stl_from_cad():
    model = load_model((DATA / "plate_ascii.stl").read_bytes(), ".STL")
    assert model.triangle_count > 12  # пластина з отвором, не просто брусок
    assert not model.polylines


def test_step_wireframe_has_lines_and_arcs():
    model = parse_step((DATA / "plate.step").read_bytes())
    assert model.polylines
    # 12 ребер бруска відрізками і кола отвору дугами з багатьох точок.
    assert any(len(poly) == 2 for poly in model.polylines)
    arcs = [poly for poly in model.polylines if len(poly) > 2]
    assert arcs
    # Точки дуги лежать на колі радіуса 8 з центром (20, 15).
    for x, y, _z in arcs[0]:
        assert abs(((x - 20) ** 2 + (y - 15) ** 2) ** 0.5 - 8) < 1e-6


@pytest.mark.parametrize("data, suffix", [
    (b"not a model at all", ".stl"),
    (b"ISO-10303-21;\nDATA;\nENDSEC;\n", ".step"),
    (b"just text", ".step"),
    (TETRA, ".obj"),
])
def test_bad_model_files(data, suffix):
    with pytest.raises(ModelError):
        load_model(data, suffix)


# ---- рядок специфікації ----

@pytest.fixture
def line_setup(services, admin, part):
    item = services.catalog.create_item(admin, "ОС-1", "Стенд")
    rev = services.catalog.current_revision(item.id)
    line_id = services.spec.add_line(
        admin, rev.id, part_id=part("Кронштейн"), is_printed=True,
        print_weight_mg=12500, print_material="  PETG   CF ")
    return {"item": item, "rev": rev, "line": line_id}


def test_printed_fields_saved(services, line_setup):
    line = services.spec.get_line(line_setup["line"])
    assert line.is_printed is True
    assert line.print_weight_mg == 12500
    assert line.print_material == "PETG CF"
    assert line.print_summary == "PETG CF, 12,5 г"


def test_new_line_is_not_printed(services, admin, line_setup, part):
    line_id = services.spec.add_line(admin, line_setup["rev"].id, part_id=part("Гвинт"))
    line = services.spec.get_line(line_id)
    assert (line.is_printed, line.print_weight_mg, line.print_summary) == (False, 0, "")


@pytest.mark.parametrize("fields, message", [
    ({"print_weight_mg": -1}, "від'ємною"),
    ({"print_weight_mg": 100_000_001}, "завелика"),
    ({"print_material": "x" * 101}, "100 символів"),
])
def test_printed_fields_rejected(services, admin, line_setup, fields, message):
    with pytest.raises(CatalogError, match=message):
        services.spec.update_line(admin, line_setup["line"], is_printed=True, **fields)


def test_model_saved_with_thumbnail_in_item_folder(services, admin, line_setup, tmp_path):
    services.print_models.set_model(admin, line_setup["line"], TETRA, ".STL", b"png-bytes")
    line = services.spec.get_line(line_setup["line"])
    assert line.model_file_id and line.model_thumb_file_id
    assert services.print_models.model_name(line) == "Кронштейн_1.stl"
    path = services.print_models.model_path(line)
    folder = (tmp_path / "store").joinpath(
        *item_dir_parts(services.repos, line_setup["item"].id))
    assert folder.name == "Стенд"  # папка виробу, як для його фото
    assert path == folder / "Кронштейн_1.stl"
    assert path.read_bytes() == TETRA
    assert services.print_models.thumb_bytes(line) == b"png-bytes"
    assert (folder / "Кронштейн_мініатюра_1.png").is_file()


def test_model_needs_printed_line(services, admin, line_setup, part):
    plain = services.spec.add_line(admin, line_setup["rev"].id, part_id=part("Гвинт"))
    with pytest.raises(CatalogError, match="тип виготовлення"):
        services.print_models.set_model(admin, plain, TETRA, ".stl")


def test_model_wrong_format_and_rights(services, admin, viewer, line_setup):
    with pytest.raises(MediaError):
        services.print_models.set_model(admin, line_setup["line"], b"x", ".obj")
    with pytest.raises(AccessDenied):
        services.print_models.set_model(viewer, line_setup["line"], TETRA, ".stl")


def test_unchecking_printed_clears_model(services, admin, line_setup):
    services.print_models.set_model(admin, line_setup["line"], TETRA, ".stl", b"png")
    files_before = services.repos.files.count()
    services.spec.update_line(admin, line_setup["line"], is_printed=False)
    line = services.spec.get_line(line_setup["line"])
    assert (line.is_printed, line.print_weight_mg, line.print_material) == (False, 0, "")
    assert line.model_file_id is None and line.model_thumb_file_id is None
    # Записи files без посилань прибрано (сам файл у папці лишається).
    assert services.repos.files.count() == files_before - 2


def test_remove_model(services, admin, line_setup):
    services.print_models.set_model(admin, line_setup["line"], TETRA, ".stl")
    services.print_models.set_model(admin, line_setup["line"], None)
    line = services.spec.get_line(line_setup["line"])
    assert line.model_file_id is None and line.is_printed
    with pytest.raises(CatalogError):
        services.print_models.model_path(line)


def test_model_moves_with_item(services, admin, line_setup, tmp_path):
    """Перейменування виробу переносить і модель (media_layout.py)."""
    services.print_models.set_model(admin, line_setup["line"], TETRA, ".stl", b"png")
    old_folder = (tmp_path / "store").joinpath(
        *item_dir_parts(services.repos, line_setup["item"].id))
    services.catalog.update_item(admin, line_setup["item"].id, "ОС-1", "Стенд 2", "")
    line = services.spec.get_line(line_setup["line"])
    assert services.print_models.model_path(line) == (
        old_folder.parent / "Стенд 2" / "Кронштейн_1.stl")
    assert not old_folder.exists()


def test_copy_paste_keeps_printed_fields(services, admin, line_setup):
    services.print_models.set_model(admin, line_setup["line"], TETRA, ".stl", b"png")
    source = services.spec.get_line(line_setup["line"])
    other = services.catalog.create_item(admin, "ОС-2", "Інший")
    rev2 = services.catalog.current_revision(other.id)
    added, skipped = services.spec.paste_lines(
        admin, rev2.id, [services.spec.copy_fields(source)])
    assert (added, skipped) == (1, [])
    [copy] = services.spec.list_lines(rev2.id)
    assert copy.is_printed and copy.print_material == "PETG CF"
    assert copy.model_file_id == source.model_file_id


def test_report_note_mentions_print(services, line_setup):
    report = services.reports.build(line_setup["item"].id, full=False)
    assert report.lines[0].note == "Виготовлення: 3D друк, PETG CF, 12,5 г"


def test_migration_v17_marks_lines_not_printed(tmp_path):
    """Стара база v16: наявні рядки отримують «не друкована», дані не губляться."""
    url = f"sqlite:///{(tmp_path / 'v16.db').as_posix()}"
    repos = open_database(url)
    for column in ("is_printed", "print_weight_mg", "print_material", "model_file_id",
                   "model_thumb_file_id"):
        repos.db.execute(f"ALTER TABLE spec_lines DROP COLUMN {column}")
    repos.db.execute("UPDATE schema_info SET version = 16")
    repos.db.execute(
        "INSERT INTO items (kind, code, name, discipline, created_at)"
        " VALUES ('module', 'ОС-1', 'Стенд', 'mixed', 'x')")
    item_id = repos.db.query_one("SELECT id FROM items")["id"]
    repos.db.execute(
        "INSERT INTO item_revisions (item_id, rev_number, status, created_at)"
        " VALUES (?, 1, 'draft', 'x')", (item_id,))
    rev_id = repos.db.query_one("SELECT id FROM item_revisions")["id"]
    repos.db.execute("INSERT INTO spec_lines (revision_id, name, note)"
                     " VALUES (?, 'Гвинт', 'стара')", (rev_id,))
    repos.db.close()
    repos = open_database(url)
    assert repos.db.query_one("SELECT version FROM schema_info")["version"] == SCHEMA_VERSION
    [line] = repos.spec.list_lines(rev_id)
    assert (line.name, line.note, line.is_printed, line.model_file_id) == (
        "Гвинт", "стара", False, None)
    repos.db.close()


def test_print_summary_without_details():
    line = SpecLine(1, 1, 1, "", "Корпус", "part", 1, "шт", 0, "", "", is_printed=True)
    assert line.print_summary == "так"
