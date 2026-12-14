"""Наповнення чернетки ревізії: склад із модулів і специфікація. Фото і відео
в media_service.py.

Усі зміни дозволені лише в чернетці і лише тому, хто може правити виріб:
адміністратору або автору-конструктору, поки редагування не закрито
(guards.require_revision_editable).
"""

from __future__ import annotations

from ..db import Repositories
from ..models import KIND_MODULE, LINE_TYPE_LABELS, Component, SpecLine, User
from .guards import CatalogError, get_revision, require_revision_editable


class CompositionService:
    def __init__(self, repos: Repositories):
        self.repos = repos

    # ---- склад ----

    def list_components(self, revision_id: int) -> list[Component]:
        return self.repos.revisions.list_components(revision_id)

    def add_component(self, user: User, revision_id: int, child_revision_id: int,
                      quantity: int = 1, note: str = "") -> int:
        parent = require_revision_editable(self.repos, user, revision_id)
        child = get_revision(self.repos, child_revision_id)
        child_item = self.repos.items.get(child.item_id)
        if child_item.kind != KIND_MODULE:
            # Оснастка є кінцевим виробом і в інший виріб не входить.
            raise CatalogError("До складу можна додати лише модуль")
        if quantity < 1:
            raise CatalogError("Кількість має бути не менше 1")
        if self._contains_item(child_revision_id, parent.item_id):
            raise CatalogError("Модуль уже містить цей виріб у своєму складі, вийде цикл")
        return self.repos.revisions.add_component(revision_id, child_revision_id, quantity, note)

    def _contains_item(self, revision_id: int, item_id: int) -> bool:
        """Чи є item_id серед revision_id і всіх її вкладених модулів (пошук у глибину)."""
        stack = [revision_id]
        visited: set[int] = set()
        while stack:
            rev_id = stack.pop()
            if rev_id in visited:
                continue
            visited.add(rev_id)
            if get_revision(self.repos, rev_id).item_id == item_id:
                return True
            stack.extend(c.child_revision_id for c in self.repos.revisions.list_components(rev_id))
        return False

    def update_component(self, user: User, component_id: int,
                         quantity: int, note: str = "") -> None:
        comp = self._component(component_id)
        require_revision_editable(self.repos, user, comp.revision_id)
        if quantity < 1:
            raise CatalogError("Кількість має бути не менше 1")
        self.repos.revisions.update_component(component_id, quantity, note)

    def remove_component(self, user: User, component_id: int) -> None:
        comp = self._component(component_id)
        require_revision_editable(self.repos, user, comp.revision_id)
        self.repos.revisions.delete_component(component_id)

    def _component(self, component_id: int) -> Component:
        comp = self.repos.revisions.get_component(component_id)
        if comp is None:
            raise CatalogError("Рядок складу не знайдено")
        return comp

    # ---- специфікація ----

    def list_lines(self, revision_id: int) -> list[SpecLine]:
        return self.repos.spec.list_lines(revision_id)

    @staticmethod
    def _validate_line(fields: dict) -> dict:
        if "name" in fields:
            fields["name"] = fields["name"].strip()
            if not fields["name"]:
                raise CatalogError("Назва рядка специфікації обов'язкова")
        if "quantity" in fields and float(fields["quantity"]) <= 0:
            raise CatalogError("Кількість має бути більше нуля")
        if "unit_price_cents" in fields and int(fields["unit_price_cents"]) < 0:
            raise CatalogError("Ціна не може бути від'ємною")
        if "line_type" in fields and fields["line_type"] not in LINE_TYPE_LABELS:
            raise CatalogError(f"Невідомий тип рядка: {fields['line_type']}")
        url = fields.get("url", "").strip()
        if url and not url.lower().startswith(("http://", "https://")):
            raise CatalogError("Посилання має починатися з http:// або https://")
        if "url" in fields:
            fields["url"] = url
        return fields

    def add_line(self, user: User, revision_id: int, **fields) -> int:
        require_revision_editable(self.repos, user, revision_id)
        if "name" not in fields:
            raise CatalogError("Назва рядка специфікації обов'язкова")
        return self.repos.spec.add_line(revision_id, **self._validate_line(fields))

    def update_line(self, user: User, line_id: int, **fields) -> None:
        line = self._line(line_id)
        require_revision_editable(self.repos, user, line.revision_id)
        self.repos.spec.update_line(line_id, **self._validate_line(fields))

    def delete_line(self, user: User, line_id: int) -> None:
        """Видаляє рядок разом з його фото (каскад у базі) і непотрібними файлами."""
        line = self._line(line_id)
        require_revision_editable(self.repos, user, line.revision_id)
        with self.repos.db.transaction():
            self.repos.spec.delete_line(line_id)  # фото деталі видаляються каскадом
            self.repos.files.delete_orphans()

    def _line(self, line_id: int) -> SpecLine:
        line = self.repos.spec.get_line(line_id)
        if line is None:
            raise CatalogError("Рядок специфікації не знайдено")
        return line
