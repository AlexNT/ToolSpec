"""Розкладка таблиць звіту по сторінках PDF без розриву рядків.

QTextDocument сам ріже рядок таблиці на межі сторінки: частина тексту чи
фото лишається внизу, решта їде на наступну. Заборони розриву рядка в Qt
немає (page-break-inside не підтримується, а примусовий розрив усередині
клітинок дає порожні сторінки, перевірено на Qt 6.12). Тому spec_pdf.py
робить це у два проходи: спершу документ з однією таблицею вимірюється тут
(plan_table), а потім будується заново, з окремою таблицею на кожну
сторінку. Кожна з них починається рядком назв стовпців, а ширини стовпців
задані однаковими, щоб таблиця не «стрибала» між сторінками.

Вимірюється і малюється та сама розкладка (page_layout), тому рядки в PDF
лежать саме там, де їх порахували. Тести: tests/test_report_pages.py.
"""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import QRectF, QSizeF, Qt
from PySide6.QtGui import (
    QAbstractTextDocumentLayout, QColor, QGuiApplication, QPagedPaintDevice, QPainter, QPalette,
    QTextDocument, QTextLength, QTextTable,
)

# Поле з кожного боку аркуша. До 29.12.2026 виходило 32 мм (12 своїх і 20 від
# print_), різницю віддано таблиці під стовпець «КТ».
MARGIN_MM = 15
# Висота «нескінченної» сторінки для вимірювання рядків без розривів. Qt
# тримає координати в 1/64 пікселя в int32, тобто до 33 млн; беремо з запасом.
_ENDLESS_PX = 10_000_000
# Запас унизу сторінки в логічних пікселях: рамка окремої
# таблиці, округлення і порожній абзац, який Qt ставить між таблицями.
_SPARE_PX = 6


@dataclass
class TablePlan:
    """Як розкласти таблицю.

    widths: ширини стовпців у логічних пікселях екрана.
    pages: межі порцій рядків без шапки, [початок, кінець), одна на сторінку.
    new_page: True, якщо вже першу порцію треба почати з нової сторінки, бо
    після шапки звіту і фото не лишилось місця навіть на один рядок.
    """

    widths: list[float]
    pages: list[tuple[int, int]]
    new_page: bool


def _screen_dpi() -> float:
    """Скільки логічних пікселів у дюймі вважає Qt, зазвичай 96.

    У цих пікселях задаються розміри в документі, і Qt множить їх на
    відношення роздільної здатності принтера до цього числа.
    """
    return QGuiApplication.primaryScreen().logicalDotsPerInchY()


def page_layout(doc: QTextDocument, device: QPagedPaintDevice,
                endless: bool = False) -> QTextDocument:
    """Копія документа, розкладена на аркуші device з полями MARGIN_MM.

    endless: одна нескінченна сторінка, щоб виміряти рядки без розривів.
    Копія живе не довше за doc: PySide видаляє її разом з ним.
    """
    copy = doc.clone()
    copy.documentLayout().setPaintDevice(device)
    root = copy.rootFrame().frameFormat()
    # У логічних пікселях: на роздільну здатність принтера множить сам Qt.
    root.setMargin(MARGIN_MM / 25.4 * _screen_dpi())
    copy.rootFrame().setFrameFormat(root)
    height = _ENDLESS_PX if endless else device.height()
    copy.setPageSize(QSizeF(device.width(), height))
    return copy


