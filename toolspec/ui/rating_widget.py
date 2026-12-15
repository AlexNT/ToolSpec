"""Віджет оцінки зірками від 1 до 5.

П'ять плоских кнопок із символами ★ (заповнена) і ☆ (порожня). Колір
береться з палітри (текст кнопки), тому в темній темі зірки не стають
світлими плямами. Клік по зірці N випромінює rated(N); сам віджет нічого
не зберігає, це робить вкладка через FeedbackService.
"""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QHBoxLayout, QToolButton, QWidget

FULL, EMPTY = "★", "☆"
STARS = 5


class StarRating(QWidget):
    """rated(int): користувач клікнув зірку з цим номером (1-5)."""

    rated = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._value = 0
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self.buttons: list[QToolButton] = []
        font = QFont()
        font.setPointSize(16)
        for number in range(1, STARS + 1):
            btn = QToolButton()
            btn.setAutoRaise(True)
            btn.setFont(font)
            btn.setToolTip(f"Оцінка {number} з {STARS}")
            # number=number фіксує значення в момент створення кнопки,
            # інакше всі кнопки бачили б останнє значення циклу.
            btn.clicked.connect(lambda _checked=False, number=number: self.rated.emit(number))
            layout.addWidget(btn)
            self.buttons.append(btn)
        layout.addStretch(1)
        self.set_value(0)

    def value(self) -> int:
        return self._value

    def set_value(self, value: int) -> None:
        """Скільки зірок заповнити; 0 означає «ще не оцінено»."""
        self._value = value
        for number, btn in enumerate(self.buttons, start=1):
            btn.setText(FULL if number <= value else EMPTY)
