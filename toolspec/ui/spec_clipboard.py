"""Копіювання і вставка рядків специфікації через буфер обміну (18.12.2026).

Прохання Oleksii: у таблиці специфікації контекстне меню правої кнопки.
Зараз у ньому «Копіювати позицію...» і «Вставити рядки (N)».
«Копіювати позицію...» з 28.12.2026 (прохання Oleksii) відкриває діалог
рядка специфікації, заповнений даними вибраного рядка, і після «Зберегти»
додає новий рядок у кінець цієї ж специфікації (SpecService.copy_line).
До того пункт відкривав форму копії позиції номенклатури; вона лишилась
у вікні «Номенклатура», кнопка «Копіювати».
Ctrl+C кладе вибрані рядки в буфер без вікна, Ctrl+V або «Вставити»
додає їх у специфікацію іншого виробу або того самого. Пункт «Копіювати
всі рядки» і Ctrl+Shift+C прибрано того ж дня на прохання Oleksii, а
пункт меню з копіюванням у буфер замінено вікном.

Перша версія копіювання мовчки нічого не робила: рядки бралися з
selectionModel().selectedRows(), а той вважає рядок вибраним, лише коли
вибрані всі його клітинки. QTableView при кліку мишею не виділяє схованих
колонок (тут схована «Позначення»), тож список завжди був порожній.
Тепер рядки збираються з selectedIndexes(), а без виділення береться
поточний рядок. Після копіювання в рядку стану головного вікна видно
«Скопійовано рядків: N».

У буфер обміну кладуться два формати одразу:
- MIME_TYPE: JSON з полями рядків (SpecService.copy_fields). Його читає
  «Вставити», тож вставка працює і між двома запущеними копіями програми.
- звичайний текст, рядки через табуляцію з заголовком: вставляється в
  Excel чи лист як таблиця.

Вставка дозволена лише там, де кнопки правки специфікації ввімкнені
(tab.editable), а остаточно права перевіряє SpecService.paste_lines.
Копіювати може будь-яка роль, бо це лише читання.

Модуль окремо від spec_tab.py, щоб вкладка лишилась про показ таблиці;
SpecTab лише викликає install_copy_menu.
"""

from __future__ import annotations

import json

from PySide6.QtCore import QEvent, QMimeData, QObject, Qt
from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import QApplication, QMainWindow, QMenu, QMessageBox

from ..models import SpecLine, format_usd
from .common import guarded
from .spec_line_dialog import SpecLineDialog

# Власний тип даних у буфері. Версія в імені: якщо поля колись зміняться
# несумісно, стара програма просто не побачить, що можна вставити.
MIME_TYPE = "application/x-toolspec-spec-lines.v1"

_TEXT_HEADER = ["Назва", "К-сть", "Од.", "Ціна, $", "Посилання", "Примітка"]


def _qty_text(value: float) -> str:
    return f"{value:g}".replace(".", ",")


def lines_to_text(lines: list[SpecLine]) -> str:
    """Рядки таблицею через табуляцію, перший рядок заголовок."""
    rows = [_TEXT_HEADER]
    for line in lines:
        rows.append([line.name, _qty_text(line.quantity), line.unit,
                     format_usd(line.unit_price_usd_e4), line.url,
                     " ".join(line.note.split())])  # перенос рядка розірвав би таблицю
    return "\n".join("\t".join(row) for row in rows)


def lines_to_mime(services, lines: list[SpecLine]) -> QMimeData:
    """Дані для буфера обміну: JSON для вставки в програмі і текст для інших програм."""
    mime = QMimeData()
    payload = {"lines": [services.spec.copy_fields(line) for line in lines]}
    mime.setData(MIME_TYPE, json.dumps(payload, ensure_ascii=False).encode("utf-8"))
    mime.setText(lines_to_text(lines))
    return mime


def lines_from_mime(mime: QMimeData | None) -> list[dict]:
    """Скопійовані рядки з буфера або [], якщо там щось інше чи зіпсоване."""
    if mime is None or not mime.hasFormat(MIME_TYPE):
        return []
    try:
        payload = json.loads(bytes(mime.data(MIME_TYPE)).decode("utf-8"))
        lines = payload["lines"]
    except (ValueError, KeyError, TypeError):
        return []
    return [line for line in lines if isinstance(line, dict)] if isinstance(lines, list) else []


def clipboard_lines() -> list[dict]:
    return lines_from_mime(QApplication.clipboard().mimeData())


