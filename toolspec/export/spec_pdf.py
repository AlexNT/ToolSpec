"""Звіт по специфікації у PDF: повний (з фото) і скорочений.

Дані дає services/report_service.py (SpecReport), тут лише верстка. PDF
пишеться засобами Qt (QTextDocument з HTML і QPdfWriter), без reportlab
чи інших бібліотек: PySide6 і так лежить в exe, тож збірка не росте і
не з'являються нові залежності для PyInstaller. QtPdf (переглядач PDF) для
цього не потрібен, він у ToolSpec.spec виключений.

HTML у QTextDocument підтримує лише частину CSS: таблиці з border,
cellpadding і шириною у відсотках, кольори фону клітинок, font-size. Тому
верстка навмисно проста. Розміри картинок задаються в логічних пікселях
(96 на дюйм), при друці Qt сам переводить їх у роздільну здатність PDF;
ширина аркуша A4 без полів близько 700 таких пікселів.

Сторінки нумеруються самим QTextDocument.print_: він додає номер унизу,
коли розмір сторінки документа не задано (тому setPageSize тут не
викликається).
"""

from __future__ import annotations

import html
import re
from pathlib import Path
from urllib.parse import urlsplit

from PySide6.QtCore import QMarginsF, Qt, QUrl
from PySide6.QtGui import QFont, QImage, QPageLayout, QPageSize, QPdfWriter, QTextDocument

from ..models import format_money, format_rate
from ..services.guards import CatalogError
from ..services.report_service import ReportLine, SpecReport

# Розміри фото на аркуші в логічних пікселях (див. опис модуля).
LINE_PHOTO_PX = 64     # мініатюра в рядку специфікації
ITEM_PHOTO_PX = 220    # фото виробу, по три в ряд
# Картинка в PDF зберігається вдвічі більшою за розмір на аркуші: при друці
# 300 dpi так ще не видно пікселів, а файл не росте від 12-мегапіксельних фото.
_QUALITY = 2
PDF_DPI = 300
PAGE_MARGIN_MM = 12


class ReportError(CatalogError):
    """PDF не вдалось записати (файл відкритий у переглядачі, немає прав)."""


def _qty(value: float) -> str:
    # 2.0 як «2», 1.5 як «1,5», як і в таблиці специфікації.
    return f"{value:g}".replace(".", ",")


def _e(text: str) -> str:
    return html.escape(text or "")


def link_caption(url: str) -> str:
    """Що писати замість повної адреси: домен без www («rozetka.com.ua»).

    Повна адреса магазину на папері не читається і ламає ширину таблиці, а
    за доменом видно, де купувати; у PDF напис лишається клікабельним.
    """
    host = urlsplit(url).hostname or ""
    return host.removeprefix("www.") or url


def default_file_name(report: SpecReport) -> str:
    """Ім'я файлу за замовчуванням: «ОС-1 Стенд, специфікація.pdf».

    Символи, заборонені в іменах файлів Windows, замінюються на «_».
    """
    kind = "специфікація" if report.full else "специфікація скорочена"
    base = f"{report.code} {report.name}".strip()
    base = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", base).strip(" .")
    return f"{base}, {kind}.pdf" if base else f"{kind}.pdf"


def _rate_text(report: SpecReport) -> str:
    if report.rate is None:
        return ("недоступний: ціни рядків у $ у гривнях не пораховані,"
                " у таких клітинках прочерк")
    date = f" на {report.rate_date}" if report.rate_date else ""
    return f"{format_rate(report.rate)} грн за 1 ${date} (НБУ)"


def _header_html(report: SpecReport) -> str:
    rows = [
        ("Позначення", report.code),
        ("Назва", report.name),
        ("Каталог", report.folder or "-"),
        ("Автор", report.author or "-"),
    ]
    if report.full:
        rows.append(("Додав", report.added_by or "-"))
    rows += [
        ("Дата звіту", report.created_at.strftime("%d.%m.%Y %H:%M")),
        ("Курс долара", _rate_text(report)),
    ]
    if report.full and report.description.strip():
        rows.append(("Опис", report.description.strip()))
    body = "".join(
        f'<tr><td width="18%"><b>{_e(label)}</b></td>'
        # Переноси рядків в описі зберігаємо: у HTML звичайний \n зник би.
        f'<td>{_e(value).replace(chr(10), "<br>")}</td></tr>'
        for label, value in rows)
    return (f"<h2>{_e(report.title)}</h2>"
            f'<table cellpadding="2" cellspacing="0" width="100%">{body}</table>')


def _image_tag(doc: QTextDocument, key: str, data: bytes, size_px: int) -> str:
    """Кладе фото в ресурси документа і повертає <img>; «-», якщо фото не читається.

    Картинка зменшується до size_px * _QUALITY по більшій стороні, а на аркуші
    показується розміром size_px по більшій стороні, з тими ж пропорціями.
    """
    image = QImage.fromData(data)
    if image.isNull():
        return "-"
    limit = size_px * _QUALITY
    if image.width() > limit or image.height() > limit:
        image = image.scaled(limit, limit, Qt.AspectRatioMode.KeepAspectRatio,
                             Qt.TransformationMode.SmoothTransformation)
    url = QUrl(f"toolspec-img:{key}")
    doc.addResource(QTextDocument.ResourceType.ImageResource, url, image)
    scale = size_px / max(image.width(), image.height())
    width = max(1, round(image.width() * scale))
    height = max(1, round(image.height() * scale))
    return f'<img src="{url.toString()}" width="{width}" height="{height}">'


