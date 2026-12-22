"""Ширина стовпців таблиці за вмістом і вікно під таблицю (22.12.2026,
прохання Oleksii: «автоматично виставляти ширину стовпця по вмісту, а потім
підганяти ширину вікна»).

Раніше в «Номенклатурі» перший стовпець «Назва» мав режим Stretch: він
отримував лише залишок місця, і назви обрізались до «Гвинт ...». Тепер
усі стовпці в режимі Interactive (їх можна тягнути руками), ширину кожному
дає вміст, а розтягується лише останній стовпець, щоб справа не лишалось
порожнього місця.

Використовують parts_dialog.py, part_picker.py і users_dialog.py:
fit_columns після кожного заповнення таблиці, grow_window_to_table один
раз після першого показу вікна (з showEvent через QTimer, бо до показу
розміри віджетів ще не пораховані). Вікно лише ширшає, ніколи не
вужчає, і не виходить за доступну ширину екрана; розгорнуте вікно не
чіпається.
"""

from __future__ import annotations

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QHeaderView, QSplitter, QTableWidget, QWidget

# Найширший стовпець за вмістом, пікселі. Дуже довга назва чи примітка
# інакше розтягнула б таблицю на кілька екранів; решту видно в підказці
# клітинки і після ручного розширення стовпця.
MAX_COLUMN_WIDTH = 420
# Частка доступної ширини екрана, яку може зайняти вікно після розширення:
# трохи менше за весь екран, щоб вікно не лягало краєм на межу.
MAX_SCREEN_SHARE = 0.95


def fit_columns(table: QTableWidget, fixed: dict[int, int] | None = None) -> None:
    """Ширина кожного стовпця за вмістом і заголовком, не більше MAX_COLUMN_WIDTH.

    fixed: стовпці зі сталою шириною (номер -> пікселі), наприклад мініатюри
    фото, які resizeColumnsToContents підігнав би під саму картинку.
    Останній видимий стовпець тягнеться на решту ширини таблиці.
    """
    header = table.horizontalHeader()
    header.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
    # Останній стовпець у режимі розтягування не дає себе виміряти, тому на
    # час підгонки розтягування вимикається.
    header.setStretchLastSection(False)
    table.resizeColumnsToContents()
    for col in range(table.columnCount()):
        if table.columnWidth(col) > MAX_COLUMN_WIDTH:
            table.setColumnWidth(col, MAX_COLUMN_WIDTH)
    for col, width in (fixed or {}).items():
        table.setColumnWidth(col, width)
    header.setStretchLastSection(True)


def needed_width(table: QTableWidget) -> int:
    """Ширина таблиці, при якій усі видимі стовпці вміщаються без прокрутки.

    Сума ширин стовпців (для останнього, що розтягується, ширина за
    вмістом), плюс номери рядків зліва, рамка і місце під вертикальну
    смугу прокрутки (вона з'являється, коли рядків багато).
    """
    header = table.horizontalHeader()
    visible = [c for c in range(table.columnCount()) if not table.isColumnHidden(c)]
    total = 0
    for col in visible:
        width = table.columnWidth(col)
        if col == visible[-1]:
            # Розтягнутий останній стовпець зараз може бути ширшим за потрібне.
            width = min(max(table.sizeHintForColumn(col), header.sectionSizeHint(col)),
                        MAX_COLUMN_WIDTH)
        total += width
    if table.verticalHeader().isVisible():
        total += table.verticalHeader().width()
    total += 2 * table.frameWidth()
    total += table.verticalScrollBar().sizeHint().width()
    return total


def grow_window_to_table(table: QTableWidget, splitter: QSplitter | None = None) -> int:
    """Розширює вікно таблиці так, щоб таблиця вмістила всі стовпці.

    splitter: роздільник, в одній з частин якого стоїть таблиця; приріст
    ширини віддається саме цій частині, а не ділиться між усіма.
    Повертає, на скільки пікселів розширено вікно (0: не треба або нікуди).
    """
    window = table.window()
    if window.isMaximized() or window.isFullScreen():
        return 0
    extra = needed_width(table) - table.width()
    if extra <= 0:
        return 0
    screen = window.screen()
    limit = int(screen.availableGeometry().width() * MAX_SCREEN_SHARE) if screen else None
    new_width = window.width() + extra
    if limit is not None:
        new_width = min(new_width, max(limit, window.width()))
    grown = new_width - window.width()
    if grown <= 0:
        return 0
    old_sizes = splitter.sizes() if splitter is not None else None
    window.resize(new_width, window.height())
    if splitter is not None:
        index = _splitter_index(splitter, table)
        if index is not None:
            sizes = list(old_sizes)
            sizes[index] += grown
            splitter.setSizes(sizes)
    _keep_on_screen(window)
    return grown


def _splitter_index(splitter: QSplitter, widget: QWidget) -> int | None:
    """Номер частини роздільника, усередині якої лежить widget."""
    for index in range(splitter.count()):
        part = splitter.widget(index)
        if part is widget or part.isAncestorOf(widget):
            return index
    return None


def _keep_on_screen(window: QWidget) -> None:
    """Зсуває вікно ліворуч, якщо після розширення воно вилізло за правий край екрана."""
    screen = window.screen()
    if screen is None:
        return
    area = screen.availableGeometry()
    frame = window.frameGeometry()
    if frame.right() > area.right():
        window.move(max(area.left(), window.x() - (frame.right() - area.right())), window.y())


def grow_after_show(table: QTableWidget, splitter: QSplitter | None = None) -> None:
    """grow_window_to_table після того, як Qt розкладе щойно показане вікно.

    Викликати з showEvent вікна один раз: до першого показу ширина таблиці
    ще не порахована, а таймер з нулем спрацьовує після обробки подій показу.
    """
    QTimer.singleShot(0, lambda: grow_window_to_table(table, splitter))

