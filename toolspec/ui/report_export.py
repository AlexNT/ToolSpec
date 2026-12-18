"""Кнопки звітів вкладки «Специфікація»: вибір файлу, запис PDF, відкриття.

Дані звіту дає AppServices.reports (services/report_service.py), верстку
toolspec/export/spec_pdf.py. Тут лише діалог «Зберегти як» і відкриття
готового файлу системним переглядачем PDF.

Папка, куди зберегли останній звіт, запам'ятовується до закриття
програми; перший раз пропонується папка «Документи».
"""

from __future__ import annotations

from pathlib import Path
from typing import Callable

from PySide6.QtCore import QStandardPaths, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QFileDialog, QWidget

from ..export.spec_pdf import default_file_name, write_pdf
from .common import Session, guarded

# Остання папка звітів у цьому запуску програми.
_last_dir: Path | None = None


def _ask_path(parent: QWidget, suggested: Path) -> Path | None:
    """Діалог «Зберегти звіт». None, якщо людина натиснула «Скасувати»."""
    name, _ = QFileDialog.getSaveFileName(parent, "Зберегти звіт", str(suggested),
                                          "PDF (*.pdf)")
    if not name:
        return None
    path = Path(name)
    return path if path.suffix.lower() == ".pdf" else path.with_name(path.name + ".pdf")


def _open_file(path: Path) -> None:
    QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))


def export_spec_report(parent: QWidget, session: Session, item_id: int, full: bool,
                       ask_path: Callable[[QWidget, Path], Path | None] | None = None,
                       open_file: Callable[[Path], None] | None = None) -> Path | None:
    """Формує звіт по виробу, питає, куди зберегти, пише PDF і відкриває його.

    full: True для повного звіту з фото, False для скороченого.
    ask_path і open_file підміняються в тестах, щоб не відкривати вікон.
    Повертає шлях до файлу або None (скасовано чи помилка, яку вже показано).
    """
    global _last_dir
    # Підстановка тут, а не в значеннях за замовчуванням: так тести можуть
    # підмінити _ask_path і _open_file у модулі і натиснути саму кнопку.
    ask_path = ask_path or _ask_path
    open_file = open_file or _open_file
    ok, report = guarded(parent, lambda: session.services.reports.build(item_id, full))
    if not ok:
        return None
    folder = _last_dir or Path(QStandardPaths.writableLocation(
        QStandardPaths.StandardLocation.DocumentsLocation))
    path = ask_path(parent, folder / default_file_name(report))
    if path is None:
        return None
    ok, written = guarded(parent, lambda: write_pdf(report, path))
    if not ok:
        return None
    _last_dir = written.parent
    open_file(written)
    return written
