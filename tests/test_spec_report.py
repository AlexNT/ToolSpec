"""Звіти по специфікації: повний з фото і скорочений (прохання Oleksii 18.12.2026).

Курс НБУ підставляється вручну, мережа не потрібна. PDF пишеться в tmp_path.
Текст у PDF без дисплея (offscreen) не перевіряємо: шрифтів там немає, тому
зміст звіту дивимось через QTextDocument (build_document).
"""

from datetime import datetime

import pytest

from toolspec.export.spec_pdf import (
    ReportError, build_document, default_file_name, link_caption, write_pdf,
)
from toolspec.services.exchange_rate import UsdRate
from toolspec.services.guards import CatalogError


@pytest.fixture(autouse=True)
def qapp():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


def _item(services, user, part, photo_file):
    """Виріб з двома рядками: гвинт з фото позиції і кабель без фото."""
    services.rates.set(UsdRate(40.0, "18.12.2026"))
    item = services.catalog.create_item(user, "ОС-1", "Стенд", description="Для перевірки",
                                        author="Петренко")
    rev = services.catalog.current_revision(item.id)
    screw = part("Гвинт")
    services.parts.set_photo(user, screw, photo_file.read_bytes(), ".png")
    services.spec.add_line(user, rev.id, part_id=screw, quantity=4, price_usd_e4=12_500,
                           url="https://www.example.com/a?b=1", note="нержавійка")
    services.spec.add_line(user, rev.id, part_id=part("Кабель"), quantity=1.5, unit="м",
                           price_uah_cents=4_000)
    services.media.add_photo(user, rev.id, photo_file)
    return item


def test_full_report_data(services, admin, part, photo_file):
    item = _item(services, admin, part, photo_file)
    report = services.reports.build(item.id, full=True, now=datetime(2026, 12, 18, 10, 0))
    assert (report.code, report.name, report.author) == ("ОС-1", "Стенд", "Петренко")
    assert report.rate == 40.0 and report.rate_date == "18.12.2026"
    assert [line.name for line in report.lines] == ["Гвинт", "Кабель"]
    # 1,25 $ * 40 = 50 грн за штуку, 4 шт = 200 грн; кабель 40 грн * 1,5 = 60 грн.
    assert report.lines[0].unit_price_uah_cents == 5_000
    assert report.lines[0].total_uah_cents == 20_000
    assert report.total_uah_cents == 26_000
    assert report.lines[0].photo == photo_file.read_bytes()
    assert report.lines[1].photo is None and not report.lines[1].photo_missing
    assert len(report.item_photos) == 1
    assert report.missing_photos == 0


def test_short_report_has_no_photos(services, admin, part, photo_file):
    item = _item(services, admin, part, photo_file)
    report = services.reports.build(item.id, full=False)
    assert report.item_photos == []
    assert all(line.photo is None for line in report.lines)
    text = build_document(report).toPlainText()
    assert "Гвинт" in text and "260,00 грн" in text
    # У скороченому немає колонок посилання, примітки і фото.
    assert "Посилання" not in text and "нержавійка" not in text and "Фото" not in text


def test_reports_show_part_kt(services, admin, part, photo_file):
    """КТ береться з позиції номенклатури; без нього клітинка порожня."""
    item = _item(services, admin, part, photo_file)
    services.parts.update(admin, part("Гвинт"), kt="КТ-0042")
    for full in (True, False):
        report = services.reports.build(item.id, full=full)
        assert [line.kt for line in report.lines] == ["КТ-0042", ""]
        text = build_document(report).toPlainText()
        assert "КТ\n" in text and "КТ-0042" in text


def test_report_line_without_part_has_empty_kt(services, admin, part, photo_file):
    """Старий рядок без позиції номенклатури звіт не ламає."""
    item = _item(services, admin, part, photo_file)
    services.repos.db.execute("UPDATE spec_lines SET part_id = NULL")
    for full in (True, False):
        assert [x.kt for x in services.reports.build(item.id, full=full).lines] == ["", ""]


def test_short_report_only_accounting_lines(services, admin, part, photo_file):
    """Без галочки «Переносити у звіт для бухгалтерії» рядок лише в повному звіті."""
    item = _item(services, admin, part, photo_file)
    rev = services.catalog.current_revision(item.id)
    screw = services.spec.list_lines(rev.id)[0]
    services.spec.update_line(admin, screw.id, to_accounting=False)
    short = services.reports.build(item.id, full=False)
    # Гвинт (200 грн) відкинуто, сума лише за кабелем, номери без пропуску.
    assert [(line.position, line.name) for line in short.lines] == [(1, "Кабель")]
    assert short.total_uah_cents == 6_000 and short.skipped_lines == 1
    assert "Гвинт" not in build_document(short).toPlainText()
    full = services.reports.build(item.id, full=True)
    assert [line.name for line in full.lines] == ["Гвинт", "Кабель"]
    assert full.total_uah_cents == 26_000


