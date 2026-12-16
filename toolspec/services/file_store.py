"""Сховище фото і відео в спільній папці (Google Диск).

Вміст файлів лежить не в базі, а в папці, яку синхронізує Google Диск
(у Oleksii це d:\\GoogleDisk(ganymede@taf-ua.com)\\ToolSpec). Це та сама
папка, де лежить файл налаштувань _налаштування\\підключення.json, і
програма знаходить її сама (drive_folder.py); toolspec.json (files_root)
лише перекриває знайдене, якщо людина вказала папку вручну. На кожному
комп'ютері Диск може стояти за іншим шляхом, тому в базі (files.rel_path) лише шлях відносно кореня, з прямими
слешами: «Стенди/Електроніка/ОС-1/Плата_3f9c2a1b7d4e.jpg».

Розкладка: <корінь>/<каталоги виробу>/<позначення виробу>/<файл>. Каталог
береться на момент додавання файлу. Якщо виріб потім переїде в інший
каталог, файл лишається, де був: шлях у базі незмінний, тож посилання не
ламається, а синхронізація не мусить нічого переносити.

Ім'я файлу: «<назва виробу>_<номер>.<розширення>», наприклад
«Плата керування_3.jpg» (рішення Oleksii 15.12.2026). Номер наступний після
найбільшого, що вже є в папці виробу для цієї назви, з будь-яким
розширенням: фото і відео нумеруються разом, а номер видаленого файлу не
повторюється (файли з папки програма не видаляє). Після запису ім'я не
змінюється.

Обмеження: номер рахується за локальною копією папки. Якщо два комп'ютери
майже одночасно додадуть файл до того самого виробу, кожен візьме той
самий номер, і Google Диск зробить конфліктну копію «(1)». Записи в базі
при цьому не зіпсуються, але один з файлів доведеться шукати під іменем
з «(1)».

Файл спершу пишеться під тимчасовою назвою (.part) і лише потім
перейменовується: Диск не встигне синхронізувати половину.

Файли, на які більше не посилається жоден запис (видалене фото), з папки
не видаляються. Це свідомо: спільну папку краще не чистити автоматично
з кожного клієнта. Прибирання сиріт можна додати окремою командою.
"""

from __future__ import annotations

import os
import re
from pathlib import Path

from ..db import Repositories
from .guards import CatalogError

# Каталог для виробів поза каталогами.
NO_FOLDER = "Без каталогу"
# Символи, заборонені в іменах файлів Windows, і керівні символи.
_FORBIDDEN = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
# Імена пристроїв Windows, які не можна використати як ім'я папки.
_RESERVED = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)),
             *(f"LPT{i}" for i in range(1, 10))}
# Обмеження довжини однієї частини шляху. Windows без довгих шляхів
# тримає до 260 знаків на весь шлях, а корінь Google Диска вже довгий.
_MAX_PART = 60


class FileStoreError(CatalogError):
    """Файл неможливо прочитати чи записати: папку не задано, Диск не синхронізувався."""


def safe_part(text: str, fallback: str = "_") -> str:
    """Частина шляху, придатна для Windows: без заборонених символів і крапок у кінці."""
    cleaned = _FORBIDDEN.sub("_", text).strip().rstrip(". ")[:_MAX_PART].rstrip(". ")
    if not cleaned:
        return fallback
    if cleaned.upper().split(".")[0] in _RESERVED:
        cleaned = "_" + cleaned
    return cleaned


def item_dir_parts(repos: Repositories, item_id: int) -> list[str]:
    """Папки для файлів виробу: шлях каталогів і позначення виробу."""
    item = repos.items.get(item_id)
    if item is None:
        raise CatalogError("Виріб не знайдено")
    names: list[str] = []
    seen: set[int] = set()
    folder_id = item.folder_id
    while folder_id is not None and folder_id not in seen:
        seen.add(folder_id)
        folder = repos.folders.get(folder_id)
        if folder is None:
            break
        names.append(safe_part(folder.name))
        folder_id = folder.parent_id
    names.reverse()
    return (names or [NO_FOLDER]) + [safe_part(item.code)]


