"""Середня панель: вибір ревізії виробу і дерево його складу.

Клік по вузлу дерева відкриває в картці ревізію саме цього виробу, тому
специфікацію вкладеного виробу видно, не шукаючи його в списку.
"""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QComboBox, QHBoxLayout, QLabel, QPushButton, QTreeWidget, QTreeWidgetItem,
    QVBoxLayout, QWidget,
)

from ..models import STATUS_LABELS
from ..services.catalog_service import TreeNode
from .common import Session, confirm, guarded
from .dialogs import ComponentDialog

# Роль у даних вузла дерева, де лежить id рядка складу (для видалення).
_COMPONENT_ROLE = Qt.ItemDataRole.UserRole + 1


class StructurePanel(QWidget):
    """revision_selected(id ревізії) при виборі ревізії або вузла дерева;
    changed() після зміни складу, щоб головне вікно оновило картку."""

    revision_selected = Signal(int)
    changed = Signal()

    def __init__(self, session: Session, parent=None):
        super().__init__(parent)
        self.session = session
        self.item_id = 0

        self.title = QLabel("Виберіть виріб у списку")
        self.revision_combo = QComboBox()
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["Виріб", "Ревізія", "К-сть", "Статус"])
        self.tree.setColumnWidth(0, 260)
        self.add_btn = QPushButton("Додати виріб у склад")
        self.remove_btn = QPushButton("Прибрати зі складу")

        top = QHBoxLayout()
        top.addWidget(QLabel("Ревізія:"))
        top.addWidget(self.revision_combo, 1)
        buttons = QHBoxLayout()
        buttons.addWidget(self.add_btn)
        buttons.addWidget(self.remove_btn)
        buttons.addStretch(1)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.title)
        layout.addLayout(top)
        layout.addWidget(self.tree)
        layout.addLayout(buttons)

        self.add_btn.setVisible(session.can_edit)
        self.remove_btn.setVisible(session.can_edit)
        self.revision_combo.currentIndexChanged.connect(self._on_revision)
        self.tree.currentItemChanged.connect(self._on_node)
        self.add_btn.clicked.connect(self._add_component)
        self.remove_btn.clicked.connect(self._remove_component)
        self._update_buttons()

    def current_revision_id(self) -> int:
        return self.revision_combo.currentData() or 0

    def show_item(self, item_id: int, revision_id: int | None = None) -> None:
        """Показує виріб; revision_id вибирає ревізію, інакше остання."""
        self.item_id = item_id
        self.revision_combo.blockSignals(True)
        self.revision_combo.clear()
        if item_id:
            catalog = self.session.services.catalog
            item = catalog.get_item(item_id)
            self.title.setText(f"Склад виробу {item.code}: {item.name}")
            for rev in catalog.list_revisions(item_id):
                self.revision_combo.addItem(f"{rev.label} ({STATUS_LABELS[rev.status]})", rev.id)
            index = self.revision_combo.findData(revision_id) if revision_id else -1
            self.revision_combo.setCurrentIndex(
                index if index >= 0 else self.revision_combo.count() - 1
            )
        else:
            self.title.setText("Виберіть виріб у списку")
        self.revision_combo.blockSignals(False)
        self._on_revision()

    def refresh_labels(self) -> None:
        """Оновлює підписи ревізій у списку (після перейменування), не змінюючи вибору."""
        catalog = self.session.services.catalog
        for index in range(self.revision_combo.count()):
            rev = catalog.get_revision(self.revision_combo.itemData(index))
            self.revision_combo.setItemText(index, f"{rev.label} ({STATUS_LABELS[rev.status]})")
        self._fill_tree()

    def _on_revision(self, *_args) -> None:
        self._fill_tree()
        self.revision_selected.emit(self.current_revision_id())

    def _fill_tree(self) -> None:
        self.tree.clear()
        rev_id = self.current_revision_id()
        if rev_id:
            root = self.session.services.catalog.build_tree(rev_id)
            self.tree.addTopLevelItem(self._make_node(root))
            self.tree.expandAll()
        self._update_buttons()

    def _make_node(self, node: TreeNode) -> QTreeWidgetItem:
        widget_item = QTreeWidgetItem([
            f"{node.item.code}  {node.item.name}",
            node.revision.label,
            str(node.quantity),
            STATUS_LABELS[node.revision.status],
        ])
        widget_item.setData(0, Qt.ItemDataRole.UserRole, node.revision.id)
        widget_item.setData(0, _COMPONENT_ROLE, node.component_id)
        for child in node.children:
            widget_item.addChild(self._make_node(child))
        return widget_item

    def _on_node(self, current: QTreeWidgetItem | None, _previous=None) -> None:
        self._update_buttons()
        if current is not None:
            self.revision_selected.emit(current.data(0, Qt.ItemDataRole.UserRole))

    def _selected_root_component(self) -> int | None:
        """id рядка складу, якщо вибрано прямого нащадка кореня.

        Прибирати можна лише прямі компоненти ревізії, вибраної вгорі: глибші
        вузли належать складу іншого виробу і правляться в його ревізії.
        """
        current = self.tree.currentItem()
        if current is None or current.parent() is None or current.parent().parent() is not None:
            return None
        return current.data(0, _COMPONENT_ROLE)

    def _update_buttons(self) -> None:
        # Чернетка виробу, який користувачу дозволено правити.
        draft = self.session.can_edit_revision(self.current_revision_id())
        self.add_btn.setEnabled(draft)
        self.remove_btn.setEnabled(draft and self._selected_root_component() is not None)

    def _add_component(self) -> None:
        dialog = ComponentDialog(self.session.services, self.item_id, self)
        if not dialog.exec():
            return
        values = dialog.values()
        if values["child_revision_id"] is None:
            return
        ok, _ = guarded(self, lambda: self.session.services.composition.add_component(
            self.session.user, self.current_revision_id(), **values))
        if ok:
            self._fill_tree()
            self.changed.emit()

    def _remove_component(self) -> None:
        component_id = self._selected_root_component()
        if component_id is None or not confirm(self, "Прибрати виріб зі складу ревізії?"):
            return
        ok, _ = guarded(self, lambda: self.session.services.composition.remove_component(
            self.session.user, component_id))
        if ok:
            self._fill_tree()
            self.changed.emit()
