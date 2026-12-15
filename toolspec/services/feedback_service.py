"""Коментарі до виробу та оцінка від 1 до 5 зірок.

Права (permissions.py): писати й оцінювати може кожен користувач, включно з
роллю «Перегляд»; правити коментар лише автор; видалити автор або
адміністратор. Коли адміністратор закрив виріб (edit_locked), автор уже не
змінює і не видаляє свій коментар і не змінює й не прибирає свою оцінку.
Оцінка одна від людини на виріб: повторна замінює попередню, remove_rating
прибирає її зовсім.
"""

from __future__ import annotations

from ..db import Repositories
from ..models import Comment, RatingSummary, User
from .guards import CatalogError, get_item
from .permissions import (
    AccessDenied, can_change_rating, can_delete_comment, can_edit_comment,
)

# Межа довжини коментаря в символах. Колонка TEXT обмежень не має, а межа
# не дає випадково вставити в коментар цілий документ з буфера.
MAX_COMMENT_LENGTH = 4000
MIN_STARS, MAX_STARS = 1, 5


class FeedbackService:
    def __init__(self, repos: Repositories):
        self.repos = repos

    # ---- коментарі ----

    def list_comments(self, item_id: int) -> list[Comment]:
        return self.repos.comments.list_for_item(item_id)

    @staticmethod
    def _clean(body: str) -> str:
        body = body.strip()
        if not body:
            raise CatalogError("Коментар порожній")
        if len(body) > MAX_COMMENT_LENGTH:
            raise CatalogError(f"Коментар довший за {MAX_COMMENT_LENGTH} символів")
        return body

    def _comment(self, comment_id: int) -> Comment:
        comment = self.repos.comments.get(comment_id)
        if comment is None:
            raise CatalogError("Коментар не знайдено, можливо, його вже видалили")
        return comment

    def add_comment(self, user: User, item_id: int, body: str) -> int:
        get_item(self.repos, item_id)
        return self.repos.comments.add(item_id, user.id, self._clean(body))

    @staticmethod
    def _locked_error(item) -> AccessDenied:
        return AccessDenied(f"Редагування виробу {item.code} закрито адміністратором,"
                            " відгуки на ньому змінює лише адміністратор")

    def update_comment(self, user: User, comment_id: int, body: str) -> None:
        comment = self._comment(comment_id)
        item = get_item(self.repos, comment.item_id)
        if not can_edit_comment(user, comment, item):
            if comment.user_id == user.id:
                raise self._locked_error(item)
            raise AccessDenied("Змінювати коментар може лише його автор")
        self.repos.comments.update(comment_id, self._clean(body))

    def delete_comment(self, user: User, comment_id: int) -> None:
        comment = self._comment(comment_id)
        item = get_item(self.repos, comment.item_id)
        if not can_delete_comment(user, comment, item):
            if comment.user_id == user.id:
                raise self._locked_error(item)
            raise AccessDenied("Видалити коментар може лише автор або адміністратор")
        self.repos.comments.delete(comment_id)

    def can_edit_comment(self, user: User, comment: Comment) -> bool:
        """Для інтерфейсу: чи вмикати кнопку «Змінити»."""
        return can_edit_comment(user, comment, get_item(self.repos, comment.item_id))

    def can_delete_comment(self, user: User, comment: Comment) -> bool:
        return can_delete_comment(user, comment, get_item(self.repos, comment.item_id))

    def can_change_rating(self, user: User, item_id: int) -> bool:
        """Для інтерфейсу: чи вмикати зірки і «Прибрати мою оцінку»."""
        has = self.repos.ratings.get(item_id, user.id) is not None
        return can_change_rating(user, get_item(self.repos, item_id), has)

    # ---- оцінки ----

    def set_rating(self, user: User, item_id: int, stars: int) -> None:
        """Ставить або змінює оцінку користувача. stars: ціле від 1 до 5."""
        if isinstance(stars, bool) or not isinstance(stars, int) \
                or not MIN_STARS <= stars <= MAX_STARS:
            raise CatalogError(f"Оцінка має бути цілим числом від {MIN_STARS} до {MAX_STARS}")
        self._require_rating_change(user, item_id)
        self.repos.ratings.set(item_id, user.id, stars)

    def remove_rating(self, user: User, item_id: int) -> None:
        """Прибирає власну оцінку. Чужу прибрати не можна нікому."""
        self._require_rating_change(user, item_id)
        self.repos.ratings.remove(item_id, user.id)

    def _require_rating_change(self, user: User, item_id: int) -> None:
        item = get_item(self.repos, item_id)
        has = self.repos.ratings.get(item_id, user.id) is not None
        if not can_change_rating(user, item, has):
            raise self._locked_error(item)

    def my_rating(self, user: User, item_id: int) -> int | None:
        return self.repos.ratings.get(item_id, user.id)

    def rating_summary(self, item_id: int) -> RatingSummary:
        return self.repos.ratings.summary(item_id)

    def rating_summaries(self, item_ids: list[int] | None = None) -> dict[int, RatingSummary]:
        """Середні оцінки для таблиці виробів одним запитом. Немає ключа: оцінок немає."""
        return self.repos.ratings.summaries(item_ids)
