"""Фото, відео і 3D-моделі прямо з папки ToolSpec на Google Диску, без синхронізації.

Навіщо (22.12.2026): файли лежать у спільній папці Диска, і раніше програма
бачила лише її локальну копію. На комп'ютері без Google Диска або без
ярлика на папку фото не показувались, хоча доступ людині дали. Тепер id
папки один для всіх (files_folder_id у resources/organization.json), і
файли читаються через Drive API (drive_api.py) під поштою, якою людина
увійшла. Досить відкрити їй папку на Диску.

DriveStore має ті самі методи, що й FileStore (save, move, move_back,
remove, path, read), і той самий rel_path у базі: «Стенди/ОС-1/Плата_1.jpg».
Якщо локальна копія папки є, працює FileStore, а DriveStore він питає лише
про файли, які ще не синхронізувались (make_store).

Кеш. Завантажений файл лягає в %TEMP%\\ToolSpec\\drive\\<id>_<md5>\\<ім'я>.
Змінений файл має інший md5, тож застарілої копії бути не може. Windows
може чистити тимчасову папку, тоді файл завантажиться знову.

Відмінність від локальної папки: Диск дозволяє дві папки чи два файли з
однаковим іменем поруч. Папки з однаковим іменем переглядаються всі, а з
однакових файлів береться той, у якого розмір як у базі. Якщо двоє
одночасно додадуть файл до одного виробу, обидва можуть отримати той самий
номер (так само, як і з локальною папкою).
"""

from __future__ import annotations

import hashlib
import logging
import os
import re
import tempfile
import threading
import uuid
from pathlib import Path
from typing import Any, Callable

from .drive_api import DriveApi, DriveEntry
from .file_store import (
    _SERVICE_FILES, FileStore, FileStoreError, last_number, safe_part,
)

log = logging.getLogger(__name__)

# Від якого розміру передача йде через runner (вікно з індикатором у
# інтерфейсі): менші файли проходять швидше, ніж вікно встигне з'явитись.
BIG_BYTES = 2 * 1024 * 1024
# Що завантажується наперед у фоні: картинки, з яких складаються таблиці.
_PREFETCH_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif"}
_PREFETCH_MAX_BYTES = 5 * 1024 * 1024
# Одне фото з Диска йде близько секунди, майже весь час це очікування
# відповіді, тому качаємо кілька одночасно.
_PREFETCH_THREADS = 6
_FOLDER_LINK = re.compile(r"/folders/([\w-]+)")


class DriveWriteNeeded(FileStoreError):
    """Для запису потрібна згода людини в Google. grant() відкриває її в браузері.

    Інтерфейс (ui/common.guarded) питає людину, кличе grant і повторює дію.
    """

    def __init__(self, grant: Callable[[], None]):
        super().__init__(
            "Щоб додавати й переносити фото, відео і моделі, ToolSpec потрібен дозвіл Google"
            " змінювати файли на Диску. Без нього можна лише переглядати.")
        self.grant = grant


def folder_id_from(text: str) -> str:
    """id папки з посилання «https://drive.google.com/drive/folders/<id>?...» або самого id."""
    match = _FOLDER_LINK.search(text)
    return match.group(1) if match else text.strip()


def _direct(work: Callable[[], Any], _title: str) -> Any:
    return work()