def test_short_report_without_accounting_lines(services, admin, part, photo_file, tmp_path):
    """Жодної галочки: замість таблиці пояснення, PDF усе одно пишеться."""
    item = _item(services, admin, part, photo_file)
    rev = services.catalog.current_revision(item.id)
    for line in services.spec.list_lines(rev.id):
        services.spec.update_line(admin, line.id, to_accounting=False)
    report = services.reports.build(item.id, full=False)
    text = build_document(report).toPlainText()
    assert report.lines == [] and "немає рядків з галочкою" in text and "Разом" not in text
    assert write_pdf(report, tmp_path / "звіт.pdf").is_file()


def test_full_report_document_text(services, admin, part, photo_file):
    item = _item(services, admin, part, photo_file)
    text = build_document(services.reports.build(item.id, full=True)).toPlainText()
    for expected in ("ОС-1", "Петренко", "40,0000 грн за 1 $ на 18.12.2026",
                     "example.com", "нержавійка", "Фото виробу", "Разом: 260,00 грн"):
        assert expected in text


def test_missing_photo_file_gives_dash(services, admin, part, photo_file, tmp_path):
    """Файл фото зник з папки Диска: звіт будується, фото рахуються як недоступні."""
    item = _item(services, admin, part, photo_file)
    for path in (tmp_path / "store").rglob("*.png"):
        path.unlink()
    report = services.reports.build(item.id, full=True)
    assert report.lines[0].photo is None and report.lines[0].photo_missing
    assert report.item_photos == []
    assert report.missing_photos == 2
    assert "Фото недоступні: 2" in build_document(report).toPlainText()


def test_report_without_rate(services, admin, part, photo_file):
    item = _item(services, admin, part, photo_file)
    services.rates.set(None)
    report = services.reports.build(item.id, full=False)
    assert report.lines[0].total_uah_cents is None
    assert report.total_uah_cents is None
    assert "курс $ недоступний" in build_document(report).toPlainText()


def test_report_unknown_item(services, admin):
    with pytest.raises(CatalogError):
        services.reports.build(999, full=True)


def test_viewer_can_build_report(services, admin, viewer, part, photo_file):
    item = _item(services, admin, part, photo_file)
    assert services.reports.build(item.id, full=True).lines


def test_write_pdf(services, admin, part, photo_file, tmp_path):
    item = _item(services, admin, part, photo_file)
    for full in (True, False):
        report = services.reports.build(item.id, full=full)
        path = write_pdf(report, tmp_path / default_file_name(report))
        assert path.read_bytes().startswith(b"%PDF")


def test_write_pdf_to_missing_folder_fails(services, admin, part, photo_file, tmp_path):
    item = _item(services, admin, part, photo_file)
    report = services.reports.build(item.id, full=False)
    with pytest.raises(ReportError):
        write_pdf(report, tmp_path / "немає" / "звіт.pdf")


def test_file_name_and_link_caption(services, admin):
    item = services.catalog.create_item(admin, "ОС/2", 'Стенд "А"')
    report = services.reports.build(item.id, full=False)
    assert default_file_name(report) == "ОС_2 Стенд _А_, специфікація скорочена.pdf"
    assert link_caption("https://www.rozetka.com.ua/x/y") == "rozetka.com.ua"
    assert link_caption("не адреса") == "не адреса"


def test_spec_tab_report_buttons(services, admin, part, photo_file, tmp_path, monkeypatch):
    """Кнопка у вкладці пише PDF у вибраний файл і відкриває його."""
    from toolspec.ui import report_export
    from toolspec.ui.common import Session
    from toolspec.ui.spec_tab import SpecTab

    item = _item(services, admin, part, photo_file)
    opened = []
    target = tmp_path / "звіт.pdf"
    monkeypatch.setattr(report_export, "_ask_path", lambda parent, suggested: target)
    monkeypatch.setattr(report_export, "_open_file", opened.append)
    tab = SpecTab(Session(services, admin))
    assert not tab.report_btn.isEnabled()
    # Підписи кнопок з 21.12.2026 (прохання Oleksii): «Звіт повний» замість «Звіт PDF».
    assert (tab.report_btn.text(), tab.short_report_btn.text()) == ("Звіт повний...",
                                                                "Звіт скорочений...")
    tab.show_revision(services.catalog.current_revision(item.id).id, True)
    assert tab.report_btn.isEnabled() and tab.short_report_btn.isEnabled()
    tab.report_btn.click()
    assert target.is_file() and opened == [target]
    # Скасування в діалозі: файлу немає, нічого не відкривається.
    assert report_export.export_spec_report(
        tab, tab.session, item.id, False, ask_path=lambda parent, suggested: None,
        open_file=opened.append) is None
    assert opened == [target]
