"""Номенклатура з передмодерацією (з 18.12.2026, прохання Oleksii).

Назва рядка специфікації більше не вводиться вручну, а вибирається з
цього каталогу. Хто що може:
- адміністратор додає позиції одразу схваленими, править, схвалює і
  видаляє будь-які;
- конструктор лише пропонує нову позицію (стан pending); у специфікацію
  її можна взяти тільки після схвалення адміністратором. Свою пропозицію,
  поки її не схвалили, конструктор може відкликати (видалити);
- перегляд нічого не змінює.

Назва позиції унікальна без урахування регістру і зайвих пробілів серед
усіх позицій, включно з тими, що чекають схвалення: інакше двоє
запропонували б те саме. Порівнюється ключ models.part_name_key, той самий,
що з v16 лежить у catalog_parts.name_key під UNIQUE індексом. Сервіс
перевіряє заздалегідь, щоб дати зрозуміле повідомлення; індекс ловить
випадок, коли двоє додали ту саму назву одночасно, і його помилку
_unique_name перекладає в таке саме повідомлення.

Видалити схвалену позицію можна лише, коли на неї не посилається жоден
рядок специфікації: інакше рядок лишився б без джерела назви.

Група (v13): позиція лежить в одній групі чи підгрупі або без групи
(group_id None). Групу вибирає той, хто вносить позицію, змінює
адміністратор разом з іншими полями. Самі групи веде part_group_service.py.

Фото позиції (v12): одне на позицію, файл лежить у спільній папці в
підпапці PARTS_PHOTO_DIR під назвою позиції. Ставить і прибирає фото той,
хто може правити позицію: адміністратор будь-яку, конструктор лише свою
пропозицію, поки її не схвалили.

Копія позиції (18.12.2026, прохання Oleksii): нова позиція з тими самими
типом, одиницею, ціною, посиланням, приміткою, групою і фото, але під
іншою назвою (назва унікальна, тож «(копія)» за замовчуванням). Права як
у нової позиції: від адміністратора схвалена, від конструктора чекає.
Фото не копіюється файлом: копія посилається на той самий рядок files.
Це безпечно, бо рядок files прибирає лише delete_orphans, коли на нього
не посилається вже жодна позиція, фото чи відео, а самі файли в спільній
папці програма не видаляє ніколи. Заміна чи прибирання фото однієї
позиції міняє лише її photo_file_id і не чіпає іншу.

Друкована деталь (v18, прохання Oleksii 21.12.2026): ті самі поля, що в
рядку специфікації (v17): галочка, вага, пластик і модель STL/STEP з
мініатюрою. Поля перевіряє print_fields.py, модель ставить set_model з
тими самими правами, що й фото; файли лежать поруч з фото позиції в
PARTS_PHOTO_DIR. Копія позиції бере ті самі файли моделі, як і фото.
Рядок специфікації, де вибрали друковану позицію, переймає її значення
(див. SpecService._validate_line).

КТ (v18, прохання Oleksii 21.12.2026): внутрішній номер позиції, вільний
текст до MAX_PART_KT символів. Унікальність не перевіряється, бо правило
нумерації ще не назване; копія позиції КТ не переймає.

Ціна за грам (v19, прохання Oleksii 22.12.2026): print_price_g_cents у
копійках за грам. З неї і ваги рахується ціна рядка специфікації з цією
позицією (CatalogPart.print_price_uah_cents, SpecService). Копія позиції
ціну грама переймає, бо це властивість пластику, а не номер.

Одиниця виміру (прохання Oleksii 28.12.2026): вписується у формі позиції,
порожня стає «шт». Діалог рядка підставляє її, коли позицію вибирають.
Зміна одиниці позиції вже збережені рядки не чіпає: кількість у них
введена в старій одиниці.
"""

from __future__ import annotations

from contextlib import contextmanager

from ..db import Repositories
from ..db.database import is_unique_violation
from ..models import (
    DEFAULT_UNIT, LINE_TYPE_LABELS, MAX_PART_KT, MAX_PRINT_PRICE_G_CENTS, MAX_UNIT, PART_APPROVED,
    PART_PENDING, CatalogPart, User,
    normalize_part_name, part_name_key,
)
from .guards import CatalogError
from .media_limits import check_model, check_photo
from .media_service import MediaService
from .permissions import AccessDenied, can_moderate_parts, require_edit
from .print_fields import validate_print_fields
from .print_models import THUMB_SUFFIX_NAME

