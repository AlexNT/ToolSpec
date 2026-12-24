"""Доступ до номенклатури (таблиця catalog_parts, з v11).

Правила (хто пропонує, хто схвалює, унікальність назви) перевіряє
services/parts_service.py, тут лише SQL. Колонку name_key (v16) пише
лише цей модуль: на ній стоїть UNIQUE індекс ux_parts_name_key, останній
захист від двох однакових назв, якщо двоє додадуть позицію одночасно.
"""

from __future__ import annotations

from ..models import PART_APPROVED, CatalogPart, part_name_key
from .database import Database
from .timeutil import now_iso

# Поля, які людина вводить у формі позиції. status і авторів пишуть окремі методи.
# group_id (v13): група номенклатури, None означає «без групи».
# kt (v18): «КТ», внутрішній номер. Поля друкованої деталі (v18). model_file_id і model_thumb_file_id тут лише
# для очищення, коли галочку «Друкована деталь» знімають; нову модель ставить
# set_model, сервіс не пропускає їх з форми (print_fields.py).
_PART_COLUMNS = ("name", "line_type", "unit", "unit_price_cents", "url", "note", "group_id",
                 "is_printed", "print_weight_mg", "print_material", "model_file_id",
                 "model_thumb_file_id", "kt", "print_price_g_cents", "manufacture")


def _with_key(values: dict) -> dict:
    """Додає name_key (v16), якщо змінюється назва. Ключ пишеться лише тут,
    тому всі вставки й перейменування проходять через add і update."""
    if "name" in values:
        values["name_key"] = part_name_key(values["name"])
    return values


_SELECT = (
    "SELECT p.*, COALESCE(u.login, '') AS proposer_login FROM catalog_parts p"
    " LEFT JOIN users u ON u.id = p.proposed_by"
)


def _to_part(row: dict) -> CatalogPart:
    return CatalogPart(
        id=row["id"], name=row["name"], line_type=row["line_type"], unit=row["unit"],
        unit_price_cents=row["unit_price_cents"], url=row["url"], note=row["note"],
        status=row["status"], proposed_by=row["proposed_by"],
        proposer_login=row["proposer_login"], photo_file_id=row["photo_file_id"],
        group_id=row["group_id"], is_printed=bool(row["is_printed"]),
        print_weight_mg=row["print_weight_mg"], print_material=row["print_material"],
        model_file_id=row["model_file_id"], model_thumb_file_id=row["model_thumb_file_id"],
        kt=row["kt"], print_price_g_cents=row["print_price_g_cents"],
        manufacture=row["manufacture"],
    )


class PartsRepo:
    def __init__(self, db: Database):
        self.db = db

    def add(self, status: str, user_id: int | None, **fields) -> int:
        """Нова позиція. Схвалена одразу отримує approved_by/approved_at від того ж user_id."""
        values = _with_key({k: fields[k] for k in _PART_COLUMNS if k in fields})
        now = now_iso()
        approved = status == PART_APPROVED
        cols = [*values.keys(), "status", "proposed_by", "created_at", "approved_by", "approved_at"]
        params = (*values.values(), status, user_id, now,
                  user_id if approved else None, now if approved else "")
        marks = ", ".join("?" for _ in cols)
        return self.db.insert(
            f"INSERT INTO catalog_parts ({', '.join(cols)}) VALUES ({marks}) RETURNING id", params
        )

    def find_by_key(self, key: str) -> CatalogPart | None:
        """Позиція з таким ключем назви (part_name_key) або None."""
        row = self.db.query_one(f"{_SELECT} WHERE p.name_key = ?", (key,))
        return _to_part(row) if row else None

    def get(self, part_id: int) -> CatalogPart | None:
        row = self.db.query_one(f"{_SELECT} WHERE p.id = ?", (part_id,))
        return _to_part(row) if row else None

    def list(self, status: str | None = None) -> list[CatalogPart]:
        """Усі позиції або лише з указаним станом, за назвою.

        Сортування за назвою робить Python: LOWER у SQLite не знає кирилиці,
        і «Гвинт» з «болт» стали б не в тому порядку.
        """
        if status is None:
            rows = self.db.query_all(_SELECT)
        else:
            rows = self.db.query_all(f"{_SELECT} WHERE p.status = ?", (status,))
        return sorted((_to_part(r) for r in rows), key=lambda p: p.name.lower())

    def update(self, part_id: int, **fields) -> None:
        values = _with_key({k: fields[k] for k in _PART_COLUMNS if k in fields})
        if not values:
            return
        assignments = ", ".join(f"{k} = ?" for k in values)
        self.db.execute(
            f"UPDATE catalog_parts SET {assignments} WHERE id = ?", (*values.values(), part_id)
        )

    def set_photo(self, part_id: int, file_id: int | None) -> None:
        """Ставить або (None) прибирає фото позиції. Сам файл не видаляється."""
        self.db.execute(
            "UPDATE catalog_parts SET photo_file_id = ? WHERE id = ?", (file_id, part_id)
        )

    def set_model(self, part_id: int, model_id: int | None, thumb_id: int | None) -> None:
        """3D-модель друкованої позиції і її мініатюра (v18); None прибирає. Файли не видаляються."""
        self.db.execute(
            "UPDATE catalog_parts SET model_file_id = ?, model_thumb_file_id = ? WHERE id = ?",
            (model_id, thumb_id, part_id),
        )

    def approve(self, part_id: int, user_id: int) -> None:
        self.db.execute(
            "UPDATE catalog_parts SET status = ?, approved_by = ?, approved_at = ? WHERE id = ?",
            (PART_APPROVED, user_id, now_iso(), part_id),
        )

    def delete(self, part_id: int) -> None:
        self.db.execute("DELETE FROM catalog_parts WHERE id = ?", (part_id,))

    def usage_count(self, part_id: int) -> int:
        """Скільки рядків специфікації посилаються на позицію."""
        row = self.db.query_one(
            "SELECT COUNT(*) AS n FROM spec_lines WHERE part_id = ?", (part_id,)
        )
        return int(row["n"])

    def count_in_groups(self, group_ids: list[int]) -> int:
        """Скільки позицій лежить у вказаних групах (для перевірки перед видаленням групи)."""
        if not group_ids:
            return 0
        marks = ", ".join("?" for _ in group_ids)
        row = self.db.query_one(
            f"SELECT COUNT(*) AS n FROM catalog_parts WHERE group_id IN ({marks})", tuple(group_ids)
        )
        return int(row["n"])

    def rename_in_spec(self, part_id: int, name: str) -> None:
        """Назва рядка специфікації копія назви позиції: тримаємо їх однаковими."""
        self.db.execute("UPDATE spec_lines SET name = ? WHERE part_id = ?", (name, part_id))
