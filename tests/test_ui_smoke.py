"""Перевірка, що вікна будуються і показують дані (без дисплея, offscreen).

Кліки мишею тут не імітуються: мета впіймати помилки імпорту, сигналів і
заповнення таблиць, які інакше видно лише при ручному запуску.
"""

import pytest

pytest.importorskip("PySide6")

from PySide6.QtGui import QAction  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from toolspec.models import KIND_MODULE, KIND_TOOL  # noqa: E402
from toolspec.ui.common import Session  # noqa: E402
from toolspec.ui.login_dialog import FirstAdminDialog, LoginDialog  # noqa: E402
from toolspec.ui.main_window import MainWindow  # noqa: E402
from toolspec.ui.users_dialog import UsersDialog  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def _fill(services, user, photo_file):
    module = services.catalog.create_item(user, "М-1", "Плата керування", revision_name="А")
    tool = services.catalog.create_item(user, "ОС-1", "Стенд перевірки", revision_name="А")
    m_rev = services.catalog.list_revisions(module.id)[0]
    t_rev = services.catalog.list_revisions(tool.id)[0]
    line = services.composition.add_line(user, m_rev.id, name="Резистор", quantity=10,
                                         unit_price_cents=150, url="https://example.com/r")
    services.media.add_photo(user, m_rev.id, photo_file, "Плата", line)
    services.composition.add_component(user, t_rev.id, m_rev.id, 2)
    return tool, m_rev


def test_main_window_for_designer(qapp, services, designer, photo_file):
    tool, m_rev = _fill(services, designer, photo_file)
    window = MainWindow(Session(services, designer))
    window.items.reload(tool.id)
    assert window.items.list.topLevelItemCount() == 2
    # Дерево: корінь ОС-1 і під ним модуль М-1.
    root = window.structure.tree.topLevelItem(0)
    assert root.text(0).startswith("ОС-1")
    assert root.child(0).text(0).startswith("М-1")
    window.card.show_revision(m_rev.id)
    assert window.card.spec.table.rowCount() == 1
    assert window.card.links.table.rowCount() == 1
    assert window.card.photos.list.count() == 1
    assert window.card.spec.add_btn.isEnabled()
    window.close()


def test_viewer_sees_no_edit_buttons(qapp, services, designer, viewer, photo_file):
    _fill(services, designer, photo_file)
    window = MainWindow(Session(services, viewer))
    assert not window.card.spec.add_btn.isVisibleTo(window)
    assert not window.new_rev_action.isVisible()
    window.close()


def test_dialogs_build(qapp, services, admin):
    assert FirstAdminDialog(services.auth) is not None
    assert LoginDialog(services.auth) is not None
    dialog = UsersDialog(Session(services, admin))
    assert dialog.table.rowCount() == 1


def test_main_window_opens_maximized(qapp, services, admin):
    from PySide6.QtCore import Qt

    from toolspec.ui.app import open_main_window

    window = open_main_window(Session(services, admin))
    assert window.windowState() & Qt.WindowState.WindowMaximized
    assert not window.windowState() & Qt.WindowState.WindowFullScreen
    window.close()


def test_icon_file_has_all_sizes(qapp):
    import struct

    from toolspec.ui.resources import app_icon, resources_dir

    data = (resources_dir() / "toolspec.ico").read_bytes()
    _reserved, kind, count = struct.unpack("<HHH", data[:6])
    assert kind == 1 and count == 7  # 16, 24, 32, 48, 64, 128, 256 px
    assert not app_icon().isNull()


def test_login_dialog_prefills_last_login(qapp, services, admin):
    dialog = LoginDialog(services.auth, last_login="admin")
    assert dialog.login_edit.text() == "admin"
    assert dialog.password_edit.text() == ""


def test_single_new_item_button(qapp, services, designer):
    window = MainWindow(Session(services, designer))
    texts = [a.text() for a in window.findChildren(QAction)]
    assert "Новий виріб" in texts
    assert "Нова оснастка" not in texts and "Новий модуль" not in texts
    window.close()


