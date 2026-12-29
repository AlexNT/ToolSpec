"""Об'єкти предметної області і довідники значень.

Репозиторії перетворюють рядки бази на ці dataclass, сервіси й інтерфейс
працюють лише з ними. Коди значень (tool, mechanical, admin...) зберігаються
в базі латиницею, а людські назви для інтерфейсу лежать у словниках *_LABELS.
"""

from __future__ import annotations

from dataclasses import dataclass

# Ролі користувачів
ROLE_ADMIN = "admin"
ROLE_DESIGNER = "designer"
ROLE_VIEWER = "viewer"
ROLE_LABELS = {
    ROLE_ADMIN: "Адміністратор",
    ROLE_DESIGNER: "Конструктор",
    ROLE_VIEWER: "Перегляд",
}

# Тип виробу
KIND_TOOL = "tool"
KIND_MODULE = "module"
KIND_LABELS = {KIND_TOOL: "Оснастка", KIND_MODULE: "Модуль"}

# Напрям виробу
DISCIPLINE_LABELS = {
    "mechanical": "Механічний",
    "electronic": "Електронний",
    "mixed": "Змішаний",
}

# Статус ревізії. З версії схеми 8 ревізій в інтерфейсі немає і статус не
# перевіряється; коди лишились, бо колонка status у базі обов'язкова.
STATUS_DRAFT = "draft"
STATUS_RELEASED = "released"
STATUS_LABELS = {STATUS_DRAFT: "Чернетка", STATUS_RELEASED: "Зафіксована"}

# Тип рядка специфікації
LINE_TYPE_LABELS = {
    "part": "Деталь",
    "purchased": "Покупний виріб",
    "material": "Матеріал",
}

# Тип виготовлення деталі (v20, прохання Oleksii 24.12.2026), замість
# галочки «Друкована деталь». Порожній код: деталь не виготовляється
# (покупна). Вага, пластик і ціна грама мають сенс лише для 3D друку, файл
# моделі можна прикріпити до будь-якого типу.
MANUFACTURE_PRINT = "print3d"
MANUFACTURE_LABELS = {
    "": "Не виготовляється",
    MANUFACTURE_PRINT: "3D друк",
    "milling": "Фрезування",
    "turning": "Точіння",
    "laser": "Лазерна різка",
}

# Пластики для друкованої деталі (v17): лише підказка у випадному списку,
# поле вільне, можна вписати будь-який інший матеріал.
PRINT_MATERIALS = ("PLA", "PETG", "ABS", "ASA", "TPU", "PA (нейлон)", "PC", "Смола")

# Найбільша вага друкованої деталі, 100 кг у міліграмах: захист від
# помилкового введення, реальні деталі важать грами чи сотні грамів.
MAX_PRINT_WEIGHT_MG = 100_000_000
# Найдовша назва пластику, як VARCHAR(100) у spec_lines і catalog_parts (print_material).
MAX_PRINT_MATERIAL = 100
# Одиниці виміру позиції номенклатури (28.12.2026): лише підказка у випадному
# списку, поле вільне. Перша це значення для нової позиції.
DEFAULT_UNIT = "шт"
UNITS = (DEFAULT_UNIT, "м", "см", "мм", "м²", "кг", "г", "л", "мл", "компл", "уп", "пара")
# Найдовша одиниця, як VARCHAR(16) у catalog_parts.unit і spec_lines.unit.
MAX_UNIT = 16
# Найдовший «КТ» позиції номенклатури, як VARCHAR(60) у catalog_parts.kt (v18).
MAX_PART_KT = 60
# Найдовший «КТ» виробу, як VARCHAR(60) у items.kt (v21).
MAX_ITEM_KT = 60
# Найбільша ціна грама друку (v19), 1000 грн у копійках: захист від
# помилкового введення, реальні пластики коштують кілька гривень за грам.
MAX_PRINT_PRICE_G_CENTS = 100_000
# Найбільша ціна одиниці, що вміщується в INTEGER колонки unit_price_cents.
MAX_UNIT_PRICE_CENTS = 2_000_000_000

