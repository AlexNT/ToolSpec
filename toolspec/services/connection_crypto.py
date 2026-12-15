"""Шифрування файлу спільного підключення парольною фразою.

Файл _налаштування/підключення.enc.json у папці ToolSpec на Google Диску
містить рядок підключення користувача бази toolspec_app. Без шифрування
пароль бази міг би прочитати будь-хто з доступом до папки. Тепер для цього
потрібна ще й фраза, яку адміністратор повідомляє людям окремо.

Як шифрується:
- ключ 32 байти виводиться з фрази через scrypt (n=2**15, r=8, p=1, сіль
  16 випадкових байт). scrypt навмисно повільний і їсть 32 МБ пам'яті, щоб
  перебір фраз був дорогим;
- рядок шифрується AES-256-GCM з випадковим nonce 12 байт. GCM ще й
  перевіряє цілісність: неправильна фраза чи пошкоджений файл дають
  помилку, а не сміття.
Параметри scrypt пишуться у файл, тож їх можна буде посилити, не
ламаючи старі файли.

Стійкість тримається на фразі: коротку фразу з файлу можна підібрати. Тому
мінімальна довжина MIN_PASSPHRASE.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

FORMAT = "toolspec-connection-v1"
MIN_PASSPHRASE = 10
_SCRYPT = {"n": 2**15, "r": 8, "p": 1}
# Межа пам'яті для hashlib.scrypt: 128 * r * n = 32 МБ плюс запас.
_MAXMEM = 64 * 1024 * 1024


class WrongPassphrase(Exception):
    """Фраза не підходить до файлу (або файл пошкоджений)."""


def _b64(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")


def _key(passphrase: str, salt: bytes, n: int, r: int, p: int) -> bytes:
    return hashlib.scrypt(passphrase.encode("utf-8"), salt=salt, n=n, r=r, p=p,
                          maxmem=_MAXMEM, dklen=32)


def encrypt(url: str, passphrase: str) -> str:
    """Текст файлу (JSON) з зашифрованим рядком підключення."""
    if len(passphrase) < MIN_PASSPHRASE:
        raise ValueError(f"Фраза має бути не коротша за {MIN_PASSPHRASE} символів")
    salt, nonce = os.urandom(16), os.urandom(12)
    key = _key(passphrase, salt, **_SCRYPT)
    # FORMAT як додаткові дані GCM: файл іншого формату не розшифрується тихо.
    sealed = AESGCM(key).encrypt(nonce, url.encode("utf-8"), FORMAT.encode())
    return json.dumps({
        "format": FORMAT, "kdf": "scrypt", **_SCRYPT,
        "salt": _b64(salt), "nonce": _b64(nonce), "ciphertext": _b64(sealed),
    }, indent=2)


def decrypt(text: str, passphrase: str) -> str:
    """Рядок підключення з тексту файлу.

    Помилки: WrongPassphrase (не та фраза або файл змінено), ValueError
    (це не файл підключення ToolSpec).
    """
    try:
        data = json.loads(text)
        if data.get("format") != FORMAT or data.get("kdf") != "scrypt":
            raise ValueError("невідомий формат")
        salt = base64.b64decode(data["salt"])
        nonce = base64.b64decode(data["nonce"])
        sealed = base64.b64decode(data["ciphertext"])
        params = {k: int(data[k]) for k in ("n", "r", "p")}
    except (ValueError, KeyError, TypeError) as exc:
        raise ValueError("Файл підключення пошкоджений або іншого формату") from exc
    key = _key(passphrase, salt, **params)
    try:
        return AESGCM(key).decrypt(nonce, sealed, FORMAT.encode()).decode("utf-8")
    except InvalidTag as exc:
        raise WrongPassphrase("Фраза не підходить до файлу підключення") from exc
