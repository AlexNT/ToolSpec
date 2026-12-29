"""Блок «Оцінка і відгуки»: оцінка виробу зірками і коментарі.

З 29.12.2026 блок лежить в окремому вікні (feedback_dialog.py), бо на
вкладці «Загальне» не вміщався на малих екранах. Доступ до нього:
ItemCard.comments. Ім'я класу й файлу лишилось від давньої вкладки.

Угорі середня оцінка і власна оцінка користувача (StarRating), нижче
список коментарів від старих до нових і поле для нового. Правила (хто що
може) перевіряє FeedbackService, тут кнопки лише вмикаються відповідно.
Час у базі в UTC, показується в локальному часі комп'ютера.
"""

from __future__ import annotations

from datetime import datetime

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QHBoxLayout, QInputDialog, QLabel, QListWidget, QListWidgetItem, QPlainTextEdit,
    QPushButton, QVBoxLayout, QWidget,
)

from ..models import ROLE_ADMIN, Comment
from .common import Session, confirm, guarded
from .rating_widget import StarRating


def local_time(iso: str | None) -> str:
    """Рядок ISO 8601 з бази в локальний час «2026-12-15 20:58»."""
    if not iso:
        return ""
    try:
        return datetime.fromisoformat(iso).astimezone().strftime("%Y-%m-%d %H:%M")
    except ValueError:
        return iso  # нестандартний рядок, внесений руками: показати як є


