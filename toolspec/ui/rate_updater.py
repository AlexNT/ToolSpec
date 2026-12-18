"""Оновлення курсу долара НБУ у фоні: при запуску і щогодини.

Запит до НБУ йде в окремому потоці (threading), щоб повільна мережа не
морозила вікно: таймаут запиту 15 с. Результат повертається в головний
потік сигналом Qt (з'єднання між потоками Qt ставить у чергу сам), і вже
там курс записується в AppServices.rates, у кеш toolspec.json (колбек
on_saved з app.py) і оголошується сигналом updated, щоб головне вікно
оновило напис і ціни в гривнях.

Помилка мережі курс не скидає: лишається попередній (з кешу чи з
минулого запиту), а текст помилки зберігається в last_error для підказки.
Логіка курсу і розбір відповіді в services/exchange_rate.py.
"""

from __future__ import annotations

import logging
import threading
from typing import Callable

from PySide6.QtCore import QObject, QTimer, Signal

from ..services.exchange_rate import ExchangeRates, RateError, UsdRate, fetch_nbu_rate

log = logging.getLogger(__name__)

# Курс НБУ змінюється раз на робочий день, тож щогодинного запиту досить,
# щоб новий курс з'явився без перезапуску програми.
REFRESH_INTERVAL_MS = 60 * 60 * 1000


class RateUpdater(QObject):
    """rates: спільний об'єкт курсу з AppServices.
    fetcher: функція без аргументів, що повертає UsdRate (тести підміняють).
    on_saved(rate): куди зберегти новий курс (кеш у toolspec.json).
    """

    updated = Signal()
    # Внутрішній сигнал з робочого потоку: (UsdRate або None, текст помилки).
    _finished = Signal(object, str)

    def __init__(self, rates: ExchangeRates,
                 fetcher: Callable[[], UsdRate] = fetch_nbu_rate,
                 on_saved: Callable[[UsdRate], None] | None = None, parent=None):
        super().__init__(parent)
        self.rates = rates
        self.fetcher = fetcher
        self.on_saved = on_saved
        self.last_error = ""
        self._busy = False
        self._finished.connect(self._apply)
        self.timer = QTimer(self)
        self.timer.setInterval(REFRESH_INTERVAL_MS)
        self.timer.timeout.connect(self.refresh)

    def start(self) -> None:
        """Перший запит одразу і далі щогодини."""
        self.refresh()
        self.timer.start()

    def refresh(self) -> None:
        """Запускає запит у фоновому потоці, якщо попередній уже закінчився."""
        if self._busy:
            return
        self._busy = True
        threading.Thread(target=self._work, name="nbu-rate", daemon=True).start()

    def _work(self) -> None:
        """Тіло робочого потоку. Сам нічого в інтерфейсі не чіпає, лише шле сигнал."""
        try:
            self._finished.emit(self.fetcher(), "")
        except RateError as exc:
            self._finished.emit(None, str(exc))
        except Exception as exc:  # noqa: BLE001 (будь-яка помилка не має вбити потік мовчки)
            log.exception("Курс НБУ: несподівана помилка")
            self._finished.emit(None, f"Курс не оновлено: {exc}")

    def _apply(self, rate: UsdRate | None, error: str) -> None:
        """Головний потік: зберігає новий курс або помилку і повідомляє вікно."""
        self._busy = False
        self.last_error = error
        if rate is not None:
            self.rates.set(rate)
            if self.on_saved is not None:
                try:
                    self.on_saved(rate)
                except OSError:
                    # Кеш лише для запуску без мережі; не записався, то й не біда.
                    log.exception("Курс НБУ: не вдалось записати кеш")
        else:
            log.warning("Курс НБУ не оновлено: %s", error)
        self.updated.emit()
