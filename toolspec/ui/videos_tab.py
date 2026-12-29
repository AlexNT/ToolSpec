"""Вкладка відео виробу: список, додавання, видалення, відкриття.

Вбудованого плеєра немає: модуль QtMultimedia додав би до exe десятки
мегабайт кодеків. Відео відкривається програмою, яку Windows має для цього
формату (Кіно й ТБ, VLC тощо), через тимчасовий файл (MediaService.export_video).
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QAbstractItemView, QFileDialog, QHBoxLayout, QHeaderView, QInputDialog, QLabel,
    QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from ..models import Video, format_size
from ..services.media_limits import MAX_VIDEO_BYTES, MB, VIDEO_SUFFIXES
from .column_widths import ColumnWidths
from .common import Session, confirm, guarded


class VideosTab(QWidget):
    def __init__(self, session: Session, parent=None):
        super().__init__(parent)
        self.session = session
        self.revision_id = 0
        self.videos: list[Video] = []

        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["Підпис", "Файл", "Розмір"])
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        # «Підпис» займає решту місця, мишею міняються лише «Файл» і «Розмір».
        self.widths = ColumnWidths(self.table, "videos", session)
        self.open_btn = QPushButton("Відкрити")
        self.add_btn = QPushButton("Додати відео")
        self.delete_btn = QPushButton("Видалити відео")
        hint = QLabel(f"Подвійний клік відкриває відео в програмі Windows. "
                      f"Найбільший файл {MAX_VIDEO_BYTES // MB} МБ.")

        buttons = QHBoxLayout()
        buttons.addWidget(self.open_btn)
        buttons.addStretch(1)
        buttons.addWidget(self.add_btn)
        buttons.addWidget(self.delete_btn)
        for btn in (self.add_btn, self.delete_btn):
            btn.setVisible(session.can_edit)
        layout = QVBoxLayout(self)
        layout.addWidget(hint)
        layout.addWidget(self.table)
        layout.addLayout(buttons)

        self.open_btn.clicked.connect(self._open)
        self.table.doubleClicked.connect(self._open)
        self.add_btn.clicked.connect(self._add)
        self.delete_btn.clicked.connect(self._delete)

    def show_revision(self, revision_id: int, editable: bool) -> None:
        self.revision_id = revision_id
        self.add_btn.setEnabled(editable)
        self.delete_btn.setEnabled(editable)
        self._fill()

    def _fill(self) -> None:
        self.videos = (self.session.services.media.list_videos(self.revision_id)
                       if self.revision_id else [])
        self.table.setRowCount(len(self.videos))
        for row, video in enumerate(self.videos):
            for col, text in enumerate((video.caption or "-", video.file_name,
                                        format_size(video.size_bytes))):
                cell = QTableWidgetItem(text)
                cell.setData(Qt.ItemDataRole.UserRole, video.id)
                self.table.setItem(row, col, cell)
        self.table.resizeColumnsToContents()
        self.widths.apply()
        self.open_btn.setEnabled(bool(self.videos))

    def _current(self) -> Video | None:
        row = self.table.currentRow()
        return self.videos[row] if 0 <= row < len(self.videos) else None

    def _open(self, *_args) -> None:
        video = self._current()
        if video is None:
            return
        ok, path = guarded(self, lambda: self.session.services.media.export_video(video))
        if ok:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))

    def _add(self) -> None:
        patterns = " ".join(f"*{s}" for s in sorted(VIDEO_SUFFIXES))
        files, _ = QFileDialog.getOpenFileNames(self, "Виберіть відео", "", f"Відео ({patterns})")
        if not files:
            return
        caption, _ = QInputDialog.getText(self, "Відео", "Підпис (можна залишити порожнім):")
        for path in files:
            guarded(self, lambda p=path: self.session.services.media.add_video(
                self.session.user, self.revision_id, Path(p), caption.strip()))
        self._fill()

    def _delete(self) -> None:
        video = self._current()
        if video is None or not confirm(self, f"Видалити відео «{video.file_name}»?"):
            return
        ok, _ = guarded(self, lambda: self.session.services.media.delete_video(
            self.session.user, video.id))
        if ok:
            self._fill()
