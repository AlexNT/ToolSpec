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

# Статус ревізії
STATUS_DRAFT = "draft"
STATUS_RELEASED = "released"
STATUS_LABELS = {STATUS_DRAFT: "Чернетка", STATUS_RELEASED: "Зафіксована"}

# Тип рядка специфікації
LINE_TYPE_LABELS = {
    "part": "Деталь",
    "purchased": "Покупний виріб",
    "material": "Матеріал",
}


@dataclass
class User:
    id: int
    login: str
    full_name: str
    role: str
    is_active: bool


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
    author_login: str = ""          # логін автора, лише для показу (JOIN з users)
    folder_id: int | None = None    # каталог; None означає «поза каталогами»


@dataclass
class Folder:
    """Каталог виробів. parent_id None у каталогів верхнього рівня."""

    id: int
    parent_id: int | None
    name: str


@dataclass
class Revision:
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
    """Рядок складу: ревізія модуля, що входить у ревізію виробу."""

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

    @property
    def total_cents(self) -> int:
        # Кількість може бути дробовою (метри кабелю), тому округлюємо суму.
        return round(self.quantity * self.unit_price_cents)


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
