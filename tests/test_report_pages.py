"""Таблиця специфікації у PDF на кількох сторінках (прохання Oleksii 29.12.2026).

Рядок не розривається, назви стовпців повторюються на кожній сторінці.
Текст у PDF під offscreen не малюється, тому сторінку рядка беремо з розкладки
документа (page_layout), а що вона збігається зі справжнім друком,
перевіряємо за кількістю сторінок готового PDF.
"""

from datetime import datetime

import pytest
from PySide6.QtCore import QBuffer, QMarginsF
from PySide6.QtGui import QColor, QImage, QPageLayout, QPageSize, QPdfWriter

from toolspec.export import spec_pdf
from toolspec.export.spec_pdf import build_document, write_pdf
from toolspec.export.table_pages import (
    MARGIN_MM, cell_rect, fit_widths, page_layout, plan_table, spec_tables, split_rows,
)
from toolspec.services.report_service import ReportLine, SpecReport


@pytest.fixture(autouse=True)
def qapp():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


def _png(width, height):
    image = QImage(width, height, QImage.Format.Format_RGB32)
    image.fill(QColor("#4488cc"))
    buffer = QBuffer()
    buffer.open(QBuffer.OpenModeFlag.WriteOnly)
    image.save(buffer, "PNG")
    return bytes(buffer.data())


def _report(full, count, item_photos=0, long_note=0):
    """Звіт з рядками різної висоти; long_note: номер рядка, вищого за аркуш."""
    photos = [_png(400, 300), _png(300, 400), None]
    lines = [ReportLine(
        n, f"Позиція {n}" + "<br>".join([" довга назва"] * (n % 4)), 2, "шт", 100, 200,
        note="\n".join(["примітка"] * (200 if n == long_note else n % 6)) if full else "",
        photo=photos[n % 3] if full else None) for n in range(1, count + 1)]
    return SpecReport(full, "ОС-1", "Стенд", "", "", "", "", datetime(2026, 12, 29), 40.0,
                      "29.12.2026", lines, [_png(800, 600)] * item_photos)


def _writer(path):
    writer = QPdfWriter(str(path))
    writer.setResolution(spec_pdf.PDF_DPI)
    writer.setPageLayout(QPageLayout(
        QPageSize(QPageSize.PageSizeId.A4), QPageLayout.Orientation.Portrait,
        QMarginsF(0, 0, 0, 0), QPageLayout.Unit.Millimeter))
    return writer


def _row_pages(doc, writer):
    """Для кожної таблиці список рядків, рядок це (перша, остання) сторінка."""
    paged = page_layout(doc, writer)
    result = []
    for table in spec_tables(paged):
        rows = []
        for row in range(table.rows()):
            rects = [cell_rect(paged, table, row, col) for col in range(table.columns())]
            rows.append((int(min(r.top() for r in rects) // writer.height()),
                         int(max(r.bottom() for r in rects) // writer.height())))
        result.append(rows)
    return result, paged.pageCount()


def _pdf_pages(path):
    from PySide6.QtPdf import QPdfDocument
    pdf = QPdfDocument()
    pdf.load(str(path))
    count = pdf.pageCount()
    pdf.close()
    return count


@pytest.mark.parametrize("full, count, item_photos", [
    (False, 150, 0), (True, 40, 0), (True, 40, 2), (True, 33, 5), (True, 12, 9), (True, 12, 12),
])
def test_rows_are_whole_and_header_repeats(tmp_path, full, count, item_photos):
    report = _report(full, count, item_photos)
    writer = _writer(tmp_path / "міряння.pdf")
    single = build_document(report)
    plan = plan_table(single, writer)
    doc = build_document(report, plan)
    tables, page_count = _row_pages(doc, writer)
    assert len(tables) > 1
    pages = [rows[0][0] for rows in tables]
    # Кожна таблиця починається з назв стовпців і вся лежить на своїй сторінці.
    assert pages == list(range(pages[0], pages[0] + len(tables)))
    for page, rows, table in zip(pages, tables, spec_tables(doc)):
        assert all(row == (page, page) for row in rows)
        assert table.cellAt(0, 0).firstCursorPosition().block().text() == "№"
    # Усі рядки на місці і по одному разу, після останньої сторінки порожніх немає.
    assert sum(len(rows) - 1 for rows in tables) == count + 1
    assert page_count == pages[-1] + 1
    assert _pdf_pages(write_pdf(report, tmp_path / "звіт.pdf")) == page_count


def test_without_plan_qt_breaks_rows(tmp_path):
    """Навіщо план: одна таблиця розриває рядки. Якщо це впаде, Qt навчився сам."""
    tables, _ = _row_pages(build_document(_report(True, 40, 2)), _writer(tmp_path / "x.pdf"))
    assert any(first != last for first, last in tables[0])


def test_row_taller_than_page_keeps_other_rows_whole(tmp_path):
    report = _report(True, 8, long_note=4)
    writer = _writer(tmp_path / "міряння.pdf")
    single = build_document(report)
    doc = build_document(report, plan_table(single, writer))
    tables, page_count = _row_pages(doc, writer)
    broken = [row for rows in tables for row in rows if row[0] != row[1]]
    assert len(broken) == 1
    # Шапка всередині надто високого рядка: її повторює сам Qt через <thead>.
    assert all(t.format().headerRowCount() == 1 for t in spec_tables(doc))
    assert _pdf_pages(write_pdf(report, tmp_path / "звіт.pdf")) == page_count


def test_one_line_report_is_one_page(tmp_path):
    assert _pdf_pages(write_pdf(_report(False, 1), tmp_path / "звіт.pdf")) == 1


@pytest.mark.parametrize("full", [True, False])
def test_long_kt_keeps_table_on_page(tmp_path, full):
    """КТ на 60 символів без пробілів не виштовхує таблицю за край аркуша."""
    report = _report(full, 30)
    for line in report.lines:
        line.kt = "Ш" * 60
    writer = _writer(tmp_path / "міряння.pdf")
    single = build_document(report)
    doc = build_document(report, plan_table(single, writer))
    paged = page_layout(doc, writer)
    for table in spec_tables(paged):
        width = paged.documentLayout().frameBoundingRect(table).width()
        # Запас 5 точок (0,4 мм) на округлення ширин стовпців.
        assert width <= writer.width() - 2 * MARGIN_MM / 25.4 * spec_pdf.PDF_DPI + 5
    tables, _ = _row_pages(doc, writer)
    assert all(first == last for rows in tables for first, last in rows)


def test_fit_widths():
    assert fit_widths([10, 20, 30], 60) == [10, 20, 30]
    # Зайве забирається лише в найширших стовпців.
    assert fit_widths([10, 100, 40], 90) == [10, 40, 40]
    assert fit_widths([10, 100, 100], 90) == [10, 40, 40]


def test_split_rows():
    assert split_rows([], 10, 10) == ([], False)
    assert split_rows([5, 5, 5], 10, 20) == ([(0, 2), (2, 3)], False)
    # На першій сторінці не лишилось місця: таблиця починається з нової.
    assert split_rows([5, 5], 4, 20) == ([(0, 2)], True)
    # Заголовок переходить разом з нею і займає там місце.
    assert split_rows([5, 5, 5], 4, 15, heading=3) == ([(0, 2), (2, 3)], True)
    # Рядок, вищий за сторінку, лежить окремо від сусідів.
    assert split_rows([5, 50, 5], 10, 20) == ([(0, 1), (1, 2), (2, 3)], False)