def draw_pages(doc: QTextDocument, writer: QPagedPaintDevice) -> None:
    """Малює документ у PDF по сторінках, з номером унизу праворуч.

    Замість QTextDocument.print_: той сам вирішує, які додати поля, і його
    розкладка розходилась з виміряною тут (рядок вискакував на зайву
    сторінку). Поля самого writer мають бути нульові.
    """
    paged = page_layout(doc, writer)
    width, height = writer.width(), writer.height()
    margin = MARGIN_MM / 25.4 * writer.logicalDpiY()
    painter = QPainter(writer)
    painter.setFont(doc.defaultFont())
    try:
        for page in range(paged.pageCount()):
            if page:
                writer.newPage()
            painter.save()
            painter.translate(0, -page * height)
            context = QAbstractTextDocumentLayout.PaintContext()
            context.clip = QRectF(0, page * height, width, height)
            # Чорний явно: у темній темі текст палітри білий.
            context.palette.setColor(QPalette.ColorRole.Text, QColor("black"))
            painter.setClipRect(context.clip)
            paged.documentLayout().draw(painter, context)
            painter.restore()
            painter.setPen(QColor("black"))
            painter.drawText(QRectF(margin, height - margin, width - 2 * margin, margin * 0.7),
                             int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter),
                             str(page + 1))
    finally:
        painter.end()


def spec_tables(doc: QTextDocument) -> list[QTextTable]:
    """Таблиці специфікації і виготовлених деталей: лише в них є рядок назв
    стовпців (<thead>)."""
    return [frame for frame in doc.rootFrame().childFrames()
            if isinstance(frame, QTextTable) and frame.format().headerRowCount()]


def cell_rect(doc: QTextDocument, table: QTextTable, row: int, column: int) -> QRectF:
    """Прямокутник вмісту клітинки (без її відступів) у пікселях пристрою."""
    cell = table.cellAt(row, column)
    layout = doc.documentLayout()
    block = cell.firstCursorPosition().block()
    last = cell.lastCursorPosition().block()
    rect = layout.blockBoundingRect(block)
    while block != last:
        block = block.next()
        rect = rect.united(layout.blockBoundingRect(block))
    return rect


def split_rows(heights: list[float], first_space: float, space: float, heading: float = 0
               ) -> tuple[list[tuple[int, int]], bool]:
    """Ділить рядки на сторінки: скільки цілих рядків вміщується, стільки й кладе.

    heights: висоти рядків без шапки; first_space і space: місце для них на
    першій сторінці таблиці і на наступних, шапку вже віднято.
    heading: висота заголовка над таблицею, він займає місце на новій сторінці,
    якщо таблиця переходить туди вся.
    Рядок, вищий за цілу сторінку, без розриву не показати: він отримує
    власну порцію, і Qt ділить його сам, повторюючи шапку.
    Повертає порції і ознаку, що перша починається з нової сторінки.
    """
    if not heights:
        return [], False
    new_page = heights[0] > first_space
    left = space - heading if new_page else first_space
    pages, start = [], 0
    for row, height in enumerate(heights):
        # Після надто високого рядка left від'ємний, тож наступний рядок
        # сам потрапляє на нову сторінку.
        if row > start and height > left:
            pages.append((start, row))
            start, left = row, space
        left -= height
    pages.append((start, len(heights)))
    return pages, new_page


def fit_widths(widths: list[float], available: float) -> list[float]:
    """Втискає стовпці в ширину аркуша, звужуючи лише найширші.

    Qt не робить стовпець вужчим за найдовше слово, тож КТ чи назва без
    пробілів виштовхнули б таблицю за край. Шукаємо межу, до якої обрізати
    широкі стовпці: сума min(ширина, межа) дорівнює available. Довге слово в
    такому стовпці Qt переносить посередині. Вузькі стовпці не змінюються.
    """
    # Кожен стовпець отримав добавку 0,05, на неї не зважаємо.
    if sum(widths) <= available + 0.1 * len(widths):
        return widths
    left, limit = available, 0.0
    for n, width in enumerate(sorted(widths)):
        limit = left / (len(widths) - n)
        if width >= limit:
            break
        left -= width
    return [min(width, limit) for width in widths]


