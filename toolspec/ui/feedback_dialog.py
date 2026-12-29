"""Вікно «Оцінка і відгуки» і рядок з кнопкою, яка його відкриває.

До 29.12.2026 блок з оцінкою і коментарями стояв унизу вкладки «Загальне» і
разом з фото й відомостями не давав головному вікну стати нижчим за 852 px:
на екрані 1366x768 картка виробу не вміщалась (прохання Oleksii). Тепер на
картці один рядок (FeedbackBar) із середньою оцінкою, кількістю коментарів
і кнопкою, а сам блок (CommentsTab з comments_tab.py) лежить у вікні.

Використовує item_card.py. FeedbackDialog створюється один на картку і
показується повторно, CommentsTab у ньому оновлюється разом з карткою.
"""

from __future__ import annotations

from PySide6.QtWidgets import (
    QDialog, QDialogButtonBox, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget,
)

from .comments_tab import CommentsTab
from .common import Session


class FeedbackDialog(QDialog):
    """Вікно з оцінкою й коментарями виробу, вибраного в таблиці."""

    def __init__(self, session: Session, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Оцінка і відгуки")
        self.item_label = QLabel()
        self.item_label.setWordWrap(True)
        self.feedback = CommentsTab(session)
        buttons = QDialogButtonBox()
        close_btn = buttons.addButton("Закрити", QDialogButtonBox.ButtonRole.RejectRole)
        # Інакше Enter міг би закрити вікно посеред роботи з відгуками.
        close_btn.setAutoDefault(False)
        for btn in self.feedback.findChildren(QPushButton):
            btn.setAutoDefault(False)
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addWidget(self.item_label)
        layout.addWidget(self.feedback, 1)
        layout.addWidget(buttons)
        # Висота менша за 497 px: стільки лишається вікну на екрані 1280x720 з
        # масштабом 125 % без панелі задач і заголовка.
        self.resize(560, 480)


class FeedbackBar(QWidget):
    """Рядок картки: «Оцінка: 4,3 ★ (7), коментарів: 2» і кнопка вікна.

    self.dialog це вікно, self.feedback блок усередині нього.
    """

    def __init__(self, session: Session, parent=None):
        super().__init__(parent)
        self.session = session
        self.dialog = FeedbackDialog(session, self)
        self.feedback = self.dialog.feedback
        self.label = QLabel()
        self.label.setWordWrap(True)
        self.open_btn = QPushButton("Оцінка і відгуки...")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.label, 1)
        layout.addWidget(self.open_btn)
        # open(), а не exec(): вікно модальне, але тести не зависають.
        self.open_btn.clicked.connect(self.dialog.open)
        self.feedback.changed.connect(self.refresh)
        self.refresh()

    def show_item(self, item_id: int) -> None:
        """Перемикає вікно і рядок на виріб; 0 означає, що нічого не вибрано."""
        try:
            self.feedback.show_item(item_id)
        finally:
            # Навіть якщо відгуки не прочитались, кнопка має відповідати
            # вибраному виробу, а не попередньому.
            self.open_btn.setEnabled(bool(item_id))
        self.refresh()

    def refresh(self) -> None:
        """Переписує рядок картки і назву виробу у вікні після зміни відгуків."""
        item_id = self.feedback.item_id
        self.open_btn.setEnabled(bool(item_id))
        if not item_id:
            self.label.clear()
            self.dialog.item_label.clear()
            return
        services = self.session.services
        item = services.catalog.get_item(item_id)
        self.dialog.item_label.setText(f"{item.code}  {item.name}")
        summary = services.feedback.rating_summary(item_id)
        rating = f"Оцінка: {summary.text}" if summary.count else "Оцінок ще немає"
        self.label.setText(f"{rating}, коментарів: {len(self.feedback.comments)}")
