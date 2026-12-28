"""Діалог рядка специфікації: назва лише з номенклатури.

З 18.12.2026 (прохання Oleksii) поля «Позначення» немає, а назву не
вводять довільно: це випадний список схвалених позицій каталогу
(parts_service.py) з пошуком за частиною назви. Якщо потрібної позиції
немає, кнопка поруч відкриває форму нової: від адміністратора вона
одразу потрапляє в список, від конструктора йде на схвалення.

Вибір позиції підставляє її одиницю виміру, а ціну й посилання лише
непорожні (у нових позиціях їх немає, бо у формі позиції таких полів
немає). Ціну й посилання можна змінити саме для цього рядка.

Одиниця з 28.12.2026 лише для читання (прохання Oleksii): вона задається
в позиції номенклатури. Рядок, збережений раніше з іншою одиницею, при
відкритті й збереженні її не втрачає, бо кількість введена саме в ній;
під полем видно одиницю позиції, а взяти її можна, вибравши позицію ще
раз. Старий рядок без позиції теж лишається зі своєю одиницею. Старий рядок, назви якого в каталозі немає,
показує свою назву окремим пунктом «(немає в каталозі)»: залишити її можна,
а змінити лише на позицію з каталогу.

Поля «Тип» з 18.12.2026 немає (прохання Oleksii). values() не передає
line_type, тож у старих рядках тип лишається як був, а нові отримують
значення за замовчуванням з бази.

Ціна з 18.12.2026 (схема v15, прохання Oleksii) вводиться в $ або в грн,
перемикач поруч з полем. Введене в $ іде в базу як є, введене в грн
сервіс ділить на поточний курс НБУ (spec_service.py). Під полем підказка
з перерахунком в іншу валюту. Новий рядок і рядок з нульовою ціною
відкриваються в «грн», рядок з ціною в $ у «$». Без курсу пункт «грн»
вимкнений, і тоді завжди «$». Старий
рядок з гривневою ціною відкривається в грн; якщо ціну не змінювати, вона
так і лишається гривневою (без курсу теж можна зберегти інші поля).

Кнопка «Каталог...» поруч з назвою (21.12.2026, прохання Oleksii)
відкриває вікно вибору з деревом груп, пошуком і мініатюрами
(part_picker.py). Автодоповнення в самому полі лишилось для тих, хто
знає назву.

Блоку «Друкована деталь» у цьому діалозі немає з 21.12.2026 (прохання
Oleksii): друк задається лише в позиції номенклатури, а рядок бере його
з позиції під час збереження (SpecService._validate_line).

Ціна друкованої деталі (22.12.2026, прохання Oleksii): якщо в позиції
задані вага і ціна за грам, поле ціни заповнюється їхнім добутком у грн і
стає лише для читання, перемикач валюти вимикається, а під полем видно,
як ціну пораховано. Те саме рахує і сервіс під час збереження, тож поле
тут лише показує результат.

Копія рядка (28.12.2026, прохання Oleksii): з copy=True діалог так само
заповнений даними line, але зберігається новий рядок (SpecService.copy_line,
викликає spec_clipboard.py). Стару назву поза номенклатурою в копії
залишити не можна, бо новий рядок вимагає позиції номенклатури.
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QCompleter, QDoubleSpinBox, QHBoxLayout, QLabel, QLineEdit,
    QMessageBox, QPushButton, QVBoxLayout, QWidget,
)

from ..models import (
    DEFAULT_UNIT, CatalogPart, SpecLine, format_money, format_rate, format_usd, format_weight, parse_money,
    parse_usd, uah_cents_to_usd_e4, usd_e4_to_uah_cents,
)
from ..services.permissions import can_moderate_parts
from ..services.spec_service import NO_RATE_MESSAGE
from .common import Session
from .dialogs import _FormDialog
from . import part_picker
from .parts_dialog import propose_part

# Позначка пункту зі старою назвою, якої немає в каталозі.
_NOT_IN_CATALOG = " (немає в каталозі)"

# Дані пунктів перемикача валюти.
USD = "USD"
UAH = "UAH"


class SpecLineDialog(_FormDialog):
    def __init__(self, session: Session, line: SpecLine | None = None, parent=None,
                 copy: bool = False):
        super().__init__("Копія рядка специфікації" if copy else "Рядок специфікації", parent)
        self.session = session
        self.line = line
        self.copy = copy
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
        self.pick_btn = QPushButton("Каталог...")
        self.pick_btn.setToolTip("Вибрати позицію в номенклатурі за групами, з фото")
        name_row = QWidget()
        name_layout = QHBoxLayout(name_row)
        name_layout.setContentsMargins(0, 0, 0, 0)
        name_layout.addWidget(self.name_combo, 1)
        name_layout.addWidget(self.pick_btn)
        name_layout.addWidget(self.propose_btn)

        self.quantity_spin = QDoubleSpinBox()
        self.quantity_spin.setDecimals(3)
        self.quantity_spin.setRange(0.001, 1_000_000)
        self.quantity_spin.setValue(line.quantity if line else 1)
        # Одиниця лише показується. Без фокуса, щоб курсор у полі не натякав,
        # що її можна вписати.
        self.unit_edit = QLineEdit(line.unit if line else DEFAULT_UNIT)
        self.unit_edit.setReadOnly(True)
        self.unit_edit.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.unit_edit.setToolTip("Одиниця задається в позиції номенклатури")
        self.unit_hint = QLabel()
        self.unit_hint.setWordWrap(True)
        self.unit_hint.hide()
        unit_row = QWidget()
        unit_box = QVBoxLayout(unit_row)
        unit_box.setContentsMargins(0, 0, 0, 0)
        unit_box.addWidget(self.unit_edit)
        unit_box.addWidget(self.unit_hint)
        # Ціна текстом, а не QDoubleSpinBox: так зручно вводити «1 234,50» і
        # немає похибки float при перетворенні в копійки.
        self.rate = session.services.rates.rate
        self.price_edit = QLineEdit()
        self.currency_combo = QComboBox()
        self.currency_combo.addItem("$", USD)
        self.currency_combo.addItem("грн", UAH)
        if self.rate is None:
            # Без курсу гривні нема на що перерахувати (див. NO_RATE_MESSAGE).
            self.currency_combo.model().item(1).setEnabled(False)
        # Текст старої гривневої ціни: якщо його не змінили, ціна лишається як була.
        self._legacy_text = ""
        if line is not None and not line.is_usd:
            self._legacy_text = format_money(line.unit_price_cents)
            self.price_edit.setText(self._legacy_text)
            self.currency_combo.setCurrentIndex(1)
        elif line is not None and line.unit_price_usd_e4:
            # Ціна вже в $: показуємо її як збережено, без перерахунку туди й назад.
            self.price_edit.setText(format_usd(line.unit_price_usd_e4))
        else:
            # Новий рядок або рядок з нульовою ціною: за замовчуванням «грн»
            # (прохання Oleksii 18.12.2026, ціни зазвичай відомі в гривнях).
            # Без курсу пункт «грн» вимкнений, тоді лишається «$».
            self.price_edit.setText("0,00")
            if self.rate is not None:
                self.currency_combo.setCurrentIndex(1)
        self.price_hint = QLabel()
        # Підказка з перерахунком під полем, у тому ж рядку форми.
        price_row = QWidget()
        price_box = QVBoxLayout(price_row)
        price_box.setContentsMargins(0, 0, 0, 0)
        price_layout = QHBoxLayout()
        price_layout.addWidget(self.price_edit, 1)
        price_layout.addWidget(self.currency_combo)
        price_box.addLayout(price_layout)
        price_box.addWidget(self.price_hint)
        # Як пораховано ціну друкованої деталі; порожній і схований для інших.
        self.printed_label = QLabel()
        self.printed_label.setWordWrap(True)
        self.printed_label.hide()
        price_box.addWidget(self.printed_label)
        self.url_edit = QLineEdit(line.url if line else "")
        self.url_edit.setPlaceholderText("https://...")
        self.note_edit = QLineEdit(line.note if line else "")
        # Для нового рядка галочка стоїть: більшість комплектуючих закуповується
        # і має потрапити в облік; зняти її треба лише для винятків.
        self.accounting_check = QCheckBox("Переносити у звіт для бухгалтерії")
        self.accounting_check.setChecked(line.to_accounting if line else True)
        self.form.addRow("Назва", name_row)
        self.form.addRow("Кількість", self.quantity_spin)
        self.form.addRow("Одиниця", unit_row)
        self.form.addRow("Ціна за од.", price_row)
        self.form.addRow("Посилання", self.url_edit)
        self.form.addRow("Примітка", self.note_edit)
        self.form.addRow("Бухгалтерія", self.accounting_check)
        self.resize(560, 320)

        self.parts: dict[int, CatalogPart] = {}
        self._load_parts(line.part_id if line else None)
        self.name_combo.currentIndexChanged.connect(self._on_part_chosen)
        self.propose_btn.clicked.connect(self._propose)
        self.pick_btn.clicked.connect(self._pick)
        self.price_edit.textChanged.connect(self._update_price_hint)
        self.currency_combo.currentIndexChanged.connect(self._update_price_hint)
        self._update_price_hint()
        self._filling = False
        self._apply_printed_price(self.parts.get(self.name_combo.currentData()))
        self._update_unit_hint()

    def _load_parts(self, select_id: int | None) -> None:
        """Заповнює список назв схваленими позиціями і вибирає select_id.

        Для нового рядка нічого не вибрано (поле порожнє), щоб людина не
        зберегла випадково першу позицію зі списку. У копії рядка поза
        номенклатурою в полі лишається стара назва текстом, без пункту
        списку: accept попросить вибрати позицію.
        """
        self.parts = {p.id: p for p in self.session.services.parts.list_approved()}
        combo = self.name_combo
        combo.blockSignals(True)
        combo.clear()
        keep_old_name = self.line is not None and not self.copy
        if keep_old_name and (self.line.part_id is None
                              or self.line.part_id not in self.parts):
            combo.addItem(self.line.name + _NOT_IN_CATALOG, None)
        for part in self.parts.values():
            combo.addItem(part.name, part.id)
        index = combo.findData(select_id) if select_id is not None else -1
        if index < 0 and keep_old_name:
            index = 0  # старий рядок: пункт з його назвою
        combo.setCurrentIndex(index)
        if index < 0:
            combo.setEditText(self.line.name if self.copy and self.line else "")
        combo.blockSignals(False)

    def _on_part_chosen(self, _index: int) -> None:
        """Підставляє типові значення вибраної позиції в поля рядка."""
        if self._filling:
            return
        part = self.parts.get(self.name_combo.currentData())
        self._apply_printed_price(part)
        if part is None:
            # Повернулись до старої назви поза каталогом: одиниця теж стара.
            if self.line is not None:
                self.unit_edit.setText(self.line.unit)
            self._update_unit_hint()
            return
        self.unit_edit.setText(part.unit)
        self._update_unit_hint()
        # Ціну й посилання з 18.12.2026 у формі позиції не вводять, вони є лише
        # в позиціях, перенесених міграцією v11. Порожні значення не затирають
        # уже введене в рядку.
        # Ціна позиції стара, гривнева (unit_price_cents); без курсу її не
        # підставляємо, бо зберегти рядок у грн тоді не вийде.
        if part.unit_price_cents and self.rate is not None and not self.printed_price:
            self.currency_combo.setCurrentIndex(1)
            self.price_edit.setText(format_money(part.unit_price_cents))
        if part.url:
            self.url_edit.setText(part.url)

    def _update_unit_hint(self) -> None:
        """Пояснення під полем, коли збережена одиниця інша, ніж у позиції."""
        part = self.parts.get(self.name_combo.currentData())
        differs = part is not None and part.unit != self.unit_edit.text()
        self.unit_hint.setVisible(differs)
        self.unit_hint.setText(
            f"У номенклатурі «{part.unit}». Щоб узяти її, виберіть позицію ще раз"
            " кнопкою «Каталог...» і перевірте кількість" if differs else "")

    def _unit(self, part_id: int | None) -> str:
        """Одиниця для збереження рядка з позицією part_id.

        Для нового рядка чи зміненої позиції завжди одиниця позиції: назву
        могли набрати руками, і тоді поле її ще не показало. Для тієї самої
        позиції те, що в полі: збережена одиниця або взята повторним вибором.
        """
        changed = self.line is None or self.line.part_id != part_id
        if changed and part_id in self.parts:
            return self.parts[part_id].unit
        return self.unit_edit.text()

    @property
    def printed_price(self) -> bool:
        """Чи рахується ціна з ваги і ціни за грам (поле ціни лише для читання)."""
        return self.price_edit.isReadOnly()

    def _apply_printed_price(self, part: CatalogPart | None) -> None:
        """Ціна з ваги і ціни за грам позиції part, або звичайне поле ціни.

        Для друкованої позиції з вагою і ціною грама ставить «грн» і добуток
        у поле, яке вже не правиться: сервіс однаково перерахує ціну під
        час збереження. Для будь-якої іншої позиції поле знову відкрите,
        а введене в ньому лишається.
        """
        price = part.print_price_uah_cents if part is not None else None
        locked = price is not None
        self.price_edit.setReadOnly(locked)
        self.currency_combo.setEnabled(not locked)
        self.printed_label.setVisible(locked)
        if not locked:
            self.printed_label.clear()
            return
        text = (f"Ціна з ваги: {format_weight(part.print_weight_mg)} г по "
                f"{format_money(part.print_price_g_cents)} грн/г = {format_money(price)} грн")
        if self.rate is None:
            text += ". Без курсу НБУ рядок не зберегти, ціна рахується в гривнях"
        else:
            self.currency_combo.setCurrentIndex(1)
        self.price_edit.setText(format_money(price))
        self.printed_label.setText(text)

    def _pick(self) -> None:
        """Вибір позиції у вікні з деревом груп (part_picker.py)."""
        current = self.name_combo.currentData()
        part = part_picker.pick_part(self.session, self, current)
        if part is not None:
            self.select_part(part.id)

    def select_part(self, part_id: int) -> None:
        """Ставить у поле назви позицію part_id і підставляє її значення.

        Якщо позиції немає в списку (її схвалили вже після відкриття
        діалогу), список перечитується."""
        index = self.name_combo.findData(part_id)
        if index < 0:
            self._load_parts(part_id)
            index = self.name_combo.findData(part_id)
        if index == self.name_combo.currentIndex():
            # Той самий пункт сигналу не дасть, а значення позиції все одно потрібні.
            self._on_part_chosen(index)
        else:
            self.name_combo.setCurrentIndex(index)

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
            raise ValueError("Виберіть назву з номенклатури")
        raise ValueError(
            f"Назви «{text}» немає в номенклатурі. Виберіть її зі списку"
            f" або натисніть «{self.propose_btn.text().rstrip('.')}».")

    def currency(self) -> str:
        """USD або UAH: у чому введено ціну."""
        return self.currency_combo.currentData()

    def _update_price_hint(self, *_args) -> None:
        """Під полем ціни перерахунок в іншу валюту за поточним курсом."""
        if self.rate is None:
            self.price_hint.setText("Курс НБУ недоступний, ціну можна ввести лише в $")
            return
        try:
            if self.currency() == USD:
                cents = usd_e4_to_uah_cents(parse_usd(self.price_edit.text()), self.rate)
                text = f"≈ {format_money(cents)} грн"
            else:
                usd = uah_cents_to_usd_e4(parse_money(self.price_edit.text()), self.rate)
                text = f"= {format_usd(usd)} $, у базі зберігається в доларах"
        except ValueError:
            text = ""
        self.price_hint.setText(f"{text} (курс {format_rate(self.rate)})" if text else "")

    def _price_values(self) -> dict:
        """Ціна для SpecService: price_usd_e4 або price_uah_cents, або нічого.

        Нічого: старий гривневий рядок, ціну якого не змінювали.
        ValueError, якщо ціна не число або введена в грн без курсу.
        """
        text = self.price_edit.text()
        try:
            if self.currency() == USD:
                return {"price_usd_e4": parse_usd(text)}
            if self._legacy_text and text.strip() == self._legacy_text:
                return {}
            cents = parse_money(text)
        except ValueError:
            raise ValueError("Ціна має бути числом, наприклад 12,50") from None
        if self.rate is None:
            raise ValueError(NO_RATE_MESSAGE)
        return {"price_uah_cents": cents}

    def values(self) -> dict:
        """Поля для SpecService. ValueError, якщо назва не з каталогу або ціна не число."""
        part_id = self._part_id()
        price = self._price_values()
        values = {
            "quantity": self.quantity_spin.value(),
            "unit": self._unit(part_id),
            **price,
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