class SpecCopyActions(QObject):
    """Пункти меню і гарячі клавіші копіювання для SpecTab.

    tab: SpecTab, звідки беруться таблиця, session, revision_id, editable,
    _fill і changed. Ctrl+C і Ctrl+V працюють, коли фокус у таблиці. Клавіші ловить eventFilter, а не QShortcut: у QTableView свій
    Ctrl+C (копіює текст однієї клітинки), і фільтр гарантує, що спрацює
    наш. Комбінації в діях задано, щоб меню їх показувало.
    """

    def __init__(self, tab):
        super().__init__(tab)
        self.tab = tab
        table = tab.table
        # Ctrl+C: рядки в буфер без вікна. У меню цього пункту немає (прохання
        # Oleksii: у меню копія рядка через діалог, copy_line).
        self.copy_selected = QAction("Копіювати рядки в буфер", table)
        self.copy_selected.setShortcut(QKeySequence.StandardKey.Copy)
        self.paste = QAction("Вставити", table)
        self.paste.setShortcut(QKeySequence.StandardKey.Paste)
        for action in (self.copy_selected, self.paste):
            # Лише коли фокус у таблиці, щоб не перехоплювати Ctrl+C в інших полях.
            action.setShortcutContext(Qt.ShortcutContext.WidgetShortcut)
        table.installEventFilter(self)
        self.copy_selected.triggered.connect(self.copy)
        self.copy_row = QAction("Копіювати позицію...", table)
        self.copy_row.triggered.connect(self.copy_line)
        self.paste.triggered.connect(self.paste_lines)
        table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        table.customContextMenuRequested.connect(self._show_menu)

    def _action_for_key(self, event) -> QAction | None:
        if event.matches(QKeySequence.StandardKey.Copy):
            return self.copy_selected
        if event.matches(QKeySequence.StandardKey.Paste):
            return self.paste
        return None

    def eventFilter(self, obj, event) -> bool:
        """Ctrl+C і Ctrl+V у таблиці замість її власної обробки."""
        kind = event.type()
        if kind not in (QEvent.Type.ShortcutOverride, QEvent.Type.KeyPress):
            return False
        action = self._action_for_key(event)
        if action is None:
            return False
        if kind == QEvent.Type.ShortcutOverride:
            # Забираємо клавішу в глобальних скорочень: далі прийде KeyPress сюди ж.
            event.accept()
            return True
        self.update_actions()
        if action.isEnabled():
            action.trigger()
        return True

    def selected_line_ids(self) -> list[int]:
        """id вибраних рядків у порядку таблиці (а не в порядку кліків).

        selectedIndexes, а не selectedRows: див. опис модуля про сховану
        колонку. Якщо нічого не виділено, береться поточний рядок.
        """
        table = self.tab.table
        rows = {index.row() for index in table.selectionModel().selectedIndexes()}
        if not rows and table.currentRow() >= 0:
            rows = {table.currentRow()}
        ids = []
        for row in sorted(rows):
            cell = table.item(row, 0)
            if cell is not None and cell.data(Qt.ItemDataRole.UserRole) is not None:
                ids.append(cell.data(Qt.ItemDataRole.UserRole))
        return ids

    def update_actions(self) -> int:
        """Вмикає пункти за станом таблиці і буфера. Повертає кількість рядків у буфері."""
        count = len(self.selected_line_ids())
        self.copy_selected.setEnabled(count > 0)
        # Копія додає рядок у цю ж специфікацію, тож потрібні ті самі права, що й на «Додати».
        self.copy_row.setEnabled(bool(count == 1 and self.tab.editable and self.tab.revision_id))
        in_clipboard = len(clipboard_lines())
        self.paste.setText(f"Вставити рядки ({in_clipboard})" if in_clipboard else "Вставити")
        self.paste.setEnabled(bool(in_clipboard and self.tab.editable and self.tab.revision_id))
        return in_clipboard

    def _show_menu(self, pos) -> None:
        self.update_actions()
        menu = QMenu(self.tab.table)
        menu.addAction(self.copy_row)
        menu.addSeparator()
        menu.addAction(self.paste)
        menu.exec(self.tab.table.viewport().mapToGlobal(pos))

    def copy_line(self, *_args) -> int | None:
        """Діалог з даними вибраного рядка; «Зберегти» додає новий рядок у кінець.

        Повертає id нового рядка або None: скасовано, помилка (її показує
        guarded), вибрано не один рядок або специфікацію не можна правити.
        """
        tab = self.tab
        ids = self.selected_line_ids()
        if len(ids) != 1 or not tab.editable or not tab.revision_id:
            return None
        spec = tab.session.services.spec
        ok, line = guarded(tab, lambda: spec.get_line(ids[0]))
        if not ok:
            return None
        dialog = SpecLineDialog(tab.session, line, parent=tab, copy=True)
        if not dialog.exec():
            return None
        ok, line_id = guarded(tab, lambda: spec.copy_line(
            tab.session.user, line.id, **dialog.values()))
        if not ok:
            return None
        tab._fill()
        tab.changed.emit()
        # Новий рядок останній: виділяємо його, щоб було видно, що з'явилось.
        tab.table.selectRow(tab.table.rowCount() - 1)
        return line_id

    def copy(self, *_args) -> int:
        """Кладе в буфер вибрані рядки і пише про це в рядку стану. Повертає кількість."""
        tab = self.tab
        if not tab.revision_id:
            return 0
        wanted = set(self.selected_line_ids())
        lines = [line for line in tab.session.services.spec.list_lines(tab.revision_id)
                 if line.id in wanted]
        if lines:
            QApplication.clipboard().setMimeData(lines_to_mime(tab.session.services, lines))
            self._status(f"Скопійовано рядків специфікації: {len(lines)}")
        else:
            self._status("Виберіть рядки, які треба скопіювати")
        return len(lines)

    def _status(self, text: str) -> None:
        """Коротке повідомлення в рядку стану головного вікна (5 с), якщо воно є."""
        window = self.tab.window()
        if isinstance(window, QMainWindow):
            window.statusBar().showMessage(text, 5000)

    def paste_lines(self) -> int:
        """Додає рядки з буфера в кінець специфікації. Повертає, скільки додано."""
        tab = self.tab
        lines = clipboard_lines()
        if not lines or not tab.editable or not tab.revision_id:
            return 0
        ok, result = guarded(tab, lambda: tab.session.services.spec.paste_lines(
            tab.session.user, tab.revision_id, lines))
        if not ok:
            return 0
        added, skipped = result
        if added:
            tab._fill()
            tab.changed.emit()
        if skipped:
            QMessageBox.information(
                tab, "Вставка рядків",
                f"Додано рядків: {added}. Пропущено, бо позиції немає в номенклатурі"
                " або вона ще не схвалена:\n" + "\n".join(f"- {name}" for name in skipped))
        return added
