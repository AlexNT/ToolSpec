"""Ліва панель: дерево каталогів і діалог вибору каталогу для переміщення.

Верхній пункт «Усі вироби» показує всі вироби, включно з тими, що лежать
поза каталогами. Вибір каталогу показує його вироби разом з виробами
підкаталогів (фільтр рахує FolderService.descendant_ids).
"""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QDialog, QDialogButtonBox, QHBoxLayout, QInputDialog, QPushButton, QTreeWidget,
    QTreeWidgetItem, QVBoxLayout, QWidget,
)

from ..services.folder_service import FolderNode
from .common import Session, confirm, guarded

# Позначка пункту «Усі вироби» / «Поза каталогами» замість id каталогу.
# Не None: QTreeWidgetItem.data повертає None і для порожніх даних.
ROOT = -1


def _fill_tree(tree: QTreeWidget, session: Session, root_text: str) -> QTreeWidgetItem:
    """Заповнює дерево: корінь root_text, під ним каталоги. Повертає корінь."""
    tree.clear()
    root = QTreeWidgetItem([root_text])
    root.setData(0, Qt.ItemDataRole.UserRole, ROOT)
    tree.addTopLevelItem(root)

    def add(parent: QTreeWidgetItem, node: FolderNode) -> None:
        item = QTreeWidgetItem([node.folder.name])
        item.setData(0, Qt.ItemDataRole.UserRole, node.folder.id)
        parent.addChild(item)
        for child in sorted(node.children, key=lambda n: n.folder.name.lower()):
            add(item, child)

    for node in sorted(session.services.folders.tree(), key=lambda n: n.folder.name.lower()):
        add(root, node)
    tree.expandAll()
    return root


def _find(tree: QTreeWidget, folder_id: int) -> QTreeWidgetItem | None:
    stack = [tree.topLevelItem(i) for i in range(tree.topLevelItemCount())]
    while stack:
        item = stack.pop()
        if item.data(0, Qt.ItemDataRole.UserRole) == folder_id:
            return item
        stack.extend(item.child(i) for i in range(item.childCount()))
    return None


class FoldersPanel(QWidget):
    """folder_selected(id каталогу або None для «Усі вироби»)."""

    folder_selected = Signal(object)

    def __init__(self, session: Session, parent=None):
        super().__init__(parent)
        self.session = session
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["Каталоги"])
        self.new_btn = QPushButton("Новий")
        self.new_btn.setToolTip("Новий підкаталог у вибраному каталозі")
        self.rename_btn = QPushButton("Перейменувати")
        self.delete_btn = QPushButton("Видалити")
        buttons = QHBoxLayout()
        for btn in (self.new_btn, self.rename_btn, self.delete_btn):
            btn.setVisible(session.can_edit)
            buttons.addWidget(btn)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.tree)
        layout.addLayout(buttons)

        self.tree.currentItemChanged.connect(self._on_current)
        self.new_btn.clicked.connect(self._create)
        self.rename_btn.clicked.connect(self._rename)
        self.delete_btn.clicked.connect(self._delete)
        self.reload()

    def current_folder_id(self) -> int | None:
        item = self.tree.currentItem()
        value = item.data(0, Qt.ItemDataRole.UserRole) if item else ROOT
        return None if value == ROOT else value

    def reload(self, select_id: int | None = None) -> None:
        keep = select_id if select_id is not None else self.current_folder_id()
        self.tree.blockSignals(True)
        root = _fill_tree(self.tree, self.session, "Усі вироби")
        self.tree.setCurrentItem(_find(self.tree, keep) if keep is not None else root)
        if self.tree.currentItem() is None:
            self.tree.setCurrentItem(root)
        self.tree.blockSignals(False)
        self._on_current()

    def _on_current(self, *_args) -> None:
        folder_id = self.current_folder_id()
        self.rename_btn.setEnabled(folder_id is not None)
        self.delete_btn.setEnabled(folder_id is not None)
        self.folder_selected.emit(folder_id)

    def _create(self) -> None:
        name, ok = QInputDialog.getText(self, "Новий каталог", "Назва:")
        if not ok:
            return
        done, new_id = guarded(self, lambda: self.session.services.folders.create(
            self.session.user, name, self.current_folder_id()))
        if done:
            self.reload(new_id)

    def _rename(self) -> None:
        folder_id = self.current_folder_id()
        if folder_id is None:
            return
        old = self.tree.currentItem().text(0)
        name, ok = QInputDialog.getText(self, "Перейменувати каталог", "Назва:", text=old)
        if ok:
            done, _ = guarded(self, lambda: self.session.services.folders.rename(
                self.session.user, folder_id, name))
            if done:
                self.reload(folder_id)

    def _delete(self) -> None:
        folder_id = self.current_folder_id()
        if folder_id is None:
            return
        folders = self.session.services.folders
        if folders.is_empty(folder_id):
            question = "Видалити порожній каталог?"
        else:
            question = ("Каталог не порожній. Його вироби і підкаталоги перейдуть "
                        "на рівень вище. Видалити каталог?")
        if not confirm(self, question):
            return
        # Після видалення виділяємо батьківський каталог, туди перейшов вміст.
        parent = folders.get(folder_id).parent_id
        done, _ = guarded(self, lambda: folders.delete(self.session.user, folder_id, force=True))
        if done:
            self.reload(parent)


class FolderPickDialog(QDialog):
    """Вибір каталогу, куди перемістити виріб. «Поза каталогами» дає None."""

    def __init__(self, session: Session, current: int | None, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Перемістити в каталог")
        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        root = _fill_tree(self.tree, session, "Поза каталогами")
        self.tree.setCurrentItem(_find(self.tree, current) if current is not None else root)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText("Перемістити")
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("Скасувати")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addWidget(self.tree)
        layout.addWidget(buttons)
        self.resize(360, 420)

    def folder_id(self) -> int | None:
        item = self.tree.currentItem()
        value = item.data(0, Qt.ItemDataRole.UserRole) if item else ROOT
        return None if value == ROOT else value
