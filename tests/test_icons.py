"""Іконки панелі дій: намальовані, видимі на обох темах, оновлюються з темою.

Видимість перевіряється за яскравістю намальованих пікселів: на світлій
темі лінії мають бути темними, на темній світлими, інакше іконка зливається
з тлом панелі.
"""

import pytest

pytest.importorskip("PySide6")

from PySide6.QtGui import QAction  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from toolspec.ui.common import Session  # noqa: E402
from toolspec.ui.icons import ICON_NAMES, make_icon  # noqa: E402
from toolspec.ui.main_window import MainWindow  # noqa: E402
from toolspec.ui.theme import DARK, LIGHT, apply_theme, build_palette  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def _ink_lightness(icon, size=24):
    """Середня яскравість (0-255) непрозорих пікселів і їх кількість."""
    image = icon.pixmap(size, size).toImage()
    values = []
    for y in range(image.height()):
        for x in range(image.width()):
            color = image.pixelColor(x, y)
            if color.alpha() > 128:
                values.append(color.lightness())
    return (sum(values) / len(values) if values else None), len(values)


@pytest.mark.parametrize("name", ICON_NAMES)
def test_icon_visible_on_both_themes(qapp, name):
    light, light_count = _ink_lightness(make_icon(name, build_palette(LIGHT)))
    dark, dark_count = _ink_lightness(make_icon(name, build_palette(DARK)))
    # Щось намальовано, але не залито все поле.
    assert 10 < light_count < 24 * 24 // 2
    assert 10 < dark_count < 24 * 24 // 2
    # Тло світлої теми #f0f0f0, темної #2b2b2b: лінії мають контрастувати.
    assert light < 100
    assert dark > 160


def test_unknown_icon_name_fails(qapp):
    with pytest.raises(KeyError):
        make_icon("немає-такої", build_palette(LIGHT))


def test_toolbar_actions_have_icons_and_follow_theme(qapp, services, admin):
    apply_theme(qapp, LIGHT)
    window = MainWindow(Session(services, admin), LIGHT)
    actions = [window.new_item_action, window.edit_item_action, window.delete_item_action,
               window.move_item_action, window.lock_action, window.users_action,
               window.dark_action]
    assert all(not a.icon().isNull() for a in actions)
    # Підписи лишились на місці поруч з іконками.
    assert "Новий виріб" in [a.text() for a in window.findChildren(QAction)]
    before, _ = _ink_lightness(window.new_item_action.icon())
    window.dark_action.trigger()
    after, _ = _ink_lightness(window.new_item_action.icon())
    assert before < 100 < 160 < after
    window.dark_action.trigger()
    window.close()
    apply_theme(qapp, LIGHT)


def test_lock_icon_follows_lock_state(qapp, services, admin, designer):
    item = services.catalog.create_item(designer, "ОС-3", "Стенд")
    window = MainWindow(Session(services, admin))
    window.items.reload(item.id)
    closed = window.lock_action.icon().pixmap(24, 24).toImage()
    window.lock_action.trigger()
    window.items.reload(item.id)
    assert window.lock_action.text() == "Відкрити редагування"
    assert window.lock_action.icon().pixmap(24, 24).toImage() != closed
    window.close()


def test_spec_tab_buttons_have_icons_and_follow_theme(qapp, services, admin):
    """Кнопки вкладки «Специфікація» з іконками (21.12.2026, прохання Oleksii),
    після зміни теми лінії перемальовуються під нове тло."""
    from toolspec.ui.spec_tab import SpecTab

    apply_theme(qapp, LIGHT)
    tab = SpecTab(Session(services, admin))
    buttons = [tab.add_btn, tab.edit_btn, tab.delete_btn, tab.report_btn,
               tab.short_report_btn, tab.models_btn]
    assert all(not btn.icon().isNull() for btn in buttons)
    light, _ = _ink_lightness(tab.report_btn.icon())
    apply_theme(qapp, DARK)
    QApplication.processEvents()  # PaletteChange доходить подією
    dark, _ = _ink_lightness(tab.report_btn.icon())
    apply_theme(qapp, LIGHT)
    assert light < 100 < 160 < dark
