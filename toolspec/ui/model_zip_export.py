"""Кнопка «3D-моделі (zip)...» вкладки «Специфікація» (21.12.2026, прохання Oleksii).

Архів збирає services/model_archive.py, тут лише діалог «Зберегти як»,
запис файлу і повідомлення, що вийшло. Папка, куди зберегли останній
архів, запам'ятовується до закриття програми, як і для звітів PDF.
"""

from __future__ import annotations

from pathlib import Path
from typing import Callable

from PySide6.QtCore import QStandardPaths, Qt
from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox, QWidget

from .common import USER_ERRORS, Session

# Остання папка архівів у цьому запуску програми.
_last_dir: Path | None = None


def _ask_path(parent: QWidget, suggested: Path) -> Path | None:
    """Діалог «Зберегти архів». None, якщо людина натиснула «Скасувати»."""
    name, _ = QFileDialog.getSaveFileName(parent, "Зберегти 3D-моделі", str(suggested),
                                          "ZIP (*.zip)")
    if not name:
        return None
    path = Path(name)
    return path if path.suffix.lower() == ".zip" else path.with_name(path.name + ".zip")


def _report(parent: QWidget, text: str) -> None:
    QMessageBox.information(parent, "ToolSpec", text)


def export_models_zip(parent: QWidget, session: Session, item_id: int,
                      ask_path: Callable[[QWidget, Path], Path | None] | None = None,
                      report: Callable[[QWidget, str], None] | None = None) -> Path | None:
    """Збирає моделі виробу в zip, питає, куди зберегти, і пише файл.

    ask_path і report підміняються в тестах. Повертає шлях або None
    (скасовано чи помилка, яку вже показано).
    """
    global _last_dir
    ask_path = ask_path or _ask_path
    report = report or _report
    archive_service = session.services.model_archive
    folder = _last_dir or Path(QStandardPaths.writableLocation(
        QStandardPaths.StandardLocation.DownloadLocation))
    path = ask_path(parent, folder / archive_service.default_file_name(item_id))
    if path is None:
        return None
    # Читання моделей з Диска може тривати, тож курсор очікування; помилку
    # показуємо вже зі звичайним курсором.
    QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
    try:
        archive = archive_service.build_zip(item_id)
        path.write_bytes(archive.data)
        error = ""
    except USER_ERRORS as exc:
        error = str(exc)
    except OSError as exc:  # папка лише для читання, диск повний
        error = f"Не вдалося записати {path}: {exc.strerror or exc}"
    finally:
        QApplication.restoreOverrideCursor()
    if error:
        QMessageBox.warning(parent, "ToolSpec", error)
        return None
    _last_dir = path.parent
    text = f"Збережено 3D-моделей: {len(archive.names)}\n{path}"
    if archive.missing:
        text += ("\n\nНе вдалося прочитати з папки Диска (ще не синхронізовано?): "
                 + ", ".join(archive.missing))
    report(parent, text)
    return path