def _item_photos_html(doc: QTextDocument, report: SpecReport) -> str:
    if not report.item_photos:
        return ""
    cells = [_image_tag(doc, f"item{n}", data, ITEM_PHOTO_PX)
             for n, data in enumerate(report.item_photos)]
    rows = []
    for start in range(0, len(cells), 3):
        chunk = cells[start:start + 3] + [""] * (3 - len(cells[start:start + 3]))
        rows.append("<tr>" + "".join(
            f'<td width="33%" align="center">{cell}</td>' for cell in chunk) + "</tr>")
    return ('<h3>Фото виробу</h3><table cellpadding="4" cellspacing="0" width="100%">'
            + "".join(rows) + "</table>")


def _name_cell(line: ReportLine) -> str:
    name = _e(line.name)
    if line.designation:
        # Позначення лишилось лише у старих рядках, показуємо дрібно під назвою.
        name += f'<br><span style="font-size:7pt">{_e(line.designation)}</span>'
    return name


def _lines_html(doc: QTextDocument, report: SpecReport) -> str:
    if report.full:
        headers = ["№", "Фото", "Назва", "К-сть", "Од.", "Ціна, грн", "Сума, грн",
                   "Посилання", "Примітка"]
    else:
        headers = ["№", "Назва", "К-сть", "Од.", "Ціна, грн", "Сума, грн"]
    # Числа праворуч, щоб копійки стояли одна під одною.
    right = {"К-сть", "Ціна, грн", "Сума, грн"}
    # Вузьким колонкам ширина задана, інакше Qt ділить її порівну і «№»
    # у скороченому звіті займає стільки ж, скільки назва.
    widths = {"№": "4%", "К-сть": "7%", "Од.": "6%"}
    head = "".join(
        f'<th bgcolor="#e6e6e6"{f" width={widths[h]}" if h in widths else ""}>{h}</th>'
        for h in headers)
    rows = []
    for n, line in enumerate(report.lines):
        values = {
            "№": str(line.position),
            "Назва": _name_cell(line),
            "К-сть": _qty(line.quantity),
            "Од.": _e(line.unit),
            "Ціна, грн": format_money(line.unit_price_uah_cents),
            "Сума, грн": format_money(line.total_uah_cents),
        }
        if report.full:
            if line.photo:
                values["Фото"] = _image_tag(doc, f"line{n}", line.photo, LINE_PHOTO_PX)
            else:
                values["Фото"] = "-"
            # Колір задано явно: інакше Qt бере колір посилань з палітри
            # програми, і в темній темі на білому аркуші він ледь видно.
            values["Посилання"] = (f'<a href="{_e(line.url)}" style="color:#0645ad">'
                                   f'{_e(link_caption(line.url))}</a>'
                                   if line.url else "")
            values["Примітка"] = _e(line.note).replace("\n", "<br>")
        rows.append("<tr>" + "".join(
            f'<td{" align=right" if h in right else ""}>{values[h]}</td>' for h in headers)
            + "</tr>")
    total = report.total_uah_cents
    total_text = (f"{format_money(total)} грн" if total is not None
                  else "не пораховано, курс $ недоступний")
    span = len(headers)
    rows.append(f'<tr><td colspan="{span}" align="right"><b>Разом: {total_text}</b></td></tr>')
    return ('<h3>Специфікація</h3>'
            '<table border="1" cellpadding="3" cellspacing="0" width="100%"'
            ' style="border-collapse:collapse">'
            f"<tr>{head}</tr>" + "".join(rows) + "</table>")


def build_document(report: SpecReport) -> QTextDocument:
    """Документ Qt зі звітом. Окремо від write_pdf, щоб тести бачили текст."""
    doc = QTextDocument()
    font = QFont("Arial")
    font.setPointSizeF(9)
    doc.setDefaultFont(font)
    parts = [_header_html(report)]
    if report.full:
        parts.append(_item_photos_html(doc, report))
    if report.lines:
        parts.append(_lines_html(doc, report))
    else:
        parts.append("<p>Специфікація порожня.</p>")
    if report.missing_photos:
        parts.append(f"<p><i>Фото недоступні: {report.missing_photos}. Файли не знайдено"
                     " в папці ToolSpec на Google Диску (можливо, ще не синхронізовано),"
                     " на їхньому місці прочерк.</i></p>")
    doc.setHtml("".join(parts))
    return doc


def write_pdf(report: SpecReport, path: Path) -> Path:
    """Записує звіт у PDF (A4, книжкова орієнтація). Повертає шлях.

    Помилки: ReportError, якщо файл не записався. QPdfWriter про це сам не
    повідомляє, тому перевіряємо, що файл з'явився і непорожній.
    """
    path = Path(path)
    doc = build_document(report)
    writer = QPdfWriter(str(path))
    writer.setResolution(PDF_DPI)
    writer.setTitle(report.title)
    writer.setCreator("ToolSpec")
    writer.setPageLayout(QPageLayout(
        QPageSize(QPageSize.PageSizeId.A4), QPageLayout.Orientation.Portrait,
        QMarginsF(PAGE_MARGIN_MM, PAGE_MARGIN_MM, PAGE_MARGIN_MM, PAGE_MARGIN_MM),
        QPageLayout.Unit.Millimeter))
    # Час останнього запису: якщо файл уже був, перевіряємо, що його переписано.
    before = path.stat().st_mtime_ns if path.exists() else None
    doc.print_(writer)
    # Файл дописується і закривається, коли QPdfWriter знищено.
    del writer
    if not path.is_file() or path.stat().st_size == 0 or (
            before is not None and path.stat().st_mtime_ns == before):
        raise ReportError(f"Не вдалось записати PDF у {path}. Можливо, файл відкритий"
                          " в іншій програмі або немає прав на запис у цю папку.")
    return path
