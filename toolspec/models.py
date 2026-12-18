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

# Стан позиції номенклатури (таблиця catalog_parts, v11).
# Конструктор пропонує позицію (pending), адміністратор схвалює (approved);
# у рядок специфікації можна взяти лише схвалену. Відхилена пропозиція
# просто видаляється, окремого стану для неї немає.
PART_PENDING = "pending"
PART_APPROVED = "approved"
PART_STATUS_LABELS = {PART_PENDING: "очікує схвалення", PART_APPROVED: "схвалено"}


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


@dataclass
class SpecLine:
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

    @property
    def total_cents(self) -> int:
        # Кількість може бути дробовою (метри кабелю), тому округлюємо суму.
        return round(self.quantity * self.unit_price_cents)


@dataclass
class CatalogPart:
    """Позиція номенклатури: звідси береться назва рядка специфікації.

    Тип, одиниця, ціна і посилання тут типові: при виборі позиції вони
    підставляються в рядок специфікації, а там їх можна змінити (ціна в
    рядку фіксує ціну на момент збирання). З 18.12.2026 форма позиції
    показує лише назву і фото, тож у нових позицій ці поля мають значення
    за замовчуванням; заповнені лишились у позиціях, перенесених міграцією v11.
    """
    id: int
    name: str
    line_type: str = "purchased"
    unit: str = "шт"
    unit_price_cents: int = 0
    url: str = ""
    note: str = ""
    status: str = PART_APPROVED
    proposed_by: int | None = None   # хто вніс або запропонував
    proposer_login: str = ""         # лише для показу (JOIN з users)
    photo_file_id: int | None = None  # фото позиції (files.id), v12
    group_id: int | None = None       # група номенклатури (part_groups.id), v13; None: без групи

    @property
    def is_pending(self) -> bool:
        return self.status == PART_PENDING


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
