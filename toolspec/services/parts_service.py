"""Каталог комплектації з передмодерацією (з 18.12.2026, прохання Oleksii).

Назва рядка специфікації більше не вводиться вручну, а вибирається з
цього каталогу. Хто що може:
- адміністратор додає позиції одразу схваленими, править, схвалює і
  видаляє будь-які;
- конструктор лише пропонує нову позицію (стан pending); у специфікацію
  її можна взяти тільки після схвалення адміністратором. Свою пропозицію,
  поки її не схвалили, конструктор може відкликати (видалити);
- перегляд нічого не змінює.

Назва позиції унікальна без урахування регістру серед усіх позицій,
включно з тими, що чекають схвалення: інакше двоє запропонували б те саме.
Порівняння в Python, бо LOWER у SQLite не знає кирилиці.

Видалити схвалену позицію можна лише, коли на неї не посилається жоден
рядок специфікації: інакше рядок лишився б без джерела назви.
"""

from __future__ import annotations

from ..db import Repositories
from ..models import LINE_TYPE_LABELS, PART_APPROVED, PART_PENDING, CatalogPart, User
from .guards import CatalogError
from .permissions import AccessDenied, can_moderate_parts, require_edit


class PartsService:
    def __init__(self, repos: Repositories):
        self.repos = repos

    # ---- читання ----

    def list_approved(self) -> list[CatalogPart]:
        """Позиції, з яких можна вибирати назву рядка специфікації."""
        return self.repos.parts.list(PART_APPROVED)

    def list_all(self) -> list[CatalogPart]:
        """Усі позиції для вікна каталогу: спершу ті, що чекають схвалення."""
        return sorted(self.repos.parts.list(), key=lambda p: (not p.is_pending, p.name.lower()))

    def pending_count(self) -> int:
        return len(self.repos.parts.list(PART_PENDING))

    def get(self, part_id: int) -> CatalogPart:
        part = self.repos.parts.get(part_id)
        if part is None:
            raise CatalogError("Позицію каталогу комплектації не знайдено")
        return part

    def get_approved(self, part_id: int) -> CatalogPart:
        """Позиція для рядка специфікації; та, що чекає схвалення, не годиться."""
        part = self.get(part_id)
        if part.is_pending:
            raise CatalogError(f"Позиція «{part.name}» ще чекає схвалення адміністратором")
        return part

    # ---- зміни ----

    def _validate(self, fields: dict, own_id: int | None = None) -> dict:
        values = dict(fields)
        if "name" in values:
            values["name"] = " ".join(values["name"].split())  # зайві пробіли всередині теж
            if not values["name"]:
                raise CatalogError("Назва позиції обов'язкова")
            lowered = values["name"].lower()
            for part in self.repos.parts.list():
                if part.id != own_id and part.name.lower() == lowered:
                    state = " (чекає схвалення)" if part.is_pending else ""
                    raise CatalogError(f"Позиція «{part.name}» уже є в каталозі{state}")
        if "line_type" in values and values["line_type"] not in LINE_TYPE_LABELS:
            raise CatalogError(f"Невідомий тип позиції: {values['line_type']}")
        if "unit" in values:
            values["unit"] = values["unit"].strip() or "шт"
        if "unit_price_cents" in values and int(values["unit_price_cents"]) < 0:
            raise CatalogError("Ціна не може бути від'ємною")
        if "url" in values:
            values["url"] = values["url"].strip()
            if values["url"] and not values["url"].lower().startswith(("http://", "https://")):
                raise CatalogError("Посилання має починатися з http:// або https://")
        if "note" in values:
            values["note"] = values["note"].strip()
        return values

    def propose(self, user: User, **fields) -> CatalogPart:
        """Нова позиція. Від адміністратора одразу схвалена, від конструктора чекає.

        Повертає створену позицію: інтерфейс за її станом пише, що далі.
        """
        require_edit(user)
        if "name" not in fields:
            raise CatalogError("Назва позиції обов'язкова")
        status = PART_APPROVED if can_moderate_parts(user) else PART_PENDING
        part_id = self.repos.parts.add(status, user.id, **self._validate(fields))
        return self.get(part_id)

    def approve(self, user: User, part_id: int) -> None:
        self._require_moderator(user)
        if self.get(part_id).is_pending:
            self.repos.parts.approve(part_id, user.id)

    def update(self, user: User, part_id: int, **fields) -> None:
        """Правка позиції адміністратором. Нова назва переходить у рядки специфікації.

        Ціна й інші типові значення в наявні рядки не переносяться: ціна
        рядка це ціна на момент, коли його вносили.
        """
        self._require_moderator(user)
        part = self.get(part_id)
        values = self._validate(fields, own_id=part_id)
        with self.repos.db.transaction():
            self.repos.parts.update(part_id, **values)
            if "name" in values and values["name"] != part.name:
                self.repos.parts.rename_in_spec(part_id, values["name"])

    def delete(self, user: User, part_id: int) -> None:
        """Адміністратор видаляє будь-яку невикористану позицію (так і відхиляє
        пропозицію), конструктор лише свою пропозицію, поки її не схвалили."""
        part = self.get(part_id)
        own_pending = part.is_pending and part.proposed_by == user.id
        if not can_moderate_parts(user) and not own_pending:
            require_edit(user)  # спершу пояснення для ролі «Перегляд»
            raise AccessDenied("Видаляти позиції каталогу комплектації може лише адміністратор")
        used = self.repos.parts.usage_count(part_id)
        if used:
            raise CatalogError(
                f"Позицію «{part.name}» використано в {used} рядках специфікацій, видалити не можна"
            )
        self.repos.parts.delete(part_id)

    @staticmethod
    def _require_moderator(user: User) -> None:
        if not can_moderate_parts(user):
            raise AccessDenied("Схвалювати і правити каталог комплектації може лише адміністратор")