def plan_table(doc: QTextDocument, device: QPagedPaintDevice, index: int = 0,
               placed: QTextDocument | None = None) -> TablePlan:
    """Вимірює таблицю і розкладає її рядки по сторінках.

    doc: документ без плану, де кожна таблиця ще ціла.
    index: номер таблиці серед spec_tables, від'ємний рахує з кінця.
    placed: документ, у якому попередні таблиці вже розкладено за їхніми
    планами. З нього береться лише місце на аркуші, де починається ця. Рядки в
    ньому не міряти: з примусовими розривами «нескінченні» сторінки множаться
    і координати виходять за межі int32 (див. _ENDLESS_PX).

    Перший рядок таблиці має бути шапкою (<thead>), останній сумою, між ними
    хоча б одна позиція.
    """
    scale = device.logicalDpiY() / _screen_dpi()
    endless = page_layout(doc, device, endless=True)
    table = spec_tables(endless)[index]
    fmt = table.format()
    # Відступ клітинки з двох боків і рамка: скільки додати до вмісту.
    extra = (2 * fmt.cellPadding() + fmt.border()) * scale

    # Ширина стовпця для Qt включає відступи і рамку. Мала добавка, щоб після
    # округлення до 1/64 пікселя найдовше слово стовпця не перенеслось.
    widths = [(cell_rect(endless, table, 0, col).width() + extra) / scale + 0.05
              for col in range(table.columns())]
    side = endless.rootFrame().frameFormat().leftMargin()
    fitted = fit_widths(widths, device.width() / scale - 2 * side - fmt.border())
    if fitted != widths:
        # Рядки стали вищими, тож міряємо їх уже з новими ширинами.
        widths = fitted
        set_widths(table, widths)

    tops = [min(cell_rect(endless, table, row, col).top() for col in range(table.columns()))
            for row in range(table.rows())]
    last = table.rows() - 1
    bottom = max(cell_rect(endless, table, last, col).bottom()
                 for col in range(table.columns()))
    tops.append(bottom + extra)
    heights = [below - top for top, below in zip(tops, tops[1:])]
    # Рядок «Разом» тримаємо разом з останньою позицією, щоб він не лишився
    # на окремій сторінці сам.
    total = heights.pop()
    heights[-1] += total

    # Скільки займе заголовок, якщо піде на нову сторінку: він сам і його відступи.
    title = endless.findBlock(table.firstPosition() - 1)
    title_top = endless.documentLayout().blockBoundingRect(title).top()
    title_height = (endless.documentLayout().frameBoundingRect(table).top() - title_top
                    + title.blockFormat().topMargin() * scale)

    # Де таблиця починається насправді: фото виробу могли піти на іншу сторінку.
    paged = page_layout(placed or doc, device)
    start_table = spec_tables(paged)[index]
    top = paged.documentLayout().frameBoundingRect(start_table).top()
    page_height = device.height()
    margin = paged.rootFrame().frameFormat().topMargin() * scale
    spare = _SPARE_PX * scale
    space = page_height - 2 * margin - heights[0] - spare
    first_space = page_height - margin - top % page_height - heights[0] - spare
    # Заголовок над таблицею міг лишитись унизу попередньої сторінки сам. Тоді
    # місця «немає», і він перейде на нову сторінку разом з таблицею.
    heading = paged.findBlock(start_table.firstPosition() - 1)
    heading_top = paged.documentLayout().blockBoundingRect(heading).top()
    if heading_top // page_height != top // page_height:
        first_space = -1
    pages, new_page = split_rows(heights[1:], first_space, space, title_height)
    start, end = pages[-1]
    pages[-1] = (start, end + 1)  # рядок «Разом»
    return TablePlan(widths, pages, new_page)


def set_widths(table: QTextTable, widths: list[float]) -> None:
    """Задає ширини стовпців таблиці (логічні пікселі, дробові).

    Через формат, а не атрибут width у HTML: той приймає лише цілі.
    """
    fmt = table.format()
    fmt.setColumnWidthConstraints(
        [QTextLength(QTextLength.Type.FixedLength, width) for width in widths])
    table.setFormat(fmt)
