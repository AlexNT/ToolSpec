"""Діалог рядка специфікації: назва лише з каталогу комплектації.

З 18.12.2026 (прохання Oleksii) поля «Позначення» немає, а назву не
вводять довільно: це випадний список схвалених позицій каталогу
(parts_service.py) з пошуком за частиною назви. Якщо потрібної позиції
немає, кнопка поруч відкриває форму нової: від адміністратора вона
одразу потрапляє в список, від конструктора йде на схвалення.

Вибір позиції підставляє її тип і одиницю, а ціну й посилання лише
непорожні (у нових позиціях їх немає, форма позиції має тільки назву і
фото); усе це задається саме для цього рядка. Старий рядок, назви якого в каталозі немає,
показує свою назву окремим пунктом «(немає в каталозі)»: залишити її можна,
а змінити лише на позицію з каталогу.
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QCompleter, QDoubleSpinBox, QHBoxLayout, QLineEdit, QMessageBox,
    QPushButton, QWidget,
)

from ..models import LINE_TYPE_LABELS, CatalogPart, SpecLine, format_money, parse_money
from ..services.permissions import can_moderate_parts
from .common import Session
from .dialogs import _FormDialog, _combo
from .parts_dialog import propose_part

# Позначка пункту зі старою назвою, якої немає в каталозі.
_NOT_IN_CATALOG = " (немає в каталозі)"


class SpecLineDialog(_FormDialog):
    def __init__(self, session: Session, line: SpecLine | None = None, parent=None):
        super().__init__("Рядок специфікації", parent)
        self.session = session
        self.line = line
        # Поки діалог заповнює себе, зміна назви не має перезаписувати
        # ціну й інші поля рядка значеннями з каталогу.
        self._filling = True

        self.name_combo = QComboBox()
        self.name_combo.setEditable(True)
        # Набраний текст лише шукає; нових пунктів у список він не додає.
        self.name_combo.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.name_combo.lineEdit().setPlaceholderText("Почніть вводити назву")
        completer = self.name_combo.completer()
        completer.setFilterMode(Qt.MatchFlag.MatchContains)
        completer.setCompletionMode(QCompleter.CompletionMode.PopupCompletion)
        completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        self.propose_btn = QPushButton(
            "Додати в каталог..." if can_moderate_parts(session.user) else "Запропонувати нову...")
        name_row = QWidget()
        name_layout = QHBoxLayout(name_row)
        name_layout.setContentsMargins(0, 0, 0, 0)
        name_layout.addWidget(self.name_combo, 1)
        name_layout.addWidget(self.propose_btn)

        self.type_combo = _combo(LINE_TYPE_LABELS, line.line_type if line else None)
        self.quantity_spin = QDoubleSpinBox()
        self.quantity_spin.setDecimals(3)
        self.quantity_spin.setRange(0.001, 1_000_000)
        self.quantity_spin.setValue(line.quantity if line else 1)
        self.unit_edit = QLineEdit(line.unit if line else "шт")
        # Ціна текстом, а не QDoubleSpinBox: так зручно вводити «1 234,50» і
        # немає похибки float при перетворенні в копійки.
        self.price_edit = QLineEdit(format_money(line.unit_price_cents) if line else "0,00")
        self.url_edit = QLineEdit(line.url if line else "")
        self.url_edit.setPlaceholderText("https://...")
        self.note_edit = QLineEdit(line.note if line else "")
        # Для нового рядка галочка стоїть: більшість комплектуючих закуповується
        # і має потрапити в облік; зняти її треба лише для винятків.
        self.accounting_check = QCheckBox("Переносити у звіт для бухгалтерії")
        self.accounting_check.setChecked(line.to_accounting if line else True)
        self.form.addRow("Назва", name_row)
        self.form.addRow("Тип", self.type_combo)
        self.form.addRow("Кількість", self.quantity_spin)
        self.form.addRow("Одиниця", self.unit_edit)
        self.form.addRow("Ціна за од., грн", self.price_edit)
        self.form.addRow("Посилання", self.url_edit)
        self.form.addRow("Примітка", self.note_edit)
        self.form.addRow("Бухгалтерія", self.accounting_check)
        self.resize(560, 320)

        self.parts: dict[int, CatalogPart] = {}
        self._load_parts(line.part_id if line else None)
        self.name_combo.currentIndexChanged.connect(self._on_part_chosen)
        self.propose_btn.clicked.connect(self._propose)
        self._filling = False

    def _load_parts(self, select_id: int | None) -> None:
        """Заповнює список назв схваленими позиціями і вибирає select_id.

        Для нового рядка нічого не вибрано (поле порожнє), щоб людина не
        зберегла випадково першу позицію зі списку.
        """
        self.parts = {p.id: p for p in self.session.services.parts.list_approved()}
        combo = self.name_combo
        combo.blockSignals(True)
        combo.clear()
        if self.line is not None and (self.line.part_id is None
                                      or self.line.part_id not in self.parts):
            combo.addItem(self.line.name + _NOT_IN_CATALOG, None)
        for part in self.parts.values():
            combo.addItem(part.name, part.id)
        index = combo.findData(select_id) if select_id is not None else -1
        if index < 0 and self.line is not None:
            index = 0  # старий рядок: пункт з його назвою
        combo.setCurrentIndex(index)
        if index < 0:
            combo.setEditText("")
        combo.blockSignals(False)

    def _on_part_chosen(self, _index: int) -> None:
        """Підставляє типові значення вибраної позиції в поля рядка."""
        if self._filling:
            return
        part = self.parts.get(self.name_combo.currentData())
        if part is None:
            return
        self.type_combo.setCurrentIndex(max(0, self.type_combo.findData(part.line_type)))
        self.unit_edit.setText(part.unit)
        # Ціну й посилання з 18.12.2026 у формі позиції не вводять, вони є лише
        # в позиціях, перенесених міграцією v11. Порожні значення не затирають
        # уже введене в рядку.
        if part.unit_price_cents:
            self.price_edit.setText(format_money(part.unit_price_cents))
        if part.url:
            self.url_edit.setText(part.url)

    def _propose(self) -> None:
        typed = self.name_combo.currentText()
        if self.name_combo.currentData() is not None or typed.endswith(_NOT_IN_CATALOG):
            typed = ""  # у полі вже вибрана позиція, а не нова назва
        part = propose_part(self.session, self, typed.strip())
        if part is not None and not part.is_pending:
            self._load_parts(part.id)
            self._on_part_chosen(self.name_combo.currentIndex())

    def _part_id(self) -> int | None:
        """id вибраної позиції. None: старий рядок лишає свою назву.

        Текст у полі можна набрати руками, тому позиція шукається за текстом
        (без урахування регістру), а не лише за поточним пунктом списку.
        ValueError, якщо такої назви в каталозі немає.
        """
        text = self.name_combo.currentText().strip()
        index = self.name_combo.findText(text, Qt.MatchFlag.MatchFixedString)
        if text and index >= 0:
            return self.name_combo.itemData(index)
        if not text:
            raise ValueError("Виберіть назву з каталогу комплектації")
        raise ValueError(
            f"Назви «{text}» немає в каталозі комплектації. Виберіть її зі списку"
            f" або натисніть «{self.propose_btn.text().rstrip('.')}».")

    def values(self) -> dict:
        """Поля для SpecService. ValueError, якщо назва не з каталогу або ціна не число."""
        part_id = self._part_id()
        try:
            price = parse_money(self.price_edit.text())
        except ValueError:
            raise ValueError("Ціна має бути числом, наприклад 12,50") from None
        values = {
            "line_type": self.type_combo.currentData(),
            "quantity": self.quantity_spin.value(),
            "unit": self.unit_edit.text().strip() or "шт",
            "unit_price_cents": price,
            "url": self.url_edit.text(),
            "note": self.note_edit.text().strip(),
            "to_accounting": self.accounting_check.isChecked(),
        }
        if part_id is not None:
            values["part_id"] = part_id
        return values

    def accept(self) -> None:
        """Не закриває діалог з помилкою у полях, щоб введене не загубилось."""
        try:
            self.values()
        except ValueError as exc:
            QMessageBox.warning(self, "ToolSpec", str(exc))
            return
        super().accept()
