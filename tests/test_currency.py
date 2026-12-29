"""Подвійна валюта: ціни зберігаються в $, вводяться в грн або $, показуються в грн.

Прохання Oleksii 18.12.2026, схема v15 (spec_lines.unit_price_usd_e4).
Курс НБУ тут ніколи не береться з мережі: відповідь НБУ підставляється.
"""

import pytest

from toolspec.config import load_config, save_usd_rate
from toolspec.db import open_database
from toolspec.db.schema import SCHEMA_VERSION
from toolspec.models import (
    SpecLine, format_rate, format_usd, parse_usd, uah_cents_to_usd_e4, usd_e4_to_uah_cents,
)
from toolspec.services.exchange_rate import (
    RateError, UsdRate, fetch_nbu_rate, parse_nbu_response, rate_from_settings,
)
from toolspec.services.guards import CatalogError
from toolspec.services.permissions import AccessDenied

NBU_BODY = ('[{"r030":840,"txt":"Долар США","rate":40.0,"cc":"USD",'
            '"exchangedate":"18.12.2026","special":"N"}]').encode("utf-8")


# ---- перерахунок і формат ----

def test_conversion_both_ways():
    # 12,50 $ за курсом 40 = 500 грн = 50000 копійок, і назад.
    assert usd_e4_to_uah_cents(125_000, 40.0) == 50_000
    assert uah_cents_to_usd_e4(50_000, 40.0) == 125_000
    # Дрібна гривнева ціна не зникає: 0,50 грн за курсом 45,2247 = 0,0111 $.
    assert uah_cents_to_usd_e4(50, 45.2247) == 111
    with pytest.raises(ValueError):
        uah_cents_to_usd_e4(100, 0)


def test_format_and_parse_usd():
    assert format_usd(125_000) == "12,50"
    assert format_usd(24_096) == "2,4096"
    assert format_usd(12_345_670_000) == "1 234 567,00"
    assert format_usd(None) == "-"
    assert parse_usd("12,5") == 125_000
    assert parse_usd("1 234.5678") == 12_345_678
    assert parse_usd("") == 0
    with pytest.raises(ValueError):
        parse_usd("дванадцять")
    assert format_rate(45.2247) == "45,2247"


def test_line_prices_in_uah():
    usd_line = SpecLine(1, 1, 1, "", "Гвинт", "part", 3, "шт", 0, "", "",
                        unit_price_usd_e4=25_000)  # 2,50 $
    assert usd_line.unit_price_uah_cents(40.0) == 10_000
    assert usd_line.total_uah_cents(40.0) == 30_000
    assert usd_line.total_uah_cents(None) is None  # без курсу не вгадуємо
    old_line = SpecLine(2, 1, 2, "", "Гайка", "part", 2, "шт", 150, "", "")
    assert not old_line.is_usd
    assert old_line.total_uah_cents(None) == 300  # стара гривнева ціна курсу не потребує


# ---- курс НБУ ----

def test_parse_nbu_response():
    assert parse_nbu_response(NBU_BODY) == UsdRate(40.0, "18.12.2026")
    for bad in (b"not json", b"[]", b'[{"cc":"EUR","rate":1}]', b'[{"cc":"USD","rate":0}]'):
        with pytest.raises(RateError):
            parse_nbu_response(bad)


def test_fetch_nbu_rate_without_network():
    assert fetch_nbu_rate(lambda url, timeout: NBU_BODY).rate == 40.0

    def offline(url, timeout):
        raise OSError("мережа недоступна")
    with pytest.raises(RateError, match="Немає зв'язку"):
        fetch_nbu_rate(offline)


def test_rate_cache_in_config(tmp_path):
    assert rate_from_settings(load_config(tmp_path).usd_rate, "") is None
    save_usd_rate(tmp_path, 45.22471, "21.12.2026")
    config = load_config(tmp_path)
    assert (config.usd_rate, config.usd_rate_date) == ("45.2247", "21.12.2026")
    assert rate_from_settings(config.usd_rate, config.usd_rate_date) == UsdRate(45.2247, "21.12.2026")
    assert rate_from_settings("сміття", "") is None
    assert rate_from_settings("-1", "") is None


# ---- сервіси ----

def _rev(services, designer):
    item = services.catalog.create_item(designer, "ОС-1", "Стенд")
    return item, services.catalog.current_revision(item.id)


