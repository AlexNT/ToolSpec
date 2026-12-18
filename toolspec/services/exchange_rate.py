"""Курс долара до гривні: офіційний курс НБУ, кеш і поточне значення.

Прохання Oleksii 18.12.2026: ціни вводять у гривнях або доларах, у базі
вони лежать у доларах (spec_lines.unit_price_usd_e4, схема v15), а
показуються в гривнях за поточним курсом. Курс бере ui/rate_updater.py
при запуску і щогодини, тут лише розбір відповіді НБУ і зберігання.

Джерело: відкритий API НБУ без ключа,
https://bank.gov.ua/NBUStatService/v1/statdirectory/exchange?valcode=USD&json
Відповідь: [{"r030":840,"txt":"Долар США","rate":45.2247,"cc":"USD",
"exchangedate":"21.12.2026"}]. exchangedate це дата, на яку встановлено
курс; НБУ публікує курс наперед, тож вона може бути пізнішою за сьогодні.

Останній отриманий курс пишеться в toolspec.json (usd_rate, usd_rate_date),
щоб без мережі програма показувала ціни за ним, з датою в написі. Якщо
курсу немає зовсім (перший запуск без мережі), ціни в $ не перераховуються
в гривні, а ввести ціну в гривнях не можна.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Callable

NBU_USD_URL = "https://bank.gov.ua/NBUStatService/v1/statdirectory/exchange?valcode=USD&json"


class RateError(Exception):
    """Курс не вдалось отримати або розібрати. Текст для людини."""


@dataclass(frozen=True)
class UsdRate:
    rate: float  # гривень за 1 долар
    date: str    # дата курсу НБУ, ДД.ММ.РРРР, як її дає НБУ


def parse_nbu_response(body: bytes) -> UsdRate:
    """Розбирає відповідь НБУ. RateError, якщо в ній немає додатного курсу USD."""
    try:
        data = json.loads(body.decode("utf-8"))
        entry = next(e for e in data if str(e.get("cc", "")).upper() == "USD")
        rate = float(entry["rate"])
        date = str(entry.get("exchangedate", "")).strip()
    except (ValueError, TypeError, KeyError, StopIteration, AttributeError) as exc:
        raise RateError(f"НБУ повернув незрозумілу відповідь: {exc}") from exc
    if rate <= 0:
        raise RateError(f"НБУ повернув неправильний курс: {rate}")
    return UsdRate(rate, date)


def _http_get(url: str, timeout: float) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": "ToolSpec"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read()


def fetch_nbu_rate(get: Callable[[str, float], bytes] = _http_get,
                   timeout: float = 15) -> UsdRate:
    """Курс USD з сайту НБУ. get підмінюється в тестах.

    Помилки: RateError з поясненням (немає мережі, сайт не відповів, інша відповідь).
    """
    try:
        body = get(NBU_USD_URL, timeout)
    except (urllib.error.URLError, OSError) as exc:
        raise RateError(f"Немає зв'язку з сайтом НБУ: {exc}") from exc
    return parse_nbu_response(body)


def rate_from_settings(rate_text: str, date: str) -> UsdRate | None:
    """Курс з toolspec.json; None, якщо там порожньо або щось неправильне."""
    try:
        rate = float(str(rate_text).replace(",", "."))
    except ValueError:
        return None
    return UsdRate(rate, str(date)) if rate > 0 else None


class ExchangeRates:
    """Поточний курс для сервісів і вікон. Один на програму, живе в AppServices.

    current: None, поки курсу немає ні з мережі, ні з кешу.
    """

    def __init__(self, current: UsdRate | None = None):
        self.current = current

    @property
    def rate(self) -> float | None:
        """Гривень за 1 $ або None."""
        return self.current.rate if self.current else None

    def set(self, rate: UsdRate | None) -> None:
        self.current = rate
