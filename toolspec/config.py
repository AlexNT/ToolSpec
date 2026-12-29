"""Конфігурація програми.

Налаштування лежать у JSON-файлі toolspec.json у папці даних (%APPDATA%\\ToolSpec,
див. paths.py). Якщо файлу немає, він створюється з порожнім підключенням,
і програма при старті просить його вказати.

Ключі:
- database_url: рядок підключення до спільної бази PostgreSQL (Neon),
  postgresql://user:pass@host/db?sslmode=require. Містить пароль і живе
  лише тут, у папці даних користувача; у код, README і git не потрапляє.
  Задається у вікні «База даних» (ui/db_settings_dialog.py). Програма
  працює лише з PostgreSQL (рішення Oleksii, 15.12.2026). sqlite:///...
  шар бази ще розуміє, але тільки для тестів.
- files_root: спільна папка для фото і відео, яку синхронізує Google Диск
  (services/file_store.py), задана вручну. Абсолютний шлях на цьому
  комп'ютері: на іншому Диск може стояти за іншим шляхом, тому в базі лише
  шляхи відносно неї. Порожньо (звичайний випадок): програма знаходить
  папку сама там, де лежить файл налаштувань (services/drive_folder.py).
- files_dir: папка, де версія 1 тримала фото файлами. Потрібна лише щоб
  при запуску перенести звідти старі фото (services/legacy_files.py).
- last_login: логін останнього успішного входу, програма пише його сама.
- theme: кольорова схема, light або dark, програма пише її при перемиканні.
- usd_rate, usd_rate_date: останній отриманий курс долара НБУ (гривень за
  1 $, рядком «45.2247») і його дата «21.12.2026». Програма пише їх сама
  (ui/rate_updater.py) і бере, поки нового курсу з мережі немає.
- picker_group: id групи номенклатури, в якій востаннє вибрали позицію для
  рядка специфікації, або -1 «Усі позиції», -2 «Без групи» (числа з
  ui/part_groups_panel.py). Програма пише його сама (ui/part_picker.py).
- column_widths: ширина стовпців, виставлена мишею, у пікселях:
  {"spec": {"Назва": 300}}, таблиця, потім назва стовпця. Програма пише їх
  сама (ui/column_widths.py); стовпці, яких тут немає, мають ширину за вмістом.

Відносні шляхи рахуються від папки, де лежить файл конфігурації, а не від
поточної папки процесу.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

CONFIG_FILE_NAME = "toolspec.json"

DEFAULTS = {
    "database_url": "",
    "files_dir": "data/files",
}


@dataclass(frozen=True)
class AppConfig:
    """Розібрана конфігурація з уже абсолютними шляхами."""

    database_url: str
    files_dir: Path
    files_root: Path | None = None
    last_login: str = ""
    theme: str = "light"  # light або dark, див. toolspec/ui/theme.py
    usd_rate: str = ""       # кеш курсу НБУ, див. services/exchange_rate.py
    usd_rate_date: str = ""
    picker_group: int | None = None  # None: ще нічого не вибирали
    # Таблиця -> назва стовпця -> пікселі, див. ui/column_widths.py.
    column_widths: dict[str, dict[str, int]] = field(default_factory=dict)


def resolve_sqlite_url(url: str, base_dir: Path) -> str:
    """Робить шлях у sqlite-URL абсолютним відносно base_dir (лише тести і старі файли).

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


def _int_or_none(value) -> int | None:
    """Ціле число або None. Зіпсоване руками значення дрібного налаштування
    не має заважати запуску програми."""
    try:
        return int(value)
    except (TypeError, ValueError, OverflowError):
        return None


def _column_widths(value) -> dict[str, dict[str, int]]:
    """Ширини стовпців без зіпсованих записів: лишаються тільки цілі додатні.

    Відкинутий стовпець просто матиме ширину за вмістом. bool у Python теж
    int, тому тип порівнюється точно.
    """
    if not isinstance(value, dict):
        return {}
    return {
        table: {name: width for name, width in columns.items()
                if type(width) is int and width > 0}
        for table, columns in value.items() if isinstance(columns, dict)
    }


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

    database_url = resolve_sqlite_url(str(data["database_url"]).strip(), base_dir)
    files_root = str(data.get("files_root", "")).strip()
    return AppConfig(
        files_root=Path(files_root) if files_root else None,
        database_url=database_url,
        files_dir=files_dir,
        last_login=str(data.get("last_login", "")),
        theme=str(data.get("theme", "light")),
        usd_rate=str(data.get("usd_rate", "")),
        usd_rate_date=str(data.get("usd_rate_date", "")),
        picker_group=_int_or_none(data.get("picker_group")),
        column_widths=_column_widths(data.get("column_widths")),
    )


def save_setting(base_dir: Path, key: str, value: str) -> None:
    """Змінює один ключ у toolspec.json.

    Файл читається заново і змінюється лише цей ключ, щоб не стерти правки,
    які людина внесла руками, поки програма працювала.
    """
    save_settings(base_dir, {key: value})


def _read_raw(base_dir: Path) -> dict:
    """Поточний вміст toolspec.json поверх значень за замовчуванням."""
    config_path = base_dir / CONFIG_FILE_NAME
    data = dict(DEFAULTS)
    if config_path.exists():
        data.update(json.loads(config_path.read_text(encoding="utf-8")))
    return data


def save_settings(base_dir: Path, values: dict) -> None:
    """Як save_setting, але кілька ключів за один запис файлу."""
    config_path = base_dir / CONFIG_FILE_NAME
    data = _read_raw(base_dir)
    data.update(values)
    config_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def save_last_login(base_dir: Path, login: str) -> None:
    """Логін останнього успішного входу. Пароль сюди не пишеться ніколи."""
    save_setting(base_dir, "last_login", login)


def save_database_url(base_dir: Path, url: str) -> None:
    """Новий рядок підключення. Діє з наступного відкриття бази."""
    save_setting(base_dir, "database_url", url)


def save_files_root(base_dir: Path, folder: Path | None) -> None:
    save_setting(base_dir, "files_root", str(folder) if folder else "")


def save_theme(base_dir: Path, theme: str) -> None:
    save_setting(base_dir, "theme", theme)


def save_picker_group(base_dir: Path, group: int) -> None:
    """Група, з якої вікно вибору позиції відкриється наступного разу."""
    save_settings(base_dir, {"picker_group": group})


def save_column_width(base_dir: Path, table: str, column: str, width: int | None) -> None:
    """Ширина одного стовпця; None прибирає запис (знову за вмістом).

    Решта ширин береться з файлу, а не з пам'яті: друга відкрита копія
    програми могла тим часом записати свої.
    """
    widths = _column_widths(_read_raw(base_dir).get("column_widths"))
    columns = widths.setdefault(table, {})
    if width is None:
        columns.pop(column, None)
    else:
        columns[column] = width
    save_settings(base_dir, {"column_widths": widths})


def save_usd_rate(base_dir: Path, rate: float, date: str) -> None:
    """Кеш курсу НБУ: курс з чотирма знаками, як його дає НБУ, і дата курсу."""
    save_settings(base_dir, {"usd_rate": f"{rate:.4f}", "usd_rate_date": date})