def test_price_entered_in_usd_is_not_converted(services, designer, part):
    services.rates.set(UsdRate(40.0, "18.12.2026"))
    item, rev = _rev(services, designer)
    line_id = services.spec.add_line(designer, rev.id, part_id=part("Гвинт"), quantity=2,
                                     price_usd_e4=125_000)
    line = services.repos.spec.get_line(line_id)
    assert line.unit_price_usd_e4 == 125_000
    assert line.unit_price_cents == 50_000  # гривні на момент введення, для довідки
    assert services.catalog.compute_price(item.id) == 100_000
    # Курс змінився: долари ті самі, гривні нові.
    services.rates.set(UsdRate(41.0, "19.12.2026"))
    assert services.repos.spec.get_line(line_id).unit_price_usd_e4 == 125_000
    assert services.catalog.compute_price(item.id) == 102_500


def test_price_entered_in_uah_is_stored_in_usd(services, designer, part):
    services.rates.set(UsdRate(40.0, "18.12.2026"))
    item, rev = _rev(services, designer)
    line_id = services.spec.add_line(designer, rev.id, part_id=part("Гвинт"),
                                     price_uah_cents=10_000)  # 100 грн
    line = services.repos.spec.get_line(line_id)
    assert line.unit_price_usd_e4 == 25_000  # 2,50 $
    assert services.catalog.compute_price(item.id) == 10_000
    services.spec.update_line(designer, line_id, price_uah_cents=20_000)
    assert services.repos.spec.get_line(line_id).unit_price_usd_e4 == 50_000


def test_uah_price_needs_rate(services, designer, part):
    services.rates.set(None)
    item, rev = _rev(services, designer)
    with pytest.raises(CatalogError, match="Курс долара недоступний"):
        services.spec.add_line(designer, rev.id, part_id=part("Гвинт"), price_uah_cents=100)
    # У доларах без курсу ввести можна, але ціну виробу в гривнях не вигадуємо.
    services.spec.add_line(designer, rev.id, part_id=part("Гвинт"), price_usd_e4=10_000)
    assert services.catalog.compute_price(item.id) is None


def test_price_validation(services, designer, part):
    services.rates.set(UsdRate(40.0, "18.12.2026"))
    _item, rev = _rev(services, designer)
    gvynt = part("Гвинт")
    with pytest.raises(CatalogError, match="від'ємною"):
        services.spec.add_line(designer, rev.id, part_id=gvynt, price_usd_e4=-1)
    with pytest.raises(CatalogError, match="від'ємною"):
        services.spec.add_line(designer, rev.id, part_id=gvynt, price_uah_cents=-1)
    with pytest.raises(CatalogError, match="щось одне"):
        services.spec.add_line(designer, rev.id, part_id=gvynt,
                               price_usd_e4=1, price_uah_cents=1)


def test_convert_legacy_prices(services, admin, designer, part):
    item, rev = _rev(services, designer)
    # Старий рядок: ціна лише в гривнях (так пишуть рядки до v15).
    old_id = services.spec.add_line(designer, rev.id, part_id=part("Гвинт"),
                                    quantity=2, unit_price_cents=4_000)
    new_id = services.spec.add_line(designer, rev.id, part_id=part("Гайка"),
                                    price_usd_e4=10_000)
    assert services.spec.legacy_price_count() == 1

    services.rates.set(None)
    with pytest.raises(CatalogError, match="недоступний"):
        services.spec.convert_legacy_prices(admin)
    services.rates.set(UsdRate(40.0, "18.12.2026"))
    with pytest.raises(AccessDenied):
        services.spec.convert_legacy_prices(designer)
    assert services.catalog.compute_price(item.id) == 8_000 + 4_000

    assert services.spec.convert_legacy_prices(admin) == 1
    old = services.repos.spec.get_line(old_id)
    assert old.unit_price_usd_e4 == 10_000 and old.unit_price_cents == 4_000  # гривні лишились
    assert services.repos.spec.get_line(new_id).unit_price_usd_e4 == 10_000
    assert services.spec.legacy_price_count() == 0
    assert services.spec.convert_legacy_prices(admin) == 0


