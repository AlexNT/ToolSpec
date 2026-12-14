"""Робоча папка: у зібраному exe дані мають лежати поруч з exe, а не в
тимчасовій папці розпакування PyInstaller."""

import sys
from pathlib import Path

import main


def test_app_dir_from_sources():
    assert main.app_dir() == Path(main.__file__).resolve().parent


def test_app_dir_frozen(monkeypatch, tmp_path):
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(tmp_path / "ToolSpec.exe"))
    assert main.app_dir() == tmp_path.resolve()
