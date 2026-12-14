"""Читання конфігурації і формати чисел. Фото і відео в test_media.py."""

import json

from toolspec.config import load_config
from toolspec.models import format_money, parse_money


def test_config_created_with_relative_paths(tmp_path):
    cfg = load_config(tmp_path)
    assert (tmp_path / "toolspec.json").exists()
    assert cfg.database_url == "sqlite:///" + (tmp_path / "data" / "toolspec.db").resolve().as_posix()
    assert cfg.files_dir == (tmp_path / "data" / "files").resolve()


def test_config_keeps_postgres_url(tmp_path):
    url = "postgresql://user:pw@10.0.0.5:5432/toolspec"
    (tmp_path / "toolspec.json").write_text(json.dumps({"database_url": url}))
    assert load_config(tmp_path).database_url == url


def test_money_format():
    assert format_money(123450) == "1 234,50"
    assert format_money(None) == "-"
    assert parse_money("1 234,5") == 123450
    assert parse_money("") == 0


def test_last_login_saved_without_password(tmp_path):
    from toolspec.config import save_last_login

    (tmp_path / "toolspec.json").write_text(json.dumps({"files_dir": "photos"}))
    save_last_login(tmp_path, "kostya")
    saved = json.loads((tmp_path / "toolspec.json").read_text(encoding="utf-8"))
    assert saved["last_login"] == "kostya"
    assert saved["files_dir"] == "photos"  # інші ключі не стерті
    assert not any("pass" in key for key in saved)
    assert load_config(tmp_path).last_login == "kostya"


def test_theme_saved(tmp_path):
    from toolspec.config import save_theme

    assert load_config(tmp_path).theme == "light"
    save_theme(tmp_path, "dark")
    assert load_config(tmp_path).theme == "dark"
