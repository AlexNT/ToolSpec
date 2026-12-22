"""Іконки на кнопках усіх вікон (прохання Oleksii 22.12.2026).

Перевіряється, що кожна кнопка з текстом у кожному вікні програми має
іконку, що однаковий текст дає однакову іконку і що після зміни теми
іконки перемальовуються під нові кольори.
"""

import pytest

pytest.importorskip("PySide6")

from PySide6.QtWidgets import (  # noqa: E402
    QApplication, QDialogButtonBox, QMessageBox, QPushButton, QWidget,
)

from toolspec.ui import button_icons  # noqa: E402
from toolspec.ui.common import Session  # noqa: E402
from toolspec.ui.icons import ICON_NAMES  # noqa: E402
from toolspec.ui.theme import DARK, LIGHT, apply_theme  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance() or QApplication([])
    yield app
    apply_theme(app, LIGHT)


def _missing(widget: QWidget) -> list[str]:
    """Тексти кнопок без іконки після оформлення вікна."""
    button_icons.decorate_tree(widget)
    return [b.text() for b in widget.findChildren(QPushButton)
            if b.text().strip() and b.icon().isNull()]


def _windows(services, admin, tmp_path):
    """Усі вікна і діалоги програми, з даними, щоб видно було всі кнопки."""
    from toolspec.services.google_auth import GoogleAuth, OrgSettings
    from toolspec.ui.db_settings_dialog import DbSettingsDialog
    from toolspec.ui.dialogs import ItemDialog, PasswordDialog
    from toolspec.ui.folders_panel import FolderPickDialog
    from toolspec.ui.login_dialog import GoogleSignInDialog
    from toolspec.ui.main_window import MainWindow
    from toolspec.ui.part_picker import PartPickerDialog
    from toolspec.ui.parts_dialog import PartEditDialog, PartsDialog
    from toolspec.ui.passphrase_dialog import ClientAccessDialog, PassphraseDialog
    from toolspec.ui.spec_line_dialog import SpecLineDialog
    from toolspec.ui.users_dialog import UserEditDialog, UsersDialog

    session = Session(services, admin)
    item = services.catalog.create_item(admin, "ОС-1", "Стенд")
    part = services.parts.propose(admin, name="Кронштейн", is_printed=True)
    window = MainWindow(session, LIGHT)
    window.card.show_item(item.id)
    org = OrgSettings("cid", "s", "https://a", "https://t", "taf-ua.com", "F")
    return {
        "головне вікно": window,
        "номенклатура": PartsDialog(session),
        "позиція": PartEditDialog(part, session=session),
        "рядок специфікації": SpecLineDialog(session),
        "вибір позиції": PartPickerDialog(session),
        "виріб": ItemDialog(),
        "пароль": PasswordDialog(),
        "каталог виробу": FolderPickDialog(session, None),
        "користувачі": UsersDialog(session),
        "користувач": UserEditDialog(admin),
        "вхід": GoogleSignInDialog(GoogleAuth(org, tmp_path)),
        "база даних": DbSettingsDialog("", files_root=tmp_path),
        "фраза": PassphraseDialog("Введіть фразу"),
        "доступ клієнтів": ClientAccessDialog("postgresql://o:p@h/db", tmp_path),
    }


def test_every_button_has_icon(qapp, services, admin, tmp_path):
    apply_theme(qapp, LIGHT)
    missing = {name: texts for name, window in _windows(services, admin, tmp_path).items()
               if (texts := _missing(window))}
    assert missing == {}


def test_table_names_are_known_icons():
    assert set(button_icons.BUTTON_ICONS.values()) <= set(ICON_NAMES)
    assert set(button_icons.STANDARD_ICONS.values()) <= set(ICON_NAMES)


@pytest.mark.parametrize("text, name", [
    ("&Видалити", "delete"),
    ("Вибрати файл...", "folder_open"),
    ("Номенклатура (3)", "parts"),
    ("  Закрити ", "close"),
    ("Скасувати", "close"),
])
def test_same_action_same_icon(qapp, text, name):
    assert button_icons.icon_name_for(QPushButton(text)) == name


def test_unknown_text_gets_no_icon(qapp):
    button = QPushButton("Щось нове")
    button_icons.decorate(button)
    assert button.icon().isNull()


def test_standard_buttons_by_role(qapp):
    """Стандартні кнопки без перекладу Qt («OK», «&Yes») беруть іконку за роллю."""
    box = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok
                           | QDialogButtonBox.StandardButton.Cancel)
    assert button_icons.icon_name_for(box.button(QDialogButtonBox.StandardButton.Ok)) == "check"
    assert button_icons.icon_name_for(
        box.button(QDialogButtonBox.StandardButton.Cancel)) == "close"
    message = QMessageBox(QMessageBox.Icon.Question, "ToolSpec", "Видалити?",
                          QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
    assert _missing(message) == []
    assert button_icons.icon_name_for(message.button(QMessageBox.StandardButton.No)) == "close"


def test_own_icon_is_kept(qapp):
    """Кнопку, якій іконку поставив свій код, фільтр не перемальовує."""
    from toolspec.ui.icons import make_icon

    button = QPushButton("Видалити")
    own = make_icon("zip_models", qapp.palette())
    button.setIcon(own)
    button_icons.decorate(button)
    assert button.icon().cacheKey() == own.cacheKey()


def test_filter_follows_theme(qapp):
    """Фільтр ставить іконку при показі і перемальовує її після зміни теми."""
    icon_filter = button_icons.install(qapp)
    try:
        apply_theme(qapp, LIGHT)
        button = QPushButton("Закрити")
        button.show()
        qapp.processEvents()
        light_key = button.icon().cacheKey()
        assert not button.icon().isNull()
        apply_theme(qapp, DARK)
        qapp.processEvents()
        assert button.icon().cacheKey() != light_key
        light = button.icon().pixmap(24, 24).toImage()
        # На темній темі лінії світлі.
        ink = [light.pixelColor(x, y).lightness() for y in range(24) for x in range(24)
               if light.pixelColor(x, y).alpha() > 128]
        assert ink and sum(ink) / len(ink) > 160
        button.close()
    finally:
        qapp.removeEventFilter(icon_filter)
        apply_theme(qapp, LIGHT)
