"""Доступ до ревізій (item_revisions) і їхнього складу (revision_components).

Правила на кшталт «зафіксовану ревізію не можна правити» тут не
перевіряються: це бізнес-логіка, вона в services/catalog_service.py.
"""

from __future__ import annotations

from ..models import STATUS_DRAFT, STATUS_RELEASED, Component, Revision
from .database import Database
from .timeutil import now_iso


def _to_revision(row: dict) -> Revision:
    return Revision(
        id=row["id"],
        item_id=row["item_id"],
        rev_number=row["rev_number"],
        status=row["status"],
        notes=row["notes"],
        assembly_price_cents=row["assembly_price_cents"],
        created_at=row["created_at"],
        released_at=row["released_at"],
        name=row["name"],
    )


_COMPONENT_SELECT = """
    SELECT c.id, c.revision_id, c.child_revision_id, c.quantity, c.note,
           r.item_id AS child_item_id, r.rev_number AS child_rev_number,
           i.code AS child_code, i.name AS child_name
    FROM revision_components c
    JOIN item_revisions r ON r.id = c.child_revision_id
    JOIN items i ON i.id = r.item_id
"""


class RevisionsRepo:
    def __init__(self, db: Database):
        self.db = db

    # ---- ревізії ----

    def add(self, item_id: int, notes: str, user_id: int | None, name: str = "") -> int:
        """Нова чернетка з наступним номером для цього виробу.

        Номер (rev_number) лишається для порядку ревізій, людина бачить name.
        """
        row = self.db.query_one(
            "SELECT COALESCE(MAX(rev_number), 0) AS m FROM item_revisions WHERE item_id = ?",
            (item_id,),
        )
        return self.db.insert(
            "INSERT INTO item_revisions"
            " (item_id, rev_number, name, status, notes, created_at, created_by)"
            " VALUES (?, ?, ?, ?, ?, ?, ?) RETURNING id",
            (item_id, int(row["m"]) + 1, name, STATUS_DRAFT, notes, now_iso(), user_id),
        )

    def get(self, revision_id: int) -> Revision | None:
        row = self.db.query_one("SELECT * FROM item_revisions WHERE id = ?", (revision_id,))
        return _to_revision(row) if row else None

    def list_for_item(self, item_id: int) -> list[Revision]:
        rows = self.db.query_all(
            "SELECT * FROM item_revisions WHERE item_id = ? ORDER BY rev_number", (item_id,)
        )
        return [_to_revision(r) for r in rows]

    def rename(self, revision_id: int, name: str) -> None:
        self.db.execute("UPDATE item_revisions SET name = ? WHERE id = ?", (name, revision_id))

    def update_notes(self, revision_id: int, notes: str) -> None:
        self.db.execute("UPDATE item_revisions SET notes = ? WHERE id = ?", (notes, revision_id))

    def mark_released(self, revision_id: int, price_cents: int, user_id: int | None) -> None:
        self.db.execute(
            "UPDATE item_revisions SET status = ?, assembly_price_cents = ?,"
            " released_at = ?, released_by = ? WHERE id = ?",
            (STATUS_RELEASED, price_cents, now_iso(), user_id, revision_id),
        )

    def delete(self, revision_id: int) -> None:
        self.db.execute("DELETE FROM item_revisions WHERE id = ?", (revision_id,))

    # ---- склад ----

    def add_component(self, revision_id: int, child_revision_id: int,
                      quantity: int, note: str = "") -> int:
        return self.db.insert(
            "INSERT INTO revision_components (revision_id, child_revision_id, quantity, note)"
            " VALUES (?, ?, ?, ?) RETURNING id",
            (revision_id, child_revision_id, quantity, note),
        )

    def get_component(self, component_id: int) -> Component | None:
        row = self.db.query_one(_COMPONENT_SELECT + " WHERE c.id = ?", (component_id,))
        return Component(**row) if row else None

    def list_components(self, revision_id: int) -> list[Component]:
        rows = self.db.query_all(
            _COMPONENT_SELECT + " WHERE c.revision_id = ? ORDER BY i.code", (revision_id,)
        )
        return [Component(**r) for r in rows]

    def update_component(self, component_id: int, quantity: int, note: str) -> None:
        self.db.execute(
            "UPDATE revision_components SET quantity = ?, note = ? WHERE id = ?",
            (quantity, note, component_id),
        )

    def delete_component(self, component_id: int) -> None:
        self.db.execute("DELETE FROM revision_components WHERE id = ?", (component_id,))

    def count_usages(self, revision_id: int) -> int:
        """У скільки складів входить ця ревізія (щоб не видалити використовувану)."""
        row = self.db.query_one(
            "SELECT COUNT(*) AS n FROM revision_components WHERE child_revision_id = ?",
            (revision_id,),
        )
        return int(row["n"])

    def list_parents(self, child_item_id: int) -> list[dict]:
        """Де використовується виріб: код, назва і ревізія батьківського виробу."""
        return self.db.query_all(
            """
            SELECT DISTINCT pi.id AS item_id, pi.code, pi.name, pr.rev_number, pr.name AS rev_name
            FROM revision_components c
            JOIN item_revisions cr ON cr.id = c.child_revision_id
            JOIN item_revisions pr ON pr.id = c.revision_id
            JOIN items pi ON pi.id = pr.item_id
            WHERE cr.item_id = ?
            ORDER BY pi.code, pr.rev_number
            """,
            (child_item_id,),
        )
