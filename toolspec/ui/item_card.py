"""Права панель: картка виробу з вкладками Загальне, Специфікація і Відео.
Посилання на комплектуючі з 18.12.2026 у таблиці специфікації.
З 18.12.2026 (прохання Oleksii) фото, оцінка і відгуки не окремі вкладки:
на вкладці «Загальне» згори вниз йдуть відомості з примітками, сітка
мініатюр (PhotosTab) і блок оцінки з коментарями (CommentsTab), розділені
роздільниками.

Ревізій з версії схеми 8 немає. Вкладки специфікації, фото і відео
працюють з id робочої ревізії виробу (catalog.current_revision), бо в базі
ці дані прив'язані до неї; людина бачить лише виріб.
"""

from __future__ import annotations

import logging

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFormLayout, QLabel, QPlainTextEdit, QPushButton, QSplitter, QTabWidget,
    QVBoxLayout, QWidget,
)

from ..models import format_money
from .comments_tab import CommentsTab
from .common import USER_ERRORS, Session, guarded
from .photos_tab import PhotosTab
from .spec_tab import SpecTab
from .videos_tab import VideosTab

_log = logging.getLogger(__name__)


class OverviewTab(QWidget):
    """Відомості про виріб, ціна за специфікацією, примітки, фото і відгуки.

    Фото (self.photos) і відгуки (self.feedback) оновлює не show_item, а
    ItemCard окремими викликами: помилка файлу фото не має лишати відомості
    чи відгуки від попереднього виробу, і навпаки. Середню оцінку показує
    сам блок відгуків, тому окремого рядка «Оцінка» у відомостях немає.
    """

    changed = Signal()

    def __init__(self, session: Session, parent=None):
        super().__init__(parent)
        self.session = session
        self.item_id = 0
        self.labels = {key: QLabel() for key in (
            "item", "kt", "folder", "author", "added_by", "price",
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
        form.addRow("КТ", self.labels["kt"])
        form.addRow("Каталог", self.labels["folder"])
        form.addRow("Автор", self.labels["author"])
        form.addRow("Додав", self.labels["added_by"])
        form.addRow("Опис", self.description)
        form.addRow("Ціна", self.labels["price"])
        info = QWidget()
        info_layout = QVBoxLayout(info)
        info_layout.setContentsMargins(0, 0, 0, 0)
        info_layout.addLayout(form)
        info_layout.addWidget(QLabel("Примітки"))
        info_layout.addWidget(self.notes_edit)
        info_layout.addWidget(self.save_notes_btn)

        self.photos = PhotosTab(session)
        photos_box = QWidget()
        photos_layout = QVBoxLayout(photos_box)
        photos_layout.setContentsMargins(0, 0, 0, 0)
        photos_layout.addWidget(QLabel("Фото"))
        photos_layout.addWidget(self.photos)

        self.feedback = CommentsTab(session)
        feedback_box = QWidget()
        feedback_layout = QVBoxLayout(feedback_box)
        feedback_layout.setContentsMargins(0, 0, 0, 0)
        feedback_layout.addWidget(QLabel("Оцінка і відгуки"))
        feedback_layout.addWidget(self.feedback)

        # Роздільники: людина сама вирішує, скільки місця віддати мініатюрам
        # і відгукам. Відомості не розтягуються (коефіцієнт 0), запас ділять
        # фото і відгуки порівну.
        splitter = QSplitter(Qt.Orientation.Vertical)
        splitter.addWidget(info)
        splitter.addWidget(photos_box)
        splitter.addWidget(feedback_box)
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)
        splitter.setStretchFactor(2, 1)
        splitter.setChildrenCollapsible(False)
        layout = QVBoxLayout(self)
        layout.addWidget(splitter)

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
        self.labels["kt"].setText(item.kt or "-")
        self.labels["folder"].setText(services.folders.path(item.folder_id) or "поза каталогами")
        # Автор (items.author) вписують у формі виробу; «Додав» це той, хто
        # створив запис (items.created_by), лише для читання. Це можуть бути
        # різні люди.
        self.labels["author"].setText(item.author or "-")
        self.labels["added_by"].setText(item.author_full or "-")
        self.description.setText(item.description or "-")
        # Ціна рахується щоразу заново зі специфікації, у гривнях за поточним
        # курсом НБУ (ціни рядків у $, схема v15). None: курсу немає.
        ok, cents = guarded(self, lambda: catalog.compute_price(item_id))
        if not ok:
            self.labels["price"].setText("-")
        elif cents is None:
            self.labels["price"].setText("курс $ недоступний")
        else:
            self.labels["price"].setText(f"{format_money(cents)} грн")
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
        # Фото й відгуки живуть на вкладці «Загальне»; атрибути лишились,
        # щоб головне вікно й тести зверталися до них як раніше.
        self.photos = self.overview.photos
        self.comments = self.overview.feedback
        self.videos = VideosTab(session)
        self.addTab(self.overview, "Загальне")
        self.addTab(self.spec, "Специфікація")
        self.addTab(self.videos, "Відео")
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
        # інші показувати попередній виріб. 16.12.2026 саме так блок
        # відгуків лишався вимкненим: до нього черга не доходила.
        for update in (
            lambda: self.overview.show_item(item_id),
            lambda: self.spec.show_revision(rev_id, editable),
            lambda: self.photos.show_revision(rev_id, editable),
            lambda: self.videos.show_revision(rev_id, editable),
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
        # Специфікація впливає на ціну і на підписи старих фото деталей.
        # Право правки беремо наново: раніше тут стояло True, і після правки
        # специфікації кнопки фото вмикались навіть там, де правити не можна.
        self.overview.show_item(self.item_id)
        self.photos.show_revision(self.revision_id, self.session.can_edit_item(self.item_id))
        self.changed.emit()

    def _on_feedback_changed(self) -> None:
        # Середню в самому блоці відгуків він оновлює сам; назовні сигнал
        # потрібен для колонки «Оцінка» в таблиці виробів.
        self.changed.emit()
