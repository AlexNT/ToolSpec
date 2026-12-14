"""Вироби та їхні ревізії.

Життя ревізії:
1. Створення виробу одразу дає чернетку Р1.
2. Чернетку правлять: склад, специфікація, фото (composition_service.py).
3. release_revision фіксує ревізію і записує ціну збирання.
4. Щоб щось змінити після фіксації, new_revision робить копію останньої
   ревізії (склад, специфікація, записи фото) з наступним номером.

Ціна ревізії = сума рядків специфікації + сума (ціна ревізії вкладеного
виробу * кількість) по складу. Для зафіксованого вкладеного виробу береться записана ціна,
для чернетки рахується поточна.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from ..db import Repositories
from ..models import KIND_MODULE, Item, Revision, User
from .guards import (
    CatalogError, get_item, get_revision, require_item_editable, require_revision_editable,
)
from .permissions import can_edit_item, require_admin, require_edit


@dataclass
class TreeNode:
    """Вузол дерева складу для показу в інтерфейсі."""

    item: Item
    revision: Revision
    quantity: int = 1
    component_id: int | None = None  # None для кореня дерева
    children: list["TreeNode"] = field(default_factory=list)


class CatalogService:
    def __init__(self, repos: Repositories):
        self.repos = repos

    # ---- вироби ----

    def list_items(self, text: str = "", folder_ids: list[int] | None = None) -> list[Item]:
        """folder_ids None: усі вироби; інакше лише з цих каталогів."""
        return self.repos.items.list(None, text.strip(), folder_ids)

    def get_item(self, item_id: int) -> Item:
        return get_item(self.repos, item_id)

    def can_edit_item(self, user: User, item_id: int) -> bool:
        """Для інтерфейсу: чи вмикати кнопки правки цього виробу."""
        return can_edit_item(user, get_item(self.repos, item_id))

    def set_edit_locked(self, user: User, item_id: int, locked: bool) -> None:
        """Закрити (locked=True) або відкрити редагування виробу. Лише адміністратор.

        Замок стоїть на виробі, а не на ревізії: він закриває для автора і
        сам виріб, і всі його ревізії, включно з новими.
        """
        require_admin(user)
        get_item(self.repos, item_id)
        self.repos.items.set_edit_locked(item_id, locked)

    def _validate_item(self, code: str, name: str) -> tuple[str, str]:
        code, name = code.strip(), name.strip()
        if not code or not name:
            raise CatalogError("Позначення і назва обов'язкові")
        return code, name

    def _check_code_free(self, code: str, own_id: int | None = None) -> None:
        # Окремий запит замість ловлі помилки UNIQUE: текст помилки драйвера
        # різний у SQLite і PostgreSQL, а людині потрібне зрозуміле пояснення.
        for other in self.repos.items.list(text=code):
            if other.code == code and other.id != own_id:
                raise CatalogError(f"Позначення «{code}» уже використане")

    def _check_revision_name(self, item_id: int | None, name: str,
                             own_id: int | None = None) -> str:
        """Назва ревізії обов'язкова і не повторюється в межах виробу."""
        name = name.strip()
        if not name:
            raise CatalogError("Введіть назву ревізії")
        if item_id is not None:
            for rev in self.repos.revisions.list_for_item(item_id):
                if rev.id != own_id and rev.label.lower() == name.lower():
                    raise CatalogError(f"Ревізія «{name}» у цього виробу вже є")
        return name

    def create_item(self, user: User, code: str, name: str, description: str = "",
                    folder_id: int | None = None, revision_name: str = "") -> Item:
        """Створює виріб у каталозі folder_id разом із першою чернеткою ревізії.

        revision_name: назва першої ревізії, обов'язкова (номер не підставляється).

        Поділу на оснастки й модулі більше немає. Колонки kind і discipline
        у базі обов'язкові з перших версій, тому пишуться постійні значення:
        'module' (будь-який виріб може входити в склад) і 'mixed'.
        """
        require_edit(user)
        code, name = self._validate_item(code, name)
        revision_name = self._check_revision_name(None, revision_name)
        self._check_code_free(code)
        if folder_id is not None and self.repos.folders.get(folder_id) is None:
            raise CatalogError("Каталог не знайдено")
        with self.repos.db.transaction():
            item_id = self.repos.items.add(
                KIND_MODULE, code, name, "mixed", description, user.id, folder_id
            )
            self.repos.revisions.add(item_id, "", user.id, revision_name)
        return self.get_item(item_id)

    def update_item(self, user: User, item_id: int, code: str, name: str,
                    description: str) -> None:
        item = require_item_editable(self.repos, user, item_id)
        code, name = self._validate_item(code, name)
        self._check_code_free(code, own_id=item_id)
        # discipline не показується в інтерфейсі, тому зберігається як було.
        self.repos.items.update(item_id, code, name, item.discipline, description)

    def delete_item(self, user: User, item_id: int) -> None:
        """Видаляє виріб з усіма ревізіями, якщо його не використовує інший виріб.

        Фото і відео видаляються каскадом, а їхні файли з таблиці files, якщо
        на них не посилається інший виріб.
        """
        require_item_editable(self.repos, user, item_id)
        for rev in self.repos.revisions.list_for_item(item_id):
            if self.repos.revisions.count_usages(rev.id):
                raise CatalogError("Виріб входить у склад інших виробів, спершу приберіть його звідти")
        with self.repos.db.transaction():
            self.repos.items.delete(item_id)
            self.repos.files.delete_orphans()

    def where_used(self, item_id: int) -> list[dict]:
        return self.repos.revisions.list_parents(item_id)

    # ---- ревізії ----

    def list_revisions(self, item_id: int) -> list[Revision]:
        return self.repos.revisions.list_for_item(item_id)

    def get_revision(self, revision_id: int) -> Revision:
        return get_revision(self.repos, revision_id)

    def latest_revision(self, item_id: int) -> Revision | None:
        revs = self.list_revisions(item_id)
        return revs[-1] if revs else None

    def update_notes(self, user: User, revision_id: int, notes: str) -> None:
        require_revision_editable(self.repos, user, revision_id)
        self.repos.revisions.update_notes(revision_id, notes)

    def rename_revision(self, user: User, revision_id: int, name: str) -> None:
        """Нова назва ревізії. Лише для чернетки: зафіксована ревізія незмінна."""
        rev = require_revision_editable(self.repos, user, revision_id)
        self.repos.revisions.rename(
            revision_id, self._check_revision_name(rev.item_id, name, revision_id)
        )

    def new_revision(self, user: User, item_id: int, revision_name: str,
                     base_revision_id: int | None = None) -> Revision:
        """Нова чернетка з назвою revision_name як копія base_revision_id
        (або останньої ревізії).

        Файли фото і відео не копіюються, лише записи: обидві ревізії
        посилаються на той самий рядок files, а він видаляється лише коли
        посилань не лишилось.
        """
        require_item_editable(self.repos, user, item_id)
        revision_name = self._check_revision_name(item_id, revision_name)
        base = (get_revision(self.repos, base_revision_id) if base_revision_id
                else self.latest_revision(item_id))
        with self.repos.db.transaction():
            new_id = self.repos.revisions.add(
                item_id, f"Створено на основі {base.label}" if base else "", user.id,
                revision_name,
            )
            if base is not None:
                self._copy_content(base.id, new_id)
        return get_revision(self.repos, new_id)

    def _copy_content(self, src_id: int, dst_id: int) -> None:
        spec = self.repos.spec
        line_map: dict[int, int] = {}
        for line in spec.list_lines(src_id):
            line_map[line.id] = spec.add_line(
                dst_id, position=line.position, designation=line.designation,
                name=line.name, line_type=line.line_type, quantity=line.quantity,
                unit=line.unit, unit_price_cents=line.unit_price_cents,
                url=line.url, note=line.note,
            )
        for comp in self.repos.revisions.list_components(src_id):
            self.repos.revisions.add_component(
                dst_id, comp.child_revision_id, comp.quantity, comp.note
            )
        media = self.repos.media
        for photo in media.list_photos(src_id):
            if photo.file_id is None:
                continue  # старе фото без файлу в базі, копіювати нічого
            media.add_photo(
                dst_id, photo.file_id, photo.caption,
                line_map.get(photo.spec_line_id) if photo.spec_line_id else None,
            )
        for video in media.list_videos(src_id):
            media.add_video(dst_id, video.file_id, video.caption)

    def delete_revision(self, user: User, revision_id: int) -> None:
        """Видаляє чернетку разом з її фото і відео."""
        rev = require_revision_editable(self.repos, user, revision_id)
        if self.repos.revisions.count_usages(revision_id):
            raise CatalogError("Ревізія входить у склад інших виробів")
        if len(self.list_revisions(rev.item_id)) == 1:
            raise CatalogError("Не можна видалити єдину ревізію, видаліть виріб")
        with self.repos.db.transaction():
            self.repos.revisions.delete(revision_id)
            self.repos.files.delete_orphans()

    def release_revision(self, user: User, revision_id: int) -> Revision:
        """Фіксує ревізію і записує ціну збирання.

        Усі вкладені вироби в складі мають бути зафіксовані: інакше ціна і склад
        батьківської ревізії залежали б від чернетки, яку ще можуть змінити.
        """
        rev = require_revision_editable(self.repos, user, revision_id)
        for comp in self.repos.revisions.list_components(revision_id):
            child = get_revision(self.repos, comp.child_revision_id)
            if not child.is_released:
                raise CatalogError(
                    f"Виріб {comp.child_code} {child.label} ще чернетка, спершу зафіксуйте його"
                )
        price = self.compute_price(revision_id)
        self.repos.revisions.mark_released(rev.id, price, user.id)
        return get_revision(self.repos, revision_id)

    def compute_price(self, revision_id: int) -> int:
        """Ціна збирання в копійках (див. опис модуля)."""
        return self._price(revision_id, set())

    def _price(self, revision_id: int, path: set[int]) -> int:
        if revision_id in path:
            # Цикл не дає створити composition_service, але якщо його внесли в
            # базу руками, краще явна помилка, ніж нескінченна рекурсія.
            raise CatalogError("У складі є цикл")
        rev = get_revision(self.repos, revision_id)
        if rev.is_released and rev.assembly_price_cents is not None:
            return rev.assembly_price_cents
        total = self.repos.spec.lines_total_cents(revision_id)
        for comp in self.repos.revisions.list_components(revision_id):
            total += comp.quantity * self._price(comp.child_revision_id, path | {revision_id})
        return total

    # ---- дерево складу ----

    def build_tree(self, revision_id: int) -> TreeNode:
        rev = get_revision(self.repos, revision_id)
        root = TreeNode(item=self.get_item(rev.item_id), revision=rev)
        self._fill(root, {rev.item_id})
        return root

    def _fill(self, node: TreeNode, seen_items: set[int]) -> None:
        for comp in self.repos.revisions.list_components(node.revision.id):
            if comp.child_item_id in seen_items:
                continue  # захист від циклу, див. _price
            child = TreeNode(
                item=self.get_item(comp.child_item_id),
                revision=get_revision(self.repos, comp.child_revision_id),
                quantity=comp.quantity,
                component_id=comp.id,
            )
            node.children.append(child)
            self._fill(child, seen_items | {comp.child_item_id})
