"""Перенос фото версії 1 з папки data/files у базу.

У версії 1 фото лежали файлами, а в photos.file_path був шлях відносно
files_dir. Схема v3 додала таблицю files, але шар бази не знає, де була
папка, тому вміст переносить ця функція при кожному запуску. Коли
переносити нічого, вона робить один короткий запит.

Файли на диску не видаляються: це резервна копія на випадок, якщо з
переносом щось не так. Папку data/files можна прибрати руками, коли
переконаєтесь, що всі фото видно в програмі.
"""

from __future__ import annotations

from pathlib import Path

from ..db import Repositories


def migrate_legacy_files(repos: Repositories, files_dir: Path) -> tuple[int, list[str]]:
    """Повертає (скільки перенесено, шляхи, яких не знайшлося на диску).

    Фото без файлу лишається в базі зі старим шляхом, інтерфейс покаже
    «файл не знайдено»; запис не видаляється, щоб не втратити підпис.
    """
    moved, missing = 0, []
    for row in repos.media.list_legacy_photos():
        path = Path(files_dir) / row["file_path"]
        if not path.is_file():
            missing.append(row["file_path"])
            continue
        with repos.db.transaction():
            file_id = repos.files.add(path.name, path.suffix.lower(), path.read_bytes())
            repos.media.attach_file(row["id"], file_id)
        moved += 1
    return moved, missing
