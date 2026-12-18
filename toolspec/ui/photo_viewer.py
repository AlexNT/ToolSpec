"""Вікно збільшеного перегляду фото виробу.

Відкривається кліком по мініатюрі в `photos_tab.PhotosTab`. Закривається
клавішею Esc або кліком мишею по фото. Стрілки вліво і вправо гортають
фото того самого виробу. Картинки вікно отримує готовими від PhotosTab,
файлів з Диска само не читає.
"""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QGuiApplication, QPixmap
from PySide6.QtWidgets import QDialog, QLabel, QVBoxLayout

# Частка доступної площі екрана, яку займає вікно. Не весь екран, щоб
# було видно, що це окреме вікно поверх програми.
_SCREEN_SHARE = 0.85

# Сторінка перегляду: картинка (порожня, якщо файл недоступний), підпис,
# текст помилки (порожній, якщо картинка є).
Page = tuple[QPixmap, str, str]


class PhotoViewer(QDialog):
    """Показує одне фото на весь розмір вікна зі збереженням пропорцій.

    pages: список сторінок у порядку сітки мініатюр.
    index: з якої почати.
    index_changed(int): випромінюється при гортанні стрілками.
    """

    index_changed = Signal(int)

    def __init__(self, pages: list[Page], index: int, parent=None):
        super().__init__(parent)
        self.pages = pages
        self.index = max(0, min(index, len(pages) - 1))
        self.setModal(True)
        self.image = QLabel()
        self.image.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.image.setWordWrap(True)
        # Без мінімуму QLabel з великою картинкою не дав би вікну зменшитись.
        self.image.setMinimumSize(1, 1)
        self.caption = QLabel()
        self.caption.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout = QVBoxLayout(self)
        layout.addWidget(self.image, 1)
        layout.addWidget(self.caption)
        self.resize(self._start_size())
        self._show_page()

    def _start_size(self) -> QSize:
        """Розмір вікна: частка екрана, на якому стоїть батьківське вікно."""
        screen = self.screen() or QGuiApplication.primaryScreen()
        if screen is None:  # без дисплея в окремих тестових середовищах
            return QSize(800, 600)
        area = screen.availableGeometry().size()
        return QSize(int(area.width() * _SCREEN_SHARE), int(area.height() * _SCREEN_SHARE))

    def _show_page(self) -> None:
        if not self.pages:
            self.image.setText("Немає фото")
            return
        pixmap, caption, error = self.pages[self.index]
        count = f"{self.index + 1} з {len(self.pages)}"
        self.setWindowTitle(f"Фото {count}: {caption}")
        hint = "Esc або клік: закрити"
        if len(self.pages) > 1:
            hint += ", стрілки: попереднє і наступне"
        self.caption.setText(f"{caption}   ({count}; {hint})")
        if pixmap.isNull():
            self.image.setPixmap(QPixmap())
            self.image.setText(error or "Фото недоступне")
            return
        self._fit()

    def _fit(self) -> None:
        """Вписує картинку в поточний розмір поля зі збереженням пропорцій.

        Маленьке фото не розтягується більше за свій розмір: збільшений
        знімок 200x150 був би просто розмитим.
        """
        if not self.pages:
            return
        pixmap = self.pages[self.index][0]
        if pixmap.isNull():
            return
        target = self.image.size()
        if pixmap.width() <= target.width() and pixmap.height() <= target.height():
            self.image.setPixmap(pixmap)
            return
        self.image.setPixmap(pixmap.scaled(
            target, Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation))

    def go(self, step: int) -> None:
        """Перехід на step фото вперед (або назад, якщо від'ємне), по колу."""
        if len(self.pages) < 2:
            return
        self.index = (self.index + step) % len(self.pages)
        self._show_page()
        self.index_changed.emit(self.index)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._fit()

    def mousePressEvent(self, event) -> None:
        # Клік будь-де у вікні закриває перегляд, як просив Oleksii.
        if event.button() == Qt.MouseButton.LeftButton:
            self.accept()
            return
        super().mousePressEvent(event)

    def keyPressEvent(self, event) -> None:
        # Esc закриває сам QDialog (reject), тут лише стрілки.
        if event.key() == Qt.Key.Key_Left:
            self.go(-1)
        elif event.key() == Qt.Key.Key_Right:
            self.go(1)
        else:
            super().keyPressEvent(event)