def test_theme_toggle_changes_palette_and_reports(qapp, services, designer):
    from PySide6.QtGui import QPalette

    from toolspec.ui.theme import DARK, LIGHT, apply_theme, normalize

    apply_theme(qapp, LIGHT)
    light_bg = qapp.palette().color(QPalette.ColorRole.Window).lightness()
    saved = []
    window = MainWindow(Session(services, designer), LIGHT, saved.append)
    assert not window.dark_action.isChecked()
    window.dark_action.trigger()
    dark_bg = qapp.palette().color(QPalette.ColorRole.Window).lightness()
    assert dark_bg < light_bg
    assert saved == [DARK]
    window.dark_action.trigger()
    assert saved == [DARK, LIGHT]
    assert normalize("зіпсоване") == LIGHT
    window.close()


def test_paste_photo_from_clipboard(qapp, services, designer):
    from PySide6.QtGui import QColor, QImage

    module = services.catalog.create_item(designer, "М-9", "Модуль", revision_name="А")
    rev = services.catalog.list_revisions(module.id)[0]
    window = MainWindow(Session(services, designer))
    tab = window.card.photos
    tab.show_revision(rev.id, True)
    image = QImage(40, 30, QImage.Format.Format_RGB32)
    image.fill(QColor("red"))
    qapp.clipboard().setImage(image)
    assert tab.paste()
    assert tab.list.count() == 1
    assert len(services.media.list_photos(rev.id)) == 1
    window.close()


def test_author_column_and_lock_button(qapp, services, admin, designer):
    services.catalog.create_item(designer, "ОС-7", "Стенд", revision_name="А")
    window = MainWindow(Session(services, admin))
    row = window.items.list.topLevelItem(0)
    assert row.text(3) == "kostya" and row.text(4) == "відкрито"
    window.items.list.setCurrentItem(row)
    window.lock_action.trigger()
    assert window.items.list.topLevelItem(0).text(4) == "закрито"
    window.close()
    # Конструктор бачить закритий виріб лише для читання.
    window = MainWindow(Session(services, designer))
    window.items.reload(window.items.list.topLevelItem(0).data(0, 256))
    assert not window.edit_item_action.isEnabled()
    assert not window.lock_action.isVisible()
    window.close()


def test_folders_panel_filters_items(qapp, services, designer):
    folder = services.folders.create(designer, "Стенди")
    sub = services.folders.create(designer, "Електроніка", folder)
    services.catalog.create_item(designer, "ОС-1", "У підкаталозі", folder_id=sub, revision_name="А")
    services.catalog.create_item(designer, "ОС-2", "Поза каталогами", revision_name="А")
    window = MainWindow(Session(services, designer))
    tree = window.folders.tree
    root = tree.topLevelItem(0)
    assert root.text(0) == "Усі вироби" and root.child(0).text(0) == "Стенди"
    assert window.items.list.topLevelItemCount() == 2
    tree.setCurrentItem(root.child(0))  # каталог разом з підкаталогом
    assert window.items.list.topLevelItemCount() == 1
    assert window.items.list.topLevelItem(0).text(2) == "Стенди / Електроніка"
    # Новий виріб створюється у вибраному каталозі.
    assert window.folders.current_folder_id() == folder
    window.close()


def test_light_theme_is_light_and_dark_is_dark(qapp):
    """Світла тема не повинна брати системну темну палітру Windows."""
    from PySide6.QtGui import QPalette

    from toolspec.ui.theme import DARK, LIGHT, apply_theme

    apply_theme(qapp, DARK)
    for role in (QPalette.ColorRole.Window, QPalette.ColorRole.Base, QPalette.ColorRole.Button):
        assert qapp.palette().color(role).lightness() < 80
    apply_theme(qapp, LIGHT)
    for role in (QPalette.ColorRole.Window, QPalette.ColorRole.Base, QPalette.ColorRole.Button):
        assert qapp.palette().color(role).lightness() > 200
    assert qapp.palette().color(QPalette.ColorRole.Text).lightness() < 60


def test_new_item_dialog_has_revision_name(qapp):
    from toolspec.ui.dialogs import ItemDialog

    dialog = ItemDialog(folder_text="Стенди")
    dialog.code_edit.setText("ОС-5")
    dialog.name_edit.setText("Стенд")
    dialog.revision_edit.setText("Дослідний")
    assert dialog.values()["revision_name"] == "Дослідний"
    assert ItemDialog(item=None).revision_edit is not None