class DriveStore:
    """Сховище в папці root_id. runner(work, title): як виконувати довгу передачу.

    Без runner вона йде в тому самому потоці (тести); інтерфейс ставить
    свій, з індикатором (ui/drive_progress.py).
    """

    def __init__(self, api: DriveApi, root_id: str, cache_dir: Path | None = None):
        self.api = api
        self.root_id = folder_id_from(root_id)
        self.cache_dir = (Path(cache_dir) if cache_dir
                          else Path(tempfile.gettempdir()) / "ToolSpec" / "drive")
        self.runner: Callable[[Callable[[], Any], str], Any] = _direct
        # Переліки папок за сеанс: id папки -> вміст. Скидаються, коли
        # потрібного файлу в них немає (його міг щойно додати інший).
        self._lists: dict[str, list[DriveEntry]] = {}
        self._root_ok = False
        self._lock = threading.RLock()

    # ---- пошук ----

    def _children(self, folder_id: str, fresh: bool = False) -> list[DriveEntry]:
        with self._lock:
            if folder_id == self.root_id and not self._root_ok:
                # Перелік чужої папки Google віддає порожнім чи з невиразною
                # помилкою, тому доступ до кореня перевіряємо окремо.
                self.api.get(self.root_id)
                self._root_ok = True
            if fresh or folder_id not in self._lists:
                self._lists[folder_id] = self.api.children(folder_id)
            return self._lists[folder_id]

    def _folders(self, parts: list[str], fresh: bool = False) -> list[str]:
        """id усіх папок за шляхом parts (зазвичай одна, порожньо, якщо немає)."""
        level = [self.root_id]
        for part in parts:
            level = [e.id for folder in level for e in self._children(folder, fresh)
                     if e.is_folder and e.name.casefold() == part.casefold()]
        return level

    def _find(self, rel_path: str, size: int | None, fresh: bool) -> tuple[str, DriveEntry] | None:
        """(id папки, файл) для rel_path; з однакових імен перевага збігу розміру."""
        *parts, name = rel_path.split("/")
        found = [(folder, e) for folder in self._folders(parts, fresh)
                 for e in self._children(folder, fresh)
                 if not e.is_folder and e.name.casefold() == name.casefold()]
        for pair in found:
            if size is None or pair[1].size == size:
                return pair
        return found[0] if found else None

    def _locate(self, rel_path: str, size: int | None = None) -> tuple[str, DriveEntry]:
        found = self._find(rel_path, size, fresh=False)
        if found is None or (size is not None and found[1].size != size):
            found = self._find(rel_path, size, fresh=True)
        if found is None:
            raise FileStoreError(
                f"Файлу {rel_path} немає в папці ToolSpec на Google Диску. Можливо, комп'ютер,"
                " де його додали, ще не синхронізувався. Спробуйте пізніше.")
        if size is not None and found[1].size != size:
            raise FileStoreError(f"Файл {rel_path} на Google Диску має інший розмір, ніж"
                                 " записано в базі. Можливо, він ще завантажується.")
        return found

    # ---- читання ----

    def _cache_path(self, entry: DriveEntry) -> Path:
        # Ім'я файлу лишається справжнім: його показує відеоплеєр, а з
        # розширення беруть формат 3D-моделі.
        return self.cache_dir / f"{entry.id}_{entry.md5[:8]}" / safe_part(entry.name, "файл")

    def _fetch(self, entry: DriveEntry) -> Path:
        """Копія файлу в кеші; завантажує, якщо її ще немає."""
        target = self._cache_path(entry)
        if target.is_file() and target.stat().st_size == entry.size:
            return target
        data = self.api.download(entry.id)
        if entry.md5 and hashlib.md5(data).hexdigest() != entry.md5:
            raise FileStoreError(f"Файл {entry.name} завантажився з помилкою. Спробуйте ще раз.")
        self._put(target, data)
        return target

    @staticmethod
    def _put(target: Path, data: bytes) -> None:
        """Пише в кеш через тимчасове ім'я: фоновий потік і вікно можуть качати одне й те саме."""
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            part = target.with_name(f"{uuid.uuid4().hex}.part")
            part.write_bytes(data)
            try:
                os.replace(part, target)
            except PermissionError:
                # Інший потік уже поклав цей файл, і його зараз читають.
                part.unlink(missing_ok=True)
                if not target.is_file():
                    raise
        except OSError as exc:
            raise FileStoreError(f"Немає куди зберегти файл з Диска: {exc}") from exc

    def path(self, rel_path: str, expected_size: int | None = None) -> Path:
        """Шлях до копії файлу на цьому комп'ютері. FileStoreError, якщо не вдалось."""
        _folder, entry = self._locate(rel_path, expected_size)
        if entry.size >= BIG_BYTES and not self._cache_path(entry).is_file():
            return self.runner(lambda: self._fetch(entry), f"Завантаження {entry.name}")
        return self._fetch(entry)

    def read(self, rel_path: str, expected_size: int | None = None) -> bytes:
        return self.path(rel_path, expected_size).read_bytes()

    def prefetch(self) -> int:
        """Качає картинки всієї папки в кеш, повертає їх кількість. Для фонового потоку.

        Без цього таблиця з мініатюрами при першому відкритті качала б їх по
        одній і вікно стояло б. Помилки лише в журнал: файл завантажиться,
        коли знадобиться.
        """
        folders, found = [self.root_id], []
        while folders:
            try:
                entries = list(self._children(folders.pop()))
            except FileStoreError as exc:
                log.warning("Папку на Диску не переглянуто: %s", exc)
                continue
            for entry in entries:
                if entry.is_folder:
                    folders.append(entry.id)
                elif (Path(entry.name).suffix.lower() in _PREFETCH_SUFFIXES
                      and entry.size <= _PREFETCH_MAX_BYTES):
                    found.append(entry)
        done: list[str] = []

        def worker() -> None:
            while True:
                try:
                    entry = found.pop()  # pop списку атомарний, окремий замок не потрібен
                except IndexError:
                    return
                try:
                    self._fetch(entry)
                    done.append(entry.id)
                except FileStoreError as exc:
                    log.warning("Фото %s не завантажено наперед: %s", entry.name, exc)

        # Потоки daemon, а не ThreadPoolExecutor: той при закритті програми
        # чекав би, поки докачається вся черга.
        threads = [threading.Thread(target=worker, daemon=True)
                   for _ in range(min(_PREFETCH_THREADS, len(found)))]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        return len(done)

    def start_prefetch(self) -> threading.Thread:
        thread = threading.Thread(target=self.prefetch, name="drive-prefetch", daemon=True)
        thread.start()
        return thread

    # ---- запис ----

    def require_write(self) -> None:
        """DriveWriteNeeded, якщо людина ще не дозволила програмі змінювати файли."""
        if not self.api.can_write:
            raise DriveWriteNeeded(self.api.request_write)

    def _ensure_folder(self, parts: list[str]) -> str:
        """id папки за шляхом, відсутні створює. Дивиться свіжий вміст, щоб не
        зробити другу папку поруч з тією, яку щойно створив інший."""
        current = self.root_id
        for part in parts:
            entries = self._children(current, fresh=True)
            match = next((e for e in entries if e.is_folder
                          and e.name.casefold() == part.casefold()), None)
            if match is None:
                match = self.api.create_folder(current, part)
                entries.append(match)
            current = match.id
        return current

    def save(self, data: bytes, dir_parts: list[str], base_name: str, suffix: str) -> str:
        """Як FileStore.save: «<base_name>_<номер><suffix>», повертає rel_path."""
        self.require_write()
        parts = [safe_part(p) for p in dir_parts]
        stem = safe_part(base_name, "файл")
        folder = self._ensure_folder(parts)
        names = [e.name for f in self._folders(parts) for e in self._children(f, fresh=True)]
        name = f"{stem}_{last_number(names, stem) + 1}{suffix.lower()}"

        def work() -> DriveEntry:
            return self.api.upload(folder, name, data)

        entry = (self.runner(work, f"Запис {name} на Google Диск")
                 if len(data) >= BIG_BYTES else work())
        with self._lock:
            self._children(folder).append(entry)
        try:
            # Щойно записане одразу в кеш, щоб не качати назад.
            self._put(self._cache_path(entry), data)
        except FileStoreError as exc:
            log.warning("%s", exc)
        return "/".join(parts + [name])

    def _relocate(self, rel_path: str, parts: list[str], name: str) -> str:
        """Переносить файл у папку parts під вільним іменем на основі name."""
        self.require_write()
        old_folder, entry = self._locate(rel_path)
        folder = self._ensure_folder(parts)
        taken = {e.name.casefold() for f in self._folders(parts)
                 for e in self._children(f, fresh=True)}
        base, number, free = Path(name), 1, name
        while free.casefold() in taken:
            number += 1
            free = f"{base.stem} ({number}){base.suffix}"
        self.api.move(entry.id, old_folder, folder, free)
        with self._lock:
            self._lists.pop(old_folder, None)
            self._lists.pop(folder, None)
        return "/".join(parts + [free])

    def move(self, rel_path: str, dir_parts: list[str]) -> str:
        """Переносить файл у папку dir_parts, повертає новий rel_path.

        На відміну від FileStore це справжнє перенесення, а не копія: копія
        чужого файлу належала б тому, хто переносить, а оригінал, якого
        редактор не може викинути в кошик, лишився б поруч. Якщо запис у
        базу потім не вдасться, media_layout.py кличе move_back.
        """
        return self._relocate(rel_path, [safe_part(p) for p in dir_parts],
                              rel_path.rsplit("/", 1)[-1])

    def move_back(self, new_path: str, old_path: str) -> None:
        *parts, name = old_path.split("/")
        self._relocate(new_path, parts, name)

    def remove(self, rel_path: str) -> None:
        """Після move файлу на старому місці вже немає; прибирає порожні папки.

        У кошик іде лише папка, де немає нічого, крім службових файлів.
        Невдача не помилка: чужу папку редактор викинути не може.
        """
        parts = rel_path.split("/")[:-1]
        while parts:
            folders = self._folders(parts, fresh=True)
            if len(folders) != 1:
                return
            if any(e.is_folder or e.name.lower() not in _SERVICE_FILES
                   for e in self._children(folders[0], fresh=True)):
                return
            try:
                self.api.trash(folders[0])
            except FileStoreError as exc:
                log.warning("Порожню папку %s не прибрано: %s", "/".join(parts), exc)
                return
            parts = parts[:-1]
            with self._lock:
                self._lists.clear()


def make_store(files_root: Path | None, drive: DriveStore | None) -> FileStore | DriveStore:
    """Яке сховище брати: локальна копія папки, якщо вона є, інакше сам Диск.

    Локальна швидша і працює без згоди на запис, тому має перевагу; файли,
    яких у ній ще немає, вона читає через drive.
    """
    if drive is not None and (files_root is None or not Path(files_root).is_dir()):
        return drive
    return FileStore(files_root, remote=drive)
