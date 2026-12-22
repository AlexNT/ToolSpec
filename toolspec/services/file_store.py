"""Сховище фото і відео в спільній папці (Google Диск).

Вміст файлів лежить не в базі, а в папці, яку синхронізує Google Диск
(у Oleksii це d:\\GoogleDisk(ganymede@taf-ua.com)\\ToolSpec). Це та сама
папка, де лежить файл налаштувань _налаштування\\підключення.json, і
програма знаходить її сама (drive_folder.py); toolspec.json (files_root)
лише перекриває знайдене, якщо людина вказала папку вручну. На кожному
комп'ютері Диск може стояти за іншим шляхом, тому в базі (files.rel_path) лише шлях відносно кореня, з прямими
слешами: «Стенди/Електроніка/ОС-1/Плата_3f9c2a1b7d4e.jpg».

Розкладка: <корінь>/<каталоги виробу>/<назва виробу>/<файл>, тобто та сама
ієрархія, що в дереві каталогів програми, і останньою папкою назва виробу
(рішення Oleksii 18.12.2026; до того останньою папкою було позначення).
Виріб поза каталогами лежить у «Без каталогу». Якщо виріб перейменують чи
перемістять або перейменують каталог, його файли переносить
media_layout.py (move і remove нижче); там же масове розкладання старих
файлів, яке запускає адміністратор.

Ім'я файлу: «<назва виробу>_<номер>.<розширення>», наприклад
«Плата керування_3.jpg» (рішення Oleksii 15.12.2026). Номер наступний після
найбільшого, що вже є в папці виробу для цієї назви, з будь-яким
розширенням: фото і відео нумеруються разом, а номер видаленого файлу не
повторюється (файли з папки програма не видаляє). Після запису ім'я не
змінюється.

На комп'ютері без локальної копії папки працює drive_store.py: той самий
набір методів, але через Google Drive API. Він же дочитує файли, яких у
локальній копії ще немає (параметр remote).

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
import shutil
from pathlib import Path
from typing import TYPE_CHECKING, Iterable

from ..db import Repositories
from .guards import CatalogError

if TYPE_CHECKING:  # drive_store імпортує цей файл, справжній імпорт був би циклом
    from .drive_store import DriveStore

# Каталог для виробів поза каталогами.
NO_FOLDER = "Без каталогу"
# Символи, заборонені в іменах файлів Windows, і керівні символи.
_FORBIDDEN = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
# Службові файли Windows і Google Диска, які не заважають вважати папку
# порожньою (див. FileStore.remove).
_SERVICE_FILES = {"desktop.ini", "thumbs.db"}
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
    """Папки для файлів виробу: шлях каталогів і назва виробу.

    Кожна частина вже очищена safe_part: недопустимі для Windows символи
    замінено на «_», довжина до _MAX_PART.
    """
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
    return (names or [NO_FOLDER]) + [safe_part(item.name, "виріб")]


def last_number(names: Iterable[str], stem: str) -> int:
    """Найбільший номер серед імен «<stem>_<номер>.*» (0, якщо таких немає).

    Враховуються і .part, і конфліктні копії Диска «<stem>_5 (1).jpg»:
    їхній номер теж зайнятий.
    """
    pattern = re.compile(re.escape(stem) + r"_(\d+)(?: \(\d+\))?\.", re.IGNORECASE)
    return max((int(m.group(1)) for name in names if (m := pattern.match(name))), default=0)


class FileStore:
    """Читання і запис файлів у папці root. root None означає «папку не задано».

    remote: DriveStore, з якого читаються файли, ще не синхронізовані на цей
    комп'ютер. None: тоді про них лише повідомляється.
    """

    def __init__(self, root: Path | None, remote: DriveStore | None = None):
        self.root = Path(root) if root else None
        self.remote = remote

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

    def require_write(self) -> None:
        """У локальну папку пише сама Windows, окремий дозвіл Google не потрібен."""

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
        """Найбільший номер серед файлів для stem у папці, див. last_number."""
        return last_number((entry.name for entry in folder.iterdir()), stem)

    def move(self, rel_path: str, dir_parts: list[str]) -> str:
        """Копіює файл у папку dir_parts під тим самим ім'ям і повертає новий rel_path.

        Старий файл лишається: його прибирає remove, коли база вже показує на
        новий шлях. Так при збої між кроками в папці буде зайва копія, а не
        запис без файлу. Якщо в новій папці вже є файл з таким ім'ям, нове
        ім'я «<ім'я> (2).ext», «(3)»... Наявний файл не перезаписується.
        FileStoreError, якщо старого файлу немає (Диск ще не синхронізував).
        """
        source = self._local_path(rel_path)
        parts = [safe_part(p) for p in dir_parts]
        folder = self._root().joinpath(*parts)
        folder.mkdir(parents=True, exist_ok=True)
        number = 1
        while True:
            name = source.name if number == 1 else f"{source.stem} ({number}){source.suffix}"
            target = folder / name
            part = target.with_name(name + ".part")
            if not target.exists():
                try:
                    with open(part, "xb") as stream, open(source, "rb") as src:
                        shutil.copyfileobj(src, stream)
                except FileExistsError:
                    pass
                else:
                    break
            number += 1
        os.replace(part, target)
        return "/".join(parts + [name])

    def move_back(self, new_path: str, old_path: str) -> None:
        """Скасування move, коли шлях не записався в базу. Тут нічого робити:
        move лишає старий файл на місці, зайвою буде тільки копія."""

    def remove(self, rel_path: str) -> None:
        """Прибирає старий файл після перенесення. Нема файлу, нема й помилки."""
        target = self._root().joinpath(*rel_path.split("/"))
        try:
            target.unlink()
        except FileNotFoundError:
            return
        # Порожні папки, що лишились від старого місця, прибираються, щоб на
        # Диску не росло дерево порожніх каталогів. Корінь не чіпаємо.
        # Google Диск і Провідник кладуть у папки службові desktop.ini і
        # Thumbs.db; без цього папка ніколи не порожня, і 18.12.2026 після
        # перейменування виробу на Диску лишилась стара папка поруч з новою.
        folder = target.parent
        root = self._root()
        while folder != root and root in folder.parents:
            try:
                entries = list(folder.iterdir())
                if any(e.name.lower() not in _SERVICE_FILES or not e.is_file()
                       for e in entries):
                    break  # у папці є справжні файли чи підпапки: лишаємо
                for entry in entries:
                    entry.unlink()
                folder.rmdir()
            except OSError:
                break
            folder = folder.parent

    def path(self, rel_path: str, expected_size: int | None = None) -> Path:
        """Повний шлях до наявного файлу. FileStoreError, якщо файлу ще немає.

        Чого немає в локальній копії, береться прямо з Диска (remote).
        """
        try:
            return self._local_path(rel_path, expected_size)
        except FileStoreError as local_error:
            if self.remote is None:
                raise
            try:
                return self.remote.path(rel_path, expected_size)
            except FileStoreError as exc:
                raise FileStoreError(f"{local_error} Прямо з Диска теж не вдалось: {exc}") from exc

    def _local_path(self, rel_path: str, expected_size: int | None = None) -> Path:
        """Те саме лише для локальної копії папки."""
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
