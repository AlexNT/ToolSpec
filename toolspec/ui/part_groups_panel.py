"""Ліва панель вікна «Номенклатура»: дерево груп і підгруп (v13).

Верхній пункт «Усі позиції» показує все, «Без групи» позиції, яким
групу ще не вибрали (усі, внесені до v13). Вибір групи показує її позиції
разом з позиціями підгруп (PartGroupService.descendant_ids).

Кнопки керування групами бачить лише адміністратор; права однаково
перевіряє сервіс (part_group_service.py), тут лише інтерфейс.

Ту саму панель без кнопок (manage=False) використовує вікно вибору
позиції для рядка специфікації (part_picker.py): там групи лише фільтр.
"""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QGridLayout, QInputDialog, QPushButton, QTreeWidget, QTreeWidgetItem, QVBoxLayout,
    QWidget,
)

from ..services.part_group_service import PartGroupNode
from ..services.permissions import can_moderate_parts
from .common import Session, confirm, guarded

# Позначки службових пунктів замість id групи. Не None: QTreeWidgetItem.data
# повертає None і для порожніх даних. id груп у базі додатні, тож не збігаються.
ALL_GROUPS = -1
NO_GROUP = -2

_ROLE = Qt.ItemDataRole.UserRole


class PartGroupsPanel(QWidget):
    """group_selected(id групи, ALL_GROUPS або NO_GROUP)."""

    group_selected = Signal(object)

    def __init__(self, session: Session, parent=None, manage: bool = True):
        """manage=False: без кнопок керування групами навіть в адміністратора."""
        super().__init__(parent)
        self.session = session
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["Групи"])
        self.new_btn = QPushButton("Нова група")
        self.new_btn.setToolTip("Група верхнього рівня")
        self.sub_btn = QPushButton("Підгрупа")
        self.sub_btn.setToolTip("Нова підгрупа у вибраній групі")
        self.rename_btn = QPushButton("Перейменувати")
        self.delete_btn = QPushButton("Видалити")
        self.delete_btn.setToolTip("Видалити можна лише порожню групу: без підгруп і позицій")
        buttons = QGridLayout()
        admin = manage and can_moderate_parts(session.user)
        for index, btn in enumerate((self.new_btn, self.sub_btn, self.rename_btn,
                                     self.delete_btn)):
            btn.setVisible(admin)
            buttons.addWidget(btn, index // 2, index % 2)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.tree)
        layout.addLayout(buttons)

        self.tree.currentItemChanged.connect(self._on_current)
        self.new_btn.clicked.connect(lambda: self._create(None))
        self.sub_btn.clicked.connect(lambda: self._create(self.current_group_id()))
        self.rename_btn.clicked.connect(self._rename)
        self.delete_btn.clicked.connect(self._delete)
        self.reload()

    def current_value(self) -> int:
        """id вибраної групи або ALL_GROUPS / NO_GROUP."""
        item = self.tree.currentItem()
        return item.data(0, _ROLE) if item else ALL_GROUPS

    def current_group_id(self) -> int | None:
        """id вибраної справжньої групи, None для службових пунктів."""
        value = self.current_value()
        return value if value > 0 else None

    def filter_ids(self) -> set[int | None] | None:
        """Які group_id показувати: None означає всі позиції, {None} лише без групи."""
        value = self.current_value()
        if value == ALL_GROUPS:
            return None
        if value == NO_GROUP:
            return {None}
        return set(self.session.services.part_groups.descendant_ids(value))

    def select(self, value: int) -> None:
        item = self._find(value)
        if item is not None:
            self.tree.setCurrentItem(item)

    def reload(self, select: int | None = None) -> None:
        keep = select if select is not None else self.current_value()
        self.tree.blockSignals(True)
        self.tree.clear()
        root = QTreeWidgetItem(["Усі позиції"])
        root.setData(0, _ROLE, ALL_GROUPS)
        self.tree.addTopLevelItem(root)

        def add(parent: QTreeWidgetItem, node: PartGroupNode) -> None:
            item = QTreeWidgetItem([node.group.name])
            item.setData(0, _ROLE, node.group.id)
            parent.addChild(item)
            for child in node.children:
                add(item, child)

        for node in self.session.services.part_groups.tree():
            add(root, node)
        no_group = QTreeWidgetItem(["Без групи"])
        no_group.setData(0, _ROLE, NO_GROUP)
        self.tree.addTopLevelItem(no_group)
        self.tree.expandAll()
        self.tree.setCurrentItem(self._find(keep) or root)
        self.tree.blockSignals(False)
        self._on_current()

    def _find(self, value: int) -> QTreeWidgetItem | None:
        stack = [self.tree.topLevelItem(i) for i in range(self.tree.topLevelItemCount())]
        while stack:
            item = stack.pop()
            if item.data(0, _ROLE) == value:
                return item
            stack.extend(item.child(i) for i in range(item.childCount()))
        return None

    def _on_current(self, *_args) -> None:
        real = self.current_group_id() is not None
        for btn in (self.sub_btn, self.rename_btn, self.delete_btn):
            btn.setEnabled(real)
        self.group_selected.emit(self.current_value())

    def _create(self, parent_id: int | None) -> None:
        title = "Нова підгрупа" if parent_id is not None else "Нова група"
        name, ok = QInputDialog.getText(self, title, "Назва:")
        if not ok:
            return
        done, new_id = guarded(self, lambda: self.session.services.part_groups.create(
            self.session.user, name, parent_id))
        if done:
            self.reload(new_id)

    def _rename(self) -> None:
        group_id = self.current_group_id()
        if group_id is None:
            return
        old = self.tree.currentItem().text(0)
        name, ok = QInputDialog.getText(self, "Перейменувати групу", "Назва:", text=old)
        if ok:
            done, _ = guarded(self, lambda: self.session.services.part_groups.rename(
                self.session.user, group_id, name))
            if done:
                self.reload(group_id)

    def _delete(self) -> None:
        group_id = self.current_group_id()
        if group_id is None:
            return
        groups = self.session.services.part_groups
        name = self.tree.currentItem().text(0)
        if not confirm(self, f"Видалити групу «{name}»?"):
            return
        parent = groups.get(group_id).parent_id
        done, _ = guarded(self, lambda: groups.delete(self.session.user, group_id))
        if done:
            self.reload(parent if parent is not None else ALL_GROUPS)
