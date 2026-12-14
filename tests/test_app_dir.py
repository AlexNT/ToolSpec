"""Папка програми: у зібраному exe це папка exe, а не тимчасова папка
розпакування PyInstaller. Звідти копіюються дані старих версій."""

import sys
from pathlib import Path

import main


def test_app_dir_from_sources():
    assert main.app_dir() == Path(main.__file__).resolve().parent


def test_app_dir_frozen(monkeypatch, tmp_path):
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(tmp_path / "ToolSpec.exe"))
    assert main.app_dir() == tmp_path.resolve()
