"""Права панель: картка ревізії з вкладками Загальне, Специфікація, Фото, Відео, Посилання."""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QFormLayout, QLabel, QLineEdit, QListWidget, QPlainTextEdit, QPushButton, QTabWidget,
    QVBoxLayout, QWidget,
)

from ..models import STATUS_LABELS, format_money
from .common import Session, guarded
from .photos_tab import PhotosTab
from .spec_tab import LinksTab, SpecTab
from .videos_tab import VideosTab


class OverviewTab(QWidget):
    """Відомості про виріб і ревізію, ціна, примітки, де використовується."""

    changed = Signal()

    def __init__(self, session: Session, parent=None):
        super().__init__(parent)
        self.session = session
        self.revision_id = 0
        self.labels = {key: QLabel() for key in (
            "item", "folder", "status", "created", "released", "price",
        )}
        for label in self.labels.values():
            label.setWordWrap(True)
        self.description = QLabel()
        self.description.setWordWrap(True)
        self.notes_edit = QPlainTextEdit()
        self.notes_edit.setMaximumHeight(90)
        # Назва ревізії вводиться вручну і правиться, поки ревізія чернетка.
        self.rev_name_edit = QLineEdit()
        self.save_notes_btn = QPushButton("Зберегти назву і примітки")
        self.save_notes_btn.setVisible(session.can_edit)
        self.used_in = QListWidget()
        self.used_in.setMaximumHeight(110)

        form = QFormLayout()
        form.addRow("Виріб", self.labels["item"])
        form.addRow("Каталог", self.labels["folder"])
        form.addRow("Опис", self.description)
        form.addRow("Ревізія", self.rev_name_edit)
        form.addRow("Статус", self.labels["status"])
        form.addRow("Створена", self.labels["created"])
        form.addRow("Зафіксована", self.labels["released"])
        form.addRow("Ціна збирання", self.labels["price"])
        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(QLabel("Примітки до ревізії"))
        layout.addWidget(self.notes_edit)
        layout.addWidget(self.save_notes_btn)
        layout.addWidget(QLabel("Де використовується"))
        layout.addWidget(self.used_in)
        layout.addStretch(1)

        self.save_notes_btn.clicked.connect(self._save_notes)

    def show_revision(self, revision_id: int) -> None:
        self.revision_id = revision_id
        self.used_in.clear()
        if not revision_id:
            for label in self.labels.values():
                label.clear()
            self.description.clear()
            self.notes_edit.clear()
            self.rev_name_edit.clear()
            self.rev_name_edit.setReadOnly(True)
            self.save_notes_btn.setEnabled(False)
            return
        catalog = self.session.services.catalog
        rev = catalog.get_revision(revision_id)
        item = catalog.get_item(rev.item_id)
        self.labels["item"].setText(f"{item.code}  {item.name}")
        self.labels["folder"].setText(
            self.session.services.folders.path(item.folder_id) or "поза каталогами")
        self.description.setText(item.description or "-")
        self.rev_name_edit.setText(rev.label)
        self.labels["status"].setText(STATUS_LABELS[rev.status])
        self.labels["created"].setText(rev.created_at.replace("T", " ")[:16] + " UTC")
        self.labels["released"].setText(
            rev.released_at.replace("T", " ")[:16] + " UTC" if rev.released_at else "-"
        )
        if rev.is_released:
            price = f"{format_money(rev.assembly_price_cents)} грн (зафіксована)"
        else:
            # Для чернетки ціна рахується щоразу заново і ще може змінитися.
            ok, cents = guarded(self, lambda: catalog.compute_price(revision_id))
            price = f"{format_money(cents)} грн (поточна оцінка)" if ok else "-"
        self.labels["price"].setText(price)
        self.notes_edit.setPlainText(rev.notes)
        editable = self.session.can_edit_revision(revision_id)
        self.notes_edit.setReadOnly(not editable)
        self.rev_name_edit.setReadOnly(not editable)
        self.save_notes_btn.setEnabled(editable)
        for row in catalog.where_used(item.id):
            self.used_in.addItem(
                f"{row['code']}  {row['name']}  {row['rev_name'] or 'Р' + str(row['rev_number'])}")

    def _save_notes(self) -> None:
        catalog, user = self.session.services.catalog, self.session.user

        def save() -> None:
            catalog.rename_revision(user, self.revision_id, self.rev_name_edit.text())
            catalog.update_notes(user, self.revision_id, self.notes_edit.toPlainText())

        ok, _ = guarded(self, save)
        if ok:
            self.changed.emit()


class RevisionCard(QTabWidget):
    """Збирає вкладки і перемикає їх на вибрану ревізію."""

    changed = Signal()

    def __init__(self, session: Session, parent=None):
        super().__init__(parent)
        self.session = session
        self.revision_id = 0
        self.overview = OverviewTab(session)
        self.spec = SpecTab(session)
        self.photos = PhotosTab(session)
        self.videos = VideosTab(session)
        self.links = LinksTab(session)
        self.addTab(self.overview, "Загальне")
        self.addTab(self.spec, "Специфікація")
        self.addTab(self.photos, "Фото")
        self.addTab(self.videos, "Відео")
        self.addTab(self.links, "Посилання")
        self.spec.changed.connect(self._on_spec_changed)
        self.overview.changed.connect(self.changed)

    def show_revision(self, revision_id: int) -> None:
        self.revision_id = revision_id
        editable = self.session.can_edit_revision(revision_id)
        self.overview.show_revision(revision_id)
        self.spec.show_revision(revision_id, editable)
        self.photos.show_revision(revision_id, editable)
        self.videos.show_revision(revision_id, editable)
        self.links.show_revision(revision_id)

    def _on_spec_changed(self) -> None:
        # Специфікація впливає на ціну, посилання і список деталей для фото.
        self.overview.show_revision(self.revision_id)
        self.links.show_revision(self.revision_id)
        self.photos.show_revision(self.revision_id, True)
        self.changed.emit()
