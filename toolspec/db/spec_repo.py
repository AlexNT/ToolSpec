"""Доступ до рядків специфікації (spec_lines). Фото і відео в media_repo.py."""

from __future__ import annotations

from ..models import SpecLine
from .database import Database

_SPEC_COLUMNS = (
    "position", "designation", "name", "line_type", "quantity", "unit",
    "unit_price_cents", "url", "note", "to_accounting", "part_id", "unit_price_usd_e4",
    # v17: друкована деталь.
    "is_printed", "print_weight_mg", "print_material", "model_file_id", "model_thumb_file_id",
    "manufacture",  # v20: тип виготовлення
)


def _to_line(row: dict) -> SpecLine:
    line = SpecLine(**{k: row[k] for k in ("id", "revision_id", *_SPEC_COLUMNS)})
    # У базі прапорець цілим 0/1 (однаково для SQLite і PostgreSQL).
    line.to_accounting = bool(line.to_accounting)
    line.is_printed = bool(line.is_printed)
    return line


class SpecRepo:
    def __init__(self, db: Database):
        self.db = db

    # ---- специфікація ----

    def add_line(self, revision_id: int, **fields) -> int:
        """Додає рядок. fields: ключі з _SPEC_COLUMNS, обов'язковий лише name."""
        values = {k: fields[k] for k in _SPEC_COLUMNS if k in fields}
        if "position" not in values:
            row = self.db.query_one(
                "SELECT COALESCE(MAX(position), 0) AS m FROM spec_lines WHERE revision_id = ?",
                (revision_id,),
            )
            values["position"] = int(row["m"]) + 1
        cols = ["revision_id", *values.keys()]
        marks = ", ".join("?" for _ in cols)
        return self.db.insert(
            f"INSERT INTO spec_lines ({', '.join(cols)}) VALUES ({marks}) RETURNING id",
            (revision_id, *values.values()),
        )

    def get_line(self, line_id: int) -> SpecLine | None:
        row = self.db.query_one("SELECT * FROM spec_lines WHERE id = ?", (line_id,))
        return _to_line(row) if row else None

    def list_lines(self, revision_id: int) -> list[SpecLine]:
        rows = self.db.query_all(
            "SELECT * FROM spec_lines WHERE revision_id = ? ORDER BY position, id",
            (revision_id,),
        )
        return [_to_line(r) for r in rows]

    def update_line(self, line_id: int, **fields) -> None:
        values = {k: fields[k] for k in _SPEC_COLUMNS if k in fields}
        if not values:
            return
        assignments = ", ".join(f"{k} = ?" for k in values)
        self.db.execute(
            f"UPDATE spec_lines SET {assignments} WHERE id = ?", (*values.values(), line_id)
        )

    def delete_line(self, line_id: int) -> None:
        self.db.execute("DELETE FROM spec_lines WHERE id = ?", (line_id,))

    def set_model(self, line_id: int, model_file_id: int | None,
                  thumb_file_id: int | None) -> None:
        """Файл 3D-моделі рядка і його мініатюра (v17); None прибирає посилання."""
        self.db.execute(
            "UPDATE spec_lines SET model_file_id = ?, model_thumb_file_id = ? WHERE id = ?",
            (model_file_id, thumb_file_id, line_id))

    def legacy_prices(self) -> list[tuple[int, int]]:
        """(id, копійки) рядків, ціна яких ще в гривнях (v15: unit_price_usd_e4 IS NULL)."""
        rows = self.db.query_all(
            "SELECT id, unit_price_cents FROM spec_lines"
            " WHERE unit_price_usd_e4 IS NULL ORDER BY id")
        return [(int(r["id"]), int(r["unit_price_cents"])) for r in rows]

    def set_usd_price(self, line_id: int, usd_e4: int) -> None:
        """Ставить ціну в $; гривнева unit_price_cents лишається як була (для повернення)."""
        self.db.execute(
            "UPDATE spec_lines SET unit_price_usd_e4 = ? WHERE id = ?", (usd_e4, line_id))
