"""Ширина стовпців за вмістом і вікно під таблицю (прохання Oleksii 22.12.2026).

У «Номенклатурі» назви обрізались до «Гвинт ...», бо стовпець «Назва»
лише розтягувався на залишок місця. Тепер кожен стовпець має ширину за
вмістом, а вікно після показу ширшає, щоб таблиця вміщалась цілком.
"""

import pytest

pytest.importorskip("PySide6")

from PySide6.QtWidgets import (  # noqa: E402
    QApplication, QSplitter, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from toolspec.ui import table_fit  # noqa: E402
from toolspec.ui.common import Session  # noqa: E402

LONG = "Гвинт з циліндричною головкою і внутрішнім шестигранником М3x12 DIN 912"


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def _table(texts, columns=3):
    table = QTableWidget(len(texts), columns)
    for row, text in enumerate(texts):
        for col in range(columns):
            table.setItem(row, col, QTableWidgetItem(text if col == 0 else "так"))
    return table


def test_columns_fit_content(qapp):
    table = _table(["Гайка М3", "Гвинт М3x12 DIN 912"])
    table_fit.fit_columns(table)
    assert table.columnWidth(0) >= table.sizeHintForColumn(0)
    assert table.horizontalHeader().stretchLastSection()


def test_very_long_text_is_capped(qapp):
    table = _table([LONG * 3])
    table_fit.fit_columns(table, fixed={2: 50})
    assert table.columnWidth(0) == table_fit.MAX_COLUMN_WIDTH
    assert table.columnWidth(2) == 50


def test_window_grows_but_stays_on_screen(qapp):
    window = QWidget()
    splitter = QSplitter()
    left = QWidget()
    table = _table([LONG, "Гайка"])
    splitter.addWidget(left)
    splitter.addWidget(table)
    QVBoxLayout(window).addWidget(splitter)
    window.resize(300, 200)
    splitter.setSizes([100, 200])
    window.show()
    qapp.processEvents()
    table_fit.fit_columns(table)
    left_before = splitter.sizes()[0]
    grown = table_fit.grow_window_to_table(table, splitter)
    qapp.processEvents()
    limit = int(window.screen().availableGeometry().width() * table_fit.MAX_SCREEN_SHARE)
    assert grown > 0
    assert window.width() <= max(limit, 300)
    # Приріст пішов таблиці, а не лівій частині.
    assert abs(splitter.sizes()[0] - left_before) <= 2
    window.close()


def test_window_never_shrinks(qapp):
    window = QWidget()
    table = _table(["Гайка"], columns=1)
    QVBoxLayout(window).addWidget(table)
    window.resize(700, 300)
    window.show()
    qapp.processEvents()
    table_fit.fit_columns(table)
    assert table_fit.grow_window_to_table(table) == 0
    assert window.width() == 700
    window.close()


def test_parts_dialog_name_not_cut(qapp, services, admin):
    """Стовпець «Назва» у «Номенклатурі» тепер за вмістом, а не залишком місця."""
    from toolspec.ui.parts_dialog import PartsDialog

    services.parts.propose(admin, name="Гвинт М3x12 DIN 912 з потайною головкою")
    services.parts.propose(admin, name="Гайка")
    dialog = PartsDialog(Session(services, admin))
    dialog.show()
    qapp.processEvents()
    width = dialog.table.columnWidth(0)
    assert width >= min(dialog.table.sizeHintForColumn(0), table_fit.MAX_COLUMN_WIDTH)
    dialog.close()