class CommentsTab(QWidget):
    """changed(): змінилась оцінка або коментарі (картка оновлює середню оцінку)."""

    changed = Signal()

    def __init__(self, session: Session, parent=None):
        super().__init__(parent)
        self.session = session
        self.item_id = 0
        self.comments: list[Comment] = []

        self.summary_label = QLabel()
        # Пояснення, чому щось недоступно (виріб закрито адміністратором).
        # Без нього вимкнені зірки виглядали як поломка програми.
        self.hint_label = QLabel()
        self.hint_label.setWordWrap(True)
        self.hint_label.setVisible(False)
        self.stars = StarRating()
        self.clear_rating_btn = QPushButton("Прибрати мою оцінку")
        self.list = QListWidget()
        self.list.setWordWrap(True)
        self.new_edit = QPlainTextEdit()
        self.new_edit.setPlaceholderText("Ваш коментар до виробу")
        self.new_edit.setMaximumHeight(80)
        self.add_btn = QPushButton("Додати коментар")
        self.edit_btn = QPushButton("Змінити")
        self.delete_btn = QPushButton("Видалити")
        self.edit_btn.setToolTip("Виберіть свій коментар у списку")
        self.delete_btn.setToolTip("Виберіть коментар у списку")

        rating_row = QHBoxLayout()
        rating_row.addWidget(QLabel("Моя оцінка:"))
        rating_row.addWidget(self.stars)
        rating_row.addWidget(self.clear_rating_btn)
        rating_row.addStretch(1)
        list_buttons = QHBoxLayout()
        list_buttons.addStretch(1)
        list_buttons.addWidget(self.edit_btn)
        list_buttons.addWidget(self.delete_btn)
        layout = QVBoxLayout(self)
        # Поля дає вікно, власні подвоїли б відступ.
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.summary_label)
        layout.addWidget(self.hint_label)
        layout.addLayout(rating_row)
        layout.addWidget(QLabel("Коментарі"))
        layout.addWidget(self.list, 1)
        layout.addLayout(list_buttons)
        layout.addWidget(self.new_edit)
        layout.addWidget(self.add_btn)

        self.stars.rated.connect(self._rate)
        self.clear_rating_btn.clicked.connect(self._clear_rating)
        self.add_btn.clicked.connect(self._add)
        self.edit_btn.clicked.connect(self._edit)
        self.delete_btn.clicked.connect(self._delete)
        self.list.currentRowChanged.connect(self._update_buttons)
        self.show_item(0)

    def show_item(self, item_id: int) -> None:
        """Показує відгуки виробу; item_id=0 означає, що в таблиці нічого не вибрано."""
        if item_id != self.item_id:
            # Недописаний коментар стосувався попереднього виробу: у вікні
            # нового його можна було б помилково додати не туди.
            self.new_edit.clear()
        self.item_id = item_id
        enabled = bool(item_id)
        for widget in (self.stars, self.new_edit, self.add_btn):
            widget.setEnabled(enabled)
        self._fill()

    def _fill(self) -> None:
        feedback = self.session.services.feedback
        self.list.clear()
        if not self.item_id:
            self.comments = []
            self.summary_label.setText(
                "Виберіть виріб у таблиці ліворуч, щоб оцінити його або написати відгук")
            self._set_hint("")
            self.stars.set_value(0)
            self._update_buttons()
            return
        summary = feedback.rating_summary(self.item_id)
        self.summary_label.setText(
            f"Середня оцінка: {summary.text}" if summary.count else "Виріб ще ніхто не оцінив")
        mine = feedback.my_rating(self.session.user, self.item_id)
        self.stars.set_value(mine or 0)
        # На закритому виробі наявну оцінку змінює лише адміністратор.
        changeable = feedback.can_change_rating(self.session.user, self.item_id)
        self.stars.setEnabled(changeable)
        self.clear_rating_btn.setEnabled(mine is not None and changeable)
        locked = self.session.services.catalog.get_item(self.item_id).edit_locked
        if locked and self.session.user.role != ROLE_ADMIN:
            self._set_hint(
                "Виріб закрив адміністратор. Свою оцінку і свої коментарі тепер змінює"
                " або прибирає лише він. Новий коментар і першу оцінку дати можна.")
        else:
            self._set_hint("")
        self.comments = feedback.list_comments(self.item_id)
        for comment in self.comments:
            head = f"{comment.author}, {local_time(comment.created_at)}"
            if comment.updated_at:
                head += f" (змінено {local_time(comment.updated_at)})"
            row = QListWidgetItem(f"{head}\n{comment.body}")
            row.setData(Qt.ItemDataRole.UserRole, comment.id)
            self.list.addItem(row)
        self._update_buttons()

    def _set_hint(self, text: str) -> None:
        self.hint_label.setText(text)
        self.hint_label.setVisible(bool(text))

    def _selected(self) -> Comment | None:
        row = self.list.currentRow()
        return self.comments[row] if 0 <= row < len(self.comments) else None

    def _update_buttons(self, *_args) -> None:
        comment = self._selected()
        feedback, user = self.session.services.feedback, self.session.user
        self.edit_btn.setEnabled(comment is not None and feedback.can_edit_comment(user, comment))
        self.delete_btn.setEnabled(
            comment is not None and feedback.can_delete_comment(user, comment))
        if not self.item_id:
            self.clear_rating_btn.setEnabled(False)

    # ---- дії ----

    def _rate(self, stars: int) -> None:
        ok, _ = guarded(self, lambda: self.session.services.feedback.set_rating(
            self.session.user, self.item_id, stars))
        if ok:
            self._fill()
            self.changed.emit()

    def _clear_rating(self) -> None:
        ok, _ = guarded(self, lambda: self.session.services.feedback.remove_rating(
            self.session.user, self.item_id))
        if ok:
            self._fill()
            self.changed.emit()

    def _add(self) -> None:
        ok, _ = guarded(self, lambda: self.session.services.feedback.add_comment(
            self.session.user, self.item_id, self.new_edit.toPlainText()))
        if ok:
            self.new_edit.clear()
            self._fill()
            self.list.setCurrentRow(self.list.count() - 1)
            self.changed.emit()

    def _edit(self) -> None:
        comment = self._selected()
        if comment is None:
            return
        text, entered = QInputDialog.getMultiLineText(
            self, "Змінити коментар", "Текст коментаря:", comment.body)
        if not entered:
            return
        ok, _ = guarded(self, lambda: self.session.services.feedback.update_comment(
            self.session.user, comment.id, text))
        if ok:
            self._fill()
            self.changed.emit()

    def _delete(self) -> None:
        comment = self._selected()
        if comment is None or not confirm(self, "Видалити коментар?"):
            return
        ok, _ = guarded(self, lambda: self.session.services.feedback.delete_comment(
            self.session.user, comment.id))
        if ok:
            self._fill()
            self.changed.emit()
