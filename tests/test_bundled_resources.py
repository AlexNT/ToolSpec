"""Файли входу Google вбудовуються в exe і читаються з його розпакованої папки.

Помилка 16.12.2026: exe, перенесений на інший ПК, казав «У цій збірці немає
налаштувань входу Google». Збірку робили на ПК без resources/google_client.json,
а ToolSpec.spec тоді мовчки пропускав відсутні файли.
"""

import sys
from pathlib import Path

from toolspec.services.google_auth import load_org_settings
from toolspec.ui import resources

ROOT = Path(__file__).resolve().parent.parent


def test_frozen_exe_reads_from_meipass_not_exe_folder(monkeypatch, tmp_path):
    """У exe ресурси беруться з sys._MEIPASS, папка самого exe не важить."""
    unpacked = tmp_path / "_MEI123"
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "_MEIPASS", str(unpacked), raising=False)
    monkeypatch.setattr(sys, "executable", str(tmp_path / "empty" / "ToolSpec.exe"))
    assert resources.resources_dir() == unpacked / "resources"


def test_missing_files_give_none(tmp_path):
    """Без файлів load_org_settings повертає None, на це app.py і показує помилку."""
    assert load_org_settings(tmp_path) is None


def test_spec_refuses_build_without_google_files():
    text = (ROOT / "ToolSpec.spec").read_text(encoding="utf-8")
    assert "raise SystemExit" in text
    # Старий варіант з фільтром «if ... is_file()» у списку datas збирав exe без входу.
    assert "if Path(\"resources\", name).is_file()]" not in text
    for name in ("google_client.json", "organization.json"):
        assert name in text


def test_build_script_checks_google_files():
    text = (ROOT / "build.ps1").read_text(encoding="utf-8-sig")
    assert "google_client.json" in text and "organization.json" in text
    assert "check_exe_resources.py" in text


def test_check_exe_reports_missing(monkeypatch):
    """Перевірка готового exe називає файли, яких бракує в архіві."""
    sys.path.insert(0, str(ROOT / "tools"))
    try:
        import check_exe_resources
    finally:
        sys.path.pop(0)

    class FakeReader:
        def __init__(self, path):
            self.toc = {"resources\\toolspec.ico": None, "resources\\organization.json": None}

    import PyInstaller.archive.readers as readers
    monkeypatch.setattr(readers, "CArchiveReader", FakeReader)
    assert check_exe_resources.missing_in_exe("x.exe") == ["resources/google_client.json"]
    assert check_exe_resources.main(["", "x.exe"]) == 1
