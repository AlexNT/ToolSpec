"""Поле ціни з перемикачем «$ / грн», що перераховує число за курсом НБУ.

Частина діалогу рядка специфікації (spec_line_dialog.py), винесена окремо
29.12.2026 (прохання Oleksii: при зміні валюти ціна має перерахуватись
сама, а за замовчуванням показуватись у гривнях).

Поле пам'ятає ціну, з якої починали: ту, що прийшла з бази, або останню
введену руками, разом з її валютою. Перемикач міняє лише показ цієї ціни,
тому її можна перемикати скільки завгодно, і values() віддасть саме її, а
не число, двічі округлене через копійки. Ціна з бази 0,0354 $ за курсом 40
показується як 1,42 грн, а це назад уже 0,0355 $. Нова ціна з'являється,
лише коли людина змінила текст.
"""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtWidgets import QComboBox, QHBoxLayout, QLabel, QLineEdit, QVBoxLayout, QWidget

from ..models import (
    format_money, format_rate, format_usd, parse_money, parse_usd, uah_cents_to_usd_e4,
    usd_e4_to_uah_cents,
)
from ..services.spec_service import NO_RATE_MESSAGE

# Дані пунктів перемикача валюти.
USD = "USD"
UAH = "UAH"


@dataclass(frozen=True)
class _Price:
    """Ціна у валюті, в якій її задано."""

    currency: str
    amount: int  # десятитисячні долара для USD, копійки для UAH
    text: str  # як вона виглядає у своїй валюті
    legacy: bool = False  # гривнева ціна рядка, збереженого до схеми v15


def _parse(currency: str, text: str) -> int:
    """Текст у цілі одиниці валюти. ValueError, якщо це не число."""
    try:
        return parse_usd(text) if currency == USD else parse_money(text)
    except OverflowError:  # «inf» для float число, але не ціна
        raise ValueError(text) from None


def _format(currency: str, amount: int) -> str:
    return format_usd(amount) if currency == USD else format_money(amount)


class PriceField(QWidget):
    """Поле ціни, перемикач валюти і підказка з сумою в іншій валюті.

    rate: гривень за долар або None, якщо курс невідомий.
    """

    def __init__(self, rate: float | None, parent=None):
        super().__init__(parent)
        self.rate = rate
        # Ціна, з якої починали, і те, що зараз показано замість неї. Поки
        # текст поля дорівнює _shown_text, людина ціну не змінювала.
        self._origin: _Price | None = None
        self._shown_text = ""
        self._shown_currency = USD

        # Ціна текстом, а не QDoubleSpinBox: так зручно вводити «1 234,50» і
        # немає похибки float при перетворенні в копійки.
        self.price_edit = QLineEdit()
        self.currency_combo = QComboBox()
        self.currency_combo.addItem("$", USD)
        self.currency_combo.addItem("грн", UAH)
        self.hint = QLabel()
        self.hint.setWordWrap(True)
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        row = QHBoxLayout()
        row.addWidget(self.price_edit, 1)
        row.addWidget(self.currency_combo)
        box.addLayout(row)
        box.addWidget(self.hint)

        self.set_price(UAH if rate is not None else USD, 0)
        self.price_edit.textChanged.connect(self._update_hint)
        self.currency_combo.currentIndexChanged.connect(self._on_currency_changed)

    def currency(self) -> str:
        """USD або UAH: у чому зараз показано ціну."""
        return self.currency_combo.currentData()

    def set_price(self, currency: str, amount: int, legacy: bool = False) -> None:
        """Ставить ціну і показує її в гривнях.

        Без курсу доларову ціну в гривнях не показати, вона лишається в $.
        legacy: ціна старого гривневого рядка, яку без змін не переписуємо.
        """
        self._origin = _Price(currency, amount, _format(currency, amount), legacy)
        shown = UAH if self.rate is not None else currency
        # Без курсу гривні нема на що перерахувати, тому пункт вимкнений; для
        # ціни в грн він лишається, щоб від «$» можна було повернутись.
        self.currency_combo.model().item(1).setEnabled(
            self.rate is not None or currency == UAH)
        self.currency_combo.blockSignals(True)
        self.currency_combo.setCurrentIndex(self.currency_combo.findData(shown))
        self.currency_combo.blockSignals(False)
        self._show(shown)

    def set_locked(self, locked: bool) -> None:
        """Лише показ: ціну друкованої деталі рахує програма."""
        self.price_edit.setReadOnly(locked)
        self.currency_combo.setEnabled(not locked)

    def is_locked(self) -> bool:
        return self.price_edit.isReadOnly()

    def values(self) -> dict:
        """Ціна для SpecService: price_usd_e4 або price_uah_cents, або нічого.

        Нічого: старий гривневий рядок, ціну якого не змінювали.
        ValueError, якщо ціна не число або задана в грн без курсу.
        """
        try:
            price = self._current()
        except ValueError:
            raise ValueError("Ціна має бути числом, наприклад 12,50") from None
        if price.legacy:
            return {}
        if self.rate is None and UAH in (price.currency, self.currency()):
            raise ValueError(NO_RATE_MESSAGE)
        if price.currency == USD:
            return {"price_usd_e4": price.amount}
        return {"price_uah_cents": price.amount}

    def _current(self) -> _Price:
        """Початкова ціна, якщо текст не змінювали, інакше введена. ValueError, якщо не число."""
        text = self.price_edit.text().strip()
        if self._origin is not None and text == self._shown_text:
            return self._origin
        return _Price(self._shown_currency, _parse(self._shown_currency, text), text or "0,00")

    def _convert(self, price: _Price, currency: str) -> int | None:
        """Сума price в одиницях currency; None, якщо для перерахунку немає курсу."""
        if price.currency == currency:
            return price.amount
        if self.rate is None:
            return None
        if currency == UAH:
            return usd_e4_to_uah_cents(price.amount, self.rate)
        return uah_cents_to_usd_e4(price.amount, self.rate)

    def _show(self, currency: str) -> None:
        """Показує початкову ціну в currency.

        Без курсу в іншій валюті поле порожнє: те саме число з іншим знаком
        валюти було б ціною, завищеною чи заниженою в десятки разів.
        """
        price = self._origin
        amount = self._convert(price, currency)
        if price.currency == currency:
            text = price.text
        else:
            text = "" if amount is None else _format(currency, amount)
        self._shown_currency = currency
        self._shown_text = text
        self.price_edit.setText(text)
        self._update_hint()  # setText з тим самим текстом сигналу не дає

    def _on_currency_changed(self, _index: int) -> None:
        """Перераховує ціну в нову валюту; введене не число лишає як є."""
        try:
            self._origin = self._current()
        except ValueError:
            self._origin = None
            self._shown_currency = self.currency()
            self._update_hint()
            return
        self._show(self.currency())

    def _update_hint(self, *_args) -> None:
        """Під полем та сама ціна в іншій валюті за поточним курсом."""
        if self.rate is None:
            text = "Курс НБУ недоступний, ціну можна ввести лише в $"
            if self._origin is not None and self._origin.currency != self._shown_currency:
                text += ". Поки поле порожнє, ціна лишається як була"
            self.hint.setText(text)
            return
        try:
            price = self._current()
        except ValueError:
            self.hint.clear()
            return
        if self._shown_currency == USD:
            text = f"≈ {format_money(self._convert(price, UAH))} грн"
        else:
            text = f"= {format_usd(self._convert(price, USD))} $, у базі зберігається в доларах"
        self.hint.setText(f"{text} (курс {format_rate(self.rate)})")
