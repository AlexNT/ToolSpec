"""Вироби: створення, правка, видалення, примітки, ціна.

Ревізій в інтерфейсі з версії схеми 8 немає. Кожен виріб має одну робочу
ревізію (guards.get_current_revision): у ній лежать специфікація, фото,
відео і примітки. Створення виробу одразу створює її. Від правок виріб
захищає замок адміністратора (set_edit_locked).

Складу (вкладення виробів один в одного) теж немає (15.12.2026), тому ціна
виробу це сума рядків його специфікації, рахується щоразу наживо. Зі схеми v15
ціни рядків у доларах, а ціна виробу показується в гривнях за поточним
курсом НБУ (ExchangeRates, спільний із SpecService).
"""

from __future__ import annotations

from ..db import Repositories
from ..models import KIND_MODULE, MAX_ITEM_KT, Item, Revision, User
from .exchange_rate import ExchangeRates
from .media_layout import MediaLayout
from .guards import (
    CatalogError, get_current_revision, get_item, get_revision, require_item_editable,
)
from .permissions import can_edit_item, require_admin, require_edit

# Довжина колонки items.author (VARCHAR(200), схема v14).
AUTHOR_MAX = 200


class CatalogService:
    def __init__(self, repos: Repositories, rates: ExchangeRates | None = None,
                 layout: MediaLayout | None = None):
        """layout: перенесення файлів при перейменуванні виробу (media_layout.py)."""
        self.repos = repos
        self.rates = rates if rates is not None else ExchangeRates()
        self.layout = layout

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

        Закритий виріб (опис, склад, специфікацію, фото, відео) правити може
        лише адміністратор. Коментарі й оцінки замок не чіпає.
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

    def _validate_author(self, author: str) -> str:
        """Автор виробу: довільний текст до AUTHOR_MAX символів, може бути порожнім."""
        author = " ".join(author.split())
        if len(author) > AUTHOR_MAX:
            raise CatalogError(f"Автор задовгий: більше {AUTHOR_MAX} символів")
        return author

    def _validate_kt(self, kt: str) -> str:
        """КТ виробу: вільний текст до MAX_ITEM_KT символів, може бути порожнім.

        На унікальність не перевіряється, як і КТ позиції номенклатури
        (PartsService): правило нумерації не назване.
        """
        kt = " ".join(kt.split())
        if len(kt) > MAX_ITEM_KT:
            raise CatalogError(f"КТ довший за {MAX_ITEM_KT} символів")
        return kt

    def create_item(self, user: User, code: str, name: str, description: str = "",
                    folder_id: int | None = None, author: str = "",
                    kt: str = "") -> Item:
        """Створює виріб у каталозі folder_id разом з його робочою ревізією.

        Поділу на оснастки й модулі більше немає. Колонки kind і discipline
        у базі обов'язкові з перших версій, тому пишуться постійні значення:
        'module' (будь-який виріб може входити в склад) і 'mixed'.
        """
        require_edit(user)
        code, name = self._validate_item(code, name)
        author = self._validate_author(author)
        kt = self._validate_kt(kt)
        self._check_code_free(code)
        if folder_id is not None and self.repos.folders.get(folder_id) is None:
            raise CatalogError("Каталог не знайдено")
        with self.repos.db.transaction():
            item_id = self.repos.items.add(
                KIND_MODULE, code, name, "mixed", description, user.id, folder_id,
                author, kt,
            )
            self.repos.revisions.add(item_id, "", user.id)
        return self.get_item(item_id)

    def update_item(self, user: User, item_id: int, code: str, name: str,
                    description: str, author: str | None = None,
                    kt: str | None = None) -> None:
        """Правка виробу. author=None і kt=None лишають ці поля як були."""
        item = require_item_editable(self.repos, user, item_id)
        code, name = self._validate_item(code, name)
        author = item.author if author is None else self._validate_author(author)
        kt = item.kt if kt is None else self._validate_kt(kt)
        self._check_code_free(code, own_id=item_id)
        # discipline не показується в інтерфейсі, тому зберігається як було.
        self.repos.items.update(item_id, code, name, item.discipline, description, author, kt)
        if self.layout is not None and name != item.name:
            # Остання папка файлів виробу це його назва (media_layout.py).
            self.layout.relocate_item(item_id)

    def delete_item(self, user: User, item_id: int) -> None:
        """Видаляє виріб.

        Разом з ним каскадом ідуть його ревізії, специфікація, фото, відео,
        коментарі й оцінки, а рядки files без посилань прибираються. Давні
        записи складу, що посилаються на виріб, видаляються першими, інакше
        не пустив би зовнішній ключ.
        """
        require_item_editable(self.repos, user, item_id)
        with self.repos.db.transaction():
            self.repos.revisions.delete_links_to_item(item_id)
            self.repos.items.delete(item_id)
            self.repos.files.delete_orphans()

    # ---- робоча ревізія (специфікація, фото, відео, примітки) ----

    def current_revision(self, item_id: int) -> Revision:
        """Робоча ревізія виробу. Інтерфейс передає її id вкладкам складу і файлів."""
        return get_current_revision(self.repos, item_id)

    def get_revision(self, revision_id: int) -> Revision:
        return get_revision(self.repos, revision_id)

    def update_notes(self, user: User, item_id: int, notes: str) -> None:
        """Примітки до виробу (зберігаються в робочій ревізії)."""
        require_item_editable(self.repos, user, item_id)
        self.repos.revisions.update_notes(self.current_revision(item_id).id, notes)

    def compute_price(self, item_id: int) -> int | None:
        """Ціна виробу в копійках гривні: сума рядків специфікації за поточним курсом.

        None, якщо хоч один рядок має ціну в $, а курсу немає: показати частину
        суми як повну було б неправдою.
        """
        rate = self.rates.rate
        total = 0
        for line in self.repos.spec.list_lines(self.current_revision(item_id).id):
            cents = line.total_uah_cents(rate)
            if cents is None:
                return None
            total += cents
        return total
