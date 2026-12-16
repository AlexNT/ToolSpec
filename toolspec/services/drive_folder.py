"""Пошук папки ToolSpec (фото і відео) у синхронізованому Google Диску цього комп'ютера.

Фото і відео лежать у тій самій папці на Диску, що й файл налаштувань
_налаштування/підключення.json (shared_connection.py). Тому окремо вказувати
папку не треба: програма шукає на дисках комп'ютера папку, у якій є цей
файл. Google Диск для комп'ютера кладе папки по-різному:
- режим дзеркалювання: звичайна папка, яку людина вибрала при
  налаштуванні (у Oleksii D:\\GoogleDisk(ganymede@taf-ua.com), на ZephyrEU00P
  D:\\GoogleDrive);
- режим потокової передачі: окрема літера диска (G:, H:), у корені
  «Мій диск» / «My Drive», «Спільні диски» / «Shared drives» і прихована
  .shortcut-targets-by-id, де лежать папки, на які людина додала ярлик.

Чужа папка (ToolSpec належить адміністратору) з'являється в локальному
Диску лише тоді, коли людина додала на неї ярлик у «Мій диск». Без ярлика
програма папку не знайде, і FileStore пояснить це людині.

Чому шукаємо за файлом, а не за назвою «ToolSpec»: адміністратор може
перейменувати папку, а файл налаштувань у ній лежить завжди. Якщо знайдено
кілька таких папок (наприклад, стара копія), перевага тій, де вміст файлу
збігається з файлом, який програма щойно завантажила з Диска за його id.

Глибина пошуку обмежена (MAX_DEPTH), щоб старт не перебирав увесь диск:
папку ToolSpec кладуть у корінь Диска або на один-два рівні нижче.

Папка, яку людина вказала вручну у вікні «База даних» (toolspec.json,
files_root), має перевагу, якщо вона є на диску.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Iterable, Iterator

from .shared_connection import SHARED_DIR, SHARED_FILE

# Скільки рівнів папок перебирати під кожною базою: 0 сама база, 1 її
# підпапки, 2 підпапки підпапок (Мій диск\Робота\ToolSpec).
MAX_DEPTH = 2
# Папки в корені віртуального диска Google (потокова передача), українською
# і англійською, бо назва залежить від мови інтерфейсу Google Диска.
_STREAM_ROOTS = ("Мій диск", "My Drive")
_STREAM_GROUPS = ("Спільні диски", "Shared drives", ".shortcut-targets-by-id")


def _is_dir(path: Path) -> bool:
    """is_dir без винятків. Диск без файлової системи (порожній кардрідер,
    нерозмічена флешка) кидає OSError WinError 1005 навіть на перевірку."""
    try:
        return path.is_dir()
    except OSError:
        return False


def _subdirs(folder: Path) -> list[Path]:
    """Підпапки без помилок: недоступна чи зникла папка дає порожній список."""
    try:
        return [entry for entry in folder.iterdir() if _is_dir(entry)]
    except OSError:
        return []


def _looks_like_google(name: str) -> bool:
    """Чи схоже ім'я на папку Google Диска (GoogleDrive, GoogleDisk(...), Google Drive)."""
    return "google" in name.lower()


def iter_candidate_bases(drives: Iterable[str] | None = None,
                         home: Path | None = None) -> Iterator[Path]:
    """Папки, під якими може лежати синхронізований Google Диск, по одній.

    drives: корені дисків ("D:\\"); None означає всі диски комп'ютера
    (os.listdrives, Windows). home: папка користувача; None означає
    Path.home(). Обидва параметри для тестів.

    Порядок: спершу папки дзеркалювання і «Мій диск» усіх дисків, потім
    спільні диски й цілі ярликів. Останні на віртуальному диску Google
    при першому зверненні читаються з мережі (на ZephyrEU00P холодний
    перебір H: тривав близько 14 с), тому до них доходимо лише тоді, коли
    ближчі місця нічого не дали. Генератор, щоб locate_files_root міг
    зупинитись на першій певній знахідці.
    """
    if drives is None:
        drives = os.listdrives() if hasattr(os, "listdrives") else []
    places = [Path(d) for d in drives]
    places.append(home if home is not None else Path.home())
    seen: set[str] = set()

    def fresh(base: Path) -> bool:
        key = os.path.normcase(str(base))
        if key in seen or not _is_dir(base):
            return False
        seen.add(key)
        return True

    for place in places:
        for base in [d for d in _subdirs(place) if _looks_like_google(d.name)]:
            if fresh(base):
                yield base
        for name in _STREAM_ROOTS:
            if fresh(place / name):
                yield place / name
    for place in places:
        for name in _STREAM_GROUPS:
            for base in _subdirs(place / name):
                if fresh(base):
                    yield base


def candidate_bases(drives: Iterable[str] | None = None,
                    home: Path | None = None) -> list[Path]:
    """Те саме, що iter_candidate_bases, одразу списком."""
    return list(iter_candidate_bases(drives, home))


def _has_settings(folder: Path) -> bool:
    try:
        return (folder / SHARED_DIR / SHARED_FILE).is_file()
    except OSError:
        return False


def iter_toolspec_roots(bases: Iterable[Path], max_depth: int = MAX_DEPTH) -> Iterator[Path]:
    """Папки не глибше max_depth під базами, у яких лежить файл налаштувань, по одній."""
    for base in bases:
        level = [base]
        for depth in range(max_depth + 1):
            yield from (folder for folder in level if _has_settings(folder))
            if depth < max_depth:
                level = [sub for folder in level for sub in _subdirs(folder)
                         if sub.name != SHARED_DIR]


def find_toolspec_roots(bases: Iterable[Path], max_depth: int = MAX_DEPTH) -> list[Path]:
    """Усі такі папки списком."""
    return list(iter_toolspec_roots(bases, max_depth))


def _same_text(folder: Path, expected: str) -> bool:
    try:
        local = (folder / SHARED_DIR / SHARED_FILE).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return False
    return local.strip() == expected.strip()


def pick_root(found: list[Path], expected_text: str | None) -> Path | None:
    """Вибирає одну папку зі знайдених.

    expected_text: вміст файлу налаштувань, завантажений з Диска (None, якщо
    не завантажували, як у адміністратора з власним підключенням). Перша
    папка, де вміст збігається; інакше єдина знайдена (локальна копія могла
    ще не синхронізуватись після зміни файлу); інакше None, бо з кількох
    різних папок вгадувати не можна.
    """
    if expected_text:
        for folder in found:
            if _same_text(folder, expected_text):
                return folder
    if len(found) == 1:
        return found[0]
    return None


def locate_files_root(configured: Path | None, expected_text: str | None = None,
                      bases: Iterable[Path] | None = None) -> Path | None:
    """Папка для фото і відео на цьому комп'ютері або None, якщо не знайдено.

    configured: папка з toolspec.json; береться, якщо вона є на диску.
    Якщо її немає (наприклад, toolspec.json скопійовано з іншого
    комп'ютера), шукаємо так само, як без неї. bases: де шукати (тести).
    """
    if configured is not None and _is_dir(Path(configured)):
        return Path(configured)
    if bases is None:
        bases = iter_candidate_bases()
    found: list[Path] = []
    for folder in iter_toolspec_roots(bases):
        # Вміст збігся з файлом на Диску: це точно вона, далі не шукаємо.
        if expected_text and _same_text(folder, expected_text):
            return folder
        found.append(folder)
    return pick_root(found, expected_text)
