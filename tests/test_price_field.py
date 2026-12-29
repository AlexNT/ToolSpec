"""Поле ціни з перемикачем валюти: перерахунок і збереження без зсуву.

Прохання Oleksii 29.12.2026 (toolspec/ui/price_field.py).
"""

from __future__ import annotations

import pytest

pytest.importorskip("PySide6")
from PySide6.QtWidgets import QApplication

from toolspec.services.exchange_rate import UsdRate
from toolspec.ui.common import Session
from toolspec.ui.price_field import UAH, USD, PriceField
from toolspec.ui.spec_line_dialog import SpecLineDialog


@pytest.fixture
def qapp():
    return QApplication.instance() or QApplication([])


def _switch(field, currency):
    field.currency_combo.setCurrentIndex(field.currency_combo.findData(currency))


def test_switch_converts_number(qapp):
    field = PriceField(40.0)
    assert field.currency() == UAH and field.price_edit.text() == "0,00"
    field.price_edit.setText("100")
    _switch(field, USD)
    assert field.price_edit.text() == "2,50"
    assert "100,00 грн" in field.hint.text()
    _switch(field, UAH)
    assert field.price_edit.text() == "100"  # назад те, що ввели
    assert field.values() == {"price_uah_cents": 10_000}

    _switch(field, USD)
    field.price_edit.setText("3")  # нова ціна, введена вже в $
    assert field.values() == {"price_usd_e4": 30_000}
    _switch(field, UAH)
    assert field.price_edit.text() == "120,00"
    assert field.values() == {"price_usd_e4": 30_000}


def test_switching_does_not_shift_price(qapp):
    """0,0354 $ це 1,42 грн, а 1,42 грн назад уже 0,0355 $: ціна не має зсунутись."""
    field = PriceField(40.0)
    field.set_price(USD, 354)
    assert field.currency() == UAH and field.price_edit.text() == "1,42"
    assert "0,0354 $" in field.hint.text()
    for _ in range(5):
        _switch(field, USD)
        assert field.price_edit.text() == "0,0354"
        _switch(field, UAH)
        assert field.price_edit.text() == "1,42"
    assert field.values() == {"price_usd_e4": 354}
    field.price_edit.setText("1,43")  # а введене руками вже нова ціна
    assert field.values() == {"price_uah_cents": 143}


@pytest.mark.parametrize("text", ["дванадцять", "inf", "nan"])
def test_switch_with_wrong_text(qapp, text):
    field = PriceField(40.0)
    field.price_edit.setText(text)
    _switch(field, USD)
    assert field.price_edit.text() == text and field.hint.text() == ""
    with pytest.raises(ValueError, match="числом"):
        field.values()
    field.price_edit.setText("2")
    assert field.values() == {"price_usd_e4": 20_000}


def test_without_rate(qapp):
    """Без курсу число не лишається тим самим під іншим знаком валюти."""
    field = PriceField(None)
    assert field.currency() == USD
    assert not field.currency_combo.model().item(1).isEnabled()
    field.set_price(USD, 25_000)
    assert field.currency() == USD and field.price_edit.text() == "2,50"
    assert field.values() == {"price_usd_e4": 25_000}

    field.set_price(UAH, 1_500, legacy=True)  # старий гривневий рядок
    assert field.currency() == UAH and field.price_edit.text() == "15,00"
    _switch(field, USD)
    assert field.price_edit.text() == "" and "лишається як була" in field.hint.text()
    assert field.values() == {}
    _switch(field, UAH)
    assert field.price_edit.text() == "15,00" and field.values() == {}
    field.price_edit.setText("16")
    with pytest.raises(ValueError, match="Курс долара недоступний"):
        field.values()
    field.set_price(UAH, 1_500, legacy=True)
    _switch(field, USD)
    field.price_edit.setText("0,4")
    assert field.values() == {"price_usd_e4": 4_000}


def test_dialog_save_keeps_stored_prices(qapp, services, designer, part):
    """Відкрити, поперемикати валюту і зберегти: ціни в базі ті самі."""
    services.rates.set(UsdRate(40.0, "29.12.2026"))
    item = services.catalog.create_item(designer, "ОС-1", "Стенд")
    rev = services.catalog.current_revision(item.id)
    usd_id = services.spec.add_line(designer, rev.id, part_id=part("Гвинт"), price_usd_e4=354)
    old_id = services.spec.add_line(designer, rev.id, part_id=part("Гайка"),
                                    unit_price_cents=1_501)
    for line_id, shown in ((usd_id, "1,42"), (old_id, "15,01")):
        before = services.repos.spec.get_line(line_id)
        dialog = SpecLineDialog(Session(services, designer), before)
        assert dialog.currency() == UAH and dialog.price_edit.text() == shown
        for currency in (USD, UAH, USD):
            _switch(dialog.price_field, currency)
        services.spec.update_line(designer, line_id, **dialog.values())
        after = services.repos.spec.get_line(line_id)
        assert (after.unit_price_usd_e4, after.unit_price_cents) == (
            before.unit_price_usd_e4, before.unit_price_cents)
