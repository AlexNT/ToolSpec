"""Хешування і перевірка паролів.

Використовується scrypt зі стандартної бібліотеки (hashlib), тож зовнішні
пакети не потрібні. Формат збереженого рядка:

    scrypt$<n>$<r>$<p>$<сіль hex>$<хеш hex>

Параметри пишуться в сам рядок, тому їх можна буде посилити пізніше, а
старі хеші й далі перевірятимуться своїми параметрами.

n = 2**14, r = 8, p = 1: рекомендовані мінімальні параметри для
інтерактивного входу. Пам'ять на одну перевірку 128 * n * r = 16 МБ,
час близько 50 мс, тобто перебір паролів помітно дорогий.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets

_N = 2 ** 14
_R = 8
_P = 1
_SALT_BYTES = 16
_KEY_BYTES = 32
# Вище межі пам'яті за замовчуванням (32 МБ) із запасом під більші n.
_MAXMEM = 64 * 1024 * 1024


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(_SALT_BYTES)
    key = hashlib.scrypt(
        password.encode("utf-8"), salt=salt, n=_N, r=_R, p=_P,
        dklen=_KEY_BYTES, maxmem=_MAXMEM,
    )
    return f"scrypt${_N}${_R}${_P}${salt.hex()}${key.hex()}"


def verify_password(password: str, stored: str) -> bool:
    """True, якщо пароль відповідає хешу. Зіпсований рядок хешу дає False."""
    try:
        algo, n, r, p, salt_hex, key_hex = stored.split("$")
        if algo != "scrypt":
            return False
        expected = bytes.fromhex(key_hex)
        key = hashlib.scrypt(
            password.encode("utf-8"), salt=bytes.fromhex(salt_hex),
            n=int(n), r=int(r), p=int(p), dklen=len(expected), maxmem=_MAXMEM,
        )
    except (ValueError, TypeError):
        return False
    # compare_digest порівнює за сталий час, щоб час відповіді не підказував,
    # скільки перших байтів хешу збіглося.
    return hmac.compare_digest(key, expected)
