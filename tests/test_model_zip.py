"""Усі 3D-моделі специфікації одним zip (21.12.2026, прохання Oleksii)."""

import io
import zipfile
from pathlib import Path

import pytest

from toolspec.services.guards import CatalogError

DATA = Path(__file__).parent / "data"
STEP = (DATA / "plate.step").read_bytes()
STL = (DATA / "plate_ascii.stl").read_bytes()


@pytest.fixture
def item_with_models(services, admin):
    """Виріб: дві друковані позиції з моделями (одна у двох рядках) і звичайна."""
    def printed(name, data, suffix):
        part = services.parts.propose(admin, name=name, is_printed=True)
        services.parts.set_model(admin, part.id, data, suffix, b"png")
        return part.id

    bracket = printed("Кронштейн: лівий", STEP, ".step")
    plate = printed("Пластина", STL, ".stl")
    screw = services.parts.propose(admin, name="Гвинт").id
    item = services.catalog.create_item(admin, "ОС-1", "Стенд")
    rev = services.catalog.current_revision(item.id)
    for part_id in (bracket, plate, screw, bracket):
        services.spec.add_line(admin, rev.id, part_id=part_id)
    return item


def _names(data: bytes) -> dict[str, bytes]:
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        return {name: archive.read(name) for name in archive.namelist()}


def test_zip_has_each_model_once(services, item_with_models):
    result = services.model_archive.build_zip(item_with_models.id)
    files = _names(result.data)
    # Двокрапка заборонена в іменах Windows, тому «_».
    assert files == {"Кронштейн_ лівий.step": STEP, "Пластина.stl": STL}
    assert result.missing == []
    assert services.model_archive.default_file_name(item_with_models.id) == (
        "ОС-1 Стенд, 3D-моделі.zip")


def test_same_names_get_numbers(services, admin):
    item = services.catalog.create_item(admin, "ОС-2", "Стенд")
    rev = services.catalog.current_revision(item.id)
    for name, data in (("Кронштейн", STEP), ("кронштейн (копія)", STL)):
        part = services.parts.propose(admin, name=name, is_printed=True)
        services.parts.set_model(admin, part.id, data, ".stl", b"png")
        services.spec.add_line(admin, rev.id, part_id=part.id)
    names = services.model_archive.build_zip(item.id).names
    assert names == ["Кронштейн.stl", "кронштейн (копія).stl"]
    from toolspec.services.model_archive import _free_name
    taken = set()
    assert [_free_name("А", ".stl", taken) for _ in range(3)] == ["А.stl", "А (2).stl",
                                                                  "А (3).stl"]


def test_missing_file_is_reported(services, item_with_models):
    lines = services.spec.list_lines(
        services.catalog.current_revision(item_with_models.id).id)
    services.print_models.model_path(lines[1]).unlink()  # Диск ще не віддав «Пластину»
    result = services.model_archive.build_zip(item_with_models.id)
    assert result.names == ["Кронштейн_ лівий.step"] and result.missing == ["Пластина"]
    services.print_models.model_path(lines[0]).unlink()
    with pytest.raises(CatalogError, match="Жодну 3D-модель"):
        services.model_archive.build_zip(item_with_models.id)


def test_no_models(services, admin, part):
    item = services.catalog.create_item(admin, "ОС-3", "Стенд")
    rev = services.catalog.current_revision(item.id)
    services.spec.add_line(admin, rev.id, part_id=part("Гвинт"))
    assert not services.model_archive.has_models(services.spec.list_lines(rev.id))
    with pytest.raises(CatalogError, match="немає 3D-моделей"):
        services.model_archive.build_zip(item.id)


# ---- кнопка у вкладці ----

def test_button_saves_zip(services, admin, item_with_models, tmp_path, monkeypatch):
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication, QMessageBox
    QApplication.instance() or QApplication([])
    from toolspec.ui import model_zip_export
    from toolspec.ui.common import Session
    from toolspec.ui.spec_tab import SpecTab

    warnings, reports = [], []
    monkeypatch.setattr(QMessageBox, "warning", lambda *a, **k: warnings.append(a[2]))
    target = tmp_path / "out" / "моделі"
    target.parent.mkdir()
    monkeypatch.setattr(model_zip_export, "_ask_path", lambda parent, suggested: target)
    monkeypatch.setattr(model_zip_export, "_report", lambda parent, text: reports.append(text))

    tab = SpecTab(Session(services, admin))
    tab.show_revision(services.catalog.current_revision(item_with_models.id).id, True)
    assert not tab.models_btn.isHidden()
    tab.models_btn.click()
    assert warnings == []
    assert set(_names(target.read_bytes())) == {"Кронштейн_ лівий.step", "Пластина.stl"}
    assert "Збережено 3D-моделей: 2" in reports[0]

    # Виріб без моделей: кнопки не видно.
    other = services.catalog.create_item(admin, "ОС-4", "Інший")
    tab.show_revision(services.catalog.current_revision(other.id).id, True)
    assert tab.models_btn.isHidden()


def test_button_write_error_is_shown(services, admin, item_with_models, tmp_path,
                                     monkeypatch):
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication, QMessageBox, QWidget
    QApplication.instance() or QApplication([])
    from toolspec.ui.common import Session
    from toolspec.ui.model_zip_export import export_models_zip

    warnings = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *a, **k: warnings.append(a[2]))
    missing_dir = tmp_path / "немає" / "a.zip"
    result = export_models_zip(QWidget(), Session(services, admin), item_with_models.id,
                               ask_path=lambda p, s: missing_dir, report=lambda p, t: None)
    assert result is None and "Не вдалося записати" in warnings[0]
