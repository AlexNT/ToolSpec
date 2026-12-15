"""Специфікація виробу: деталі, покупні вироби, матеріали з цінами і посиланнями.
Фото і відео в media_service.py.

Методи приймають id робочої ревізії виробу (CatalogService.current_revision),
бо рядки специфікації в базі прив'язані до неї. Зміни дозволені лише тому,
хто може правити виріб: адміністратору або автору-конструктору, поки
редагування не закрито (guards.require_revision_editable).

Складу (вкладення одних виробів в інші) з 15.12.2026 немає, рішення Oleksii:
програма веде готові оснастки і прилади, а не облік збирання. Таблиця
revision_components з давніми записами лишилась у базі, інтерфейс її не
показує.
"""

from __future__ import annotations

from ..db import Repositories
from ..models import LINE_TYPE_LABELS, SpecLine, User
from .guards import CatalogError, require_revision_editable


class SpecService:
    def __init__(self, repos: Repositories):
        self.repos = repos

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
        if "to_accounting" in fields:
            # bool у 0/1: колонка INTEGER, а psycopg не перетворює bool на ціле.
            fields["to_accounting"] = 1 if fields["to_accounting"] else 0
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
