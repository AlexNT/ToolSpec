"""Мініатюри фото в колонці «Фото» таблиці специфікації (18.12.2026)."""

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, Qt  # noqa: E402
from PySide6.QtGui import QColor, QImage  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from toolspec.ui.common import Session  # noqa: E402
from toolspec.ui.spec_tab import _HEADERS, _PHOTO_COL, SpecTab  # noqa: E402
from toolspec.ui.spec_thumbs import THUMB_H, THUMB_W  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def _png(width=80, height=60, color="red") -> bytes:
    """Справжня картинка PNG: мініатюру з неї Qt має зменшити до THUMB_W x THUMB_H."""
    image = QImage(width, height, QImage.Format.Format_RGB32)
    image.fill(QColor(color))
    data = QByteArray()
    buffer = QBuffer(data)
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    image.save(buffer, "PNG")
    return bytes(data)


def _decoration(tab, row):
    return tab.table.item(row, _PHOTO_COL).data(Qt.ItemDataRole.DecorationRole)


def test_spec_shows_part_and_line_thumbnails(qapp, services, admin, part):
    item = services.catalog.create_item(admin, "ОС-1", "Стенд")
    rev = services.catalog.current_revision(item.id)
    with_photo = part("Гвинт М3x10")
    services.parts.set_photo(admin, with_photo, _png(), ".png")
    services.spec.add_line(admin, rev.id, part_id=with_photo)
    services.spec.add_line(admin, rev.id, part_id=part("Гайка М3"))  # без фото
    # Фото, прив'язане до рядка: показується, якщо в позиції фото немає.
    third = services.spec.add_line(admin, rev.id, part_id=part("Шайба М3"))
    services.media.add_photo_data(admin, rev.id, _png(color="blue"), spec_line_id=third)

    tab = SpecTab(Session(services, admin))
    tab.show_revision(rev.id, True)
    assert _HEADERS[_PHOTO_COL] == "Фото"
    first = _decoration(tab, 0)
    assert first is not None and not first.isNull()
    assert first.width() <= THUMB_W and first.height() <= THUMB_H
    assert _decoration(tab, 1) is None
    assert _decoration(tab, 2) is not None
    assert tab.table.columnWidth(_PHOTO_COL) == THUMB_W + 8
    assert tab.table.rowHeight(0) >= THUMB_H


def test_missing_photo_file_gives_empty_cell(qapp, services, admin, part, monkeypatch):
    """Файл недоступний (Диск не синхронізував): клітинка порожня, таблиця відкрилась."""
    from toolspec.services.guards import CatalogError
    item = services.catalog.create_item(admin, "ОС-1", "Стенд")
    rev = services.catalog.current_revision(item.id)
    pid = part("Гвинт")
    services.parts.set_photo(admin, pid, _png(), ".png")
    services.spec.add_line(admin, rev.id, part_id=pid)

    def broken(file_id):
        raise CatalogError("Файл ще не синхронізовано")

    monkeypatch.setattr(services.media, "file_bytes", broken)
    tab = SpecTab(Session(services, admin))
    tab.show_revision(rev.id, True)
    assert tab.table.rowCount() == 1 and _decoration(tab, 0) is None


def test_thumbnails_are_cached(qapp, services, admin, part, monkeypatch):
    item = services.catalog.create_item(admin, "ОС-1", "Стенд")
    rev = services.catalog.current_revision(item.id)
    pid = part("Гвинт")
    services.parts.set_photo(admin, pid, _png(), ".png")
    services.spec.add_line(admin, rev.id, part_id=pid)
    services.spec.add_line(admin, rev.id, part_id=pid)  # та сама позиція двічі
    reads = []
    original = services.media.file_bytes
    monkeypatch.setattr(services.media, "file_bytes",
                        lambda file_id: reads.append(file_id) or original(file_id))
    tab = SpecTab(Session(services, admin))
    tab.show_revision(rev.id, True)
    tab.show_revision(rev.id, True)
    assert len(reads) == 1 and _decoration(tab, 1) is not None
