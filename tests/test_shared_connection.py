"""Файл спільного підключення на Диску: шифрування фразою, фраза в DPAPI, оновлення доступу."""

import json
import sys

import pytest

from toolspec.db import DatabaseError
from toolspec.db.app_role import app_role_url, new_password, set_app_role_password
from toolspec.services import connection_crypto, secret_store, shared_connection
from toolspec.services.connection_crypto import WrongPassphrase
from toolspec.services.shared_connection import (
    PassphraseRequired, read_shared_connection, resolve_database_url, write_shared_connection,
)

URL = "postgresql://toolspec_app:Secret123@ep-x-pooler.neon.tech/neondb?sslmode=require"
PHRASE = "сім слонів на мосту"


def test_encrypt_roundtrip_and_no_plaintext():
    text = connection_crypto.encrypt(URL, PHRASE)
    assert "Secret123" not in text and "toolspec_app" not in text
    assert connection_crypto.decrypt(text, PHRASE) == URL
    # Той самий рядок щоразу шифрується інакше (нова сіль і nonce).
    assert connection_crypto.encrypt(URL, PHRASE) != text


def test_wrong_phrase_and_tampering():
    text = connection_crypto.encrypt(URL, PHRASE)
    with pytest.raises(WrongPassphrase):
        connection_crypto.decrypt(text, "сім слонів на мості")
    data = json.loads(text)
    data["ciphertext"] = data["ciphertext"][:-4] + ("AAAA" if data["ciphertext"][-4:] != "AAAA" else "BBBB")
    with pytest.raises(WrongPassphrase):
        connection_crypto.decrypt(json.dumps(data), PHRASE)
    with pytest.raises(ValueError):
        connection_crypto.decrypt("{}", PHRASE)
    with pytest.raises(ValueError, match="коротша"):
        connection_crypto.encrypt(URL, "коротка")


def test_shared_file_needs_phrase(tmp_path):
    (tmp_path / "_налаштування").mkdir()
    plain = shared_connection.shared_path(tmp_path)
    plain.write_text(json.dumps({"database_url": URL}), encoding="utf-8")
    # Поки адміністратор не оновив доступ, старий відкритий файл ще читається.
    assert read_shared_connection(tmp_path, None) == URL

    path = write_shared_connection(tmp_path, URL, PHRASE)
    assert path == plain  # той самий файл: посилання на Диску не ламається
    assert "Secret123" not in path.read_text(encoding="utf-8")

    with pytest.raises(PassphraseRequired) as err:
        resolve_database_url("", tmp_path, None)
    assert not err.value.wrong
    with pytest.raises(PassphraseRequired) as err:
        resolve_database_url("", tmp_path, "не та фраза")
    assert err.value.wrong
    assert resolve_database_url("", tmp_path, PHRASE) == URL
    # Адміністратор з власним рядком фрази не потребує.
    own = URL.replace("toolspec_app", "owner")
    assert resolve_database_url(own, tmp_path, None) == own


def test_shared_file_errors_are_clear(tmp_path):
    with pytest.raises(DatabaseError, match="Вкажіть папку"):
        resolve_database_url("", None)
    with pytest.raises(DatabaseError, match="недоступна"):
        resolve_database_url("", tmp_path / "нема")
    with pytest.raises(DatabaseError, match="не синхронізував"):
        resolve_database_url("", tmp_path)
    shared_connection.shared_path(tmp_path).parent.mkdir()
    shared_connection.shared_path(tmp_path).write_text("{не json", encoding="utf-8")
    with pytest.raises(DatabaseError, match="пошкоджений"):
        read_shared_connection(tmp_path, PHRASE)
    with pytest.raises(DatabaseError):
        write_shared_connection(tmp_path, "sqlite:///x.db", PHRASE)


@pytest.mark.skipif(sys.platform != "win32", reason="DPAPI є лише у Windows")
def test_phrase_kept_in_windows_store(tmp_path):
    assert secret_store.load_passphrase(tmp_path) is None
    secret_store.save_passphrase(tmp_path, PHRASE)
    stored = (tmp_path / secret_store.FILE_NAME).read_bytes()
    assert PHRASE.encode("utf-8") not in stored
    assert secret_store.load_passphrase(tmp_path) == PHRASE
    # Пошкоджений файл не валить програму, а просто означає «фрази немає».
    (tmp_path / secret_store.FILE_NAME).write_bytes(b"\x00" * 20)
    assert secret_store.load_passphrase(tmp_path) is None
    secret_store.forget_passphrase(tmp_path)
    assert not (tmp_path / secret_store.FILE_NAME).exists()


def test_update_client_access(tmp_path, monkeypatch):
    """Новий пароль ролі і новий файл. Справжню роль у тестах не чіпаємо: це
    відрізало б робочих клієнтів, тому зміна пароля підмінена."""
    calls = []

    class FakeDb:
        def __init__(self, url):
            calls.append(("connect", url))

        def close(self):
            pass

    monkeypatch.setattr(shared_connection, "Database", FakeDb)
    monkeypatch.setattr(shared_connection, "set_app_role_password",
                        lambda db, pw: calls.append(("password", pw)))
    owner = "postgresql://neondb_owner:OwnerPw@ep-x-pooler.neon.tech/neondb?sslmode=require"
    with pytest.raises(ValueError):
        shared_connection.update_client_access(owner, tmp_path, "коротка")
    assert calls == []  # коротка фраза: пароль у базі не змінено

    path = shared_connection.update_client_access(owner, tmp_path, PHRASE)
    password = calls[-1][1]
    url = connection_crypto.decrypt(path.read_text(encoding="utf-8"), PHRASE)
    assert url == f"postgresql://toolspec_app:{password}@ep-x-pooler.neon.tech/neondb?sslmode=require"
    assert "OwnerPw" not in path.read_text(encoding="utf-8")


def test_app_role_password_rules():
    assert len(new_password()) >= 30 and new_password() != new_password()
    with pytest.raises(ValueError):
        set_app_role_password(None, "x'; DROP TABLE items; --aaaaaaaaaaaaaa")
    assert app_role_url("postgresql://o:p@h/db?s=1", "abc") == "postgresql://toolspec_app:abc@h/db?s=1"
