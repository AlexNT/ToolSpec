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
from toolspec.ui.items_panel import (  # noqa: E402
    COL_ADDED_BY, COL_AUTHOR, COL_FOLDER, COL_LOCK, COL_RATING,
)
from toolspec.ui.login_dialog import GoogleSignInDialog  # noqa: E402
from toolspec.ui.main_window import MainWindow  # noqa: E402
from toolspec.ui.spec_tab import _URL_COL  # noqa: E402
from toolspec.ui.users_dialog import UsersDialog  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def _fill(services, user, photo_file):
    module = services.catalog.create_item(user, "М-1", "Плата керування")
    tool = services.catalog.create_item(user, "ОС-1", "Стенд перевірки")
    m_rev = services.catalog.current_revision(module.id)
    part_id = services.repos.parts.add("approved", None, name="Резистор")
    line = services.spec.add_line(user, m_rev.id, part_id=part_id, quantity=10,
                                  unit_price_cents=150, url="https://example.com/r")
    services.media.add_photo(user, m_rev.id, photo_file, "Плата", line)
    return tool, module


def test_main_window_for_designer(qapp, services, designer, photo_file):
    tool, module = _fill(services, designer, photo_file)
    window = MainWindow(Session(services, designer))
    window.items.reload(tool.id)
    assert window.items.list.topLevelItemCount() == 2
    assert not hasattr(window, "structure")  # панелі складу більше немає
    window.items.reload(module.id)
    assert window.card.item_id == module.id
    assert window.card.overview.labels["price"].text() == "15,00 грн"
    assert window.card.spec.table.rowCount() == 1
    # Посилання в самій таблиці специфікації, окремої вкладки немає.
    assert window.card.spec.table.item(0, _URL_COL).text() == "Посилання"
    assert window.card.spec.url_at(0) == "https://example.com/r"
    assert not hasattr(window.card, "links")
    assert window.card.photos.list.count() == 1
    assert window.card.spec.add_btn.isEnabled()
    window.close()


def test_viewer_sees_no_edit_buttons(qapp, services, designer, viewer, photo_file):
    tool, _module = _fill(services, designer, photo_file)
    window = MainWindow(Session(services, viewer))
    assert not window.card.spec.add_btn.isVisibleTo(window)
    assert not window.new_item_action.isVisible()
    # Відгуки доступні й ролі «Перегляд».
    window.items.reload(tool.id)
    assert window.card.comments.add_btn.isEnabled()
    window.close()


def test_dialogs_build(qapp, services, admin):
    from toolspec.services.auth_service import AuthError

    with pytest.raises(AuthError):  # невідома пошта: створюється запит на доступ
        services.auth.login_google("new@taf-ua.com", "Новий")
    dialog = UsersDialog(Session(services, admin))
    assert dialog.table.rowCount() == 2
    # Запит угорі, зі станом «очікує схвалення».
    assert dialog.table.item(0, 0).text() == "new@taf-ua.com"
    assert dialog.table.item(0, 3).text() == "очікує схвалення"
    assert dialog.table.horizontalHeaderItem(4).text() == "Останній вхід"
    assert dialog.table.item(0, 4).text() == "не входив"