# Приписка до назви копії. Друга і далі копії отримують номер: «(копія 2)».
COPY_SUFFIX = "копія"

# Підпапка спільної папки для фото позицій каталогу. Підкреслення на
# початку, як у «_налаштування»: її видно окремо від каталогів виробів.
PARTS_PHOTO_DIR = "_комплектація"


class PartsService:
    def __init__(self, repos: Repositories, media: MediaService | None = None):
        """media: звідки читати й куди писати фото позицій. None лише в
        тестах без фото: тоді додати фото не можна."""
        self.repos = repos
        self.media = media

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
            raise CatalogError("Позицію номенклатури не знайдено")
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
            values["name"] = normalize_part_name(values["name"])  # зайві пробіли всередині теж
            if not values["name"]:
                raise CatalogError("Назва позиції обов'язкова")
            if len(values["name"]) > 300:  # catalog_parts.name VARCHAR(300)
                raise CatalogError("Назва позиції довша за 300 символів")
            same = self.repos.parts.find_by_key(part_name_key(values["name"]))
            if same is not None and same.id != own_id:
                raise CatalogError(_taken_message(same))
        if "line_type" in values and values["line_type"] not in LINE_TYPE_LABELS:
            raise CatalogError(f"Невідомий тип позиції: {values['line_type']}")
        if "unit" in values:
            values["unit"] = " ".join(values["unit"].split()) or DEFAULT_UNIT
            if len(values["unit"]) > MAX_UNIT:
                raise CatalogError(f"Одиниця виміру довша за {MAX_UNIT} символів")
        if "unit_price_cents" in values and int(values["unit_price_cents"]) < 0:
            raise CatalogError("Ціна не може бути від'ємною")
        if "url" in values:
            values["url"] = values["url"].strip()
            if values["url"] and not values["url"].lower().startswith(("http://", "https://")):
                raise CatalogError("Посилання має починатися з http:// або https://")
        if "note" in values:
            values["note"] = values["note"].strip()
        if "kt" in values:
            # «КТ» (v18): внутрішній номер, лише обрізаємо пробіли; порожній дозволено.
            values["kt"] = " ".join(str(values["kt"]).split())
            if len(values["kt"]) > MAX_PART_KT:
                raise CatalogError(f"КТ довший за {MAX_PART_KT} символів")
        if values.get("group_id") is not None:
            # Група (v13) має існувати: інакше позиція зникла б з дерева груп.
            if self.repos.part_groups.get(values["group_id"]) is None:
                raise CatalogError("Групу номенклатури не знайдено")
        validate_print_fields(values)
        _validate_price_per_gram(values)
        return values

    def propose(self, user: User, **fields) -> CatalogPart:
        """Нова позиція. Від адміністратора одразу схвалена, від конструктора чекає.

        Повертає створену позицію: інтерфейс за її станом пише, що далі.
        """
        require_edit(user)
        if "name" not in fields:
            raise CatalogError("Назва позиції обов'язкова")
        status = PART_APPROVED if can_moderate_parts(user) else PART_PENDING
        values = self._validate(fields)
        # Транзакція, щоб при порушенні UNIQUE база відкотила запит
        # (PostgreSQL інакше лишив би з'єднання в перерваній транзакції).
        with _unique_name(values), self.repos.db.transaction():
            part_id = self.repos.parts.add(status, user.id, **values)
        return self.get(part_id)

    def copy_name(self, part_id: int) -> str:
        """Вільна назва для копії: «<назва> (копія)», далі «(копія 2)», «(копія 3)»...

        Зайнятість перевіряється так само, як у _validate: без регістру і
        серед усіх позицій, включно з тими, що чекають схвалення.
        """
        base = self.get(part_id).name
        taken = {part_name_key(p.name) for p in self.repos.parts.list()}
        number = 1
        while True:
            tail = COPY_SUFFIX if number == 1 else f"{COPY_SUFFIX} {number}"
            candidate = f"{base} ({tail})"
            if part_name_key(candidate) not in taken:
                return candidate
            number += 1

    def copy(self, user: User, part_id: int, **fields) -> CatalogPart:
        """Нова позиція на основі наявної part_id.

        fields перекривають скопійовані значення; зазвичай це name і group_id
        з форми. Без name береться copy_name. Фото копія отримує те саме
        (photo_file_id), пояснення в описі модуля. Схвалення і автор у копії
        свої: від того, хто копіює, а не від джерела.
        Помилки: AccessDenied (роль «Перегляд»), CatalogError (немає джерела,
        назва зайнята чи порожня, немає групи).
        """
        require_edit(user)
        source = self.get(part_id)
        values = {
            "line_type": source.line_type, "unit": source.unit,
            "unit_price_cents": source.unit_price_cents, "url": source.url,
            "note": source.note, "group_id": source.group_id,
            "manufacture": source.manufacture,
            "is_printed": source.is_printed, "print_weight_mg": source.print_weight_mg,
            "print_material": source.print_material,
            "print_price_g_cents": source.print_price_g_cents,
        }
        values.update(fields)
        if "name" not in values:
            values["name"] = self.copy_name(part_id)
        status = PART_APPROVED if can_moderate_parts(user) else PART_PENDING
        values = self._validate(values)
        with _unique_name(values), self.repos.db.transaction():
            new_id = self.repos.parts.add(status, user.id, **values)
            if source.photo_file_id is not None:
                self.repos.parts.set_photo(new_id, source.photo_file_id)
            if values.get("manufacture") and source.model_file_id is not None:
                # Модель, як і фото, спільна з джерелом: той самий рядок files.
                self.repos.parts.set_model(new_id, source.model_file_id,
                                           source.model_thumb_file_id)
        return self.get(new_id)

    def approve(self, user: User, part_id: int) -> None:
        self._require_moderator(user)
        if self.get(part_id).is_pending:
            self.repos.parts.approve(part_id, user.id)

    def update(self, user: User, part_id: int, **fields) -> None:
        """Правка позиції адміністратором. Нова назва переходить у рядки специфікації.

        Ціна, одиниця й інші типові значення в наявні рядки не переносяться:
        ціна рядка це ціна на момент, коли його вносили, а кількість введена
        в тій одиниці, що стоїть у рядку.
        """
        self._require_moderator(user)
        part = self.get(part_id)
        values = self._validate(fields, own_id=part_id)
        with _unique_name(values), self.repos.db.transaction():
            self.repos.parts.update(part_id, **values)
            if "name" in values and values["name"] != part.name:
                self.repos.parts.rename_in_spec(part_id, values["name"])
            if part.model_file_id is not None and values.get("manufacture") == "":
                # Тип виготовлення прибрали: модель від'єднано від позиції.
                self.repos.files.delete_orphans()

    def delete(self, user: User, part_id: int) -> None:
        """Адміністратор видаляє будь-яку невикористану позицію (так і відхиляє
        пропозицію), конструктор лише свою пропозицію, поки її не схвалили."""
        part = self.get(part_id)
        own_pending = part.is_pending and part.proposed_by == user.id
        if not can_moderate_parts(user) and not own_pending:
            require_edit(user)  # спершу пояснення для ролі «Перегляд»
            raise AccessDenied("Видаляти позиції номенклатури може лише адміністратор")
        used = self.repos.parts.usage_count(part_id)
        if used:
            raise CatalogError(
                f"Позицію «{part.name}» використано в {used} рядках специфікацій, видалити не можна"
            )
        with self.repos.db.transaction():
            self.repos.parts.delete(part_id)
            self.repos.files.delete_orphans()

    # ---- фото позиції ----

    def set_photo(self, user: User, part_id: int, data: bytes | None,
                  suffix: str = ".png") -> None:
        """Ставить фото позиції (data) або прибирає його (data=None).

        Попереднє фото з бази прибирається, якщо більше ніде не потрібне;
        файл у спільній папці лишається, як і для фото виробів.
        Помилки: AccessDenied, MediaError (формат, розмір), FileStoreError
        (немає папки Диска), CatalogError (позиції немає).
        """
        part = self.get(part_id)
        self._require_part_editor(user, part)
        file_id = None
        with self.repos.db.transaction():
            if data is not None:
                check_photo(suffix, len(data))
                if self.media is None:
                    raise CatalogError("Фото позицій номенклатури в цьому запуску недоступні")
                file_id = self.media.store_bytes(data, [PARTS_PHOTO_DIR], part.name, suffix)
            self.repos.parts.set_photo(part_id, file_id)
            self.repos.files.delete_orphans()

    def photo_bytes(self, part: CatalogPart) -> bytes:
        """Вміст фото позиції, порожньо, якщо фото немає."""
        if part.photo_file_id is None or self.media is None:
            return b""
        return self.media.file_bytes(part.photo_file_id)

    # ---- 3D-модель друкованої позиції (v18) ----

    def set_model(self, user: User, part_id: int, data: bytes | None, suffix: str = "",
                  thumb_png: bytes | None = None) -> None:
        """Ставить або прибирає (data=None) модель позиції разом з мініатюрою.

        Так само, як PrintModelService.set_model для рядка: suffix це
        розширення моделі (.stl, .step, .stp), thumb_png готова мініатюра або
        None. Права ті самі, що на фото позиції. Рядки специфікації, що вже
        посилаються на стару модель, її не втрачають.
        Помилки: AccessDenied, CatalogError (позиції немає, вона не
        друкована), MediaError (формат, розмір), FileStoreError (папка).
        """
        part = self.get(part_id)
        self._require_part_editor(user, part)
        if data is None:
            with self.repos.db.transaction():
                self.repos.parts.set_model(part_id, None, None)
                self.repos.files.delete_orphans()
            return
        if not part.manufacture:
            raise CatalogError(
                "Модель можна додати лише до позиції, у якої вибрано тип виготовлення")
        check_model(suffix, len(data))
        if thumb_png is not None:
            check_photo(".png", len(thumb_png))
        if self.media is None:
            raise CatalogError("Файли позицій номенклатури в цьому запуску недоступні")
        # Файли пишуться до запису в базу: при збої лишиться зайвий файл,
        # а не посилання на файл, якого немає.
        model_id = self.media.store_bytes(data, [PARTS_PHOTO_DIR], part.name, suffix)
        thumb_id = (self.media.store_bytes(thumb_png, [PARTS_PHOTO_DIR],
                                           part.name + THUMB_SUFFIX_NAME, ".png")
                    if thumb_png is not None else None)
        with self.repos.db.transaction():
            self.repos.parts.set_model(part_id, model_id, thumb_id)
            self.repos.files.delete_orphans()

    def _require_part_editor(self, user: User, part: CatalogPart) -> None:
        """Адміністратор править будь-яку позицію, конструктор лише свою пропозицію."""
        if can_moderate_parts(user):
            return
        require_edit(user)
        if not (part.is_pending and part.proposed_by == user.id):
            raise AccessDenied(
                "Фото чи модель схваленої або чужої позиції каталогу може змінити лише"
                " адміністратор")

    @staticmethod
    def _require_moderator(user: User) -> None:
        if not can_moderate_parts(user):
            raise AccessDenied("Схвалювати і правити номенклатуру може лише адміністратор")