# Стан позиції номенклатури (таблиця catalog_parts, v11).
# Конструктор пропонує позицію (pending), адміністратор схвалює (approved);
# у рядок специфікації можна взяти лише схвалену. Відхилена пропозиція
# просто видаляється, окремого стану для неї немає.
PART_PENDING = "pending"
PART_APPROVED = "approved"
PART_STATUS_LABELS = {PART_PENDING: "очікує схвалення", PART_APPROVED: "схвалено"}


def normalize_part_name(name: str) -> str:
    """Назва позиції без пробілів на краях і з одним пробілом між словами."""
    return " ".join(name.split())


def part_name_key(name: str) -> str:
    """Ключ унікальності назви позиції (catalog_parts.name_key, v16).

    «Гвинт  М3» і «гвинт м3» дають той самий ключ, тож друга така позиція
    не пройде ні перевірку в PartsService, ні UNIQUE індекс у базі. Ключ
    рахує Python, а не LOWER у SQL: LOWER у PostgreSQL залежить від локалі
    бази, а в SQLite без підміни не знає кирилиці. casefold, а не lower,
    щоб «ß» і «SS» теж збігались; для кирилиці різниці немає.
    """
    return normalize_part_name(name).casefold()


@dataclass
class User:
    id: int
    login: str
    full_name: str
    role: str
    is_active: bool
    email: str = ""        # пошта Google-акаунта, порожня для входу лише паролем
    pending: bool = False  # чекає схвалення адміністратором після першого входу через Google
    last_login_at: str = ""  # останній успішний вхід, ISO 8601 в UTC; порожньо, якщо ще не входив


@dataclass
class Item:
    id: int
    kind: str
    code: str
    name: str
    discipline: str
    description: str
    created_by: int | None = None   # id автора
    edit_locked: bool = False       # редагування закрив адміністратор
    # Автор (конструктор) і той, хто вніс виріб, можуть бути різними людьми.
    author: str = ""                # автор виробу, довільний текст (items.author, v14)
    # Хто створив запис (users через created_by), лише для показу:
    author_login: str = ""          # логін, службовий після входу через Google
    author_name: str = ""           # повне ім'я з users.full_name
    author_email: str = ""          # пошта
    folder_id: int | None = None    # каталог; None означає «поза каталогами»
    kt: str = ""                    # «КТ», внутрішній номер, вільний текст (items.kt, v21)

    @property
    def author_display(self) -> str:
        """Як назвати того, хто вніс виріб: ім'я, інакше пошта, інакше логін.

        Логін у записах, створених входом через Google, службовий, тому він
        останній. Порожній рядок, якщо автора немає (created_by NULL або
        користувача видалено).
        """
        return self.author_name or self.author_email or self.author_login

    @property
    def author_full(self) -> str:
        """Хто вніс виріб, для картки: «Ім'я (пошта)», якщо відомі обидва."""
        name = self.author_display
        if self.author_email and self.author_email != name:
            return f"{name} ({self.author_email})"
        return name


@dataclass
class Folder:
    """Каталог виробів. parent_id None у каталогів верхнього рівня."""

    id: int
    parent_id: int | None
    name: str


@dataclass
class Revision:
    """Ревізія з таблиці item_revisions.

    Людина ревізій більше не бачить: у кожного виробу є одна робоча ревізія
    (найбільший rev_number), що тримає його специфікацію, фото і
    відео. Старі ревізії лежать у базі як історія.
    """

    id: int
    item_id: int
    rev_number: int
    status: str
    notes: str
    assembly_price_cents: int | None
    created_at: str
    released_at: str | None

    name: str = ""  # назва, введена вручну; порожня лише у ревізіях до версії 5

    @property
    def label(self) -> str:
        """Назва ревізії для показу. Для старих ревізій без назви: Р1, Р2..."""
        return self.name or f"Р{self.rev_number}"

    @property
    def is_released(self) -> bool:
        return self.status == STATUS_RELEASED


