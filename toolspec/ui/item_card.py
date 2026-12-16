"""Права панель: картка виробу з вкладками Загальне, Специфікація, Фото, Відео,
Посилання і Відгуки.

Ревізій з версії схеми 8 немає. Вкладки специфікації, фото і відео
працюють з id робочої ревізії виробу (catalog.current_revision), бо в базі
ці дані прив'язані до неї; людина бачить лише виріб.
"""

from __future__ import annotations

import logging

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QFormLayout, QLabel, QPlainTextEdit, QPushButton, QTabWidget,
    QVBoxLayout, QWidget,
)

from ..models import format_money
from .comments_tab import CommentsTab
from .common import USER_ERRORS, Session, guarded
from .photos_tab import PhotosTab
from .spec_tab import LinksTab, SpecTab
from .videos_tab import VideosTab

_log = logging.getLogger(__name__)


class OverviewTab(QWidget):
    """Відомості про виріб, ціна за специфікацією, оцінка, примітки."""

    changed = Signal()

    def __init__(self, session: Session, parent=None):
        super().__init__(parent)
        self.session = session
        self.item_id = 0
        self.labels = {key: QLabel() for key in (
            "item", "folder", "author", "price", "rating",
        )}
        for label in self.labels.values():
            label.setWordWrap(True)
        self.description = QLabel()
        self.description.setWordWrap(True)
        self.notes_edit = QPlainTextEdit()
        self.notes_edit.setMaximumHeight(90)
        self.save_notes_btn = QPushButton("Зберегти примітки")
        self.save_notes_btn.setVisible(session.can_edit)

        form = QFormLayout()
        form.addRow("Виріб", self.labels["item"])
        form.addRow("Каталог", self.labels["folder"])
        form.addRow("Автор", self.labels["author"])
        form.addRow("Опис", self.description)
        form.addRow("Ціна", self.labels["price"])
        form.addRow("Оцінка", self.labels["rating"])
        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(QLabel("Примітки"))
        layout.addWidget(self.notes_edit)
        layout.addWidget(self.save_notes_btn)
        layout.addStretch(1)

        self.save_notes_btn.clicked.connect(self._save_notes)

    def show_item(self, item_id: int) -> None:
        self.item_id = item_id
        if not item_id:
            for label in self.labels.values():
                label.clear()
            self.description.clear()
            self.notes_edit.clear()
            self.notes_edit.setReadOnly(True)
            self.save_notes_btn.setEnabled(False)
            return
        services = self.session.services
        catalog = services.catalog
        item = catalog.get_item(item_id)
        rev = catalog.current_revision(item_id)
        self.labels["item"].setText(f"{item.code}  {item.name}")
        self.labels["folder"].setText(services.folders.path(item.folder_id) or "поза каталогами")
        self.labels["author"].setText(item.author_login or "-")
        self.description.setText(item.description or "-")
        # Ціна рахується щоразу заново зі специфікації.
        ok, cents = guarded(self, lambda: catalog.compute_price(item_id))
        self.labels["price"].setText(f"{format_money(cents)} грн" if ok else "-")
        self.labels["rating"].setText(services.feedback.rating_summary(item_id).text)
        self.notes_edit.setPlainText(rev.notes)
        editable = self.session.can_edit_item(item_id)
        self.notes_edit.setReadOnly(not editable)
        self.save_notes_btn.setEnabled(editable)

    def _save_notes(self) -> None:
        ok, _ = guarded(self, lambda: self.session.services.catalog.update_notes(
            self.session.user, self.item_id, self.notes_edit.toPlainText()))
        if ok:
            self.changed.emit()


class ItemCard(QTabWidget):
    """Збирає вкладки і перемикає їх на вибраний виріб.

    changed() випромінюється, коли змінилось щось, що видно в інших панелях
    (ціна, оцінка в таблиці виробів).
    """

    changed = Signal()

    def __init__(self, session: Session, parent=None):
        super().__init__(parent)
        self.session = session
        self.item_id = 0
        self.revision_id = 0
        self.overview = OverviewTab(session)
        self.spec = SpecTab(session)
        self.photos = PhotosTab(session)
        self.videos = VideosTab(session)
        self.links = LinksTab(session)
        self.comments = CommentsTab(session)
        self.addTab(self.overview, "Загальне")
        self.addTab(self.spec, "Специфікація")
        self.addTab(self.photos, "Фото")
        self.addTab(self.videos, "Відео")
        self.addTab(self.links, "Посилання")
        self.addTab(self.comments, "Відгуки")
        self.spec.changed.connect(self._on_spec_changed)
        self.overview.changed.connect(self.changed)
        self.comments.changed.connect(self._on_feedback_changed)

    def show_item(self, item_id: int) -> None:
        self.item_id = item_id
        self.revision_id = (self.session.services.catalog.current_revision(item_id).id
                            if item_id else 0)
        editable = self.session.can_edit_item(item_id)
        rev_id = self.revision_id
        # Кожна вкладка оновлюється окремо: помилка в одній (наприклад, фото
        # недоступні, бо на цьому ПК не задано папку Диска) не має лишати
        # інші показувати попередній виріб. 16.12.2026 саме так вкладка
        # «Відгуки» лишалась вимкненою: до неї черга не доходила.
        for update in (
            lambda: self.overview.show_item(item_id),
            lambda: self.spec.show_revision(rev_id, editable),
            lambda: self.photos.show_revision(rev_id, editable),
            lambda: self.videos.show_revision(rev_id, editable),
            lambda: self.links.show_revision(rev_id),
            lambda: self.comments.show_item(item_id),
        ):
            try:
                update()
            except USER_ERRORS:
                # Помилки правил і недоступних файлів (не помилки коду) лише
                # пишемо в журнал: вікно з попередженням на кожен клік по
                # таблиці заважало б працювати з рештою вкладок.
                _log.warning("Вкладку картки не оновлено", exc_info=True)

    def _on_spec_changed(self) -> None:
        # Специфікація впливає на ціну, посилання і список деталей для фото.
        self.overview.show_item(self.item_id)
        self.links.show_revision(self.revision_id)
        self.photos.show_revision(self.revision_id, True)
        self.changed.emit()

    def _on_feedback_changed(self) -> None:
        # Нова оцінка змінює середню на вкладці «Загальне» і в таблиці виробів.
        self.overview.show_item(self.item_id)
        self.changed.emit()
