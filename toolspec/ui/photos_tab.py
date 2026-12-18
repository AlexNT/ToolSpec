"""Фото виробу: сітка мініатюр, збільшений перегляд у окремому вікні,
додавання фото самого виробу з файлу або з буфера обміну (кнопка чи Ctrl+V).
Фото деталей з 18.12.2026 тут не додаються, вони в позиціях номенклатури.

З 18.12.2026 (прохання Oleksii) це не окрема вкладка картки, а нижня
частина вкладки «Загальне» (`item_card.OverviewTab`). Клас лишився
PhotosTab, а атрибут картки `ItemCard.photos`, щоб не міняти звернення
з інших місць і тестів.

Файли фото лежать у спільній папці Google Диска (старі рядки ще в базі);
мініатюри будуються з байтів через QPixmap.loadFromData. Недоступний файл
не ламає вкладку: у рядку стану і у вікні перегляду пишеться причина.
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QSize, Qt
from PySide6.QtGui import QIcon, QImage, QKeySequence, QPixmap, QShortcut
from PySide6.QtWidgets import (
    QApplication, QFileDialog, QHBoxLayout, QInputDialog, QLabel, QListWidget,
    QListWidgetItem, QPushButton, QVBoxLayout, QWidget,
)

from ..models import Photo, format_size
from ..services.guards import CatalogError
from ..services.media_limits import PHOTO_SUFFIXES
from .common import Session, confirm, guarded
from .photo_viewer import PhotoViewer

# Розмір мініатюри в сітці, px. 4:3, як у більшості фото з телефону;
# вертикальні фото вписуються в ту саму рамку зі збереженням пропорцій.
_THUMB = QSize(140, 105)


def image_to_png(image: QImage) -> bytes:
    """QImage у байти PNG. PNG без втрат, тому знімок екрана лишається чітким."""
    data = QByteArray()
    buf = QBuffer(data)
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    image.save(buf, "PNG")
    return bytes(data)


def clipboard_photo() -> tuple[bytes, str] | Path | None:
    """Що можна взяти з буфера як фото.

    Повертає (байти PNG, ".png") для скопійованої картинки (знімок екрана,
    копія з браузера чи редактора), Path для скопійованого в Провіднику
    файлу зображення або None, якщо в буфері нічого придатного.
    Файл з Провідника береться як є, без перекодування в PNG: JPEG з
    телефону в PNG виріс би в кілька разів.
    """
    mime = QApplication.clipboard().mimeData()
    if mime is None:
        return None
    if mime.hasUrls():
        for url in mime.urls():
            path = Path(url.toLocalFile())
            if url.isLocalFile() and path.suffix.lower() in PHOTO_SUFFIXES:
                return path
    if mime.hasImage():
        image = QImage(mime.imageData())
        if not image.isNull():
            return image_to_png(image), ".png"
    return None


class PhotosTab(QWidget):
    """Сітка мініатюр фото робочої ревізії і кнопки правки.

    Клік по мініатюрі відкриває PhotoViewer (self.viewer) зі збільшеним
    фото. Рядок стану (self.preview) під сіткою пише, скільки фото, або
    чому вибране фото недоступне.
    """

    def __init__(self, session: Session, parent=None):
        super().__init__(parent)
        self.session = session
        self.revision_id = 0
        self.editable = False
        self.photos: dict[int, Photo] = {}
        self.errors: dict[int, str] = {}  # id фото -> чому файл не прочитався
        # Готові картинки за id фото: вікно перегляду бере їх звідси, щоб не
        # читати файл з Диска вдруге. Порожній QPixmap означає помилку.
        self.pixmaps: dict[int, QPixmap] = {}
        self.viewer: PhotoViewer | None = None

        self.list = QListWidget()
        self.list.setViewMode(QListWidget.ViewMode.IconMode)
        self.list.setIconSize(_THUMB)
        self.list.setResizeMode(QListWidget.ResizeMode.Adjust)
        self.list.setMovement(QListWidget.Movement.Static)
        self.list.setWordWrap(True)
        # Комірка трохи більша за мініатюру: місце під підпис у два рядки.
        self.list.setGridSize(QSize(_THUMB.width() + 16, _THUMB.height() + 40))
        self.list.setSpacing(4)
        self.preview = QLabel("Немає фото")
        self.preview.setWordWrap(True)
        # Тут додаються лише фото самого виробу (прохання Oleksii 18.12.2026):
        # фото деталей тепер живуть у позиціях номенклатури, тож вибору
        # «До чого» немає. Старі фото, колись прив'язані до рядків
        # специфікації, показуються з підписом «Деталь: ...», їх можна
        # переглянути й видалити, але нових таких програма не створює.
        self.add_btn = QPushButton("Додати фото")
        self.paste_btn = QPushButton("Вставити з буфера")
        self.paste_btn.setToolTip("Ctrl+V, коли фокус на фото, робить те саме")
        self.delete_btn = QPushButton("Видалити фото")

        buttons = QHBoxLayout()
        buttons.addStretch(1)
        for btn in (self.add_btn, self.paste_btn, self.delete_btn):
            buttons.addWidget(btn)
        self._edit_widgets = (self.add_btn, self.paste_btn, self.delete_btn)
        for widget in self._edit_widgets:
            widget.setVisible(session.can_edit)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.list, 1)
        layout.addWidget(self.preview)
        layout.addLayout(buttons)

        self.list.currentItemChanged.connect(self._show_preview)
        self.list.itemClicked.connect(lambda _row: self.open_viewer())
        # Enter на вибраній мініатюрі теж відкриває перегляд (з клавіатури).
        self.list.itemActivated.connect(lambda _row: self.open_viewer())
        self.add_btn.clicked.connect(self._add)
        self.paste_btn.clicked.connect(self.paste)
        self.delete_btn.clicked.connect(self._delete)
        # Ctrl+V діє, коли фокус десь усередині блоку фото (сітка, кнопки).
        # Поле приміток на тій самій вкладці лежить поза ним, тож там Ctrl+V
        # вставляє текст, як звичайно.
        shortcut = QShortcut(QKeySequence.StandardKey.Paste, self)
        shortcut.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        shortcut.activated.connect(self.paste)

    def show_revision(self, revision_id: int, editable: bool) -> None:
        self.revision_id = revision_id
        self.editable = editable
        for widget in self._edit_widgets:
            widget.setEnabled(editable)
        self._fill()

    def _fill(self) -> None:
        media = self.session.services.media
        self.list.clear()
        self.photos.clear()
        self.errors.clear()
        self.pixmaps.clear()
        if not self.revision_id:
            self._show_preview()
            return
        line_names = {}
        for line in self.session.services.spec.list_lines(self.revision_id):
            line_names[line.id] = f"{line.designation} {line.name}".strip()
        for photo in media.list_photos(self.revision_id):
            self.photos[photo.id] = photo
            title = photo.caption or "Виріб"
            if photo.spec_line_id:
                # Старе фото деталі: назва рядка, щоб не сплутати з фото виробу.
                title = f"Деталь: {photo.caption or line_names.get(photo.spec_line_id, '')}"
            pixmap = self._pixmap(photo)
            self.pixmaps[photo.id] = pixmap
            icon = (QIcon(pixmap.scaled(_THUMB, Qt.AspectRatioMode.KeepAspectRatio))
                    if not pixmap.isNull() else QIcon())
            row = QListWidgetItem(icon, title or "Фото")
            row.setToolTip(f"{photo.file_name}, {format_size(photo.size_bytes)}\n"
                           "Клік: збільшити")
            row.setData(Qt.ItemDataRole.UserRole, photo.id)
            self.list.addItem(row)
        self._show_preview()

    def _pixmap(self, photo: Photo) -> QPixmap:
        """Картинка фото; порожня, якщо файл не прочитався (причина в self.errors).

        Файл може бути недоступний: не задано папку фото на цьому ПК, Google
        Диск ще не синхронізував файл. Раніше FileStoreError звідси виходив
        назовні і зупиняв ItemCard.show_item, через що блок відгуків не
        оновлювався і лишався вимкненим (16.12.2026).
        """
        pixmap = QPixmap()
        try:
            data = self.session.services.media.photo_bytes(photo)
        except (CatalogError, OSError) as exc:
            self.errors[photo.id] = str(exc)
            return pixmap
        self.errors.pop(photo.id, None)
        if data:
            pixmap.loadFromData(data)
        return pixmap

    def _current(self) -> Photo | None:
        row = self.list.currentItem()
        return self.photos.get(row.data(Qt.ItemDataRole.UserRole)) if row else None

    def _error_text(self, photo: Photo) -> str:
        """Чому фото не показується: помилка читання або відсутній вміст."""
        error = self.errors.get(photo.id)
        if error:
            return f"Фото недоступне. {error}"
        return f"Фото не знайдено в базі: {photo.legacy_path or photo.file_name}"

    def _show_preview(self, *_args) -> None:
        """Оновлює рядок стану під сіткою для вибраного фото."""
        photo = self._current()
        if photo is None:
            self.preview.setText("Немає фото" if not self.photos
                                 else f"Фото: {len(self.photos)}. Клік по мініатюрі збільшує.")
            return
        if self.pixmaps.get(photo.id, QPixmap()).isNull():
            self.preview.setText(self._error_text(photo))
            return
        self.preview.setText(f"{photo.file_name}, {format_size(photo.size_bytes)}")

    def open_viewer(self) -> PhotoViewer | None:
        """Відкриває вибране фото у вікні перегляду.

        Вікно модальне, але показується через show(), а не exec(): так
        тести можуть перевірити його без дисплея, а людина однаково не
        клацне в картку, поки перегляд відкритий.
        """
        if self._current() is None:
            return None
        pages = []
        for i in range(self.list.count()):
            row = self.list.item(i)
            photo = self.photos[row.data(Qt.ItemDataRole.UserRole)]
            pixmap = self.pixmaps.get(photo.id, QPixmap())
            error = "" if not pixmap.isNull() else self._error_text(photo)
            pages.append((pixmap, row.text(), error))
        if self.viewer is not None:
            self.viewer.close()
        self.viewer = PhotoViewer(pages, self.list.currentRow(), self)
        # Гортання у вікні перегляду пересуває вибір у сітці, щоб після
        # закриття «Видалити фото» стосувалось того, що людина бачила.
        self.viewer.index_changed.connect(self.list.setCurrentRow)
        self.viewer.show()
        return self.viewer

    def _add(self) -> None:
        patterns = " ".join(f"*{s}" for s in sorted(PHOTO_SUFFIXES))
        files, _ = QFileDialog.getOpenFileNames(self, "Виберіть фото", "", f"Зображення ({patterns})")
        if not files:
            return
        caption, _ = QInputDialog.getText(self, "Фото", "Підпис (можна залишити порожнім):")
        for path in files:
            guarded(self, lambda p=path: self.session.services.media.add_photo(
                self.session.user, self.revision_id, Path(p), caption.strip(), None))
        self._fill()

    def paste(self) -> bool:
        """Додає фото з буфера обміну. Повертає True, якщо фото додано."""
        if not self.editable:
            return False
        found = clipboard_photo()
        if found is None:
            guarded(self, self._no_image)
            return False
        media = self.session.services.media
        if isinstance(found, Path):
            ok, _ = guarded(self, lambda: media.add_photo(
                self.session.user, self.revision_id, found, "", None))
        else:
            data, suffix = found
            ok, _ = guarded(self, lambda: media.add_photo_data(
                self.session.user, self.revision_id, data, suffix, "", None))
        if ok:
            self._fill()
            self.list.setCurrentRow(self.list.count() - 1)
        return ok

    @staticmethod
    def _no_image() -> None:
        raise ValueError("У буфері обміну немає зображення")

    def _delete(self) -> None:
        photo = self._current()
        if photo is None or not confirm(self, "Видалити вибране фото?"):
            return
        ok, _ = guarded(self, lambda: self.session.services.media.delete_photo(
            self.session.user, photo.id))
        if ok:
            self._fill()
