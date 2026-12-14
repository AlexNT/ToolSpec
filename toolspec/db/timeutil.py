"""Мітки часу для записів у базі.

Час зберігається рядком ISO 8601 в UTC (2026-12-14T18:21:13+00:00).
Такий рядок однаково читається з SQLite і PostgreSQL і правильно
сортується як текст. Локальний час показує вже інтерфейс.
"""

from datetime import datetime, timezone


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")