class FileStore:
    """Читання і запис файлів у папці root. root None означає «папку не задано»."""

    def __init__(self, root: Path | None):
        self.root = Path(root) if root else None

    def _root(self) -> Path:
        if self.root is None:
            # Сюди потрапляємо, коли drive_folder.locate_files_root нічого не знайшов.
            raise FileStoreError(
                "Папку ToolSpec з фото і відео не знайдено на цьому комп'ютері. Програма"
                " шукає її в синхронізованому Google Диску: це папка, де лежить"
                " _налаштування\\підключення.json. Перевірте, що Google Диск для комп'ютера"
                " запущений і що в «Мій диск» є ярлик на папку ToolSpec (без ярлика чужа"
                " папка на комп'ютер не потрапляє), потім перезапустіть ToolSpec. Або"
                " вкажіть папку вручну у вікні «База даних» (кнопка у вікні входу)."
            )
        if not self.root.is_dir():
            raise FileStoreError(
                f"Папка для фото і відео недоступна: {self.root}. Перевірте, що Google"
                " Диск запущений і папка синхронізується."
            )
        return self.root

    def save(self, data: bytes, dir_parts: list[str], base_name: str, suffix: str) -> str:
        """Записує файл як «<base_name>_<номер><suffix>» і повертає шлях відносно кореня.

        base_name: назва виробу. Наявний файл ніколи не перезаписується: якщо
        обраний номер раптом зайнятий, береться наступний.
        """
        root = self._root()
        stem = safe_part(base_name, "файл")
        folder = root.joinpath(*[safe_part(p) for p in dir_parts])
        folder.mkdir(parents=True, exist_ok=True)
        number = self._last_number(folder, stem) + 1
        while True:
            name = f"{stem}_{number}{suffix.lower()}"
            target = folder / name
            part = target.with_name(name + ".part")
            if not target.exists():
                try:
                    # «x»: тимчасовий файл створюється лише якщо його ще немає,
                    # тож два процеси на цьому комп'ютері не візьмуть одне ім'я.
                    with open(part, "xb") as stream:
                        stream.write(data)
                except FileExistsError:
                    pass
                else:
                    break
            number += 1
        os.replace(part, target)
        return "/".join([safe_part(p) for p in dir_parts] + [name])

    @staticmethod
    def _last_number(folder: Path, stem: str) -> int:
        """Найбільший номер серед файлів «<stem>_<номер>.*» у папці (0, якщо таких немає).

        Враховуються і .part, і конфліктні копії Диска «<stem>_5 (1).jpg»:
        їхній номер теж зайнятий.
        """
        pattern = re.compile(re.escape(stem) + r"_(\d+)(?: \(\d+\))?\.", re.IGNORECASE)
        numbers = [int(m.group(1)) for entry in folder.iterdir()
                   if (m := pattern.match(entry.name))]
        return max(numbers, default=0)

    def path(self, rel_path: str, expected_size: int | None = None) -> Path:
        """Повний шлях до наявного файлу. FileStoreError, якщо файлу ще немає."""
        target = self._root().joinpath(*rel_path.split("/"))
        if not target.is_file():
            raise FileStoreError(
                f"Файлу {rel_path} немає в папці {self.root}. Можливо, Google Диск ще"
                " не синхронізував його з іншого комп'ютера або у вас немає доступу"
                " до цієї папки. Спробуйте пізніше."
            )
        if expected_size is not None and target.stat().st_size != expected_size:
            raise FileStoreError(
                f"Файл {rel_path} ще синхронізується (розмір не збігається з записаним)."
                " Спробуйте пізніше."
            )
        return target

    def read(self, rel_path: str, expected_size: int | None = None) -> bytes:
        return self.path(rel_path, expected_size).read_bytes()
