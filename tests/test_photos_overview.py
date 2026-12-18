"""Фото на вкладці «Загальне»: сітка мініатюр і вікно збільшеного перегляду.

З 18.12.2026 окремої вкладки «Фото» в картці виробу немає (прохання
Oleksii). Тут перевіряється, що фото стоять на «Загальне», що клік по
мініатюрі відкриває PhotoViewer, що він закривається Esc і кліком, гортає
стрілками і що права правки фото лишились як були.
"""

import shutil

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import QEvent, QPoint, QPointF, Qt  # noqa: E402
from PySide6.QtGui import QColor, QImage, QKeyEvent, QMouseEvent  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from toolspec.ui.common import Session  # noqa: E402
from toolspec.ui.main_window import MainWindow  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def _item_with_photos(services, user, photo_file, count=2):
    item = services.catalog.create_item(user, "ОС-1", "Стенд")
    rev = services.catalog.current_revision(item.id)
    for i in range(count):
        # Різні картинки, бо однаковий вміст дедуплікується за sha256.
        image = QImage(40 + i, 30, QImage.Format.Format_RGB32)
        image.fill(QColor("red"))
        path = photo_file.with_name(f"p{i}.png")
        image.save(str(path), "PNG")
        services.media.add_photo(user, rev.id, path, f"Фото {i}")
    return item


def _key(widget, key):
    QApplication.sendEvent(widget, QKeyEvent(QEvent.Type.KeyPress, key,
                                             Qt.KeyboardModifier.NoModifier))


def test_no_separate_photo_tab(qapp, services, designer, photo_file):
    item = _item_with_photos(services, designer, photo_file)
    window = MainWindow(Session(services, designer))
    window.items.reload(item.id)
    card = window.card
    titles = [card.tabText(i) for i in range(card.count())]
    assert titles == ["Загальне", "Специфікація", "Відео"]
    # Сітка фото вкладена у вкладку «Загальне».
    assert card.photos is card.overview.photos
    assert card.overview.isAncestorOf(card.photos)
    assert card.photos.list.count() == 2
    assert "Фото: 2" in card.photos.preview.text()
    window.close()


def test_click_opens_viewer_and_esc_closes(qapp, services, designer, photo_file):
    item = _item_with_photos(services, designer, photo_file)
    window = MainWindow(Session(services, designer))
    window.items.reload(item.id)
    photos = window.card.photos
    row = photos.list.item(1)
    photos.list.setCurrentItem(row)
    photos.list.itemClicked.emit(row)
    viewer = photos.viewer
    assert viewer is not None and viewer.isVisible()
    assert viewer.index == 1
    assert not viewer.image.pixmap().isNull()
    assert "Фото 1" in viewer.caption.text()
    _key(viewer, Qt.Key.Key_Escape)
    assert not viewer.isVisible()
    window.close()


def test_viewer_arrows_move_selection_and_click_closes(qapp, services, designer, photo_file):
    item = _item_with_photos(services, designer, photo_file, count=3)
    window = MainWindow(Session(services, designer))
    window.items.reload(item.id)
    photos = window.card.photos
    photos.list.setCurrentRow(0)
    viewer = photos.open_viewer()
    _key(viewer, Qt.Key.Key_Right)
    assert viewer.index == 1 and photos.list.currentRow() == 1
    _key(viewer, Qt.Key.Key_Left)
    _key(viewer, Qt.Key.Key_Left)  # з першого по колу на останнє
    assert viewer.index == 2 and photos.list.currentRow() == 2
    press = QMouseEvent(QEvent.Type.MouseButtonPress, QPointF(QPoint(5, 5)),
                        QPointF(QPoint(5, 5)), Qt.MouseButton.LeftButton,
                        Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
    QApplication.sendEvent(viewer, press)
    assert not viewer.isVisible()
    window.close()


def test_viewer_without_selection_does_nothing(qapp, services, designer):
    item = services.catalog.create_item(designer, "ОС-2", "Без фото")
    window = MainWindow(Session(services, designer))
    window.items.reload(item.id)
    photos = window.card.photos
    assert photos.list.count() == 0
    assert photos.open_viewer() is None
    assert photos.preview.text() == "Немає фото"
    window.close()


def test_viewer_shows_reason_when_file_missing(qapp, services, designer, photo_file):
    item = _item_with_photos(services, designer, photo_file, count=1)
    shutil.rmtree(services.media.store.root)  # як на ПК без папки Диска
    window = MainWindow(Session(services, designer))
    window.items.reload(item.id)
    photos = window.card.photos
    photos.list.setCurrentRow(0)
    viewer = photos.open_viewer()
    assert viewer.image.pixmap().isNull()
    assert "Фото недоступне" in viewer.image.text()
    viewer.close()
    window.close()


def test_photo_buttons_follow_rights(qapp, services, admin, designer, viewer, photo_file):
    item = _item_with_photos(services, designer, photo_file, count=1)
    # Перегляд: кнопок правки фото немає, але збільшити фото можна.
    window = MainWindow(Session(services, viewer))
    window.items.reload(item.id)
    photos = window.card.photos
    assert not photos.add_btn.isVisibleTo(window)
    assert not photos.paste()
    photos.list.setCurrentRow(0)
    assert photos.open_viewer() is not None
    photos.viewer.close()
    window.close()
    # Закритий адміністратором виріб автор не править.
    services.catalog.set_edit_locked(admin, item.id, True)
    window = MainWindow(Session(services, designer))
    window.items.reload(item.id)
    assert not window.card.photos.add_btn.isEnabled()
    assert not window.card.photos.delete_btn.isEnabled()
    window.close()


def test_only_item_photos_are_added(qapp, services, designer, photo_file):
    """Вибору «До чого» немає: вставка з буфера дає фото самого виробу."""
    item = services.catalog.create_item(designer, "ОС-3", "Стенд")
    rev = services.catalog.current_revision(item.id)
    part_id = services.repos.parts.add("approved", None, name="Резистор")
    services.spec.add_line(designer, rev.id, part_id=part_id, quantity=1)
    window = MainWindow(Session(services, designer))
    window.items.reload(item.id)
    photos = window.card.photos
    assert not hasattr(photos, "target_combo")
    image = QImage(20, 20, QImage.Format.Format_RGB32)
    image.fill(QColor("blue"))
    qapp.clipboard().setImage(image)
    assert photos.paste()
    added = services.media.list_photos(rev.id)
    assert len(added) == 1 and added[0].spec_line_id is None
    window.close()


def test_old_detail_photo_is_labelled(qapp, services, designer, photo_file):
    """Старе фото, прив'язане до рядка специфікації, видно з позначкою «Деталь»."""
    item = services.catalog.create_item(designer, "ОС-4", "Стенд")
    rev = services.catalog.current_revision(item.id)
    part_id = services.repos.parts.add("approved", None, name="Конденсатор")
    line = services.spec.add_line(designer, rev.id, part_id=part_id, quantity=1)
    services.media.add_photo(designer, rev.id, photo_file, "", line)
    window = MainWindow(Session(services, designer))
    window.items.reload(item.id)
    assert window.card.photos.list.item(0).text() == "Деталь: Конденсатор"
    window.close()