def test_migration_v15_keeps_uah_prices(tmp_path):
    """Стара база v14: ціни рядків лишаються гривневими, у $ нічого не з'являється."""
    url = f"sqlite:///{(tmp_path / 'v14.db').as_posix()}"
    repos = open_database(url)
    repos.db.execute("ALTER TABLE spec_lines DROP COLUMN unit_price_usd_e4")
    repos.db.execute("UPDATE schema_info SET version = 14")
    repos.db.execute(
        "INSERT INTO items (kind, code, name, discipline, created_at)"
        " VALUES ('module', 'ОС-1', 'Стенд', 'mixed', 'x')")
    item_id = repos.db.query_one("SELECT id FROM items")["id"]
    repos.db.execute(
        "INSERT INTO item_revisions (item_id, rev_number, status, created_at)"
        " VALUES (?, 1, 'draft', 'x')", (item_id,))
    rev_id = repos.db.query_one("SELECT id FROM item_revisions")["id"]
    repos.db.execute("INSERT INTO spec_lines (revision_id, name, unit_price_cents)"
                     " VALUES (?, 'Гвинт', 150)", (rev_id,))
    repos.db.close()
    repos = open_database(url)
    assert repos.db.query_one("SELECT version FROM schema_info")["version"] == SCHEMA_VERSION
    [line] = repos.spec.list_lines(rev_id)
    assert (line.unit_price_cents, line.unit_price_usd_e4) == (150, None)
    repos.db.close()


# ---- вікна ----

def test_spec_dialog_currency(services, designer, part):
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication

    from toolspec.ui.common import Session
    from toolspec.ui.spec_line_dialog import SpecLineDialog

    QApplication.instance() or QApplication([])
    services.rates.set(UsdRate(40.0, "18.12.2026"))
    part("Гвинт")
    dialog = SpecLineDialog(Session(services, designer))
    # Нова ціна за замовчуванням у гривнях (прохання Oleksii 18.12.2026).
    assert dialog.currency() == "UAH"
    dialog.name_combo.setCurrentIndex(0)
    dialog.currency_combo.setCurrentIndex(0)
    dialog.price_edit.setText("2,5")
    assert dialog.values()["price_usd_e4"] == 25_000
    assert "100,00 грн" in dialog.price_hint.text()
    dialog.currency_combo.setCurrentIndex(1)
    dialog.price_edit.setText("100")
    assert dialog.values()["price_uah_cents"] == 10_000
    assert "2,50" in dialog.price_hint.text()

    # Без курсу «грн» вимкнено, а ціну в грн зберегти не можна.
    services.rates.set(None)
    offline = SpecLineDialog(Session(services, designer))
    assert not offline.currency_combo.model().item(1).isEnabled()
    assert offline.currency() == "USD"  # «грн» вимкнено, тож лишається «$»
    offline.currency_combo.setCurrentIndex(1)
    offline.name_combo.setCurrentIndex(0)
    with pytest.raises(ValueError, match="Курс долара недоступний"):
        offline.values()


def test_spec_dialog_default_currency_for_existing_lines(services, designer, part):
    """Будь-який рядок відкривається в «грн» (прохання Oleksii 29.12.2026).

    До цього рядок з ціною в $ відкривався в «$»."""
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication

    from toolspec.ui.common import Session
    from toolspec.ui.spec_line_dialog import SpecLineDialog

    QApplication.instance() or QApplication([])
    services.rates.set(UsdRate(40.0, "18.12.2026"))
    _item, rev = _rev(services, designer)
    usd_id = services.spec.add_line(designer, rev.id, part_id=part("Гвинт"),
                                    price_usd_e4=25_000)
    zero_id = services.spec.add_line(designer, rev.id, part_id=part("Гайка"),
                                     price_usd_e4=0)
    session = Session(services, designer)

    usd = SpecLineDialog(session, services.repos.spec.get_line(usd_id))
    assert usd.currency() == "UAH" and usd.price_edit.text() == "100,00"
    # Без змін ціна лишається тією самою в $, без перерахунку через гривні.
    assert usd.values()["price_usd_e4"] == 25_000

    zero = SpecLineDialog(session, services.repos.spec.get_line(zero_id))
    assert zero.currency() == "UAH" and zero.price_edit.text() == "0,00"
    assert zero.values()["price_uah_cents"] == 0


