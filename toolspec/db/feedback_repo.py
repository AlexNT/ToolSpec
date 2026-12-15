"""Доступ до коментарів (item_comments) і оцінок (item_ratings) виробів.

Хто може писати, правити і видаляти, тут не перевіряється: це правила,
вони в services/feedback_service.py.
"""

from __future__ import annotations

from ..models import Comment, RatingSummary
from .database import Database
from .timeutil import now_iso

# Ім'я автора для показу: повне ім'я, інакше пошта, інакше логін.
# LEFT JOIN, бо user_id може бути NULL (рядок, внесений без користувача).
_COMMENT_SELECT = """
    SELECT c.id, c.item_id, c.user_id, c.body, c.created_at, c.updated_at,
           u.full_name, u.email, u.login
    FROM item_comments c
    LEFT JOIN users u ON u.id = c.user_id
"""


def _to_comment(row: dict) -> Comment:
    return Comment(
        id=row["id"],
        item_id=row["item_id"],
        user_id=row["user_id"],
        body=row["body"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
        author=row["full_name"] or row["email"] or row["login"] or "невідомий",
    )


class CommentsRepo:
    def __init__(self, db: Database):
        self.db = db

    def add(self, item_id: int, user_id: int, body: str) -> int:
        return self.db.insert(
            "INSERT INTO item_comments (item_id, user_id, body, created_at)"
            " VALUES (?, ?, ?, ?) RETURNING id",
            (item_id, user_id, body, now_iso()),
        )

    def get(self, comment_id: int) -> Comment | None:
        row = self.db.query_one(_COMMENT_SELECT + " WHERE c.id = ?", (comment_id,))
        return _to_comment(row) if row else None

    def list_for_item(self, item_id: int) -> list[Comment]:
        """Від старих до нових, як у листуванні."""
        rows = self.db.query_all(
            _COMMENT_SELECT + " WHERE c.item_id = ? ORDER BY c.created_at, c.id", (item_id,)
        )
        return [_to_comment(r) for r in rows]

    def update(self, comment_id: int, body: str) -> None:
        self.db.execute(
            "UPDATE item_comments SET body = ?, updated_at = ? WHERE id = ?",
            (body, now_iso(), comment_id),
        )

    def delete(self, comment_id: int) -> None:
        self.db.execute("DELETE FROM item_comments WHERE id = ?", (comment_id,))


class RatingsRepo:
    def __init__(self, db: Database):
        self.db = db

    def set(self, item_id: int, user_id: int, stars: int) -> None:
        """Ставить або замінює оцінку користувача.

        ON CONFLICT ... DO UPDATE однаково працює в SQLite (з 3.24) і
        PostgreSQL і не дає двом одночасним натисканням створити два рядки.
        """
        self.db.execute(
            "INSERT INTO item_ratings (item_id, user_id, stars, updated_at) VALUES (?, ?, ?, ?)"
            " ON CONFLICT (item_id, user_id)"
            " DO UPDATE SET stars = excluded.stars, updated_at = excluded.updated_at",
            (item_id, user_id, stars, now_iso()),
        )

    def remove(self, item_id: int, user_id: int) -> None:
        self.db.execute(
            "DELETE FROM item_ratings WHERE item_id = ? AND user_id = ?", (item_id, user_id)
        )

    def get(self, item_id: int, user_id: int) -> int | None:
        """Оцінка цього користувача або None, якщо він ще не оцінював."""
        row = self.db.query_one(
            "SELECT stars FROM item_ratings WHERE item_id = ? AND user_id = ?",
            (item_id, user_id),
        )
        return int(row["stars"]) if row else None

    def summary(self, item_id: int) -> RatingSummary:
        return self.summaries([item_id]).get(item_id, RatingSummary())

    def summaries(self, item_ids: list[int] | None = None) -> dict[int, RatingSummary]:
        """Середнє і кількість голосів по виробах одним запитом (для таблиці).

        item_ids None: по всіх виробах, що мають хоч одну оцінку.
        AVG над цілим у PostgreSQL дає NUMERIC, тому явне float().
        """
        sql = "SELECT item_id, AVG(stars) AS avg_stars, COUNT(*) AS n FROM item_ratings"
        params: list = []
        if item_ids is not None:
            if not item_ids:
                return {}
            sql += f" WHERE item_id IN ({', '.join('?' for _ in item_ids)})"
            params = list(item_ids)
        sql += " GROUP BY item_id"
        return {
            int(r["item_id"]): RatingSummary(float(r["avg_stars"]), int(r["n"]))
            for r in self.db.query_all(sql, params)
        }
