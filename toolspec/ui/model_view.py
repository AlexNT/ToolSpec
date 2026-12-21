"""Перегляд 3D-моделі з поворотом мишею (21.12.2026, прохання Oleksii).

Стоїть у блоці «Друкована деталь» форми позиції номенклатури
(print_part_box.py) замість маленької картинки 160x120. ModelViewer
малює модель тим самим render_model з model_thumb.py, що й збережену
мініатюру, тому мініатюра після збереження показує той ракурс і вигляд,
які людина вибрала тут.

Керування: перетягування лівою кнопкою крутить модель (0,5° на піксель),
колесико змінює масштаб (з 21.12.2026, прохання Oleksii: замість
автозуму, через який розмір стрибав при повороті; ViewSettings.zoom),
кнопки «Ізометрія», «Спереду», «Збоку», «Зверху» ставлять стандартні
ракурси, списки «Вигляд» і «Колір» міняють стиль показу й колір пластику.

Малювання в Python повільне на великих сітках, тому під час повороту
малюється спрощена копія (не більше FAST_TRIANGLES трикутників, вершини
злиті в кубиках, mesh_simplify.py) без згладжування, а повна модель лише
після того, як кнопку миші відпустили.
Готова картинка кешується, поки не змінились ракурс чи розмір.

Без розібраної моделі (файл не розібрано, Диск не віддав модель) віджет
показує готову PNG або текст.

Збільшений перегляд (21.12.2026, прохання Oleksii: подвійний клік по
мініатюрі друкованої деталі показує модель більшою) бере ту саму панель
з resizable=True (zoom_view.py): полотно тягнеться разом з вікном, а
картинка перемальовується під новий розмір.
"""

from __future__ import annotations

from dataclasses import replace

from PySide6.QtCore import QPoint, Qt, QTimer, Signal
from PySide6.QtGui import QImage, QPainter, QPixmap
from PySide6.QtWidgets import (
    QComboBox, QHBoxLayout, QPushButton, QSizePolicy, QVBoxLayout, QWidget,
)

from ..services.mesh_simplify import cluster_triangles
from ..services.model3d import Model3D
from .model_thumb import (
    COLORS, DEFAULT_PITCH, DEFAULT_YAW, STYLE_LABELS, ViewSettings, image_to_png, render_model,
)

# Розмір вікна перегляду, 4:3 як мініатюра 320x240, але більше.
VIEW_W = 400
VIEW_H = 300

# Скільки трикутників малювати під час повороту мишею. Заміряно 21.12.2026
# на Ganymede: 20 тис. малюються за 0,35 с (поворот смикається), 8 тис.
# приблизно за 0,15 с. Повна сітка 100 тис. після відпускання миші 2,4 с.
# 12 тис. обрано, щоб типова деталь зі STEP (тестова bracket.step дає
# 9,5 тис.) крутилась без спрощення: у STEP грані розбиті окремо, і злиття
# вершин лишало б між ними щілини.
FAST_TRIANGLES = 12_000

# Понад цю площу (у пікселях) повна модель малюється без supersample:
# у збільшеному вікні 1200x900 подвійне згладжування означало б картинку
# 2400x1800, і поворот великої сітки чекав би кілька секунд. На такому
# розмірі зубці країв і без нього майже не видно.
SUPERSAMPLE_MAX_AREA = 2 * VIEW_W * VIEW_H

# Колесико: множник масштабу на крок, межі масштабу і пауза після
# останнього кроку, після якої модель малюється повністю (мс).
ZOOM_STEP = 1.15
ZOOM_MIN = 0.2
ZOOM_MAX = 20.0
ZOOM_SETTLE_MS = 250

# Градусів повороту на піксель руху миші.
DEGREES_PER_PIXEL = 0.5

# Стандартні ракурси: підпис -> (азимут, кут над горизонтом).
# «Спереду» дивиться з боку -Y, як у слайсерах; «Збоку» з боку +X.
STANDARD_VIEWS = {
    "Ізометрія": (DEFAULT_YAW, DEFAULT_PITCH),
    "Спереду": (-90.0, 0.0),
    "Збоку": (0.0, 0.0),
    "Зверху": (-90.0, 90.0),
}


def thin_model(model: Model3D, limit: int = FAST_TRIANGLES) -> Model3D:
    """Спрощена копія моделі для повороту: не більше limit трикутників.

    Вершини зливаються в кубиках (services/mesh_simplify.py), тож деталь
    лишається суцільною, лише грубішою. До 21.12.2026 бралась кожна k-та
    грань, і деталь під час повороту розсипалась на окремі трикутники.
    """
    if model.triangle_count <= limit:
        return model
    return Model3D(triangles=cluster_triangles(model.triangles, limit),
                   polylines=model.polylines, loose_polylines=model.loose_polylines,
                   solid=model.solid)


