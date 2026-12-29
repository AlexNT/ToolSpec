"""Розкладка фото і відео на Диску за деревом каталогів (18.12.2026).

Рішення Oleksii: файли виробу лежать у спільній папці в тій самій
ієрархії, що виріб у дереві каталогів програми, останньою папкою назва
виробу: <корінь>/<каталог>/<підкаталог>/<назва виробу>/<файл>
(file_store.item_dir_parts). Нові файли пишуться туди одразу
(media_service._store_file). Цей модуль тримає розкладку актуальною:

- relocate_items: після перейменування виробу, переміщення виробу в інший
  каталог, перейменування чи видалення каталогу файли зачеплених виробів
  переносяться в нову папку. Викликають CatalogService і FolderService
  після того, як зміну в базі вже записано. Перенесення найкраще-можливе:
  помилка Диска (файл не синхронізовано, папку не знайдено) пишеться в
  журнал і не скасовує саму зміну виробу чи каталогу; такий файл лишиться
  на старому місці (і далі відкривається звідти) до наступної зміни назви
  чи каталогу виробу;
- misplaced_count і relocate_all: масове розкладання файлів, збережених до
  18.12.2026 (тоді останньою папкою було позначення виробу) або тих, що не
  вдалось перенести. Дозволено лише адміністратору, бо це зміна даних на
  Диску. Кнопку в головному вікні прибрано 29.12.2026 (прохання Oleksii),
  тож з програми це зараз не викликається, лише з тестів.

Як переноситься один файл: копія в нову папку під тим самим ім'ям
(FileStore.move), новий rel_path у базі, потім старий файл прибирається
(FileStore.remove разом з порожніми папками). При збої посередині лишається
зайва копія, але не запис без файлу. Імена файлів не змінюються (лише
« (2)» при збігу імені в новій папці).

Не рухаються:
- файли, на які посилається ще щось, крім цього виробу (той самий вміст в
  іншому виробі чи фото позиції номенклатури, дедуплікація за sha256):
  у них немає однієї «правильної» папки;
- старі файли з вмістом у базі (rel_path порожній).

Інші комп'ютери читають файл за новим шляхом, щойно база оновилась. Поки
їхній Google Диск не синхронізував перенесення, фото там показується як
«ще не синхронізовано» (file_store.FileStoreError), потім саме минає.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field

from ..db import Repositories
from ..models import User
from .file_store import FileStore, item_dir_parts
from .permissions import AccessDenied, can_manage_users

log = logging.getLogger(__name__)


@dataclass
class RelocateResult:
    """Підсумок перенесення: скільки перенесено, пропущено спільних, з помилкою."""

    moved: int = 0
    shared: int = 0
    errors: list[str] = field(default_factory=list)

    def add(self, other: "RelocateResult") -> None:
        self.moved += other.moved
        self.shared += other.shared
        self.errors += other.errors


def _same_dir(rel_path: str, parts: list[str]) -> bool:
    """Чи лежить файл уже в папці parts. Без регістру: у Windows «Стенди» і
    «стенди» одна папка, і переносити файл «сам у себе» не можна."""
    current = rel_path.rsplit("/", 1)[0] if "/" in rel_path else ""
    return current.casefold() == "/".join(parts).casefold()


class MediaLayout:
    def __init__(self, repos: Repositories, store: FileStore):
        self.repos = repos
        self.store = store

    def _plan(self, item_id: int) -> tuple[list[str], list[dict], int]:
        """(цільова папка, файли не на місці й не спільні, кількість спільних не на місці)."""
        parts = item_dir_parts(self.repos, item_id)
        todo, shared = [], 0
        for row in self.repos.files.item_files(item_id):
            if _same_dir(row["rel_path"], parts):
                continue
            if self.repos.files.is_shared(row["id"], item_id):
                shared += 1
            else:
                todo.append(row)
        return parts, todo, shared

    def relocate_item(self, item_id: int) -> RelocateResult:
        """Переносить файли виробу в його папку. Помилки збирає в результат, не кидає."""
        result = RelocateResult()
        parts, todo, result.shared = self._plan(item_id)
        for row in todo:
            old = row["rel_path"]
            try:
                new = self.store.move(old, parts)
                try:
                    self.repos.files.set_location(row["id"], new, new.rsplit("/", 1)[-1])
                except Exception:
                    # Через Drive API файл уже переїхав (drive_store.move), а база
                    # показує на старе місце: повертаємо його туди.
                    self.store.move_back(new, old)
                    raise
                self.store.remove(old)
            except Exception as exc:  # noqa: BLE001 Диск, права, база: файл лишається
                log.warning("Файл %s не перенесено в %s: %s", old, "/".join(parts), exc)
                result.errors.append(f"{old}: {exc}")
            else:
                result.moved += 1
        return result

    def relocate_items(self, item_ids: list[int]) -> RelocateResult:
        """Те саме для кількох виробів (після змін каталогу)."""
        result = RelocateResult()
        for item_id in item_ids:
            result.add(self.relocate_item(item_id))
        return result

    def misplaced_count(self) -> int:
        """Скільки файлів можна перенести масовим розкладанням (без спільних)."""
        return sum(len(self._plan(item.id)[1]) for item in self.repos.items.list())

    def relocate_all(self, user: User) -> RelocateResult:
        """Масове розкладання файлів усіх виробів. Лише адміністратор (AccessDenied)."""
        if not can_manage_users(user):
            raise AccessDenied("Розкладати файли на Диску може лише адміністратор")
        # Перевірка до циклу: у relocate_item помилки не виходять назовні, і
        # людину ніхто не спитав би про дозвіл Google (ui/common.guarded).
        self.store.require_write()
        return self.relocate_items([item.id for item in self.repos.items.list()])
