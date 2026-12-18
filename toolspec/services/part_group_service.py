"""Групи і підгрупи номенклатури (v13, прохання Oleksii 18.12.2026).

Дерево довільної вкладеності, як каталоги виробів (folder_service.py),
але керує ним лише адміністратор: групи задають порядок у номенклатурі,
і пропозиції груп через схвалення ускладнили б вікно без потреби.
Конструктор вибирає групу для своєї пропозиції позиції з наявних.

Видалити можна лише порожню групу: без підгруп і без позицій. Так жодна
позиція не опиниться випадково «без групи», а адміністратор спершу сам
вирішує, куди її перенести.

Назва групи унікальна в межах батьківської групи без урахування регістру.
Порівняння в Python, бо LOWER у SQLite не знає кирилиці.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from ..db import Repositories
from ..models import PartGroup, User
from .guards import CatalogError
from .permissions import AccessDenied, can_moderate_parts


@dataclass
class PartGroupNode:
    group: PartGroup
    children: list["PartGroupNode"] = field(default_factory=list)


def _sort_key(node: PartGroupNode) -> str:
    return node.group.name.lower()


class PartGroupService:
    def __init__(self, repos: Repositories):
        self.repos = repos

    # ---- читання ----

    def tree(self) -> list[PartGroupNode]:
        """Групи верхнього рівня з підгрупами, на кожному рівні за абеткою."""
        nodes = {g.id: PartGroupNode(g) for g in self.repos.part_groups.list_all()}
        roots: list[PartGroupNode] = []
        for node in nodes.values():
            parent = nodes.get(node.group.parent_id) if node.group.parent_id else None
            (parent.children if parent else roots).append(node)
        for node in nodes.values():
            node.children.sort(key=_sort_key)
        roots.sort(key=_sort_key)
        return roots

    def descendant_ids(self, group_id: int) -> list[int]:
        """Група і всі її підгрупи: фільтр списку позицій показує їх разом."""
        children: dict[int | None, list[int]] = {}
        for g in self.repos.part_groups.list_all():
            children.setdefault(g.parent_id, []).append(g.id)
        result, stack = [], [group_id]
        while stack:
            current = stack.pop()
            if current in result:
                continue  # захист від циклу, якщо базу правили руками
            result.append(current)
            stack.extend(children.get(current, []))
        return result

    def paths(self) -> dict[int, str]:
        """id групи -> шлях для показу «Кріплення / Гвинти». Один запит на всі."""
        groups = {g.id: g for g in self.repos.part_groups.list_all()}
        result: dict[int, str] = {}
        for group_id in groups:
            names, seen, current = [], set(), group_id
            while current is not None and current in groups and current not in seen:
                seen.add(current)
                names.append(groups[current].name)
                current = groups[current].parent_id
            result[group_id] = " / ".join(reversed(names))
        return result

    def choices(self) -> list[tuple[int, str]]:
        """Пари (id, шлях) для списку вибору групи у формі позиції, за шляхом."""
        return sorted(self.paths().items(), key=lambda pair: pair[1].lower())

    def get(self, group_id: int) -> PartGroup:
        group = self.repos.part_groups.get(group_id)
        if group is None:
            raise CatalogError("Групу номенклатури не знайдено")
        return group

    def is_empty(self, group_id: int) -> bool:
        has_children = any(g.parent_id == group_id for g in self.repos.part_groups.list_all())
        return not has_children and self.repos.parts.count_in_groups([group_id]) == 0

    # ---- зміни (лише адміністратор) ----

    def _check_name(self, name: str, parent_id: int | None, own_id: int | None = None) -> str:
        name = " ".join(name.split())
        if not name:
            raise CatalogError("Назва групи не може бути порожньою")
        for g in self.repos.part_groups.list_all():
            if g.parent_id == parent_id and g.name.lower() == name.lower() and g.id != own_id:
                raise CatalogError(f"Група «{g.name}» тут уже є")
        return name

    def create(self, user: User, name: str, parent_id: int | None = None) -> int:
        """Нова група; з parent_id це підгрупа. Повертає id."""
        self._require_admin(user)
        if parent_id is not None:
            self.get(parent_id)
        return self.repos.part_groups.add(self._check_name(name, parent_id), parent_id, user.id)

    def rename(self, user: User, group_id: int, name: str) -> None:
        self._require_admin(user)
        group = self.get(group_id)
        self.repos.part_groups.rename(group_id, self._check_name(name, group.parent_id, group_id))

    def delete(self, user: User, group_id: int) -> None:
        """Видаляє порожню групу. Помилки: CatalogError, якщо є підгрупи чи позиції."""
        self._require_admin(user)
        group = self.get(group_id)
        if any(g.parent_id == group_id for g in self.repos.part_groups.list_all()):
            raise CatalogError(f"У групі «{group.name}» є підгрупи, спершу видаліть їх")
        used = self.repos.parts.count_in_groups([group_id])
        if used:
            raise CatalogError(
                f"У групі «{group.name}» {used} позицій, спершу перенесіть їх в іншу групу")
        self.repos.part_groups.delete(group_id)

    @staticmethod
    def _require_admin(user: User) -> None:
        if not can_moderate_parts(user):
            raise AccessDenied("Групи номенклатури змінює лише адміністратор")
