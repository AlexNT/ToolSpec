"""Головне вікно вміщається на малому екрані (прохання Oleksii 29.12.2026).

Найменший перевірений екран 1280x720 з масштабом Windows 125 %: це 1024x576
логічних пікселів, а без панелі задач (48) і заголовка вікна (31) лишається
1024x497. До виправлення вікно не могло бути нижчим за 852 px.
"""

import os
from pathlib import Path

import pytest

pytest.importorskip("PySide6")

from PySide6.QtGui import QFont, QFontDatabase  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from toolspec.ui.common import Session  # noqa: E402
from toolspec.ui.main_window import MainWindow  # noqa: E402

WIDTH, HEIGHT = 1024, 497
# Шрифт інтерфейсу Windows. Платформа offscreen системних шрифтів не бачить і
# бере запасний, ширший приблизно на третину: ширину вікна ним не перевірити.
SEGOE = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts" / "segoeui.ttf"


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def windows_font(qapp):
    """Segoe UI 9 pt на час тесту, як у програмі на Windows."""
    if not SEGOE.is_file():
        pytest.skip("немає шрифту Segoe UI, ширину не перевірити")
    old = qapp.font()
    font_id = QFontDatabase.addApplicationFont(str(SEGOE))
    assert font_id != -1
    qapp.setFont(QFont(QFontDatabase.applicationFontFamilies(font_id)[0], 9))
    yield
    qapp.setFont(old)
    QFontDatabase.removeApplicationFont(font_id)


@pytest.fixture
def window(qapp, windows_font, services, admin, part):
    item = services.catalog.create_item(
        admin, "ОС-1", "Подача припою", description="Довгий опис виробу для ділянки. " * 20)
    rev = services.catalog.current_revision(item.id)
    services.spec.add_line(admin, rev.id, part_id=part("Гвинт"), unit_price_cents=123456)
    win = MainWindow(Session(services, admin))
    win.items.reload(item.id)
    win.card.spec.models_btn.setVisible(True)  # найширший випадок: є 3D-моделі
    win.show()
    qapp.processEvents()
    yield win
    win.close()


@pytest.mark.parametrize("tab", [0, 1, 2])
def test_main_window_fits_small_screen(qapp, window, tab):
    window.card.setCurrentIndex(tab)
    window.resize(WIDTH, HEIGHT)
    qapp.processEvents()
    assert (window.width(), window.height()) == (WIDTH, HEIGHT)


def test_long_info_scrolls_instead_of_growing(qapp, window):
    window.resize(WIDTH, HEIGHT)
    qapp.processEvents()
    assert window.card.overview.info_scroll.verticalScrollBar().maximum() > 0


def test_feedback_window_fits_small_screen(qapp, window):
    dialog = window.card.overview.feedback_bar.dialog
    window.card.overview.feedback_bar.open_btn.click()
    qapp.processEvents()
    assert dialog.width() <= WIDTH and dialog.height() <= HEIGHT
    dialog.reject()
