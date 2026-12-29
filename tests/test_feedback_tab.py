"""Блок оцінки й відгуків у картці виробу: коли можна оцінити і коментувати.

З 29.12.2026 блок лежить у вікні «Оцінка і відгуки» (feedback_dialog.py),
window.card.comments вказує на нього, на картці лише рядок з кнопкою.

Помилка 16.12.2026 (ПК ZephyrEU00P): у toolspec.json не було задано папки
фото (`files_root`), вкладка «Фото» кидала FileStoreError посеред
ItemCard.show_item, і до вкладки «Відгуки» черга не доходила. Вона лишалась
у стані «Виберіть виріб у списку» з вимкненими зірками навіть для вибраного
виробу. Тести нижче без виправлення падають саме на цьому.
"""

import shutil

import pytest

pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication  # noqa: E402

from toolspec.ui.common import Session  # noqa: E402
from toolspec.ui.main_window import MainWindow  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def _item_with_photo(services, user, photo_file):
    item = services.catalog.create_item(user, "ОС-7", "Стенд з фото")
    rev = services.catalog.current_revision(item.id)
    services.media.add_photo(user, rev.id, photo_file, "Загальний вигляд")
    return item


def _break_store(services):
    """Як на новому ПК: файли фото в спільній папці недоступні."""
    root = services.media.store.root
    shutil.rmtree(root)


@pytest.mark.parametrize("who", ["viewer", "designer", "admin"])
def test_feedback_works_when_photo_folder_missing(qapp, services, admin, designer, viewer,
                                                  photo_file, who):
    item = _item_with_photo(services, designer, photo_file)
    _break_store(services)
    user = {"viewer": viewer, "designer": designer, "admin": admin}[who]
    window = MainWindow(Session(services, user))
    window.items.reload(item.id)
    tab = window.card.comments
    assert tab.item_id == item.id
    assert tab.stars.isEnabled()
    assert tab.add_btn.isEnabled() and tab.new_edit.isEnabled()
    assert "Виберіть виріб" not in tab.summary_label.text()
    # Фото не показується, але вкладка пояснює чому, а не мовчить.
    photos = window.card.photos
    assert photos.list.count() == 1
    photos.list.setCurrentRow(0)
    assert "недоступна" in photos.preview.text() or "немає" in photos.preview.text().lower()
    window.close()


def test_rate_and_edit_comment_from_tab(qapp, services, designer, viewer, monkeypatch):
    item = services.catalog.create_item(designer, "ОС-8", "Стенд")
    window = MainWindow(Session(services, viewer))
    window.items.reload(item.id)
    tab = window.card.comments
    tab.stars.buttons[3].click()  # 4 зірки
    assert services.feedback.my_rating(viewer, item.id) == 4
    assert tab.clear_rating_btn.isEnabled()
    tab.new_edit.setPlainText("Зручна оснастка")
    tab.add_btn.click()
    assert tab.list.count() == 1
    tab.list.setCurrentRow(0)
    assert tab.edit_btn.isEnabled() and tab.delete_btn.isEnabled()
    from toolspec.ui import comments_tab
    monkeypatch.setattr(comments_tab.QInputDialog, "getMultiLineText",
                        staticmethod(lambda *a, **k: ("Дуже зручна", True)))
    tab.edit_btn.click()
    assert services.feedback.list_comments(item.id)[0].body == "Дуже зручна"
    window.close()


def test_hint_explains_why_feedback_locked(qapp, services, admin, designer, viewer):
    item = services.catalog.create_item(designer, "ОС-9", "Стенд")
    services.feedback.set_rating(viewer, item.id, 3)
    services.feedback.add_comment(viewer, item.id, "Норм")
    services.catalog.set_edit_locked(admin, item.id, True)

    window = MainWindow(Session(services, viewer))
    window.items.reload(item.id)
    tab = window.card.comments
    assert not tab.stars.isEnabled()
    assert "закрив" in tab.hint_label.text()
    assert not tab.hint_label.isHidden()  # вкладка неактивна, тому не isVisible
    assert tab.add_btn.isEnabled()  # новий коментар дати можна
    window.close()

    window = MainWindow(Session(services, admin))
    window.items.reload(item.id)
    tab = window.card.comments
    assert tab.stars.isEnabled()
    assert tab.hint_label.isHidden()
    window.close()


def test_hint_when_nothing_selected(qapp, services, viewer):
    window = MainWindow(Session(services, viewer))
    tab = window.card.comments
    assert tab.item_id == 0
    assert not tab.stars.isEnabled()
    assert "ліворуч" in tab.summary_label.text()
    window.close()


def test_feedback_in_separate_window(qapp, services, designer, photo_file):
    """Оцінка й відгуки у вікні за кнопкою, на картці лише рядок (29.12.2026)."""
    item = _item_with_photo(services, designer, photo_file)
    window = MainWindow(Session(services, designer))
    window.items.reload(item.id)
    card = window.card
    bar = card.overview.feedback_bar
    assert card.comments is bar.dialog.feedback
    assert card.comments.window() is bar.dialog  # не на самій картці
    assert bar.label.text() == "Оцінок ще немає, коментарів: 0"
    bar.open_btn.click()
    assert bar.dialog.isVisible() and bar.dialog.isModal()
    assert "Стенд з фото" in bar.dialog.item_label.text()
    assert "Відгуки" not in [card.tabText(i) for i in range(card.count())]
    # Оцінка зірками змінює середню у вікні і в рядку картки.
    card.comments.stars.rated.emit(4)
    assert services.feedback.my_rating(designer, item.id) == 4
    assert "4" in card.comments.summary_label.text()
    card.comments.new_edit.setPlainText("Зручна")
    card.comments.add_btn.click()
    assert "4" in bar.label.text() and bar.label.text().endswith("коментарів: 1")
    bar.dialog.reject()
    assert not bar.dialog.isVisible()
    window.close()


def test_feedback_button_disabled_without_item(qapp, services, viewer):
    window = MainWindow(Session(services, viewer))
    bar = window.card.overview.feedback_bar
    assert not bar.open_btn.isEnabled()
    assert bar.label.text() == ""
    window.close()


def test_draft_comment_not_carried_to_other_item(qapp, services, designer):
    """Недописаний коментар не переходить на інший виріб, а на тому самому лишається."""
    first = services.catalog.create_item(designer, "ОС-1", "Перший")
    second = services.catalog.create_item(designer, "ОС-2", "Другий")
    window = MainWindow(Session(services, designer))
    window.items.reload(first.id)
    tab = window.card.comments
    tab.new_edit.setPlainText("Чернетка")
    window.card.show_item(first.id)
    assert tab.new_edit.toPlainText() == "Чернетка"
    window.card.show_item(second.id)
    assert tab.new_edit.toPlainText() == ""
    window.close()