def test_old_uah_line_saved_without_rate(services, designer, part):
    """Старий гривневий рядок без курсу можна зберегти, якщо ціну не чіпали."""
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication

    from toolspec.ui.common import Session
    from toolspec.ui.spec_line_dialog import SpecLineDialog

    QApplication.instance() or QApplication([])
    services.rates.set(None)
    _item, rev = _rev(services, designer)
    line_id = services.spec.add_line(designer, rev.id, part_id=part("Гвинт"),
                                     unit_price_cents=1_500)
    dialog = SpecLineDialog(Session(services, designer), services.repos.spec.get_line(line_id))
    assert dialog.currency() == "UAH" and dialog.price_edit.text() == "15,00"
    values = dialog.values()
    assert "price_uah_cents" not in values and "price_usd_e4" not in values
    services.spec.update_line(designer, line_id, **values)
    assert services.repos.spec.get_line(line_id).unit_price_usd_e4 is None


def test_main_window_shows_rate_and_uah_table(services, admin, designer, part):
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication

    from toolspec.services.exchange_rate import ExchangeRates
    from toolspec.ui.common import Session
    from toolspec.ui.main_window import MainWindow
    from toolspec.ui.rate_updater import RateUpdater

    QApplication.instance() or QApplication([])
    item, rev = _rev(services, designer)
    services.spec.add_line(designer, rev.id, part_id=part("Гвинт"), quantity=2,
                           price_usd_e4=25_000)
    services.spec.add_line(designer, rev.id, part_id=part("Гайка"), unit_price_cents=700)

    services.rates.set(None)
    window = MainWindow(Session(services, admin), department="")
    assert "недоступний" in window.rate_label.text()
    window.items.reload(item.id)
    window.card.show_item(item.id)
    assert window.card.overview.labels["price"].text() == "курс $ недоступний"
    assert window.convert_prices_action.isVisible()  # є гривневий рядок
    assert not window.convert_prices_action.isEnabled()  # без курсу переводити нема за чим
    window.close()

    # Оновлення курсу: напис, ціна в гривнях, кнопка переведення.
    updater = RateUpdater(services.rates, fetcher=lambda: UsdRate(40.0, "18.12.2026"))
    saved = []
    updater.on_saved = saved.append
    window = MainWindow(Session(services, admin), department="")
    window.rate_updater = updater
    updater.updated.connect(window._on_rate_updated)
    updater._work()  # той самий потік: сигнал доходить одразу
    assert window.rate_label.text() == "1 $ = 40,0000 грн (НБУ, 18.12.2026)"
    assert saved == [UsdRate(40.0, "18.12.2026")]
    window.items.reload(item.id)
    window.card.show_item(item.id)
    assert window.card.overview.labels["price"].text() == "207,00 грн"  # 2*2,5$*40 + 7 грн
    assert window.convert_prices_action.isEnabled()
    table = window.card.spec.table
    from toolspec.ui.spec_tab import _HEADERS
    # Колонки за назвою: з 18.12.2026 перед ними з'явилась колонка «Фото».
    total_col, usd_col = _HEADERS.index("Сума, грн"), _HEADERS.index("Ціна, $")
    assert [table.item(r, total_col).text() for r in range(2)] == ["200,00", "7,00"]
    assert [table.item(r, usd_col).text() for r in range(2)] == ["2,50", "-"]
    window.close()

    # Помилка мережі не скидає вже відомий курс.
    def offline():
        raise RateError("Немає зв'язку з сайтом НБУ")
    keeper = RateUpdater(ExchangeRates(UsdRate(40.0, "18.12.2026")), fetcher=offline)
    keeper._work()
    assert keeper.rates.rate == 40.0 and "НБУ" in keeper.last_error


def test_convert_button_for_admin_only(services, admin, designer, part, monkeypatch):
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication

    from toolspec.ui import main_window as mw
    from toolspec.ui.common import Session

    QApplication.instance() or QApplication([])
    _item, rev = _rev(services, designer)
    services.spec.add_line(designer, rev.id, part_id=part("Гвинт"), unit_price_cents=4_000)
    services.rates.set(UsdRate(40.0, "18.12.2026"))
    window = mw.MainWindow(Session(services, designer), department="")
    assert not window.convert_prices_action.isVisible()
    window.close()
    window = mw.MainWindow(Session(services, admin), department="")
    monkeypatch.setattr(mw, "confirm", lambda *a, **k: True)
    window._convert_prices()
    assert services.spec.legacy_price_count() == 0
    assert "1 рядків" in window.status_label.text()
    window.close()
