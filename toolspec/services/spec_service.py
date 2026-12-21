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

Назва рядка з 18.12.2026 береться лише з номенклатури
(parts_service.py): add_line вимагає part_id схваленої позиції і сам
копіює її назву, а переданий name ігнорує. Позначення (designation) більше
не вводиться; у старих рядках воно лишилось і показується, якщо не порожнє.
Тип, одиницю, ціну і посилання інтерфейс підставляє з позиції, але в
рядку їх можна змінити.

Ціна з 18.12.2026 (схема v15, прохання Oleksii) зберігається в доларах,
у unit_price_usd_e4 (десятитисячні долара). Інтерфейс передає або
price_usd_e4 (ввели в $, нічого не перераховується), або price_uah_cents
(ввели в грн, перераховується за поточним курсом НБУ з ExchangeRates).
Гривнева сума на момент введення пишеться в unit_price_cents для довідки.
Старі рядки з unit_price_usd_e4 = NULL лишаються гривневими, поки
адміністратор не переведе їх convert_legacy_prices. Голий unit_price_cents
без валюти лишився для тестів і дає такий самий старий гривневий рядок.

Копіювання рядків (18.12.2026, прохання Oleksii): copy_fields робить з
рядка словник полів, інтерфейс кладе його в буфер обміну
(ui/spec_clipboard.py), paste_lines додає такі словники в специфікацію
іншого чи того самого виробу. Копіюється посилання на позицію
номенклатури, кількість, одиниця, ціна (у $ як є, стара гривнева теж як
є, без перерахунку), посилання, примітка, «Бухг.» і тип; номер рядка
новий, у кінці специфікації, у тому ж порядку. Фото рядків не копіюються.

