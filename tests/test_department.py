"""Назва відділу вгорі головного вікна (поле department в organization.json).

Перевіряє читання поля з файлу, поведінку без нього і те, що вікно показує
назву в заголовку та написом на панелі дій в обох темах.
"""

import json

import pytest

pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication  # noqa: E402

from toolspec.ui.common import Session  # noqa: E402
from toolspec.ui.main_window import MainWindow  # noqa: E402
from toolspec.ui.resources import department_name, resources_dir  # noqa: E402
from toolspec.ui.theme import DARK, LIGHT, apply_theme  # noqa: E402
from toolspec.version import version_label  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def test_department_from_organization_json(tmp_path):
    (tmp_path / "organization.json").write_text(
        json.dumps({"domain": "x.com", "department": "  Production Support "}), encoding="utf-8")
    assert department_name(tmp_path) == "Production Support"


def test_department_missing_or_broken(tmp_path):
    # Файлу немає.
    assert department_name(tmp_path) == ""
    # Поля немає.
    (tmp_path / "organization.json").write_text('{"domain": "x.com"}', encoding="utf-8")
    assert department_name(tmp_path) == ""
    # Поле не рядок.
    (tmp_path / "organization.json").write_text('{"department": 5}', encoding="utf-8")
    assert department_name(tmp_path) == ""
    # Зіпсований JSON не має валити запуск.
    (tmp_path / "organization.json").write_text("{не json", encoding="utf-8")
    assert department_name(tmp_path) == ""


def test_bundled_organization_has_department():
    """Файл, що йде в exe, містить назву відділу, яку просив Oleksii."""
    assert department_name(resources_dir()) == "Production Support"


@pytest.mark.parametrize("theme", [LIGHT, DARK])
def test_main_window_shows_department(qapp, services, designer, theme):
    apply_theme(qapp, theme)
    try:
        window = MainWindow(Session(services, designer), theme, department="Production Support")
        assert window.windowTitle().startswith(
            f"ToolSpec {version_label()} · Production Support: ")
        label = window.department_label
        assert label.text() == "Production Support"
        assert label.font().bold()
        # Напис справді на панелі дій, а не лише створений.
        assert label.parent() is not None
        # Колір не задано жорстко: текст бере WindowText поточної палітри.
        assert label.palette().color(label.foregroundRole()) == qapp.palette().windowText().color()
        assert "\u2014" not in window.windowTitle() and "\u2013" not in window.windowTitle()
        window.close()
    finally:
        apply_theme(qapp, LIGHT)


def test_main_window_without_department(qapp, services, designer):
    window = MainWindow(Session(services, designer), department="")
    assert window.windowTitle().startswith(f"ToolSpec {version_label()}: ")
    assert window.department_label.parent() is None
    window.close()


def test_main_window_reads_department_by_default(qapp, services, designer):
    window = MainWindow(Session(services, designer))
    assert window.department_label.text() == "Production Support"
    window.close()