@dataclass
class Component:
    """Давній рядок складу (складу в програмі з 15.12.2026 немає, див. schema.py)."""

    id: int
    revision_id: int
    child_revision_id: int
    quantity: int
    note: str
    # Поля нижче підтягуються JOIN-ом для показу, у таблиці їх немає.
    child_item_id: int = 0
    child_code: str = ""
    child_name: str = ""
    child_rev_number: int = 0


class PrintedFields:
    """Спільне для рядка специфікації (v17) і позиції номенклатури (v18):
    обидва мають поля is_printed, print_weight_mg, print_material,
    model_file_id, model_thumb_file_id і з v20 manufacture. Клас не dataclass, лише дає
    властивість, тому порядок полів у нащадках не змінюється."""

    @property
    def print_summary(self) -> str:
        """Коротко про друк для таблиці: «PETG, 12,5 г». Порожньо, якщо деталь не друкована.

        У позиції номенклатури з ціною за грам (v19) ще «2,40 грн/г»; у рядка
        специфікації цього поля немає."""
        if not self.is_printed:
            return ""
        parts = [self.print_material] if self.print_material else []
        if self.print_weight_mg:
            parts.append(f"{format_weight(self.print_weight_mg)} г")
        price_g = getattr(self, "print_price_g_cents", 0)
        if price_g:
            parts.append(f"{format_money(price_g)} грн/г")
        return ", ".join(parts) or "так"

    @property
    def manufacture_label(self) -> str:
        """Підпис типу виготовлення («Фрезування»); порожньо, якщо не виготовляється."""
        return MANUFACTURE_LABELS.get(self.manufacture, self.manufacture) if self.manufacture else ""

    @property
    def manufacture_summary(self) -> str:
        """Для таблиць і звіту (v20): «Точіння» або «3D друк, PETG, 12,5 г»."""
        if not self.manufacture:
            return ""
        details = self.print_summary if self.manufacture == MANUFACTURE_PRINT else ""
        if details and details != "так":
            return f"{self.manufacture_label}, {details}"
        return self.manufacture_label


@dataclass
class SpecLine(PrintedFields):
    id: int
    revision_id: int
    position: int
    designation: str
    name: str
    line_type: str
    quantity: float
    unit: str
    unit_price_cents: int
    url: str
    note: str
    to_accounting: bool = True  # переносити рядок у звіт для бухгалтерії
    part_id: int | None = None  # позиція номенклатури; None у рядків до v11 без пари
    # Ціна за одиницю в десятитисячних долара (v15, 12,50 $ = 125000).
    # None: старий рядок, ціна якого ще в гривнях (unit_price_cents).
    # Для рядка з ціною в $ unit_price_cents тримає гривневий еквівалент на
    # момент введення, лише для довідки; показ рахується за поточним курсом.
    unit_price_usd_e4: int | None = None
    # Друкована деталь (v17). Вага в міліграмах (12,5 г = 12500), пластик
    # довільним текстом, файл моделі STL/STEP і мініатюра PNG як files.id.
    is_printed: bool = False
    print_weight_mg: int = 0
    print_material: str = ""
    model_file_id: int | None = None
    model_thumb_file_id: int | None = None
    # Тип виготовлення (v20): код з MANUFACTURE_LABELS, '' не виготовляється.
    manufacture: str = ""

    @property
    def is_usd(self) -> bool:
        """Чи ціна рядка зберігається в доларах (False: стара, у гривнях)."""
        return self.unit_price_usd_e4 is not None

    @property
    def total_cents(self) -> int:
        """Сума старого гривневого рядка в копійках (без курсу).

        Для рядка в $ це гривнева сума за курсом на момент введення. Для
        показу брати total_uah_cents(rate).
        """
        # Кількість може бути дробовою (метри кабелю), тому округлюємо суму.
        return round(self.quantity * self.unit_price_cents)

    def unit_price_uah_cents(self, rate: float | None) -> int | None:
        """Ціна за одиницю в копійках за курсом rate (грн за 1 $).

        None: ціна в $, а курсу немає. Старий рядок у гривнях курсу не потребує.
        """
        if not self.is_usd:
            return self.unit_price_cents
        if rate is None:
            return None
        return usd_e4_to_uah_cents(self.unit_price_usd_e4, rate)

    def total_uah_cents(self, rate: float | None) -> int | None:
        """Сума рядка в копійках за курсом rate; None, якщо ціна в $ і курсу немає.

        Сума рахується від ціни в $ (кількість * ціна * курс) з одним
        округленням наприкінці, а не від уже округленої гривневої ціни.
        """
        if not self.is_usd:
            return self.total_cents
        if rate is None:
            return None
        return usd_e4_to_uah_cents(self.quantity * self.unit_price_usd_e4, rate)