Друкована деталь (v17, прохання Oleksii 21.12.2026): is_printed,
print_weight_mg (вага в міліграмах), print_material (пластик) перевіряє
_validate_print. Файл 3D-моделі з мініатюрою ставить окремий
PrintModelService (print_models.py). Копія рядка бере ті самі файли моделі.
"""

from __future__ import annotations

from ..db import Repositories
from ..models import (
    LINE_TYPE_LABELS, MAX_PRINT_MATERIAL, MAX_PRINT_WEIGHT_MG, CatalogPart, SpecLine, User,
    uah_cents_to_usd_e4, usd_e4_to_uah_cents,
)
from .exchange_rate import ExchangeRates
from .guards import CatalogError, require_revision_editable
from .permissions import AccessDenied, can_manage_users

# Текст помилки, коли ціну в гривнях нема за чим перерахувати.
NO_RATE_MESSAGE = ("Курс долара недоступний, тому ціну в гривнях перерахувати не можна."
                   " Введіть її в доларах або спробуйте пізніше, коли з'явиться мережа.")


class SpecService:
    def __init__(self, repos: Repositories, rates: ExchangeRates | None = None):
        self.repos = repos
        # Спільний з CatalogService і вікнами об'єкт: курс оновлює ui/rate_updater.py.
        self.rates = rates if rates is not None else ExchangeRates()

    # ---- специфікація ----

    def list_lines(self, revision_id: int) -> list[SpecLine]:
        return self.repos.spec.list_lines(revision_id)

    def _approved_part(self, part_id) -> CatalogPart:
        part = self.repos.parts.get(int(part_id)) if part_id else None
        if part is None:
            raise CatalogError("Виберіть назву з номенклатури")
        if part.is_pending:
            raise CatalogError(f"Позиція «{part.name}» ще чекає схвалення адміністратором")
        return part

    def _validate_line(self, fields: dict) -> dict:
        """Перевіряє поля рядка. Назва приходить лише разом з part_id, з позиції;
        name, переданий напряму, відкидається, як і designation."""
        fields = dict(fields)
        fields.pop("name", None)
        fields.pop("designation", None)
        if "part_id" in fields:
            fields["name"] = self._approved_part(fields["part_id"]).name
        if "quantity" in fields and float(fields["quantity"]) <= 0:
            raise CatalogError("Кількість має бути більше нуля")
        if "unit_price_cents" in fields and int(fields["unit_price_cents"]) < 0:
            raise CatalogError("Ціна не може бути від'ємною")
        self._convert_price(fields)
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
        _validate_print(fields)
        return fields

    def _convert_price(self, fields: dict) -> None:
        """Перетворює ціну з інтерфейсу (price_usd_e4 або price_uah_cents) на колонки бази.

        Ціна в $ пишеться як є. Ціна в грн ділиться на поточний курс; без
        курсу CatalogError. unit_price_cents отримує гривневу суму на момент
        введення (за курсом, а без курсу 0), вона лише для довідки.
        """
        usd = fields.pop("price_usd_e4", None)
        uah = fields.pop("price_uah_cents", None)
        if usd is None and "unit_price_usd_e4" in fields:
            usd = fields.pop("unit_price_usd_e4")
        if usd is not None and uah is not None:
            raise CatalogError("Ціну задано і в грн, і в $; має бути щось одне")
        rate = self.rates.rate
        if uah is not None:
            uah = int(uah)
            if uah < 0:
                raise CatalogError("Ціна не може бути від'ємною")
            if rate is None:
                raise CatalogError(NO_RATE_MESSAGE)
            fields["unit_price_usd_e4"] = uah_cents_to_usd_e4(uah, rate)
            fields["unit_price_cents"] = uah
        elif usd is not None:
            usd = int(usd)
            if usd < 0:
                raise CatalogError("Ціна не може бути від'ємною")
            fields["unit_price_usd_e4"] = usd
            fields["unit_price_cents"] = usd_e4_to_uah_cents(usd, rate) if rate else 0

    # ---- переведення старих цін (v15) ----

    def legacy_price_count(self) -> int:
        """Скільки рядків ще мають ціну в гривнях (до схеми v15)."""
        return len(self.repos.spec.legacy_prices())

    def convert_legacy_prices(self, user: User) -> int:
        """Переводить усі гривневі ціни рядків у $ за поточним курсом. Повертає кількість.

        Лише адміністратор і лише за наявного курсу. Гривнева сума лишається в
        unit_price_cents, тож повернути можна: UPDATE spec_lines SET
        unit_price_usd_e4 = NULL для потрібних рядків. Усе в одній транзакції.
        """
        if not can_manage_users(user):
            raise AccessDenied("Переводити ціни в долари може лише адміністратор")
        rate = self.rates.rate
        if rate is None:
            raise CatalogError("Курс долара недоступний, переводити ціни нема за чим")
        with self.repos.db.transaction():
            legacy = self.repos.spec.legacy_prices()
            for line_id, cents in legacy:
                self.repos.spec.set_usd_price(line_id, uah_cents_to_usd_e4(cents, rate))
        return len(legacy)

    def add_line(self, user: User, revision_id: int, **fields) -> int:
        require_revision_editable(self.repos, user, revision_id)
        if not fields.get("part_id"):
            raise CatalogError("Виберіть назву з номенклатури")
        return self.repos.spec.add_line(revision_id, **self._validate_line(fields))

    def update_line(self, user: User, line_id: int, **fields) -> None:
        line = self._line(line_id)
        require_revision_editable(self.repos, user, line.revision_id)
        fields = self._validate_line(fields)
        with self.repos.db.transaction():
            self.repos.spec.update_line(line_id, **fields)
            if line.model_file_id is not None and fields.get("is_printed") == 0:
                # Галочку «друкована» зняли: модель від'єднано, запис files без
                # посилань прибирається (сам файл у папці лишається).
                self.repos.files.delete_orphans()

    def delete_line(self, user: User, line_id: int) -> None:
        """Видаляє рядок разом з його фото (каскад у базі) і непотрібними файлами."""
        line = self._line(line_id)
        require_revision_editable(self.repos, user, line.revision_id)
        with self.repos.db.transaction():
            self.repos.spec.delete_line(line_id)  # фото деталі видаляються каскадом
            self.repos.files.delete_orphans()

    # ---- копіювання і вставка рядків ----

    @staticmethod
    def copy_fields(line: SpecLine) -> dict:
        """Поля рядка для буфера обміну: усе, що потрібно paste_lines.

        name лише для повідомлень про пропущені рядки: при вставці назва
        береться з позиції номенклатури, як і при звичайному додаванні.
        """
        fields = {
            "part_id": line.part_id, "name": line.name, "quantity": line.quantity,
            "unit": line.unit, "url": line.url, "note": line.note,
            "to_accounting": bool(line.to_accounting), "line_type": line.line_type,
            # v17: друкована деталь. Модель і мініатюра не копіюються файлом:
            # нова копія рядка посилається на ті самі files.id (як копія
            # позиції номенклатури посилається на те саме фото).
            "is_printed": bool(line.is_printed), "print_weight_mg": line.print_weight_mg,
            "print_material": line.print_material, "model_file_id": line.model_file_id,
            "model_thumb_file_id": line.model_thumb_file_id,
        }
        if line.is_usd:
            fields["price_usd_e4"] = line.unit_price_usd_e4
        else:
            # Старий гривневий рядок лишається гривневим: без курсу і без
            # перерахунку, як у джерелі.
            fields["unit_price_cents"] = line.unit_price_cents
        return fields

    def paste_lines(self, user: User, revision_id: int,
                    lines: list[dict]) -> tuple[int, list[str]]:
        """Додає скопійовані рядки в кінець специфікації. Повертає (додано, пропущені назви).

        Рядок пропускається, якщо його позиції номенклатури вже немає, вона
        не схвалена або рядок взагалі був без позиції (старий, до v11): назву
        поза номенклатурою вносити не можна. Решта додається однією
        транзакцією: або всі, або жоден.
        Помилки: AccessDenied або CatalogError, якщо виріб не можна правити;
        CatalogError, якщо в даних рядка помилка (кількість, ціна, адреса).
        """
        require_revision_editable(self.repos, user, revision_id)
        allowed = {"part_id", "quantity", "unit", "url", "note", "to_accounting",
                   "line_type", "price_usd_e4", "unit_price_cents",
                   "is_printed", "print_weight_mg", "print_material"}
        prepared, skipped = [], []
        for source in lines:
            part_id = source.get("part_id")
            part = self.repos.parts.get(int(part_id)) if part_id else None
            if part is None or part.is_pending:
                skipped.append(str(source.get("name") or "без назви"))
                continue
            fields = {k: v for k, v in source.items() if k in allowed}
            fields = self._validate_line(fields)
            if fields.get("is_printed"):
                # Модель з буфера лише тоді, коли такий запис files ще є: буфер
                # міг пролежати, поки файл прибрали як непотрібний.
                for key in ("model_file_id", "model_thumb_file_id"):
                    file_id = source.get(key)
                    if file_id and self.repos.files.meta(int(file_id)) is not None:
                        fields[key] = int(file_id)
            prepared.append(fields)
        with self.repos.db.transaction():
            for fields in prepared:
                self.repos.spec.add_line(revision_id, **fields)
        return len(prepared), skipped

    def get_line(self, line_id: int) -> SpecLine:
        """Рядок за id. CatalogError, якщо його немає."""
        return self._line(line_id)

    def _line(self, line_id: int) -> SpecLine:
        line = self.repos.spec.get_line(line_id)
        if line is None:
            raise CatalogError("Рядок специфікації не знайдено")
        return line


def _validate_print(fields: dict) -> None:
    """Поля друкованої деталі (v17): перевіряє і приводить до колонок бази.

    is_printed=False очищає вагу, пластик і посилання на модель: рядок
    перестає бути друкованим, і старі значення в ньому лише заплутували б.
    Самі файли моделі в папці лишаються (спільну папку з клієнтів не
    чистимо), рядок files прибере delete_orphans.
    Модель задається не тут, а через PrintModelService.set_model, бо їй
    потрібен файл і мініатюра; model_file_id напряму з інтерфейсу не приймається.
    """
    fields.pop("model_file_id", None)
    fields.pop("model_thumb_file_id", None)
    if "is_printed" in fields:
        fields["is_printed"] = 1 if fields["is_printed"] else 0
        if not fields["is_printed"]:
            fields.update(print_weight_mg=0, print_material="",
                          model_file_id=None, model_thumb_file_id=None)
            return
    if "print_weight_mg" in fields:
        weight = int(fields["print_weight_mg"])
        if weight < 0:
            raise CatalogError("Вага деталі не може бути від'ємною")
        if weight > MAX_PRINT_WEIGHT_MG:
            raise CatalogError("Вага деталі завелика: найбільше 100 кг")
        fields["print_weight_mg"] = weight
    if "print_material" in fields:
        material = " ".join(str(fields["print_material"]).split())
        if len(material) > MAX_PRINT_MATERIAL:
            raise CatalogError(f"Назва пластику довша за {MAX_PRINT_MATERIAL} символів")
        fields["print_material"] = material
