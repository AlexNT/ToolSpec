"""Збереження секретів у захищеному сховищі Windows (DPAPI).

Що тут зберігається: фраза до файлу підключення (passphrase.dpapi) і
токен оновлення входу Google (google_token.dpapi). Програма шифрує їх
функцією Windows CryptProtectData: розшифрувати може лише той самий
користувач Windows на тому самому комп'ютері. Файли лежать у папці даних
(%APPDATA%\\ToolSpec). Скопійовані на інший комп'ютер чи відкриті іншим
користувачем Windows, вони марні.

Виклик через ctypes, без сторонніх пакетів: crypt32.dll є в кожній Windows.
"""

from __future__ import annotations

import ctypes
import sys
from ctypes import wintypes
from pathlib import Path

FILE_NAME = "passphrase.dpapi"
# Додаткова «сіль» DPAPI: дані, захищені іншою програмою цього ж
# користувача без цього значення, тут не розшифруються і навпаки.
_ENTROPY = b"ToolSpec connection passphrase"
# CRYPTPROTECT_UI_FORBIDDEN: ніколи не показувати діалог Windows.
_UI_FORBIDDEN = 0x1


class _Blob(ctypes.Structure):
    _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]


def _blob(data: bytes) -> _Blob:
    buffer = ctypes.create_string_buffer(data, len(data))
    return _Blob(len(data), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_char)))


def _call(func_name: str, data: bytes) -> bytes:
    if sys.platform != "win32":
        raise OSError("Захищене сховище фрази є лише у Windows")
    kernel32 = ctypes.windll.kernel32
    # Типи аргументів задано явно: без них ctypes на 64-бітній Windows
    # обрізав би вказівники до 32 біт.
    kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    kernel32.LocalFree.restype = ctypes.c_void_p
    func = getattr(ctypes.windll.crypt32, func_name)
    func.argtypes = [ctypes.POINTER(_Blob), ctypes.c_void_p, ctypes.POINTER(_Blob),
                     ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(_Blob)]
    func.restype = wintypes.BOOL
    source, entropy, result = _blob(data), _blob(_ENTROPY), _Blob()
    # Обидві функції: (дані, опис, entropy, reserved, prompt, flags, результат).
    # Опис не потрібен, тому None в обох.
    if not func(ctypes.byref(source), None, ctypes.byref(entropy), None, None,
                _UI_FORBIDDEN, ctypes.byref(result)):
        raise OSError(f"{func_name}: помилка Windows {ctypes.GetLastError()}")
    try:
        return ctypes.string_at(result.pbData, result.cbData)
    finally:
        kernel32.LocalFree(result.pbData)


def save_secret(data_dir: Path, file_name: str, value: str) -> None:
    (Path(data_dir) / file_name).write_bytes(_call("CryptProtectData", value.encode("utf-8")))


def load_secret(data_dir: Path, file_name: str) -> str | None:
    """Збережене значення або None (немає, пошкоджене чи збережене іншим користувачем Windows)."""
    path = Path(data_dir) / file_name
    if not path.is_file():
        return None
    try:
        return _call("CryptUnprotectData", path.read_bytes()).decode("utf-8")
    except (OSError, UnicodeDecodeError):
        return None


def forget_secret(data_dir: Path, file_name: str) -> None:
    (Path(data_dir) / file_name).unlink(missing_ok=True)


def save_passphrase(data_dir: Path, passphrase: str) -> None:
    save_secret(data_dir, FILE_NAME, passphrase)


def load_passphrase(data_dir: Path) -> str | None:
    return load_secret(data_dir, FILE_NAME)


def forget_passphrase(data_dir: Path) -> None:
    """Прибирає збережену фразу (після того як вона перестала підходити)."""
    forget_secret(data_dir, FILE_NAME)