@dataclass
class CatalogPart(PrintedFields):
    """Позиція номенклатури: звідси береться назва рядка специфікації.

    Тип, одиниця, ціна і посилання тут типові: при виборі позиції вони
    підставляються в рядок специфікації, а там їх можна змінити (ціна в
    рядку фіксує ціну на момент збирання). Одиницю з 28.12.2026 вписують
    лише у формі позиції, у рядку вона не редагується. Типу, ціни й посилання у формі немає (з 18.12.2026), тож у
    нових позицій вони мають значення за замовчуванням; заповнені лишились у
    позиціях, перенесених міграцією v11.
    """
    id: int
    name: str
    line_type: str = "purchased"
    unit: str = DEFAULT_UNIT
    unit_price_cents: int = 0
    url: str = ""
    note: str = ""
    status: str = PART_APPROVED
    proposed_by: int | None = None   # хто вніс або запропонував
    proposer_login: str = ""         # лише для показу (JOIN з users)
    photo_file_id: int | None = None  # фото позиції (files.id), v12
    group_id: int | None = None       # група номенклатури (part_groups.id), v13; None: без групи
    # Друкована деталь (v18, 21.12.2026), ті самі поля, що в рядку
    # специфікації (v17): вага в міліграмах, пластик, модель і мініатюра як files.id.
    is_printed: bool = False
    print_weight_mg: int = 0
    print_material: str = ""
    model_file_id: int | None = None
    model_thumb_file_id: int | None = None
    kt: str = ""  # «КТ», внутрішній номер позиції (v18), вільний текст
    # Ціна грама друку в копійках (v19, прохання Oleksii 22.12.2026), 0: не задано.
    print_price_g_cents: int = 0
    # Тип виготовлення (v20): код з MANUFACTURE_LABELS, '' не виготовляється.
    manufacture: str = ""

    @property
    def is_pending(self) -> bool:
        return self.status == PART_PENDING

    @property
    def print_price_uah_cents(self) -> int | None:
        """Ціна однієї деталі з ваги і ціни грама, у копійках.

        None, якщо позиція не друкована або вага чи ціна грама не задані:
        тоді ціну рядка вводять руками, як для будь-якої іншої позиції.
        """
        if not (self.is_printed and self.print_weight_mg and self.print_price_g_cents):
            return None
        return printed_price_cents(self.print_weight_mg, self.print_price_g_cents)


@dataclass
class PartGroup:
    """Група або підгрупа номенклатури (v13). parent_id None у груп верхнього рівня."""

    id: int
    parent_id: int | None
    name: str


@dataclass
class Photo:
    """Фото виробу (spec_line_id None) або деталі. Вміст у таблиці files."""

    id: int
    revision_id: int
    spec_line_id: int | None
    file_id: int | None
    caption: str
    file_name: str = ""
    size_bytes: int = 0
    legacy_path: str = ""  # шлях у data/files з версії 1, порожній після міграції


@dataclass
class Video:
    """Відео ревізії. Вміст у таблиці files, для перегляду розпаковується в тимчасовий файл."""

    id: int
    revision_id: int
    file_id: int
    caption: str
    file_name: str
    suffix: str
    size_bytes: int


@dataclass
class Comment:
    """Коментар до виробу. author: ім'я автора для показу (або логін, або пошта)."""

    id: int
    item_id: int
    user_id: int | None
    body: str
    created_at: str
    updated_at: str | None
    author: str = ""


