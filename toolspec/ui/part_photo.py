"""Фото деталі в каталозі комплектації: перегляд і вибір у формі позиції.

PartPhotoBox стоїть у PartEditDialog (parts_dialog.py) і лише запам'ятовує,
що людина зробила з фото: вибрала файл, вставила з буфера чи прибрала.
Записує фото PartsService.set_photo уже після «Зберегти»; до того в папці
на Диску нічого не з'являється. show_photo і make_preview_label спільні з
вікном каталогу, де праворуч видно фото вибраної позиції.

Винесено з parts_dialog.py 18.12.2026, щоб вікно каталогу не розросталось.
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QFileDialog, QHBoxLayout, QLabel, QMessageBox, QPushButton, QVBoxLayout, QWidget,
)

from ..services.media_limits import PHOTO_SUFFIXES, check_photo, read_checked
from .common import guarded
from .photos_tab import clipboard_photo

# Розмір місця під фото в пікселях: досить, щоб упізнати деталь, і форма
# не розростається на півекрана.
PREVIEW_W, PREVIEW_H = 320, 240


def make_preview_label() -> QLabel:
    """Порожнє місце під фото фіксованого розміру з рамкою з палітри
    (StyledPanel), щоб його було видно в обох темах."""
    label = QLabel()
    label.setFixedSize(PREVIEW_W, PREVIEW_H)
    label.setAlignment(Qt.AlignmentFlag.AlignCenter)
    label.setFrameShape(QLabel.Shape.StyledPanel)
    label.setWordWrap(True)
    return label


def show_photo(label: QLabel, data: bytes, empty_text: str = "Фото немає") -> None:
    """Показує байти картинки в label, вписуючи в розмір; порожні дані дають текст."""
    pixmap = QPixmap()
    if data and pixmap.loadFromData(data):
        label.setPixmap(pixmap.scaled(PREVIEW_W, PREVIEW_H,
                                      Qt.AspectRatioMode.KeepAspectRatio,
                                      Qt.TransformationMode.SmoothTransformation))
    else:
        label.setPixmap(QPixmap())
        label.setText(empty_text if not data else "Файл не схожий на зображення")


class PartPhotoBox(QWidget):
    """Перегляд фото і кнопки «Вибрати файл...», «Вставити з буфера», «Прибрати фото».

    current: фото, що вже записане (байти), або b"".
    change після роботи з формою:
      None                  фото не чіпали;
      (None, "")            фото прибрали;
      (байти, ".png")       нове фото, розширення в нижньому регістрі.
    """

    def __init__(self, current: bytes = b"", parent=None):
        super().__init__(parent)
        self.change: tuple[bytes | None, str] | None = None
        self.label = make_preview_label()
        self.file_btn = QPushButton("Вибрати файл...")
        self.paste_btn = QPushButton("Вставити з буфера")
        self.clear_btn = QPushButton("Прибрати фото")
        buttons = QHBoxLayout()
        for btn in (self.file_btn, self.paste_btn, self.clear_btn):
            buttons.addWidget(btn)
        buttons.addStretch(1)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.label)
        layout.addLayout(buttons)
        show_photo(self.label, current)
        self.clear_btn.setEnabled(bool(current))
        self.file_btn.clicked.connect(self._choose_file)
        self.paste_btn.clicked.connect(self.paste)
        self.clear_btn.clicked.connect(self.clear)

    def set_photo(self, data: bytes, suffix: str) -> None:
        """Нове фото з файлу чи буфера. Формат і розмір перевіряються одразу
        (MediaError), щоб людина дізналась про відмову до «Зберегти»."""
        check_photo(suffix, len(data))
        self.change = (data, suffix.lower())
        show_photo(self.label, data)
        self.clear_btn.setEnabled(True)

    def _choose_file(self) -> None:
        patterns = " ".join(f"*{s}" for s in sorted(PHOTO_SUFFIXES))
        path, _ = QFileDialog.getOpenFileName(self, "Фото деталі", "",
                                              f"Зображення ({patterns})")
        if path:
            guarded(self, lambda: self.set_photo(read_checked(Path(path), check_photo),
                                                 Path(path).suffix))

    def paste(self) -> bool:
        """Фото з буфера: знімок екрана, картинка з браузера або файл з Провідника.
        False, якщо в буфері зображення немає або воно не підійшло."""
        found = clipboard_photo()
        if found is None:
            QMessageBox.information(self, "ToolSpec", "У буфері обміну немає зображення")
            return False
        if isinstance(found, Path):
            ok, _ = guarded(self, lambda: self.set_photo(read_checked(found, check_photo),
                                                         found.suffix))
        else:
            ok, _ = guarded(self, lambda: self.set_photo(*found))
        return ok

    def clear(self, *_args) -> None:
        """Позначає, що фото треба прибрати (запишеться після «Зберегти»)."""
        self.change = (None, "")
        show_photo(self.label, b"")
        self.clear_btn.setEnabled(False)
