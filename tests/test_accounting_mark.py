"""Помітна позначка бухгалтерського звіту в специфікації (прохання Oleksii 29.12.2026)."""

import pytest

pytest.importorskip("PySide6")

from PySide6.QtGui import QColor, QIcon  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from toolspec.ui.accounting_mark import (  # noqa: E402
    HEADER, HEADER_TIP, NO_COLOR, YES_COLOR, mark_icon,
)
from toolspec.ui.common import Session  # noqa: E402
from toolspec.ui.spec_tab import _HEADERS, SpecTab  # noqa: E402

COL = _HEADERS.index(HEADER)


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def _fill_color(icon, mode=QIcon.Mode.Normal) -> str:
    """Колір кружка: точка під верхнім краєм, де немає білого малюнка."""
    return icon.pixmap(20, 20, mode).toImage().pixelColor(10, 3).name()


def _tab(services, user, part):
    item = services.catalog.create_item(user, "ОС-1", "Стенд")
    rev = services.catalog.current_revision(item.id)
    services.spec.add_line(user, rev.id, part_id=part("Гвинт"), to_accounting=True)
    own = services.spec.add_line(user, rev.id, part_id=part("Втулка"), to_accounting=False)
    tab = SpecTab(Session(services, user))
    tab.show_revision(rev.id, True)
    return tab, rev, own


def test_included_and_excluded_lines_look_different(qapp, services, admin, part):
    tab, _, _ = _tab(services, admin, part)
    yes, no = tab.table.item(0, COL), tab.table.item(1, COL)
    assert (yes.text(), no.text()) == ("Так", "Ні")
    assert _fill_color(yes.icon()) == QColor(YES_COLOR).name()
    assert _fill_color(no.icon()) == QColor(NO_COLOR).name()
    assert yes.toolTip() == "Іде у звіт для бухгалтерії"
    assert no.toolTip() == "Не йде у звіт для бухгалтерії"
    assert tab.table.horizontalHeaderItem(COL).toolTip() == HEADER_TIP


def test_mark_follows_saved_flag(qapp, services, admin, part):
    tab, rev, own = _tab(services, admin, part)
    services.spec.update_line(admin, own, to_accounting=True)
    tab.show_revision(rev.id, True)
    assert tab.table.item(1, COL).text() == "Так"


def test_mark_keeps_color_on_selected_row(qapp):
    """Qt не підфарбовує значок у виділеному рядку."""
    assert _fill_color(mark_icon(True), QIcon.Mode.Selected) == QColor(YES_COLOR).name()


def test_click_on_mark_does_not_change_flag(qapp, services, admin, part):
    """Позначка лише показує значення: клік по ній нічого не зберігає."""
    tab, rev, _ = _tab(services, admin, part)
    tab.table.cellClicked.emit(1, COL)
    assert [line.to_accounting for line in services.spec.list_lines(rev.id)] == [True, False]