@dataclass
class RatingSummary:
    """Середня оцінка виробу і кількість голосів. average 0.0, якщо голосів немає."""

    average: float = 0.0
    count: int = 0

    @property
    def text(self) -> str:
        """Для таблиці виробів: «4,3 ★ (7)» або «-», якщо ще ніхто не оцінив."""
        if not self.count:
            return "-"
        return f"{self.average:.1f}".replace(".", ",") + f" ★ ({self.count})"


def format_size(size_bytes: int) -> str:
    """Розмір файлу для людини: 950 КБ, 12,3 МБ."""
    if size_bytes < 1024 * 1024:
        return f"{max(1, round(size_bytes / 1024))} КБ"
    return f"{size_bytes / (1024 * 1024):.1f} МБ".replace(".", ",")


def printed_price_cents(weight_mg: int, price_g_cents: int) -> int:
    """Ціна друкованої деталі в копійках: вага в грамах (weight_mg / 1000)
    на ціну грама (копійки), округлено до копійки. 12,5 г по 2,40 грн/г = 30,00 грн."""
    return round(weight_mg * price_g_cents / 1000)


def format_weight(weight_mg: int) -> str:
    """Міліграми в грами для людини: 12500 -> «12,5», 3000 -> «3». До 0,1 г."""
    # Не :g, бо загальну вагу від мільйона грамів він показав би як 1e+06.
    return f"{weight_mg / 1000:.1f}".removesuffix(".0").replace(".", ",")


def format_money(cents: int | None) -> str:
    """Копійки у вигляд «1 234,50». None означає «ще не пораховано»."""
    if cents is None:
        return "-"
    sign = "-" if cents < 0 else ""
    whole, frac = divmod(abs(cents), 100)
    return f"{sign}{whole:,}".replace(",", " ") + f",{frac:02d}"


def parse_money(text: str) -> int:
    """Текст «1 234,5» або «1234.50» у копійки. ValueError, якщо це не число."""
    cleaned = text.strip().replace(" ", "").replace(" ", "").replace(",", ".")
    if not cleaned:
        return 0
    return round(float(cleaned) * 100)


# ---- валюта (v15) ----
# Ціни в $ зберігаються цілими десятитисячними долара: 4 знаки після коми
# потрібні, бо гривневу ціну дрібної деталі (0,50 грн) при перерахунку в
# центи округлило б у кілька разів. Курс: гривень за 1 долар (НБУ, 45,2247).
USD_E4 = 10_000


def usd_e4_to_uah_cents(usd_e4: float, rate: float) -> int:
    """Десятитисячні долара в копійки: usd_e4 / 10000 * rate * 100 = usd_e4 * rate / 100."""
    return round(usd_e4 * rate / 100)


def uah_cents_to_usd_e4(cents: int, rate: float) -> int:
    """Копійки в десятитисячні долара: cents / 100 / rate * 10000 = cents * 100 / rate.

    ValueError, якщо курс не додатний.
    """
    if rate <= 0:
        raise ValueError("Курс має бути більше нуля")
    return round(cents * 100 / rate)


def format_usd(usd_e4: int | None) -> str:
    """Десятитисячні долара у вигляд «1 234,50» або «2,4096».

    Два знаки, якщо третього й четвертого немає (ціну ввели в доларах),
    інакше чотири (ціну перерахували з гривень).
    """
    if usd_e4 is None:
        return "-"
    sign = "-" if usd_e4 < 0 else ""
    whole, frac = divmod(abs(usd_e4), USD_E4)
    frac_text = f"{frac // 100:02d}" if frac % 100 == 0 else f"{frac:04d}"
    return f"{sign}{whole:,}".replace(",", " ") + f",{frac_text}"


def parse_usd(text: str) -> int:
    """Текст «12,5» або «1 234.5678» у десятитисячні долара. ValueError, якщо не число."""
    cleaned = text.strip().replace(" ", "").replace(" ", "").replace(",", ".")
    if not cleaned:
        return 0
    return round(float(cleaned) * USD_E4)


def format_rate(rate: float) -> str:
    """Курс з чотирма знаками, як його дає НБУ: «45,2247»."""
    return f"{rate:.4f}".replace(".", ",")