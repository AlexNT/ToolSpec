"""Спільне підключення до бази з папки ToolSpec на Google Диску.

Звідки програма бере рядок підключення (resolve_database_url):
1. database_url у toolspec.json цього комп'ютера. Так працює адміністратор
   з підключенням власника бази, яке вміє створювати й оновлювати схему.
2. Інакше файл _налаштування/підключення.json у папці ToolSpec на Диску.
   У ньому рядок обмеженого користувача бази toolspec_app, зашифрований
   парольною фразою (connection_crypto.py). Фразу адміністратор повідомляє
   людям окремо; людина вводить її один раз, далі програма бере її з
   захищеного сховища Windows (secret_store.py). Файл до шифрування мав
   відкритий вигляд {"database_url": ...}; такий теж читається, поки
   адміністратор не оновив доступ.

Ім'я файлу одне для обох видів, і новий вміст пишеться в той самий файл,
а не через перейменування: так Google Диск зберігає ідентифікатор файлу, і
посилання на нього (за ним програма бере файл через вхід у Google) не
ламається.

Адміністратор оновлює доступ клієнтів (update_client_access): новий
випадковий пароль toolspec_app у базі і новий зашифрований файл. Старий
пароль після цього не діє, навіть якщо хтось зберіг копію старого файлу
(Google Диск тримає видалені файли в кошику 30 днів).
"""

from __future__ import annotations

import json
from pathlib import Path

from ..db import Database, DatabaseError, is_postgres_url
from ..db.app_role import app_role_url, new_password, set_app_role_password
from .connection_crypto import MIN_PASSPHRASE, WrongPassphrase, decrypt, encrypt

SHARED_DIR = "_налаштування"
SHARED_FILE = "підключення.json"


class PassphraseRequired(DatabaseError):
    """Потрібна фраза до файлу підключення. wrong=True: збережена чи введена не підійшла."""

    def __init__(self, message: str, wrong: bool = False):
        super().__init__(message)
        self.wrong = wrong


def shared_path(files_root: Path) -> Path:
    return Path(files_root) / SHARED_DIR / SHARED_FILE


def parse_shared_text(text: str, passphrase: str | None, source: str) -> str:
    """Рядок підключення з вмісту файлу (з папки чи завантаженого з Диска).

    source: як назвати файл у повідомленні про помилку.
    Помилки: PassphraseRequired, DatabaseError.
    """
    try:
        data = json.loads(text)
        encrypted = data.get("format") is not None
    except (ValueError, AttributeError) as exc:
        raise DatabaseError(f"Файл {source} пошкоджений, зверніться до адміністратора.") from exc
    if encrypted:
        if not passphrase:
            raise PassphraseRequired("Введіть фразу доступу, яку дав адміністратор.")
        try:
            url = decrypt(text, passphrase)
        except WrongPassphrase as exc:
            raise PassphraseRequired(
                "Фраза не підходить. Можливо, адміністратор її змінив: введіть нову.",
                wrong=True,
            ) from exc
        except ValueError as exc:
            raise DatabaseError(f"Файл {source} пошкоджений, зверніться до адміністратора.") from exc
    else:
        url = str(data.get("database_url", ""))
    url = url.strip()
    if not is_postgres_url(url):
        raise DatabaseError(f"У файлі {source} немає рядка postgresql://, зверніться до адміністратора.")
    return url


def _check_root(files_root: Path | None) -> Path:
    if files_root is None:
        raise DatabaseError("Вкажіть папку ToolSpec на Google Диску.")
    if not Path(files_root).is_dir():
        raise DatabaseError(f"Папка {files_root} недоступна. Перевірте, що Google Диск запущений.")
    return Path(files_root)


def read_shared_connection(files_root: Path | None, passphrase: str | None) -> str:
    """Рядок підключення з папки на Диску.

    Помилки: PassphraseRequired (фрази немає або вона не підходить),
    DatabaseError з поясненням для людини (немає папки, файлу, файл зіпсований).
    """
    root = _check_root(files_root)
    path = shared_path(root)
    if not path.is_file():
        raise DatabaseError(
            f"У папці {root} немає файлу {SHARED_DIR}\\{SHARED_FILE}. Можливо, Google Диск"
            " ще не синхронізував папку, вибрано не ту папку або адміністратор не дав"
            " вам доступу."
        )
    return parse_shared_text(path.read_text(encoding="utf-8"), passphrase, str(path))


def write_shared_connection(files_root: Path, url: str, passphrase: str) -> Path:
    """Шифрує рядок фразою і записує в той самий файл (див. опис модуля).

    Спершу шифрування, потім один запис невеликого тексту: напівзаписаний
    файл можливий лише при збої посеред запису кількох сотень байт.
    Помилки: DatabaseError (не той рядок), ValueError (коротка фраза).
    """
    if not is_postgres_url(url):
        raise DatabaseError("Рядок має починатись з postgresql:// або postgres://")
    text = encrypt(url, passphrase)
    path = shared_path(files_root)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as out:
        out.write(text)
    return path


def update_client_access(owner_url: str, files_root: Path, passphrase: str) -> Path:
    """Новий пароль toolspec_app у базі і новий зашифрований файл (робить адміністратор).

    Спершу перевіряється фраза і папка, потім міняється пароль: інакше при
    помилці запису файлу клієнти лишились би зі старим паролем, який уже
    не діє. Якщо запис файлу все ж впаде після зміни пароля, досить
    повторити дію.
    """
    if len(passphrase) < MIN_PASSPHRASE:
        raise ValueError(f"Фраза має бути не коротша за {MIN_PASSPHRASE} символів")
    root = _check_root(files_root)
    password = new_password()
    db = Database(owner_url)
    try:
        set_app_role_password(db, password)
    except DatabaseError:
        raise
    except Exception as exc:
        raise DatabaseError(f"Не вдалось змінити пароль {exc.__class__.__name__}: {exc}") from exc
    finally:
        db.close()
    return write_shared_connection(root, app_role_url(owner_url, password), passphrase)


def resolve_database_url(own_url: str, files_root: Path | None,
                         passphrase: str | None = None) -> str:
    """Підключення цього комп'ютера: власний рядок або спільний з папки на Диску."""
    if is_postgres_url(own_url):
        return own_url
    return read_shared_connection(files_root, passphrase)
