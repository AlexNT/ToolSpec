"""Допустимі формати і розміри файлів, що зберігаються в базі.

Чому ліміти саме такі:
- фото 20 МБ: знімок телефону 3-8 МБ, з запасом під скан у PNG;
- 3D-модель 100 МБ: пояснення біля MAX_MODEL_BYTES;
- відео 200 МБ: приблизно 2-3 хвилини Full HD з телефону. Файл читається
  в пам'ять цілком (і при записі в базу, і при відкритті), тому більші
  розміри помітно гальмують програму. Верхня межа самих баз ще вища:
  рядок BLOB у SQLite до 1 ГБ, BYTEA у PostgreSQL до 1 ГБ.
Довше відео краще стиснути або тримати на диску і додати посилання в
специфікацію.
"""

from __future__ import annotations

from pathlib import Path

PHOTO_SUFFIXES = {".jpg", ".jpeg", ".png", ".bmp", ".gif", ".webp"}
VIDEO_SUFFIXES = {".mp4", ".mov", ".avi", ".mkv", ".wmv", ".webm", ".m4v"}

# 3D-моделі друкованих деталей (v17): STL (сітка трикутників) і STEP (.step,
# .stp, точна геометрія з CAD).
MODEL_SUFFIXES = {".stl", ".step", ".stp"}

MB = 1024 * 1024
MAX_PHOTO_BYTES = 20 * MB
MAX_VIDEO_BYTES = 200 * MB
# Модель 100 МБ: двійковий STL деталі для друку зазвичай до 10-20 МБ
# (до 400 тис. трикутників), STEP ще менший. Більше, значить сітка
# експортована з надмірною деталізацією; мініатюра з неї рахувалась би хвилинами.
MAX_MODEL_BYTES = 100 * MB


class MediaError(Exception):
    """Файл не підходить: формат, розмір або його немає."""


def _check(suffix: str, size: int, allowed: set[str], limit: int, what: str) -> None:
    if suffix not in allowed:
        formats = ", ".join(sorted(s.lstrip(".") for s in allowed))
        raise MediaError(f"Непідтримуваний формат {what}: {suffix or 'без розширення'}. "
                         f"Підходять: {formats}")
    if size == 0:
        raise MediaError(f"Файл {what} порожній")
    if size > limit:
        raise MediaError(
            f"Файл {what} завеликий: {size / MB:.1f} МБ, найбільше {limit // MB} МБ".replace(".", ",", 1)
        )


def check_photo(suffix: str, size: int) -> None:
    _check(suffix.lower(), size, PHOTO_SUFFIXES, MAX_PHOTO_BYTES, "фото")


def check_video(suffix: str, size: int) -> None:
    _check(suffix.lower(), size, VIDEO_SUFFIXES, MAX_VIDEO_BYTES, "відео")


def check_model(suffix: str, size: int) -> None:
    _check(suffix.lower(), size, MODEL_SUFFIXES, MAX_MODEL_BYTES, "3D-моделі")


def read_checked(source: Path, check) -> bytes:
    """Читає файл з диска після перевірки розміру.

    Розмір перевіряється до читання: інакше файл на кілька гігабайт спершу
    повністю завантажився б у пам'ять, а лише потім отримав би відмову.
    """
    source = Path(source)
    if not source.is_file():
        raise MediaError(f"Файл не знайдено: {source}")
    check(source.suffix, source.stat().st_size)
    return source.read_bytes()