def _taken_message(part: CatalogPart) -> str:
    state = " (чекає схвалення)" if part.is_pending else ""
    return f"Позиція «{part.name}» уже є в каталозі{state}"


@contextmanager
def _unique_name(values: dict):
    """Перекладає порушення UNIQUE індексу назви (v16) у CatalogError.

    Так буває, лише коли хтось інший додав ту саму назву між перевіркою в
    _validate і записом. Транзакцію вже відкотила база, нічого не записано.
    """
    try:
        yield
    except Exception as exc:
        if not is_unique_violation(exc):
            raise
        name = values.get("name", "")
        raise CatalogError(f"Позиція «{name}» уже є в каталозі") from exc


def _validate_price_per_gram(values: dict) -> None:
    """Ціна грама друку (v19): ціле число копійок від 0 до MAX_PRINT_PRICE_G_CENTS.

    Тип виготовлення, відмінний від 3D друку (v20), обнуляє ціну разом з
    вагою і пластиком (validate_print_fields уже поставив is_printed=0), щоб ціна рядка
    більше не рахувалась з ваги. У spec_lines цієї колонки немає, тому
    перевірка тут, а не в спільному print_fields.py.
    """
    if values.get("is_printed") == 0:
        values["print_price_g_cents"] = 0
        return
    if "print_price_g_cents" in values:
        price = int(values["print_price_g_cents"])
        if price < 0:
            raise CatalogError("Ціна за грам не може бути від'ємною")
        if price > MAX_PRINT_PRICE_G_CENTS:
            raise CatalogError("Ціна за грам завелика: найбільше 1000 грн")
        values["print_price_g_cents"] = price
