"""Кнопка адміністратора «Розкласти фото і відео» (18.12.2026).

Масове перенесення файлів у спільній папці в ієрархію каталогів
(services/media_layout.py). Потрібне один раз для файлів, збережених до
18.12.2026 (тоді останньою папкою було позначення виробу), і потім для
тих, що не вдалось перенести одразу (Диск не був синхронізований).

Кількість файлів не рахується при старті вікна: для цього треба обійти всі
вироби запитами до Neon, і вхід став би повільнішим. Тому рахуємо по
кліку, з курсором очікування, і питаємо підтвердження з числом.
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QMessageBox, QWidget

from .common import Session, confirm, guarded


def relocate_all_files(parent: QWidget, session: Session) -> int | None:
    """Питає і переносить файли всіх виробів. Повертає кількість перенесених або None."""
    layout = session.services.layout
    QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
    try:
        ok, count = guarded(parent, layout.misplaced_count)
    finally:
        QApplication.restoreOverrideCursor()
    if not ok:
        return None
    if not count:
        QMessageBox.information(parent, "Фото і відео",
                                "Усі файли вже лежать у папках за каталогами виробів.")
        return 0
    if not confirm(parent, (
            f"Перенести {count} файлів фото і відео в спільній папці Google Диска в"
            " папки за деревом каталогів (<каталог>/<підкаталог>/<назва виробу>)?\n\n"
            "Імена файлів не змінюються, у базі оновлюються лише шляхи. Файли, спільні"
            " для кількох виробів чи позицій номенклатури, лишаються на місці. Поки Диск"
            " на інших комп'ютерах не синхронізується, там фото можуть тимчасово не"
            " відкриватись. Перед цим бажано зробити резервну гілку бази в Neon.")):
        return None
    QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
    try:
        ok, result = guarded(parent, lambda: layout.relocate_all(session.user))
    finally:
        QApplication.restoreOverrideCursor()
    if not ok:
        return None
    text = f"Перенесено файлів: {result.moved}."
    if result.shared:
        text += f" Лишилось на місці спільних: {result.shared}."
    if result.errors:
        shown = "\n".join(result.errors[:10])
        more = f"\n... і ще {len(result.errors) - 10}" if len(result.errors) > 10 else ""
        text += (f"\n\nНе вдалось перенести {len(result.errors)} (лишились на старому місці,"
                 f" можна повторити пізніше):\n{shown}{more}")
    QMessageBox.information(parent, "Фото і відео", text)
    return result.moved
