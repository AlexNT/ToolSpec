"""Таблиця деталей, які виготовляють, у звітах PDF (прохання Oleksii 29.12.2026).

Загальна вага рядка це вага однієї деталі на кількість. Допоміжні функції для
розкладки по сторінках беремо з test_report_pages.py.
"""

from datetime import datetime

import pytest
from test_report_pages import _pdf_pages, _report, _row_pages, _writer

from toolspec.export.spec_pdf import MADE_TITLE, build_document, paged_document, write_pdf
from toolspec.export.table_pages import page_layout, spec_tables
from toolspec.models import format_weight


@pytest.fixture(autouse=True)
def qapp():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


def _cells(table, row):
    return [table.cellAt(row, col).firstCursorPosition().block().text()
            for col in range(table.columns())]


def _build(services, admin, parts, full=True):
    """Виріб з рядками (поля позиції, кількість) і звіт по ньому."""
    item = services.catalog.create_item(admin, "ОС-1", "Стенд")
    rev = services.catalog.current_revision(item.id)
    for fields, quantity in parts:
        part_id = services.parts.propose(admin, **fields).id
        services.spec.add_line(admin, rev.id, part_id=part_id, quantity=quantity,
                               unit_price_cents=100)
    return services.reports.build(item.id, full=full, now=datetime(2026, 12, 29))


PRINTED = {"name": "Корпус", "kt": "КТ-7", "manufacture": "print3d",
           "print_weight_mg": 12_500, "print_material": "PETG"}
BOUGHT = {"name": "Гвинт"}
TURNED = {"name": "Вісь", "manufacture": "turning"}


def test_table_lists_only_made_parts(services, admin):
    report = _build(services, admin, [
        (BOUGHT, 10), (PRINTED, 3), ({**PRINTED, "name": "Кришка", "kt": "",
                                      "print_weight_mg": 4_000}, 2)])
    doc = build_document(report)
    main, made = spec_tables(doc)
    assert _cells(made, 0) == ["№", "Назва", "КТ", "Виготовлення", "К-сть",
                               "Вага однієї, г", "Загальна вага, г"]
    # Номери ті самі, що в специфікації.
    assert _cells(made, 1) == ["2", "Корпус", "КТ-7", "3D друк, PETG", "3", "12,5", "37,5"]
    assert _cells(made, 2) == ["3", "Кришка", "", "3D друк, PETG", "2", "4", "8"]
    assert _cells(made, 3)[0] == "Загальна вага: 45,5 г"
    assert main.rows() == 5  # шапка, три позиції, «Разом»


def test_no_table_without_made_parts(services, admin):
    report = _build(services, admin, [(BOUGHT, 10)])
    doc = build_document(report)
    assert len(spec_tables(doc)) == 1 and MADE_TITLE not in doc.toPlainText()


def test_short_report_takes_only_accounting_parts(services, admin):
    """Деталь без галочки бухгалтерії не йде ні в таблицю, ні в загальну вагу."""
    item_id = _build(services, admin, [
        ({**PRINTED, "name": "Кришка"}, 5), (BOUGHT, 1), (PRINTED, 3)]).code
    item = next(i for i in services.catalog.list_items() if i.code == item_id)
    rev = services.catalog.current_revision(item.id)
    lines = services.spec.list_lines(rev.id)
    services.spec.update_line(admin, lines[0].id, to_accounting=False)
    doc = build_document(services.reports.build(item.id, full=False))
    made = spec_tables(doc)[1]
    # Номер 2, як у самому скороченому звіті, а не 3, як у програмі.
    assert _cells(made, 1) == ["2", "Корпус", "КТ-7", "3D друк, PETG", "3", "12,5", "37,5"]
    assert _cells(made, 2)[0] == "Загальна вага: 37,5 г"
    # Жодної виготовленої деталі з галочкою: таблиці немає.
    services.spec.update_line(admin, lines[2].id, to_accounting=False)
    doc = build_document(services.reports.build(item.id, full=False))
    assert len(spec_tables(doc)) == 1 and MADE_TITLE not in doc.toPlainText()


def test_parts_without_weight_are_named_in_total(services, admin):
    """Точіння ваги в базі не має: прочерк, і підсумок про це каже."""
    doc = build_document(_build(services, admin, [(PRINTED, 2), (TURNED, 4)]))
    made = spec_tables(doc)[1]
    assert _cells(made, 2) == ["2", "Вісь", "", "Точіння", "4", "-", "-"]
    assert _cells(made, 3)[0] == "Загальна вага: 25 г (позицій без вказаної ваги: 1)"


def test_no_weights_at_all(services, admin):
    doc = build_document(_build(services, admin, [(TURNED, 4)]))
    made = spec_tables(doc)[1]
    assert _cells(made, 2)[0] == "Загальна вага: не вказана"


def test_format_weight_of_big_totals():
    assert format_weight(12_500) == "12,5"
    assert format_weight(3_000) == "3"
    assert format_weight(1_234_567_800) == "1234567,8"


def _made_report(full, count):
    report = _report(full, count)
    for line in report.lines:
        line.manufacture, line.weight_mg = "3D друк, PETG", 1_500
    return report


# Від 1 до 45 рядків: друга таблиця починається в різних місцях аркуша,
# зокрема зовсім унизу, де під заголовком не лишилось місця.
@pytest.mark.parametrize("full, count", [
    *((True, n) for n in [*range(1, 20), 45]), *((False, n) for n in range(20, 40, 2))])
def test_made_table_rows_are_whole(tmp_path, full, count):
    report = _made_report(full, count)
    writer = _writer(tmp_path / "міряння.pdf")
    doc = paged_document(report, writer)
    tables, page_count = _row_pages(doc, writer)
    assert all(first == last for rows in tables for first, last in rows)
    # У кожній частині шапка, решта рядків по одному разу, плюс два підсумки.
    assert sum(len(rows) - 1 for rows in tables) == 2 * (count + 1)
    for table in spec_tables(doc):
        assert _cells(table, 0)[0] == "№"
    assert _pdf_pages(write_pdf(report, tmp_path / "звіт.pdf")) == page_count

    # Заголовок стоїть на тій самій сторінці, що й перша частина таблиці.
    paged = page_layout(doc, writer)
    block = paged.begin()
    while block.text() != MADE_TITLE:
        block = block.next()
    heading = paged.documentLayout().blockBoundingRect(block).top() // writer.height()
    first_made = next(rows for rows, table in zip(tables, spec_tables(doc))
                      if _cells(table, 0)[-1] == "Загальна вага, г")
    assert first_made[0][0] == heading
