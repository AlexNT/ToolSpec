"""Дані користувача живуть поза папкою збірки, і збірка їх не чіпає."""

import re
from pathlib import Path

from toolspec.paths import migrate_old_location, prepare_data_dir, resolve_data_dir

ROOT = Path(__file__).resolve().parent.parent


def test_data_dir_is_appdata_or_override(tmp_path):
    assert resolve_data_dir({"APPDATA": str(tmp_path)}) == tmp_path / "ToolSpec"
    assert resolve_data_dir({"TOOLSPEC_DATA_DIR": str(tmp_path / "x")}) == (tmp_path / "x").resolve()


def test_data_dir_not_inside_build_output(tmp_path):
    data = resolve_data_dir({"APPDATA": str(tmp_path)})
    for build_dir in (ROOT / "dist", ROOT / "build"):
        assert build_dir.resolve() not in data.resolve().parents


def test_old_data_copied_once_and_never_overwritten(tmp_path):
    old, new = tmp_path / "dist", tmp_path / "appdata"
    (old / "data").mkdir(parents=True)
    (old / "data" / "toolspec.db").write_bytes(b"old base")
    (old / "toolspec.json").write_text("{}")
    assert migrate_old_location(old, new)
    assert (new / "data" / "toolspec.db").read_bytes() == b"old base"
    assert (old / "data" / "toolspec.db").exists()  # старе місце лишається копією

    # Нові дані не перезаписуються старими при наступному запуску.
    (new / "data" / "toolspec.db").write_bytes(b"new base")
    assert not migrate_old_location(old, new)
    assert (new / "data" / "toolspec.db").read_bytes() == b"new base"


def test_prepare_creates_folder(tmp_path):
    folder = prepare_data_dir(tmp_path / "app", {"TOOLSPEC_DATA_DIR": str(tmp_path / "d")})
    assert folder.is_dir()


def test_build_script_never_deletes_data():
    """build.ps1 і ToolSpec.spec не містять команд видалення і не згадують папку даних."""
    for name in ("build.ps1", "ToolSpec.spec"):
        text = (ROOT / name).read_text(encoding="utf-8-sig").lower()
        # \b, щоб не ловити «--noconfirm --clean» як «rm -».
        for pattern in (r"remove-item", r"\brmdir\b", r"\bdel\s", r"\brm\s+-", r"toolspec\.db", r"appdata"):
            assert not re.search(pattern, text), f"{name}: {pattern}"
