"""Головне вікно: каталоги, таблиця виробів, картка виробу, панель дій.

Розкладка зліва направо: дерево каталогів | таблиця виробів | картка
виробу. Ревізій і складу (вкладення виробів) немає з 15.12.2026.

Вікно лише з'єднує панелі сигналами і викликає сервіси на кнопках панелі
інструментів. Окремі панелі лежать у своїх файлах.
"""

from __future__ import annotations

from typing import Callable

from PySide6.QtCore import Qt
from PySide6.QtGui import QAction
from PySide6.QtWidgets import QApplication, QLabel, QMainWindow, QSplitter, QToolBar

from ..models import ROLE_LABELS
from ..services.permissions import can_manage_users
from .common import Session, confirm, guarded
from .dialogs import ItemDialog
from .folders_panel import FolderPickDialog, FoldersPanel
from .items_panel import ItemsPanel
from .item_card import ItemCard
from .theme import DARK, LIGHT, apply_theme, normalize
from .users_dialog import UsersDialog


class MainWindow(QMainWindow):
    """theme: поточна тема (light/dark); on_theme_changed(назва) викликається
    при перемиканні, щоб app.py зберіг вибір у toolspec.json. Вікно саме не
    знає, де лежить конфігурація."""

    def __init__(self, session: Session, theme: str = LIGHT,
                 on_theme_changed: Callable[[str], None] | None = None):
        super().__init__()
        self.session = session
        self.theme = normalize(theme)
        self.on_theme_changed = on_theme_changed
        user = session.user
        self.setWindowTitle(
            f"ToolSpec: {user.full_name or user.login} ({ROLE_LABELS[user.role]})"
        )

        self.folders = FoldersPanel(session)
        self.items = ItemsPanel(session)
        self.card = ItemCard(session)
        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.addWidget(self.folders)
        splitter.addWidget(self.items)
        splitter.addWidget(self.card)
        splitter.setSizes([260, 560, 640])
        self.setCentralWidget(splitter)
        self._build_toolbar()

        self.folders.folder_selected.connect(self.items.set_folder)
        self.items.item_selected.connect(self._on_item)
        # Оцінка могла змінитись на вкладці «Відгуки»: оновити колонку в таблиці.
        self.card.changed.connect(self.items.refresh_ratings)

        self.status_label = QLabel()
        self.statusBar().addWidget(self.status_label)
        self.resize(1400, 820)
        self.items.reload()

    def _build_toolbar(self) -> None:
        bar = QToolBar("Дії")
        bar.setMovable(False)
        self.addToolBar(bar)
        edit = self.session.can_edit

        def add(text: str, slot, visible: bool = True) -> QAction:
            action = QAction(text, self)
            action.triggered.connect(slot)
            action.setVisible(visible)
            bar.addAction(action)
            return action

        self.new_item_action = add("Новий виріб", self._new_item, edit)
        self.edit_item_action = add("Змінити виріб", self._edit_item, edit)
        self.delete_item_action = add("Видалити виріб", self._delete_item, edit)
        self.move_item_action = add("Перемістити в каталог", self._move_item, edit)
        bar.addSeparator()
        # Замок редагування ставить і знімає лише адміністратор.
        self.lock_action = add("Закрити редагування", self._toggle_lock,
                               can_manage_users(self.session.user))
        add("Користувачі", self._users, can_manage_users(self.session.user))
        bar.addSeparator()
        self.dark_action = add("Темна тема", self._toggle_theme)
        self.dark_action.setCheckable(True)
        self.dark_action.setChecked(self.theme == DARK)

    # ---- реакція на вибір ----

    def _on_item(self, item_id: int) -> None:
        self._show_in_card(item_id)
        editable = self.session.can_edit_item(item_id)
        for action in (self.edit_item_action, self.delete_item_action, self.move_item_action):
            action.setEnabled(editable)
        self.lock_action.setEnabled(bool(item_id))
        if item_id:
            locked = self.session.services.catalog.get_item(item_id).edit_locked
            self.lock_action.setText("Відкрити редагування" if locked else "Закрити редагування")

    def _show_in_card(self, item_id: int) -> None:
        """Картка показує виріб, вибраний у таблиці."""
        self.card.show_item(item_id)
        if item_id:
            item = self.session.services.catalog.get_item(item_id)
            self.status_label.setText(f"У картці: {item.code}  {item.name}")
        else:
            self.status_label.clear()

    # ---- дії з виробами ----

    def _new_item(self) -> None:
        """Новий виріб потрапляє в каталог, вибраний ліворуч («Усі вироби»: поза каталогами)."""
        folder_id = self.folders.current_folder_id()
        dialog = ItemDialog(folder_text=self.session.services.folders.path(folder_id), parent=self)
        if dialog.exec():
            ok, item = guarded(self, lambda: self.session.services.catalog.create_item(
                self.session.user, folder_id=folder_id, **dialog.values()))
            if ok:
                self.items.reload(item.id)

    def _edit_item(self) -> None:
        item_id = self.items.current_item_id()
        if not item_id:
            return
        item = self.session.services.catalog.get_item(item_id)
        dialog = ItemDialog(item, parent=self)
        if dialog.exec():
            values = dialog.values()
            ok, _ = guarded(self, lambda: self.session.services.catalog.update_item(
                self.session.user, item_id, **values))
            if ok:
                self.items.reload(item_id)

    def _delete_item(self) -> None:
        item_id = self.items.current_item_id()
        if not item_id or not confirm(
            self, "Видалити виріб разом зі специфікацією, фото, відео і відгуками?"):
            return
        ok, _ = guarded(self, lambda: self.session.services.catalog.delete_item(
            self.session.user, item_id))
        if ok:
            self.items.reload()

    def _move_item(self) -> None:
        item_id = self.items.current_item_id()
        if not item_id:
            return
        item = self.session.services.catalog.get_item(item_id)
        dialog = FolderPickDialog(self.session, item.folder_id, self)
        if dialog.exec():
            ok, _ = guarded(self, lambda: self.session.services.folders.move_item(
                self.session.user, item_id, dialog.folder_id()))
            if ok:
                self.items.reload(item_id)

    # ---- вигляд ----

    def _toggle_theme(self, checked: bool) -> None:
        app = QApplication.instance()
        self.theme = apply_theme(app, DARK if checked else LIGHT)
        if self.on_theme_changed is not None:
            self.on_theme_changed(self.theme)

    def _toggle_lock(self) -> None:
        item_id = self.items.current_item_id()
        if not item_id:
            return
        locked = self.session.services.catalog.get_item(item_id).edit_locked
        ok, _ = guarded(self, lambda: self.session.services.catalog.set_edit_locked(
            self.session.user, item_id, not locked))
        if ok:
            self.items.reload(item_id)

    # ---- користувачі ----

    def _users(self) -> None:
        UsersDialog(self.session, self).exec()
