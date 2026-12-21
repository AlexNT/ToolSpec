"""Збільшений перегляд мініатюри за подвійним кліком (21.12.2026).

Прохання Oleksii: подвійний клік по мініатюрі показує її більшою, а якщо
це друкована деталь з 3D-моделлю, ще більшу модель, яку можна крутити.
Викликають таблиця специфікації (spec_tab.py, колонка «Фото»), вікно
вибору позиції «Каталог...» (part_picker.py) і вікно «Номенклатура»
(parts_dialog.py, колонка «Фото» і фото вибраної позиції).

Що показується:
- є модель (model_file_id): вікно ModelZoomDialog з вкладкою «3D-модель»
  (та сама ModelViewPanel, що у формі позиції, але розтягнута на вікно) і,
  якщо є окреме фото, вкладкою «Фото»;
- лише фото: наявне вікно PhotoViewer (photo_viewer.py) з однією сторінкою;
- нічого: вікно не відкривається, open_zoom повертає None.

Обидва вікна модальні через show(), а не exec(), як PhotoViewer: інакше
тести без дисплея зависали б. Файли читаються лише через сервіси, і
недоступний Диск дає текст причини у вікні, а не вікно з помилкою.
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QEvent, QObject, QSize, Qt, Signal
from PySide6.QtGui import QGuiApplication, QPixmap
from PySide6.QtWidgets import QApplication, QDialog, QLabel, QTabWidget, QVBoxLayout, QWidget

from ..models import PrintedFields
from ..services.model3d import ModelError, load_model
from .common import USER_ERRORS, Session
from .model_view import ModelViewPanel
from .photo_viewer import PhotoViewer

# Частка екрана під вікно, як у PhotoViewer.
_SCREEN_SHARE = 0.85


def _screen_size(widget: QWidget) -> QSize:
    screen = widget.screen() or QGuiApplication.primaryScreen()
    if screen is None:
        return QSize(1000, 750)
    area = screen.availableGeometry().size()
    return QSize(int(area.width() * _SCREEN_SHARE), int(area.height() * _SCREEN_SHARE))


def _read_photo(session: Session, file_id: int) -> tuple[QPixmap, str]:
    """Картинка файлу і текст помилки (порожній, якщо прочиталась)."""
    try:
        data = session.services.media.file_bytes(file_id)
    except USER_ERRORS as exc:
        return QPixmap(), f"Фото недоступне: {exc}"
    pixmap = QPixmap()
    if not data or not pixmap.loadFromData(data):
        return QPixmap(), "Файл не схожий на зображення"
    return pixmap, ""


class ModelZoomDialog(QDialog):
    """Велика 3D-модель з поворотом і, якщо є, фото на другій вкладці.

    source: рядок специфікації або позиція номенклатури з model_file_id.
    photo_file_id: окреме фото (не мініатюра моделі) або None.
    """

    def __init__(self, session: Session, title: str, source: PrintedFields,
                 photo_file_id: int | None = None, parent=None):
        super().__init__(parent)
        self.session = session
        self.setWindowTitle(f"3D-модель: {title}")
        self.setModal(True)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.panel = ModelViewPanel(resizable=True)
        self.tabs = QTabWidget()
        self.tabs.addTab(self.panel, "3D-модель")
        self.photo_label: QLabel | None = None
        self._photo = QPixmap()
        if photo_file_id is not None:
            self._photo, error = _read_photo(session, photo_file_id)
            self.photo_label = QLabel(error)
            self.photo_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self.photo_label.setWordWrap(True)
            self.photo_label.setMinimumSize(1, 1)
            self.tabs.addTab(self.photo_label, "Фото")
        self.hint = QLabel("Потягніть модель мишею, щоб повернути. Esc: закрити")
        layout = QVBoxLayout(self)
        layout.addWidget(self.tabs, 1)
        layout.addWidget(self.hint)
        self.resize(_screen_size(self))
        self._load_model(source)

    def _load_model(self, source: PrintedFields) -> None:
        """Читає модель з папки. Не вдалося: збережена мініатюра і причина."""
        models = self.session.services.print_models
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            data = models.model_bytes(source)
            model = load_model(data, Path(models.model_name(source)).suffix)
        except (*USER_ERRORS, ModelError) as exc:
            try:
                png = models.thumb_bytes(source)
            except USER_ERRORS:
                png = b""
            self.panel.show_static(png, f"Модель недоступна: {exc}")
            self.hint.setText(f"Модель недоступна: {exc}")
            return
        finally:
            QApplication.restoreOverrideCursor()
        self.panel.set_model(model)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._fit_photo()

    def _fit_photo(self) -> None:
        if self.photo_label is None or self._photo.isNull():
            return
        target = self.photo_label.size()
        pixmap = self._photo
        if pixmap.width() > target.width() or pixmap.height() > target.height():
            pixmap = pixmap.scaled(target, Qt.AspectRatioMode.KeepAspectRatio,
                                   Qt.TransformationMode.SmoothTransformation)
        self.photo_label.setPixmap(pixmap)


def open_zoom(session: Session, parent, title: str, photo_file_id: int | None,
              model_source: PrintedFields | None = None) -> QDialog | None:
    """Відкриває збільшений перегляд і повертає вікно (None, якщо нічого показати).

    photo_file_id: фото, що стоїть у мініатюрі. Якщо це та сама мініатюра
    моделі, окремої вкладки «Фото» не буде.
    model_source: рядок чи позиція з моделлю; без model_file_id не зважаємо.
    """
    if model_source is not None and model_source.model_file_id is not None:
        photo = photo_file_id if photo_file_id != model_source.model_thumb_file_id else None
        dialog = ModelZoomDialog(session, title, model_source, photo, parent)
    elif photo_file_id is not None:
        pixmap, error = _read_photo(session, photo_file_id)
        dialog = PhotoViewer([(pixmap, title, error)], 0, parent)
        dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
    else:
        return None
    dialog.show()
    return dialog


class _DoubleClickFilter(QObject):
    """Ловить подвійний клік лівою і випромінює double_clicked.

    Сигнал, а не збережений callback: фільтр живе в C++ як дочірній об'єкт
    віджета, і пряме посилання на метод вікна створювало цикл, на якому
    збирач сміття Python падав з access violation (перевірено тестами
    21.12.2026). З'єднання сигналу з методом PySide тримає слабко."""

    double_clicked = Signal()

    def eventFilter(self, _obj, event) -> bool:
        if (event.type() == QEvent.Type.MouseButtonDblClick
                and event.button() == Qt.MouseButton.LeftButton):
            self.double_clicked.emit()
            return True
        return False


def on_double_click(widget: QWidget, callback) -> None:
    """Викликає callback() на подвійний клік лівою по widget (наприклад, по
    QLabel з фото, який сам сигналу кліку не має)."""
    event_filter = _DoubleClickFilter(widget)
    event_filter.double_clicked.connect(callback)
    widget.installEventFilter(event_filter)
