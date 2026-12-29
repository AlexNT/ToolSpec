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
ширина аркуша A4 без полів близько 680 таких пікселів.

Поля, номери сторінок і саме малювання в table_pages.draw_pages.

Рядок специфікації не розривається між сторінками, а назви стовпців
повторюються на кожній (прохання Oleksii 29.12.2026). Для цього документ
будується двічі: перший раз для вимірювання (table_pages.plan_table), другий
за готовим планом, з окремою таблицею на кожну сторінку. Таблиця деталей,
які виготовляють (в обох звітах, 29.12.2026), стоїть під специфікацією і
ділиться так само; її місце відоме лише після розкладки специфікації, тому
з нею документ будується ще раз.
"""

from __future__ import annotations

import html
import re
from pathlib import Path
from urllib.parse import urlsplit

from PySide6.QtCore import QMarginsF, Qt, QUrl
from PySide6.QtGui import (
    QFont, QImage, QPagedPaintDevice, QPageLayout, QPageSize, QPdfWriter, QTextDocument,
)

from ..models import format_money, format_rate, format_weight
from ..services.guards import CatalogError
from ..services.report_service import ReportLine, SpecReport
from .table_pages import TablePlan, draw_pages, plan_table, set_widths, spec_tables

# Розміри фото на аркуші в логічних пікселях (див. опис модуля).
LINE_PHOTO_PX = 64     # мініатюра в рядку специфікації
ITEM_PHOTO_PX = 220    # фото виробу, по три в ряд
# Картинка в PDF зберігається вдвічі більшою за розмір на аркуші: при друці
# 300 dpi так ще не видно пікселів, а файл не росте від 12-мегапіксельних фото.
_QUALITY = 2
PDF_DPI = 300
MADE_TITLE = "Деталі, що виготовляються"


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


def _lines_html(doc: QTextDocument, report: SpecReport, plan: TablePlan | None) -> str:
    """Таблиця специфікації з рядком «Разом».

    plan None: одна таблиця, як її розкладе Qt. З планом: по таблиці на
    сторінку, кожна зі своєю шапкою і однаковими ширинами стовпців.
    """
    if report.full:
        headers = ["№", "Фото", "Назва", "КТ", "К-сть", "Од.", "Ціна, грн", "Сума, грн",
                   "Посилання", "Примітка"]
    else:
        headers = ["№", "Назва", "КТ", "К-сть", "Од.", "Ціна, грн", "Сума, грн"]
    # Числа праворуч, щоб копійки стояли одна під одною.
    right = {"К-сть", "Ціна, грн", "Сума, грн"}
    # Вузьким колонкам ширина задана, інакше Qt ділить її порівну і «№»
    # у скороченому звіті займає стільки ж, скільки назва.
    # У повному звіті десять стовпців, тож там вони ще вужчі, а шрифт таблиці
    # дрібніший (8 замість 9): інакше КТ і довгі слова в назвах рвуться.
    widths = ({"№": "3%", "К-сть": "5%", "Од.": "4%"} if report.full
              else {"№": "4%", "К-сть": "7%", "Од.": "6%"})
    font = ";font-size:8pt" if report.full else ""
    rows = []
    for n, line in enumerate(report.lines):
        values = {
            "№": str(line.position),
            "Назва": _name_cell(line),
            "КТ": _e(line.kt),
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
    return _paged_table("Специфікація", headers, widths, font, rows, plan)


def _made_html(report: SpecReport, plan: TablePlan | None) -> str:
    """Таблиця деталей, які виготовляють, із загальною вагою внизу.

    Номер той самий, що в специфікації вище, щоб рядок легко було знайти. Вагу
    програма зберігає лише для 3D друку, для решти в клітинках прочерк, а в
    підсумку сказано, скільки позицій у нього не ввійшло.
    """
    headers = ["№", "Назва", "КТ", "Виготовлення", "К-сть", "Вага однієї, г",
               "Загальна вага, г"]
    right = {"К-сть", "Вага однієї, г", "Загальна вага, г"}
    widths = {"№": "4%", "К-сть": "7%"}
    rows = []
    for line in report.made_lines:
        values = {
            "№": str(line.position),
            "Назва": _name_cell(line),
            "КТ": _e(line.kt),
            "Виготовлення": _e(line.manufacture),
            "К-сть": _qty(line.quantity),
            "Вага однієї, г": format_weight(line.weight_mg) if line.weight_mg else "-",
            "Загальна вага, г": format_weight(line.total_weight_mg) if line.weight_mg else "-",
        }
        rows.append("<tr>" + "".join(
            f'<td{" align=right" if h in right else ""}>{values[h]}</td>' for h in headers)
            + "</tr>")
    unknown = sum(1 for line in report.made_lines if not line.weight_mg)
    if unknown == len(report.made_lines):
        text = "Загальна вага: не вказана"
    else:
        total = sum(line.total_weight_mg for line in report.made_lines)
        text = f"Загальна вага: {format_weight(total)} г"
        if unknown:
            text += f" (позицій без вказаної ваги: {unknown})"
    rows.append(f'<tr><td colspan="{len(headers)}" align="right"><b>{text}</b></td></tr>')
    return _paged_table(MADE_TITLE, headers, widths, ";font-size:8pt", rows, plan)


def _paged_table(title: str, headers: list[str], widths: dict[str, str], font: str,
                 rows: list[str], plan: TablePlan | None) -> str:
    """Заголовок і таблиця з готових рядків <tr>, за планом поділена на сторінки.

    widths: ширини вузьких стовпців у відсотках; font: шматок CSS з кеглем.
    """
    def table(chunk: list[str], new_page: bool) -> str:
        # За планом ширини стовпців ставить build_document через set_widths,
        # а 100 % ширини таблиці дало б Qt привід змінити їх на свій розсуд.
        cells = [f'<th bgcolor="#e6e6e6"'
                 f'{f" width={widths[h]}" if h in widths and not plan else ""}>{h}</th>'
                 for h in headers]
        full_width = "" if plan else ' width="100%"'
        page_break = ";page-break-before:always" if new_page else ""
        # <thead> повторює шапку і всередині рядка, вищого за сторінку.
        return (f'<table border="1" cellpadding="3" cellspacing="0"{full_width}'
                f' style="border-collapse:collapse{font}{page_break}">'
                f'<thead><tr>{"".join(cells)}</tr></thead>{"".join(chunk)}</table>')

    if plan is None:
        return f"<h3>{title}</h3>" + table(rows, False)
    # Заголовок переходить на нову сторінку разом з таблицею.
    style = ' style="page-break-before:always"' if plan.new_page else ""
    return f"<h3{style}>{title}</h3>" + "".join(
        table(rows[start:end], n > 0) for n, (start, end) in enumerate(plan.pages))


def build_document(report: SpecReport, plan: TablePlan | None = None,
                   made_plan: TablePlan | None = None) -> QTextDocument:
    """Документ Qt зі звітом. Окремо від write_pdf, щоб тести бачили текст.

    plan і made_plan: розкладка по сторінках специфікації і таблиці
    виготовлених деталей; без плану таблиця одна.
    """
    doc = QTextDocument()
    font = QFont("Arial")
    font.setPointSizeF(9)
    doc.setDefaultFont(font)
    parts = [_header_html(report)]
    if report.full:
        parts.append(_item_photos_html(doc, report))
    if report.lines:
        parts.append(_lines_html(doc, report, plan))
        if report.made_lines:
            parts.append(_made_html(report, made_plan))
    elif report.skipped_lines:
        parts.append("<p>У специфікації немає рядків з галочкою"
                     " «Переносити у звіт для бухгалтерії».</p>")
    else:
        parts.append("<p>Специфікація порожня.</p>")
    if report.missing_photos:
        parts.append(f"<p><i>Фото недоступні: {report.missing_photos}. Файли не знайдено"
                     " в папці ToolSpec на Google Диску (можливо, ще не синхронізовано),"
                     " на їхньому місці прочерк.</i></p>")
    doc.setHtml("".join(parts))
    if plan:
        # Спершу йдуть частини специфікації, за ними таблиця деталей.
        tables, count = spec_tables(doc), len(plan.pages)
        for table in tables[:count]:
            set_widths(table, plan.widths)
        if made_plan:
            for table in tables[count:]:
                set_widths(table, made_plan.widths)
    return doc


def paged_document(report: SpecReport, device: QPagedPaintDevice) -> QTextDocument:
    """Документ, у якому таблиці вже поділено на сторінки аркуша device."""
    whole = build_document(report)
    if not report.lines:
        return whole
    plan = plan_table(whole, device)
    doc = build_document(report, plan)
    if report.made_lines:
        doc = build_document(report, plan, plan_table(whole, device, index=-1, placed=doc))
    return doc


def write_pdf(report: SpecReport, path: Path) -> Path:
    """Записує звіт у PDF (A4, книжкова орієнтація). Повертає шлях.

    Помилки: ReportError, якщо файл не записався. QPdfWriter про це сам не
    повідомляє, тому перевіряємо, що файл з'явився і непорожній.
    """
    path = Path(path)
    writer = QPdfWriter(str(path))
    writer.setResolution(PDF_DPI)
    writer.setTitle(report.title)
    writer.setCreator("ToolSpec")
    writer.setPageLayout(QPageLayout(
        QPageSize(QPageSize.PageSizeId.A4), QPageLayout.Orientation.Portrait,
        QMarginsF(0, 0, 0, 0),  # поля дає table_pages
        QPageLayout.Unit.Millimeter))
    # Час останнього запису: якщо файл уже був, перевіряємо, що його переписано.
    before = path.stat().st_mtime_ns if path.exists() else None
    draw_pages(paged_document(report, writer), writer)
    # Файл дописується і закривається, коли QPdfWriter знищено.
    del writer
    if not path.is_file() or path.stat().st_size == 0 or (
            before is not None and path.stat().st_mtime_ns == before):
        raise ReportError(f"Не вдалось записати PDF у {path}. Можливо, файл відкритий"
                          " в іншій програмі або немає прав на запис у цю папку.")
    return path
