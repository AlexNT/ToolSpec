"""Індикатор для довгої передачі файлу з Google Диска чи на нього.

DriveStore (services/drive_store.py) віддає сюди роботу, що триває секунди
або хвилини (відео, 3D-моделі). Вона йде в окремому потоці, а головний
крутить цикл подій під модальним вікном: інакше Windows показала б
програму як таку, що не відповідає. Скасування немає: перерваний на
середині запис лишив би виріб без файлу, який людина вважає доданим.
"""

from __future__ import annotations

import threading
from typing import Any, Callable

from PySide6.QtCore import QEventLoop, QObject, Qt, Signal
from PySide6.QtWidgets import QApplication, QProgressDialog


class _Done(QObject):
    """Сигнал з робочого потоку в головний."""

    finished = Signal()


def run_with_progress(work: Callable[[], Any], title: str) -> Any:
    """Виконує work у потоці, показуючи вікно з title. Помилку work кидає далі."""
    result: dict[str, Any] = {}
    done = _Done()
    loop = QEventLoop()
    done.finished.connect(loop.quit, Qt.ConnectionType.QueuedConnection)

    def target() -> None:
        try:
            result["value"] = work()
        except BaseException as exc:  # noqa: BLE001 передаємо в головний потік як є
            result["error"] = exc
        finally:
            done.finished.emit()

    # Діапазон 0-0: смужка без відсотків, бо Drive API віддає файл одним шматком.
    dialog = QProgressDialog(title, "", 0, 0, QApplication.activeWindow())
    dialog.setCancelButton(None)
    dialog.setWindowTitle("ToolSpec")
    dialog.setWindowModality(Qt.WindowModality.ApplicationModal)
    dialog.setWindowFlag(Qt.WindowType.WindowCloseButtonHint, False)
    dialog.show()
    thread = threading.Thread(target=target, daemon=True)
    thread.start()
    # Esc ховає вікно, але цикл чекає далі: робота все одно триває.
    loop.exec(QEventLoop.ProcessEventsFlag.ExcludeUserInputEvents)
    thread.join()
    dialog.close()
    dialog.deleteLater()
    if "error" in result:
        raise result["error"]
    return result["value"]