def test_last_login_text():
    from toolspec.ui.users_dialog import last_login_text

    assert last_login_text("") == "не входив"
    # Формат «рік-місяць-день година:хвилина», година залежить від поясу ПК.
    assert last_login_text("2026-12-16T12:00:00+00:00").startswith("2026-12-16 ")
    assert last_login_text("сміття") == "сміття"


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

    module = services.catalog.create_item(designer, "М-9", "Модуль")
    rev = services.catalog.current_revision(module.id)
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
    services.catalog.create_item(designer, "ОС-7", "Стенд")
    window = MainWindow(Session(services, admin))
    row = window.items.list.topLevelItem(0)
    # З 18.12.2026 колонка «Автор» показує items.author (вписують у формі),
    # а не того, хто вніс виріб; тут автора не задано. «Додав» поруч.
    assert row.text(COL_AUTHOR) == "-" and row.text(COL_ADDED_BY) == "Конструктор"
    assert row.text(COL_LOCK) == "відкрито"
    window.items.list.setCurrentItem(row)
    window.lock_action.trigger()
    assert window.items.list.topLevelItem(0).text(COL_LOCK) == "закрито"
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
    services.catalog.create_item(designer, "ОС-1", "У підкаталозі", folder_id=sub)
    services.catalog.create_item(designer, "ОС-2", "Поза каталогами")
    window = MainWindow(Session(services, designer))
    tree = window.folders.tree
    root = tree.topLevelItem(0)
    assert root.text(0) == "Усі вироби" and root.child(0).text(0) == "Стенди"
    assert window.items.list.topLevelItemCount() == 2
    tree.setCurrentItem(root.child(0))  # каталог разом з підкаталогом
    assert window.items.list.topLevelItemCount() == 1
    assert window.items.list.topLevelItem(0).text(COL_FOLDER) == "Стенди / Електроніка"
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


def test_new_item_dialog_has_no_revision(qapp):
    from toolspec.ui.dialogs import ItemDialog

    dialog = ItemDialog(folder_text="Стенди")
    dialog.code_edit.setText("ОС-5")
    dialog.name_edit.setText("Стенд")
    # «Автор» у формі з 18.12.2026 (схема v14), «КТ» з 28.12.2026 (v21).
    assert dialog.values() == {"code": "ОС-5", "name": "Стенд", "kt": "", "author": "",
                               "description": ""}


def test_db_settings_dialog(qapp, tmp_path):
    """Новому користувачу досить папки з файлом підключення; власний рядок прихований."""
    from PySide6.QtWidgets import QLineEdit

    from toolspec.services.shared_connection import write_shared_connection
    from toolspec.ui.db_settings_dialog import DbSettingsDialog

    pg = "postgresql://u:Secret123@ep-x.neon.tech/neondb?sslmode=require"
    write_shared_connection(tmp_path, pg, "довга фраза доступу")
    dialog = DbSettingsDialog("", files_root=tmp_path, passphrase="довга фраза доступу")
    assert dialog.url_edit.echoMode() == QLineEdit.EchoMode.Password
    assert dialog._effective_url(ask_passphrase=False) == pg
    # Без збереженої фрази зберегти можна, фразу попросить старт програми.
    assert DbSettingsDialog("", files_root=tmp_path)._effective_url(ask_passphrase=False) == ""
    dialog._save()
    assert dialog.result() == dialog.DialogCode.Accepted
    assert dialog.database_url == "" and dialog.files_root == tmp_path  # пароль не скопійовано

    admin = DbSettingsDialog(pg.replace("u:", "owner:"), "немає мережі", files_root=tmp_path)
    admin._save()
    assert admin.database_url.startswith("postgresql://owner:")


def test_google_sign_in_dialog(qapp, tmp_path):
    from toolspec.services.google_auth import GoogleAuth, OrgSettings

    org = OrgSettings("cid", "s", "https://a", "https://t", "taf-ua.com", "F")
    dialog = GoogleSignInDialog(GoogleAuth(org, tmp_path))
    assert "@taf-ua.com" in dialog.label.text()
    assert not dialog.wants_db_settings
    dialog._open_db_settings()
    assert dialog.wants_db_settings


