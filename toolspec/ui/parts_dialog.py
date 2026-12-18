"""Вікно каталогу комплектації і форма однієї позиції.

Каталог відкривається кнопкою «Комплектація» на панелі головного вікна.
Адміністратор бачить запропоновані позиції вгорі зі станом «очікує
схвалення», схвалює, править і видаляє. Конструктор бачить той самий
список і може лише запропонувати нову позицію або відкликати свою
пропозицію, поки її не схвалили. Усі правила перевіряє
services/parts_service.py, тут лише кнопки.

Форма позиції з 18.12.2026 (прохання Oleksii) має лише назву і фото
деталі. Ціна, посилання, тип, одиниця і примітка задаються в самому
рядку специфікації (spec_line_dialog.py).
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView, QDialog, QFileDialog, QHBoxLayout, QHeaderView, QLabel, QLineEdit,
    QMessageBox, QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from ..models import PART_STATUS_LABELS, CatalogPart
from ..services.media_limits import PHOTO_SUFFIXES, check_photo, read_checked
from ..services.permissions import can_moderate_parts
from .common import USER_ERRORS, Session, confirm, guarded
from .dialogs import _FormDialog
from .photos_tab import clipboard_photo

# Розмір місця під фото в пікселях: досить, щоб упізнати деталь, і форма
# не розростається на півекрана.
_PREVIEW_W, _PREVIEW_H = 320, 240


def _show_photo(label: QLabel, data: bytes, empty_text: str = "Фото немає") -> None:
    """Показує байти картинки в label, вписуючи в розмір; порожні дані дають текст."""
    pixmap = QPixmap()
    if data and pixmap.loadFromData(data):
        label.setPixmap(pixmap.scaled(_PREVIEW_W, _PREVIEW_H,
                                      Qt.AspectRatioMode.KeepAspectRatio,
                                      Qt.TransformationMode.SmoothTransformation))
    else:
        label.setPixmap(QPixmap())
        label.setText(empty_text if not data else "Файл не схожий на зображення")


class PartEditDialog(_FormDialog):
    """Нова позиція (part=None) або правка наявної: назва і фото деталі.

    name: початкова назва нової позиції, наприклад те, що людина вже
    набрала в полі назви рядка специфікації.
    photo: байти наявного фото для показу (читає викликач через сервіс).
    values() дає поля для PartsService, photo_change() нове фото або None,
    якщо фото не чіпали.
    """

    def __init__(self, part: CatalogPart | None = None, name: str = "", photo: bytes = b"",
                 parent=None):
        super().__init__("Позиція комплектації", parent)
        self.name_edit = QLineEdit(part.name if part else name)
        self.photo_label = QLabel()
        self.photo_label.setFixedSize(_PREVIEW_W, _PREVIEW_H)
        self.photo_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.photo_label.setFrameShape(QLabel.Shape.StyledPanel)
        self.file_btn = QPushButton("Вибрати файл...")
        self.paste_btn = QPushButton("Вставити з буфера")
        self.clear_btn = QPushButton("Прибрати фото")
        # (байти, розширення) нового фото; (None, "") означає «прибрати».
        self._photo_change: tuple[bytes | None, str] | None = None
        self._has_photo = bool(photo)

        photo_buttons = QHBoxLayout()
        for btn in (self.file_btn, self.paste_btn, self.clear_btn):
            photo_buttons.addWidget(btn)
        photo_buttons.addStretch(1)
        photo_box = QWidget()
        photo_layout = QVBoxLayout(photo_box)
        photo_layout.setContentsMargins(0, 0, 0, 0)
        photo_layout.addWidget(self.photo_label)
        photo_layout.addLayout(photo_buttons)

        self.form.addRow("Назва", self.name_edit)
        self.form.addRow("Фото деталі", photo_box)
        _show_photo(self.photo_label, photo)
        self.clear_btn.setEnabled(self._has_photo)

        self.file_btn.clicked.connect(self._choose_file)
        self.paste_btn.clicked.connect(self.paste)
        self.clear_btn.clicked.connect(self.clear_photo)

    def values(self) -> dict:
        return {"name": self.name_edit.text()}

    def photo_change(self) -> tuple[bytes | None, str] | None:
        """None: фото не змінювали. (None, ""): прибрати. (байти, ".png"): нове."""
        return self._photo_change

    def set_photo(self, data: bytes, suffix: str) -> None:
        """Нове фото з файлу чи буфера; формат і розмір перевіряються одразу,
        щоб людина дізналась про відмову до «Зберегти»."""
        check_photo(suffix, len(data))
        self._photo_change = (data, suffix.lower())
        self._has_photo = True
        _show_photo(self.photo_label, data)
        self.clear_btn.setEnabled(True)

    def _choose_file(self) -> None:
        patterns = " ".join(f"*{s}" for s in sorted(PHOTO_SUFFIXES))
        path, _ = QFileDialog.getOpenFileName(self, "Фото деталі", "",
                                              f"Зображення ({patterns})")
        if path:
            guarded(self, lambda: self.set_photo(read_checked(Path(path), check_photo),
                                                 Path(path).suffix))

    def paste(self) -> bool:
        """Фото з буфера: знімок екрана, картинка з браузера або файл з Провідника."""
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

    def clear_photo(self, *_args) -> None:
        """Позначає, що фото треба прибрати (запишеться після «Зберегти»)."""
        self._photo_change = (None, "")
        self._has_photo = False
        _show_photo(self.photo_label, b"")
        self.clear_btn.setEnabled(False)


def _apply_photo(session: Session, parent, part_id: int, dialog: PartEditDialog) -> bool:
    """Записує зміну фото з форми, якщо вона є. False, якщо сервіс відмовив."""
    change = dialog.photo_change()
    if change is None:
        return True
    data, suffix = change
    ok, _ = guarded(parent, lambda: session.services.parts.set_photo(
        session.user, part_id, data, suffix or ".png"))
    return ok


def propose_part(session: Session, parent, name: str = "") -> CatalogPart | None:
    """Форма нової позиції і запис через сервіс. Спільна для вікна каталогу і
    діалогу рядка специфікації.

    Повертає створену позицію або None (скасовано чи помилка). Якщо позиція
    чекає схвалення, людині пояснюється, що вибрати її поки не можна. Фото
    пишеться вже після створення позиції: якщо його не вдалось зберегти
    (наприклад, немає папки Диска), позиція лишається без фото, і людина
    бачить чому.
    """
    dialog = PartEditDialog(name=name, parent=parent)
    if not dialog.exec():
        return None
    ok, part = guarded(parent, lambda: session.services.parts.propose(
        session.user, **dialog.values()))
    if not ok:
        return None
    _apply_photo(session, parent, part.id, dialog)
    if part.is_pending:
        QMessageBox.information(
            parent, "ToolSpec",
            f"Позицію «{part.name}» надіслано адміністратору на схвалення. Після"
            " схвалення вона з'явиться в списку назв.")
    return session.services.parts.get(part.id)


_HEADERS = ["Назва", "Фото", "Стан", "Вніс"]


class PartsDialog(QDialog):
    def __init__(self, session: Session, parent=None):
        super().__init__(parent)
        self.session = session
        self.moderator = can_moderate_parts(session.user)
        self.setWindowTitle("Каталог комплектації")
        self.parts: list[CatalogPart] = []

        self.filter_edit = QLineEdit()
        self.filter_edit.setPlaceholderText("Пошук за назвою")
        self.table = QTableWidget(0, len(_HEADERS))
        self.table.setHorizontalHeaderLabels(_HEADERS)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        # Фото вибраної позиції праворуч від таблиці.
        self.preview = QLabel()
        self.preview.setFixedSize(_PREVIEW_W, _PREVIEW_H)
        self.preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.preview.setFrameShape(QLabel.Shape.StyledPanel)
        self.preview.setWordWrap(True)

        # Адміністратор додає одразу в каталог, конструктор лише пропонує.
        self.add_btn = QPushButton("Додати" if self.moderator else "Запропонувати")
        self.edit_btn = QPushButton("Змінити")
        self.approve_btn = QPushButton("Схвалити")
        self.delete_btn = QPushButton("Видалити" if self.moderator else "Відкликати пропозицію")
        close_btn = QPushButton("Закрити")
        self.edit_btn.setVisible(self.moderator)
        self.approve_btn.setVisible(self.moderator)
        self.add_btn.setVisible(session.can_edit)
        self.delete_btn.setVisible(session.can_edit)

        hint = QLabel(
            "Нові позиції від конструкторів з'являються в списку назв специфікації"
            " після схвалення адміністратором.")
        hint.setWordWrap(True)
        buttons = QHBoxLayout()
        for btn in (self.add_btn, self.edit_btn, self.approve_btn, self.delete_btn):
            buttons.addWidget(btn)
        buttons.addStretch(1)
        buttons.addWidget(close_btn)
        middle = QHBoxLayout()
        middle.addWidget(self.table, 1)
        middle.addWidget(self.preview, 0, Qt.AlignmentFlag.AlignTop)
        layout = QVBoxLayout(self)
        layout.addWidget(self.filter_edit)
        layout.addLayout(middle)
        layout.addWidget(hint)
        layout.addLayout(buttons)

        self.filter_edit.textChanged.connect(self._apply_filter)
        self.table.itemSelectionChanged.connect(self._show_preview)
        self.add_btn.clicked.connect(self._add)
        self.edit_btn.clicked.connect(self._edit)
        self.approve_btn.clicked.connect(self._approve)
        self.delete_btn.clicked.connect(self._delete)
        close_btn.clicked.connect(self.accept)
        if self.moderator:
            self.table.doubleClicked.connect(self._edit)
        self.resize(900, 480)
        self._fill()

    def _fill(self, select_id: int | None = None) -> None:
        self.parts = self.session.services.parts.list_all()
        self.table.setRowCount(len(self.parts))
        for row, part in enumerate(self.parts):
            values = (
                part.name, "так" if part.photo_file_id is not None else "-",
                PART_STATUS_LABELS.get(part.status, part.status), part.proposer_login,
            )
            for col, text in enumerate(values):
                cell = QTableWidgetItem(text)
                cell.setData(Qt.ItemDataRole.UserRole, part.id)
                self.table.setItem(row, col, cell)
            if part.id == select_id:
                self.table.selectRow(row)
        self.table.resizeColumnsToContents()
        self._apply_filter(self.filter_edit.text())
        self._show_preview()

    def _apply_filter(self, text: str) -> None:
        """Ховає рядки, де назва не містить введеного (без урахування регістру)."""
        needle = text.strip().lower()
        for row, part in enumerate(self.parts):
            self.table.setRowHidden(row, bool(needle) and needle not in part.name.lower())

    def _current(self) -> CatalogPart | None:
        row = self.table.currentRow()
        return self.parts[row] if 0 <= row < len(self.parts) else None

    def _photo_bytes(self, part: CatalogPart) -> bytes:
        """Фото позиції або b"" з причиною в журналі: недоступна папка Диска
        не має заважати працювати з назвами."""
        try:
            return self.session.services.parts.photo_bytes(part)
        except USER_ERRORS as exc:
            self.preview.setToolTip(str(exc))
            return b""

    def _show_preview(self) -> None:
        part = self._current()
        self.preview.setToolTip("")
        if part is None:
            _show_photo(self.preview, b"", "Виберіть позицію")
            return
        data = self._photo_bytes(part)
        if part.photo_file_id is not None and not data:
            _show_photo(self.preview, b"", "Фото недоступне: " + self.preview.toolTip())
        else:
            _show_photo(self.preview, data)

    def _add(self) -> None:
        part = propose_part(self.session, self, self.filter_edit.text().strip())
        if part is not None:
            self._fill(part.id)

    def _edit(self, *_args) -> None:
        part = self._current()
        if part is None or not self.moderator:
            return
        dialog = PartEditDialog(part, photo=self._photo_bytes(part), parent=self)
        if dialog.exec():
            ok, _ = guarded(self, lambda: self.session.services.parts.update(
                self.session.user, part.id, **dialog.values()))
            if ok:
                _apply_photo(self.session, self, part.id, dialog)
                self._fill(part.id)

    def _approve(self) -> None:
        part = self._current()
        if part is None:
            return
        ok, _ = guarded(self, lambda: self.session.services.parts.approve(
            self.session.user, part.id))
        if ok:
            self._fill(part.id)

    def _delete(self) -> None:
        part = self._current()
        if part is None:
            return
        question = (f"Відхилити пропозицію «{part.name}»?" if part.is_pending
                    else f"Видалити позицію «{part.name}» з каталогу?")
        if not confirm(self, question):
            return
        ok, _ = guarded(self, lambda: self.session.services.parts.delete(
            self.session.user, part.id))
        if ok:
            self._fill()
