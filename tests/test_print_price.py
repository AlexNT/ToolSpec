"""Ціна за грам друкованої позиції номенклатури (v19, прохання Oleksii 22.12.2026).

Позиція з галочкою «Друкована деталь» отримала поле «Ціна за грам». Ціна
рядка специфікації з такою позицією рахується як вага в грамах на ціну
грама, у гривнях, і переводиться в $ за поточним курсом, як будь-яка
гривнева ціна. Курс тут підставляється руками, мережа не потрібна.
"""

import pytest

from toolspec.db import open_database
from toolspec.db.schema import SCHEMA_VERSION
from toolspec.models import printed_price_cents
from toolspec.services.exchange_rate import UsdRate
from toolspec.services.guards import CatalogError
from toolspec.services.spec_service import NO_RATE_MESSAGE


def test_schema_version():
    # v20 (тип виготовлення, 24.12.2026) іде після v19, тому не менше.
    assert SCHEMA_VERSION >= 19


def test_printed_price_formula():
    # 12,5 г по 2,40 грн/г = 30,00 грн; округлення до копійки.
    assert printed_price_cents(12_500, 240) == 3000
    assert printed_price_cents(333, 100) == 33
    assert printed_price_cents(0, 240) == 0


def _item_revision(services, admin):
    item = services.catalog.create_item(admin, "ОС-1", "Стенд")
    return services.catalog.current_revision(item.id)


def test_part_keeps_price_per_gram(services, admin):
    part = services.parts.propose(admin, name="Кронштейн", is_printed=True,
                                  print_weight_mg=12_500, print_material="PETG",
                                  print_price_g_cents=240)
    assert part.print_price_g_cents == 240
    assert part.print_price_uah_cents == 3000
    assert part.print_summary == "PETG, 12,5 г, 2,40 грн/г"
    # Без ваги ціну не рахуємо: рядок тоді отримує ціну, введену руками.
    no_weight = services.parts.propose(admin, name="Тримач", is_printed=True,
                                       print_price_g_cents=240)
    assert no_weight.print_price_uah_cents is None
    # Копія переймає ціну грама.
    copy = services.parts.copy(admin, part.id)
    assert copy.print_price_g_cents == 240


@pytest.mark.parametrize("price, message", [(-1, "від'ємною"), (100_001, "завелика")])
def test_bad_price_per_gram(services, admin, price, message):
    with pytest.raises(CatalogError, match=message):
        services.parts.propose(admin, name="Кронштейн", is_printed=True,
                               print_price_g_cents=price)


def test_unchecking_clears_price(services, admin):
    part = services.parts.propose(admin, name="Кронштейн", is_printed=True,
                                  print_weight_mg=1000, print_price_g_cents=300)
    services.parts.update(admin, part.id, is_printed=False)
    part = services.parts.get(part.id)
    assert (part.print_price_g_cents, part.print_price_uah_cents) == (0, None)


def test_line_price_from_weight(services, admin):
    services.rates.set(UsdRate(40.0, "22.12.2026"))
    part = services.parts.propose(admin, name="Кронштейн", is_printed=True,
                                  print_weight_mg=12_500, print_price_g_cents=240)
    rev = _item_revision(services, admin)
    # Введена руками ціна замінюється на пораховану з ваги.
    line_id = services.spec.add_line(admin, rev.id, part_id=part.id, quantity=2,
                                     price_usd_e4=999_999)
    line = services.spec.get_line(line_id)
    assert line.unit_price_cents == 3000
    assert line.unit_price_usd_e4 == 7500  # 30 грн / 40 = 0,75 $
    # Нова ціна грама в наявний рядок сама не переходить, лише після збереження рядка.
    services.parts.update(admin, part.id, print_price_g_cents=400)
    assert services.spec.get_line(line_id).unit_price_cents == 3000
    services.spec.update_line(admin, line_id, part_id=part.id, quantity=2)
    assert services.spec.get_line(line_id).unit_price_cents == 5000


