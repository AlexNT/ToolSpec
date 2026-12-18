"""Каталоги виробів: дерево довільної вкладеності.

Створювати, перейменовувати і видаляти каталоги можуть адміністратор і
конструктор (permissions.require_edit), перегляд лише бачить дерево.
Переміщення виробу в каталог вважається правкою виробу, тож конструктор
переносить лише свої відкриті вироби (guards.require_item_editable).

Видалення непорожнього каталогу нічого не губить: його вироби і
підкаталоги піднімаються на рівень вище, у батьківський каталог.

Фото і відео на Диску лежать у тій самій ієрархії (media_layout.py), тож
перейменування і видалення каталогу та переміщення виробу переносять і
файли зачеплених виробів.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from ..db import Repositories
from ..models import Folder, User
from .guards import CatalogError, require_item_editable
from .media_layout import MediaLayout
from .permissions import require_edit


@dataclass
class FolderNode:
    folder: Folder
    children: list["FolderNode"] = field(default_factory=list)


class FolderService:
    def __init__(self, repos: Repositories, layout: MediaLayout | None = None):
        """layout: перенесення файлів на Диску за новим деревом; None у тестах без папки."""
        self.repos = repos
        self.layout = layout

    def tree(self) -> list[FolderNode]:
        """Каталоги верхнього рівня з вкладеними, за абеткою."""
        nodes = {f.id: FolderNode(f) for f in self.repos.folders.list_all()}
        roots: list[FolderNode] = []
        for node in nodes.values():
            parent = nodes.get(node.folder.parent_id) if node.folder.parent_id else None
            (parent.children if parent else roots).append(node)
        return roots

    def descendant_ids(self, folder_id: int) -> list[int]:
        """Каталог і всі його підкаталоги (для фільтра таблиці виробів)."""
        children: dict[int | None, list[int]] = {}
        for f in self.repos.folders.list_all():
            children.setdefault(f.parent_id, []).append(f.id)
        result, stack = [], [folder_id]
        while stack:
            current = stack.pop()
            if current in result:
                continue  # захист від циклу, якщо базу правили руками
            result.append(current)
            stack.extend(children.get(current, []))
        return result

    def get(self, folder_id: int) -> Folder:
        return self._get(folder_id)

    def _get(self, folder_id: int) -> Folder:
        folder = self.repos.folders.get(folder_id)
        if folder is None:
            raise CatalogError("Каталог не знайдено")
        return folder

    def _check_name(self, name: str, parent_id: int | None, own_id: int | None = None) -> str:
        name = name.strip()
        if not name:
            raise CatalogError("Назва каталогу не може бути порожньою")
        for f in self.repos.folders.list_all():
            if f.parent_id == parent_id and f.name.lower() == name.lower() and f.id != own_id:
                raise CatalogError(f"Каталог «{name}» тут уже є")
        return name

    def create(self, user: User, name: str, parent_id: int | None = None) -> int:
        require_edit(user)
        if parent_id is not None:
            self._get(parent_id)
        return self.repos.folders.add(self._check_name(name, parent_id), parent_id, user.id)

    def rename(self, user: User, folder_id: int, name: str) -> None:
        require_edit(user)
        folder = self._get(folder_id)
        self.repos.folders.rename(folder_id, self._check_name(name, folder.parent_id, folder_id))
        self._relocate(self._items_under(folder_id))

    def is_empty(self, folder_id: int) -> bool:
        has_children = any(f.parent_id == folder_id for f in self.repos.folders.list_all())
        return not has_children and self.repos.folders.count_items(folder_id) == 0

    def delete(self, user: User, folder_id: int, force: bool = False) -> None:
        """Видаляє каталог. Непорожній лише з force=True (після підтвердження в UI)."""
        require_edit(user)
        folder = self._get(folder_id)
        if not force and not self.is_empty(folder_id):
            raise CatalogError("Каталог не порожній")
        affected = self._items_under(folder_id)
        with self.repos.db.transaction():
            self.repos.items.move_all(folder_id, folder.parent_id)
            self.repos.folders.move_children(folder_id, folder.parent_id)
            self.repos.folders.delete(folder_id)
        # Вироби піднялись на рівень вище, а з ними має переїхати і їхня папка на Диску.
        self._relocate(affected)

    def move_item(self, user: User, item_id: int, folder_id: int | None) -> None:
        require_item_editable(self.repos, user, item_id)
        if folder_id is not None:
            self._get(folder_id)
        self.repos.items.set_folder(item_id, folder_id)
        self._relocate([item_id])

    def _items_under(self, folder_id: int) -> list[int]:
        """Вироби в каталозі та всіх його підкаталогах."""
        return [i.id for i in self.repos.items.list(folder_ids=self.descendant_ids(folder_id))]

    def _relocate(self, item_ids: list[int]) -> None:
        """Переносить файли виробів у папки за новим деревом (media_layout.py).

        Після запису зміни в базі і без транзакції навколо: збій Диска не має
        скасувати перейменування чи переміщення.
        """
        if self.layout is not None and item_ids:
            self.layout.relocate_items(item_ids)

    def path(self, folder_id: int | None) -> str:
        """Шлях для показу: «Стенди / Електроніка». Порожній рядок для None."""
        names: list[str] = []
        seen: set[int] = set()
        while folder_id is not None and folder_id not in seen:
            seen.add(folder_id)
            folder = self.repos.folders.get(folder_id)
            if folder is None:
                break
            names.append(folder.name)
            folder_id = folder.parent_id
        return " / ".join(reversed(names))
