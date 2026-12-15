"""Доступ до ревізій (item_revisions) і складу (revision_components).

З версії схеми 8 ревізій в інтерфейсі немає: у виробу одна робоча
ревізія, рядок з найбільшим rev_number (current_for_item). Вона тримає
специфікацію, фото і відео виробу. Старі ревізії лишились у базі як історія.

Складу з 15.12.2026 в інтерфейсі немає. Тут лишились лише add_component і
list_components (тести міграції) та delete_links_to_item (видалення виробу).

Права і правила тут не перевіряються, вони в services/.
"""

from __future__ import annotations

from ..models import STATUS_DRAFT, Component, Revision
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
        """Нова ревізія з наступним номером; вона стає робочою ревізією виробу."""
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

    def current_for_item(self, item_id: int) -> Revision | None:
        """Робоча ревізія виробу (найбільший rev_number) або None, якщо її немає."""
        row = self.db.query_one(
            "SELECT * FROM item_revisions WHERE item_id = ? ORDER BY rev_number DESC LIMIT 1",
            (item_id,),
        )
        return _to_revision(row) if row else None

    def update_notes(self, revision_id: int, notes: str) -> None:
        self.db.execute("UPDATE item_revisions SET notes = ? WHERE id = ?", (notes, revision_id))

    # ---- склад ----

    def add_component(self, revision_id: int, child_revision_id: int,
                      quantity: int, note: str = "") -> int:
        return self.db.insert(
            "INSERT INTO revision_components (revision_id, child_revision_id, quantity, note)"
            " VALUES (?, ?, ?, ?) RETURNING id",
            (revision_id, child_revision_id, quantity, note),
        )

    def list_components(self, revision_id: int) -> list[Component]:
        rows = self.db.query_all(
            _COMPONENT_SELECT + " WHERE c.revision_id = ? ORDER BY i.code", (revision_id,)
        )
        return [Component(**r) for r in rows]

    def delete_links_to_item(self, child_item_id: int) -> None:
        """Прибирає давні рядки складу, що посилаються на ревізії цього виробу.

        Перед видаленням виробу: без цього не пустив би зовнішній ключ
        child_revision_id.
        """
        self.db.execute(
            "DELETE FROM revision_components WHERE child_revision_id IN"
            " (SELECT id FROM item_revisions WHERE item_id = ?)",
            (child_item_id,),
        )

