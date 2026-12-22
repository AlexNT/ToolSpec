"""Номер версії програми: формат, числа для exe і показ у заголовках вікон."""

import re
from pathlib import Path
from types import SimpleNamespace

import pytest

pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication  # noqa: E402

import toolspec  # noqa: E402
from toolspec.ui.common import Session  # noqa: E402
from toolspec.ui.login_dialog import GoogleSignInDialog  # noqa: E402
from toolspec.ui.main_window import MainWindow  # noqa: E402
from toolspec.version import VERSION, exe_name, version_label, windows_version  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def test_version_format():
    # Конкретний номер не перевіряємо, інакше тест падав би після кожного підняття.
    assert re.fullmatch(r"v[0-9]+\.[0-9]+", version_label())
    assert toolspec.__version__ == VERSION


def test_windows_version():
    assert windows_version("1.0") == (1, 0, 0, 0)
    assert windows_version("2.13") == (2, 13, 0, 0)


@pytest.mark.parametrize("bad", ["", "1", "v1.0", "1.0.0", "1.x", "1.70000"])
def test_windows_version_rejects_bad(bad):
    with pytest.raises(ValueError):
        windows_version(bad)


def test_spec_takes_version_from_module():
    """Версія в exe береться з version.py, а не вписана у .spec руками."""
    text = (ROOT / "ToolSpec.spec").read_text(encoding="utf-8")
    assert "from toolspec.version import" in text
    assert "version=_version_info" in text
    assert "name=exe_name()" in text


def test_exe_name_has_version():
    assert exe_name("1.0") == "ToolSpec_v1.0.exe"
    assert exe_name("1.10") == "ToolSpec_v1.10.exe"
    assert exe_name() == f"ToolSpec_{version_label()}.exe"


def test_build_script_uses_versioned_name():
    """build.ps1 перевіряє щойно зібраний файл, а не стару збірку без номера."""
    text = (ROOT / "build.ps1").read_text(encoding="utf-8-sig")
    assert "from toolspec.version import exe_name" in text
    assert "ToolSpec.exe" not in text


def test_main_window_title_has_version(qapp, services, designer):
    window = MainWindow(Session(services, designer), department="")
    assert window.windowTitle().startswith(f"ToolSpec {version_label()}: ")
    window.close()


def test_login_window_title_has_version(qapp):
    google = SimpleNamespace(org=SimpleNamespace(domain="example.com"))
    dialog = GoogleSignInDialog(google)
    assert dialog.windowTitle() == f"ToolSpec {version_label()}: вхід"
    dialog.close()