def test_passphrase_dialogs_build(qapp, tmp_path, monkeypatch):
    from toolspec.ui import passphrase_dialog
    from toolspec.ui.passphrase_dialog import ClientAccessDialog, PassphraseDialog

    # Модальне попередження без дисплея чекало б натискання вічно.
    warnings = []
    monkeypatch.setattr(passphrase_dialog.QMessageBox, "warning",
                        lambda *args: warnings.append(args[2]))

    dialog = PassphraseDialog("Введіть фразу")
    dialog.edit.setText("фраза")
    dialog._accept()
    assert dialog.passphrase == "фраза"
    access = ClientAccessDialog("postgresql://o:p@h/db", tmp_path)
    access.phrase.setText("раз-два-три-чотири")
    access.repeat.setText("інша")
    access._apply()  # фрази не збігаються: лише попередження, нічого не змінено
    assert warnings == ["Фрази не збігаються"]
    assert access.result() != access.DialogCode.Accepted


def test_feedback_tab_rates_and_comments(qapp, services, designer, viewer, photo_file):
    tool, _module = _fill(services, designer, photo_file)
    window = MainWindow(Session(services, viewer))
    window.items.reload(tool.id)
    tab = window.card.comments
    tab.stars.buttons[3].click()  # четверта зірка
    assert services.feedback.my_rating(viewer, tool.id) == 4
    assert tab.stars.value() == 4
    row = next(window.items.list.topLevelItem(i) for i in range(window.items.list.topLevelItemCount())
               if window.items.list.topLevelItem(i).text(0) == "ОС-1")
    assert row.text(COL_RATING) == "4,0 ★ (1)"
    tab.new_edit.setPlainText("Зручний стенд")
    tab.add_btn.click()
    assert tab.list.count() == 1 and "Зручний стенд" in tab.list.item(0).text()
    assert tab.edit_btn.isEnabled() and tab.delete_btn.isEnabled()
    window.close()


def test_feedback_tab_on_locked_item(qapp, services, admin, designer, viewer, photo_file):
    tool, _module = _fill(services, designer, photo_file)
    services.feedback.add_comment(viewer, tool.id, "Мій коментар")
    services.feedback.set_rating(viewer, tool.id, 3)
    services.catalog.set_edit_locked(admin, tool.id, True)
    window = MainWindow(Session(services, viewer))
    window.items.reload(tool.id)
    tab = window.card.comments
    tab.list.setCurrentRow(0)
    assert not tab.edit_btn.isEnabled() and not tab.delete_btn.isEnabled()
    assert not tab.stars.isEnabled() and not tab.clear_rating_btn.isEnabled()
    assert tab.add_btn.isEnabled()  # новий коментар додати можна
    window.close()


def test_spec_line_dialog_accounting_checkbox(qapp, services, designer, part):
    from toolspec.ui.spec_line_dialog import SpecLineDialog

    part("Датчик")
    dialog = SpecLineDialog(Session(services, designer))
    dialog.name_combo.setEditText("Датчик")
    assert dialog.values()["to_accounting"] is True  # новий рядок: галочка стоїть
    dialog.accounting_check.setChecked(False)
    assert dialog.values()["to_accounting"] is False


def test_user_edit_dialog_locks_active_for_admin(qapp, services, admin, viewer):
    from toolspec.models import ROLE_ADMIN, ROLE_VIEWER
    from toolspec.ui.users_dialog import UserEditDialog

    services.auth.update_user(admin, viewer.id, viewer.full_name, ROLE_VIEWER, False)
    dialog = UserEditDialog(services.repos.users.get(viewer.id))
    check, combo = dialog.active_check, dialog.role_combo
    assert check.isEnabled() and not check.isChecked()
    # Вибір адміністратора: галка стоїть і недоступна.
    combo.setCurrentIndex(combo.findData(ROLE_ADMIN))
    assert check.isChecked() and not check.isEnabled()
    # Повернення ролі: галка знову доступна і в попередньому стані.
    combo.setCurrentIndex(combo.findData(ROLE_VIEWER))
    assert check.isEnabled() and not check.isChecked()


def test_user_edit_dialog_existing_admin(qapp, services, admin):
    from toolspec.ui.users_dialog import UserEditDialog

    dialog = UserEditDialog(admin)
    assert dialog.active_check.isChecked() and not dialog.active_check.isEnabled()