class ModelViewer(QWidget):
    """Полотно з моделлю. view_changed: після повороту (миша відпущена) чи
    зміни вигляду, щоб власник знав, що мініатюру треба перемалювати."""

    view_changed = Signal()

    def __init__(self, parent=None, resizable: bool = False):
        """resizable: полотно не менше VIEW_W x VIEW_H і тягнеться з вікном
        (збільшений перегляд); інакше сталий розмір, як у формі позиції."""
        super().__init__(parent)
        if resizable:
            self.setMinimumSize(VIEW_W, VIEW_H)
            self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        else:
            self.setFixedSize(VIEW_W, VIEW_H)
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        self.model: Model3D | None = None
        self._fast: Model3D | None = None
        # zoom=1: деталь вписана сферою, масштаб не змінюється при повороті.
        self.view = ViewSettings(zoom=1.0)
        self._image: QImage | None = None
        self._static: QPixmap | None = None
        self._text = "Немає моделі"
        self._drag_from: QPoint | None = None
        self._dragging = False
        # Після останнього кроку колесика через ZOOM_SETTLE_MS модель
        # перемальовується повністю; до того спрощено, як під час повороту.
        self._settle = QTimer(self)
        self._settle.setSingleShot(True)
        self._settle.setInterval(ZOOM_SETTLE_MS)
        self._settle.timeout.connect(self._finish_zoom)

    # ---- що показувати ----

    def set_model(self, model: Model3D | None) -> None:
        """Розібрана модель для повороту; None повертає до картинки чи тексту."""
        self.model = None if model is None or model.is_empty() else model
        # Спрощена копія робиться при першому повороті: на сітці 150 тис.
        # трикутників це близько 1 с, і відкриття форми не має на це чекати.
        self._fast = None
        self._image = None
        self.setCursor(Qt.CursorShape.OpenHandCursor if self.model
                       else Qt.CursorShape.ArrowCursor)
        self.update()

    def show_static(self, png: bytes | None, text: str = "") -> None:
        """Без моделі: готова PNG (збережена мініатюра) або текст."""
        self.set_model(None)
        pixmap = QPixmap()
        self._static = pixmap if png and pixmap.loadFromData(png) else None
        self._text = text
        self.update()

    def set_view(self, view: ViewSettings) -> None:
        if view != self.view:
            self.view = view
            self._image = None
            self.update()
            self.view_changed.emit()

    def thumbnail_png(self) -> bytes | None:
        """Мініатюра 320x240 з поточним ракурсом і виглядом; None без моделі."""
        if self.model is None:
            return None
        return image_to_png(render_model(self.model, view=self.view))

    # ---- малювання ----

    def _render(self) -> QImage:
        width, height = self.width(), self.height()
        if self._image is not None and self._image.size() != self.size():
            self._image = None  # вікно змінило розмір: малюємо наново
        if self._image is None:
            if self._dragging:
                if self._fast is None:
                    self._fast = thin_model(self.model)
                self._image = render_model(self._fast, width, height, self.view, supersample=1)
            elif width * height > SUPERSAMPLE_MAX_AREA:
                self._image = render_model(self.model, width, height, self.view, supersample=1)
            else:
                self._image = render_model(self.model, width, height, self.view)
        return self._image

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        try:
            if self.model is not None:
                painter.drawImage(0, 0, self._render())
            elif self._static is not None:
                scaled = self._static.scaled(self.size(), Qt.AspectRatioMode.KeepAspectRatio,
                                             Qt.TransformationMode.SmoothTransformation)
                painter.drawPixmap((self.width() - scaled.width()) // 2,
                                   (self.height() - scaled.height()) // 2, scaled)
            else:
                # Колір тексту з палітри, щоб напис було видно в обох темах.
                painter.setPen(self.palette().windowText().color())
                painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, self._text)
            painter.setPen(self.palette().mid().color())
            painter.drawRect(self.rect().adjusted(0, 0, -1, -1))
        finally:
            painter.end()

    # ---- миша ----

    def mousePressEvent(self, event) -> None:
        if self.model is not None and event.button() == Qt.MouseButton.LeftButton:
            self._drag_from = event.position().toPoint()
            self.setCursor(Qt.CursorShape.ClosedHandCursor)

    def mouseMoveEvent(self, event) -> None:
        if self._drag_from is None:
            return
        pos = event.position().toPoint()
        delta = pos - self._drag_from
        self._drag_from = pos
        self.drag_by(delta.x(), delta.y(), final=False)

    def mouseReleaseEvent(self, _event) -> None:
        if self._drag_from is None:
            return
        self._drag_from = None
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        self.drag_by(0, 0, final=True)

    def wheelEvent(self, event) -> None:
        if self.model is None:
            return
        # angleDelta у восьмих частках градуса: один крок колесика 120.
        self.zoom_by(event.angleDelta().y() / 120)
        event.accept()

    def zoom_by(self, steps: float) -> None:
        """Масштаб на steps кроків колесика (угору більше, униз менше).

        Кожен крок множить масштаб на ZOOM_STEP; межі ZOOM_MIN і ZOOM_MAX,
        щоб деталь не зникла в точку і не вилізла за кадр цілком.
        """
        if self.model is None or not steps:
            return
        zoom = (self.view.zoom or 1.0) * ZOOM_STEP ** steps
        self.view = replace(self.view, zoom=max(ZOOM_MIN, min(ZOOM_MAX, zoom)))
        self._dragging = True
        self._image = None
        self.update()
        self._settle.start()

    def _finish_zoom(self) -> None:
        self._dragging = False
        self._image = None
        self.update()
        self.view_changed.emit()

    def drag_by(self, dx: int, dy: int, final: bool) -> None:
        """Поворот на рух миші (dx, dy) у пікселях. Окремо, щоб тести могли
        крутити без справжньої миші. final: кнопку відпущено, малюємо повну
        модель і повідомляємо власника.

        Рух праворуч крутить модель праворуч (камера йде ліворуч, азимут
        зменшується), рух униз показує модель більше згори.
        """
        self._dragging = not final
        self.view = self.view.rotated(-dx * DEGREES_PER_PIXEL, dy * DEGREES_PER_PIXEL)
        self._image = None
        self.update()
        if final:
            self.view_changed.emit()


