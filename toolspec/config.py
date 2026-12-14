"""Конфігурація програми.

Налаштування лежать у JSON-файлі toolspec.json поруч із main.py. Якщо файлу
немає, береться конфігурація за замовчуванням і файл створюється, щоб його
було видно і зручно правити руками.

Ключі:
- database_url: рядок підключення. Підтримуються
  sqlite:///відносний/шлях.db, sqlite:///C:/абсолютний/шлях.db,
  sqlite:///:memory: (для тестів) і postgresql://user:pass@host:5432/db
  (для майбутнього переносу в Cloud SQL).
- files_dir: папка, де версія 1 тримала фото файлами. Тепер фото і відео
  лежать у базі, а папка потрібна лише щоб при запуску перенести звідти
  старі фото (services/legacy_files.py).
- last_login: логін останнього успішного входу, програма пише його сама.
- theme: кольорова схема, light або dark, програма пише її при перемиканні.

Відносні шляхи рахуються від папки, де лежить файл конфігурації, а не від
поточної папки процесу: інакше запуск з іншого каталогу створив би нову
порожню базу.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

CONFIG_FILE_NAME = "toolspec.json"

DEFAULTS = {
    "database_url": "sqlite:///data/toolspec.db",
    "files_dir": "data/files",
}


@dataclass(frozen=True)
class AppConfig:
    """Розібрана конфігурація з уже абсолютними шляхами."""

    database_url: str
    files_dir: Path
    last_login: str = ""
    theme: str = "light"  # light або dark, див. toolspec/ui/theme.py


def resolve_sqlite_url(url: str, base_dir: Path) -> str:
    """Робить шлях у sqlite-URL абсолютним відносно base_dir.

    Інші URL (postgresql://, sqlite:///:memory:) повертаються без змін.
    """
    prefix = "sqlite:///"
    if not url.startswith(prefix):
        return url
    path_part = url[len(prefix):]
    if path_part == ":memory:":
        return url
    path = Path(path_part)
    if not path.is_absolute():
        path = (base_dir / path).resolve()
    return prefix + path.as_posix()


def load_config(base_dir: Path) -> AppConfig:
    """Читає toolspec.json з base_dir, створює його зі значеннями за замовчуванням, якщо немає.

    Помилки: json.JSONDecodeError, якщо файл зіпсований (краще впасти з
    явною помилкою, ніж тихо відкрити іншу базу).
    """
    config_path = base_dir / CONFIG_FILE_NAME
    data = dict(DEFAULTS)
    if config_path.exists():
        data.update(json.loads(config_path.read_text(encoding="utf-8")))
    else:
        config_path.write_text(
            json.dumps(DEFAULTS, ensure_ascii=False, indent=2), encoding="utf-8"
        )

    files_dir = Path(data["files_dir"])
    if not files_dir.is_absolute():
        files_dir = (base_dir / files_dir).resolve()

    return AppConfig(
        database_url=resolve_sqlite_url(data["database_url"], base_dir),
        files_dir=files_dir,
        last_login=str(data.get("last_login", "")),
        theme=str(data.get("theme", "light")),
    )


def save_setting(base_dir: Path, key: str, value: str) -> None:
    """Змінює один ключ у toolspec.json.

    Файл читається заново і змінюється лише цей ключ, щоб не стерти правки,
    які людина внесла руками, поки програма працювала.
    """
    config_path = base_dir / CONFIG_FILE_NAME
    data = dict(DEFAULTS)
    if config_path.exists():
        data.update(json.loads(config_path.read_text(encoding="utf-8")))
    data[key] = value
    config_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def save_last_login(base_dir: Path, login: str) -> None:
    """Логін останнього успішного входу. Пароль сюди не пишеться ніколи."""
    save_setting(base_dir, "last_login", login)


def save_theme(base_dir: Path, theme: str) -> None:
    save_setting(base_dir, "theme", theme)
