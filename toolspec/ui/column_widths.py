"""Ширина стовпців, яку людина виставила мишею (29.12.2026, прохання Oleksii).

Кожне заповнення таблиці заново підганяє стовпці під вміст (table_fit.py),
тому ручна ширина губилась уже при переході на інший виріб. ColumnWidths
стежить за заголовком таблиці, запам'ятовує перетягнуті стовпці в Session
(звідти вони йдуть у toolspec.json, ключ column_widths, див. config.py) і
після підгонки повертає їх методом apply(). Стовпці, яких людина не чіпала,
далі мають ширину за вмістом.

Ширина записана за назвою стовпця, а не за номером: у новій версії програми
стовпці можуть з'явитись, зникнути чи помінятись місцями, і чужа ширина до
сусіда не потрапить. Перейменований стовпець починає з ширини за вмістом.

Подвійний клік по межі стовпця (у Qt це підгонка за вмістом) забуває ручну
ширину, інакше повернутись до автоматичної було б нічим.

Використовують items_panel.py, spec_tab.py, videos_tab.py, parts_dialog.py,
part_picker.py і users_dialog.py.
"""

from __future__ import annotations

from PySide6.QtCore import QEvent, QObject, Qt
from PySide6.QtWidgets import QAbstractItemView, QHeaderView, QTableView

from .common import Session

# Найменша ширина, яку відновлюємо, пікселі. Вужчий стовпець майже не видно,
# і людина вирішила б, що він зник.
MIN_COLUMN_WIDTH = 30


class ColumnWidths(QObject):
    """Пам'ять ширини стовпців однієї таблиці.

    view: QTableWidget або QTreeWidget; key: назва таблиці в налаштуваннях
    («spec», «items»...), міняти її не можна, бо збережене загубиться.
    """

    def __init__(self, view: QAbstractItemView, key: str, session: Session):
        super().__init__(view)
        self.view = view
        self.key = key
        self.session = session
        self.header: QHeaderView = (
            view.horizontalHeader() if isinstance(view, QTableView) else view.header())
        # sectionResized приходить і тоді, коли ширину ставить сама програма.
        # Ручною вважаємо лише зміну, поки на заголовку натиснута ліва кнопка.
        self._pressed = False
        self._resized: set[int] = set()
        # Типова прокрутка таблиці йде цілими стовпцями: у стовпця, ширшого за
        # таблицю, правої межі не видно, і звузити його назад було б неможливо.
        view.setHorizontalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.header.viewport().installEventFilter(self)
        self.header.sectionResized.connect(self._on_resized)
        self.header.sectionHandleDoubleClicked.connect(self._forget)

    def apply(self) -> None:
        """Ставить збережені ширини. Викликати після підгонки за вмістом."""
        saved = self.session.column_widths.get(self.key)
        if not saved:
            return
        limit = self._max_width()
        # Поки останній стовпець розтягується, його власну ширину не задати.
        # Після ввімкнення розтягування вона стає найменшою.
        stretch = self.header.stretchLastSection()
        self.header.setStretchLastSection(False)
        for col in range(self.header.count()):
            width = saved.get(self._name(col))
            if width is not None:
                self.header.resizeSection(col, max(MIN_COLUMN_WIDTH, min(width, limit)))
        self.header.setStretchLastSection(stretch)

    def eventFilter(self, watched, event) -> bool:  # noqa: N802 (ім'я з Qt)
        """Межі перетягування: від натискання до відпускання лівої кнопки."""
        if event.type() == QEvent.Type.MouseButtonPress:
            if event.button() == Qt.MouseButton.LeftButton:
                self._pressed = True
                self._resized.clear()
        elif event.type() == QEvent.Type.MouseButtonRelease and self._pressed:
            self._pressed = False
            self._remember()
        return False

    def _on_resized(self, col: int, _old: int, _new: int) -> None:
        if self._pressed:
            self._resized.add(col)

    def _remember(self) -> None:
        """Записує перетягнутий стовпець, один раз на перетягування.

        Разом з ним ширину могли змінити стовпці, що займають решту місця
        (останній або в режимі Stretch): людина їх не чіпала, їх пропускаємо.
        Останній записуємо, лише якщо тягнули саме його.
        """
        cols = {c for c in self._resized
                if self.header.sectionResizeMode(c) == QHeaderView.ResizeMode.Interactive}
        self._resized.clear()
        if self.header.stretchLastSection() and len(cols) > 1:
            cols.discard(self._last_visible())
        for col in cols:
            self.session.remember_column_width(
                self.key, self._name(col), self.header.sectionSize(col))

    def _forget(self, col: int) -> None:
        self.session.remember_column_width(self.key, self._name(col), None)

    def _name(self, col: int) -> str:
        """Заголовок стовпця, за ним ширина і записана."""
        return str(self.view.model().headerData(col, Qt.Orientation.Horizontal) or "")

    def _last_visible(self) -> int:
        return max((c for c in range(self.header.count())
                    if not self.header.isSectionHidden(c)), default=-1)

    def _max_width(self) -> int:
        """Не ширше за екран: ширину могли зберегти на більшому моніторі."""
        screen = self.view.screen()
        width = screen.availableGeometry().width() if screen else 0
        return max(width, MIN_COLUMN_WIDTH)