class ModelViewPanel(QWidget):
    """ModelViewer з кнопками стандартних ракурсів і списками вигляду й кольору."""

    def __init__(self, parent=None, resizable: bool = False):
        super().__init__(parent)
        self.viewer = ModelViewer(resizable=resizable)
        self.style_combo = QComboBox()
        for code, label in STYLE_LABELS.items():
            self.style_combo.addItem(label, code)
        self.color_combo = QComboBox()
        for label, color in COLORS.items():
            self.color_combo.addItem(label, color)
        self.view_buttons: dict[str, QPushButton] = {}
        views = QHBoxLayout()
        views.setContentsMargins(0, 0, 0, 0)
        for label, (yaw, pitch) in STANDARD_VIEWS.items():
            btn = QPushButton(label)
            btn.clicked.connect(lambda _c=False, y=yaw, p=pitch: self._set_angles(y, p))
            self.view_buttons[label] = btn
            views.addWidget(btn)
        looks = QHBoxLayout()
        looks.setContentsMargins(0, 0, 0, 0)
        looks.addWidget(self.style_combo, 1)
        looks.addWidget(self.color_combo, 1)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.viewer, 1)
        layout.addLayout(views)
        layout.addLayout(looks)
        self.style_combo.currentIndexChanged.connect(self._apply_look)
        self.color_combo.currentIndexChanged.connect(self._apply_look)
        self.viewer.setToolTip("Потягніть мишею, щоб повернути модель")
        self.set_controls_enabled(False)

    def set_controls_enabled(self, enabled: bool) -> None:
        """Кнопки ракурсів і списки мають сенс лише для розібраної моделі."""
        for widget in (*self.view_buttons.values(), self.style_combo, self.color_combo):
            widget.setEnabled(enabled)

    def set_model(self, model: Model3D | None) -> None:
        self.viewer.set_model(model)
        self.set_controls_enabled(self.viewer.model is not None)

    def show_static(self, png: bytes | None, text: str = "") -> None:
        self.viewer.show_static(png, text)
        self.set_controls_enabled(False)

    def _set_angles(self, yaw: float, pitch: float) -> None:
        v = self.viewer.view
        self.viewer.set_view(replace(v, yaw=yaw, pitch=pitch))

    def _apply_look(self, *_args) -> None:
        v = self.viewer.view
        self.viewer.set_view(replace(v, style=self.style_combo.currentData(),
                                     color=self.color_combo.currentData()))