def test_line_price_manual_without_price_per_gram(services, admin):
    services.rates.set(UsdRate(40.0, "22.12.2026"))
    part = services.parts.propose(admin, name="Кронштейн", is_printed=True,
                                  print_weight_mg=12_500)
    rev = _item_revision(services, admin)
    line_id = services.spec.add_line(admin, rev.id, part_id=part.id, price_usd_e4=20_000)
    assert services.spec.get_line(line_id).unit_price_usd_e4 == 20_000


def test_line_price_from_weight_needs_rate(services, admin):
    services.rates.set(None)
    part = services.parts.propose(admin, name="Кронштейн", is_printed=True,
                                  print_weight_mg=12_500, print_price_g_cents=240)
    rev = _item_revision(services, admin)
    with pytest.raises(CatalogError, match=NO_RATE_MESSAGE[:20]):
        services.spec.add_line(admin, rev.id, part_id=part.id, price_usd_e4=10_000)


def test_migration_v19_keeps_parts(tmp_path):
    """Позиція з бази v18 після міграції має ціну грама 0, решта як була."""
    url = f"sqlite:///{(tmp_path / 'v18.db').as_posix()}"
    repos = open_database(url)
    repos.db.execute("DROP INDEX IF EXISTS ux_parts_name_key")
    repos.db.execute("ALTER TABLE catalog_parts DROP COLUMN print_price_g_cents")
    repos.db.execute("UPDATE schema_info SET version = 18")
    repos.db.execute("INSERT INTO catalog_parts (name, name_key, is_printed, print_weight_mg)"
                     " VALUES ('Кронштейн', 'кронштейн', 1, 5000)")
    repos.db.close()
    repos = open_database(url)
    assert repos.db.query_one("SELECT version FROM schema_info")["version"] == SCHEMA_VERSION
    [part] = repos.parts.list()
    assert (part.print_weight_mg, part.print_price_g_cents) == (5000, 0)
    repos.db.close()


# ---- вікна ----

@pytest.fixture
def qapp():
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


def test_part_dialog_price_per_gram(qapp, services, admin):
    from toolspec.ui.common import Session
    from toolspec.ui.parts_dialog import PartEditDialog

    part = services.parts.propose(admin, name="Кронштейн", is_printed=True,
                                  print_weight_mg=12_500, print_price_g_cents=240)
    dialog = PartEditDialog(part, session=Session(services, admin))
    box = dialog.print_box
    assert box.price_spin.value() == pytest.approx(2.4)
    assert box.cost_label.text() == "30,00 грн"
    box.price_spin.setValue(3.1)
    assert box.cost_label.text() == "38,75 грн"
    assert dialog.values()["print_price_g_cents"] == 310
    box.weight_spin.setValue(0)
    assert "потрібні вага" in box.cost_label.text()


def test_spec_dialog_locks_printed_price(qapp, services, admin, part):
    from toolspec.ui.common import Session
    from toolspec.ui.spec_line_dialog import SpecLineDialog

    services.rates.set(UsdRate(40.0, "22.12.2026"))
    printed = services.parts.propose(admin, name="Кронштейн", is_printed=True,
                                     print_weight_mg=12_500, print_price_g_cents=240)
    part("Гвинт")
    dialog = SpecLineDialog(Session(services, admin))
    dialog.select_part(printed.id)
    assert dialog.printed_price and dialog.price_edit.isReadOnly()
    assert dialog.price_edit.text() == "30,00"
    assert dialog.currency() == "UAH" and not dialog.currency_combo.isEnabled()
    assert "12,5 г по 2,40 грн/г" in dialog.printed_label.text()
    assert dialog.values()["price_uah_cents"] == 3000
    # Інша позиція знову відкриває поле ціни.
    dialog.select_part(dialog.name_combo.itemData(dialog.name_combo.findText("Гвинт")))
    assert not dialog.printed_price and dialog.currency_combo.isEnabled()
    assert dialog.printed_label.isHidden()
