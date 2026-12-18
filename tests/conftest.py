"""Спільні фікстури тестів: чиста база в тимчасовій папці і три користувачі.

PostgreSQL. Якщо задано змінну середовища TOOLSPEC_TEST_PG_URL (рядок
підключення до окремої тестової бази, наприклад toolspec_test на Neon),
кожен тест з фікстурою services проходить двічі: на SQLite і на PostgreSQL.
Для PostgreSQL тест отримує власну схему з випадковою назвою, яка
видаляється після тесту, тож тести не бачать даних один одного і робочої
бази. Без змінної PostgreSQL-варіанти просто не створюються (build.ps1
так і запускає тести). Рядок у змінній не друкується і в репозиторії не лежить.
"""

from __future__ import annotations

import os
import sys
import uuid
from contextlib import contextmanager
from pathlib import Path

import pytest

# Корінь проєкту в sys.path, щоб `import toolspec` працював без встановлення пакета.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
# Qt без вікна на екрані: тести інтерфейсу мають іти і без дисплея.
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from toolspec.models import ROLE_DESIGNER, ROLE_VIEWER  # noqa: E402
from toolspec.services import build_services  # noqa: E402


PG_URL = os.environ.get("TOOLSPEC_TEST_PG_URL", "")
BACKENDS = ["sqlite"] + (["postgres"] if PG_URL else [])
needs_pg = pytest.mark.skipif(not PG_URL, reason="TOOLSPEC_TEST_PG_URL не задано")


@contextmanager
def pg_schema():
    """Тимчасова схема в тестовій базі PostgreSQL; після блоку видаляється з усім вмістом."""
    import psycopg

    name = "t_" + uuid.uuid4().hex[:12]
    with psycopg.connect(PG_URL, autocommit=True, connect_timeout=20) as conn:
        conn.execute(f'CREATE SCHEMA "{name}"')
    try:
        yield name
    finally:
        with psycopg.connect(PG_URL, autocommit=True, connect_timeout=20) as conn:
            conn.execute(f'DROP SCHEMA "{name}" CASCADE')


@pytest.fixture(params=BACKENDS)
def services(request, tmp_path):
    # Спільна папка для фото і відео (у роботі це папка на Google Диску).
    store = tmp_path / "store"
    store.mkdir()
    if request.param == "sqlite":
        svc = build_services(f"sqlite:///{(tmp_path / 'test.db').as_posix()}", tmp_path / "files",
                             files_root=store)
        yield svc
        svc.close()
        return
    with pg_schema() as schema:
        svc = build_services(PG_URL, tmp_path / "files", search_path=schema, files_root=store)
        yield svc
        svc.close()


@pytest.fixture
def admin(services):
    return services.auth.create_first_admin("admin", "Адмін", "admin123")


@pytest.fixture
def designer(services, admin):
    return services.auth.add_user(admin, "kostya", "Конструктор", "secret1", ROLE_DESIGNER)


@pytest.fixture
def viewer(services, admin):
    return services.auth.add_user(admin, "olya", "Перегляд", "secret2", ROLE_VIEWER)


@pytest.fixture
def photo_file(tmp_path) -> Path:
    """Мінімальний PNG 1x1, щоб не тягнути в тести справжні картинки."""
    data = bytes.fromhex(
        "89504e470d0a1a0a0000000d4948445200000001000000010806000000"
        "1f15c4890000000d49444154789c6360000002000154a24f5d0000000049454e44ae426082"
    )
    path = tmp_path / "part.png"
    path.write_bytes(data)
    return path


@pytest.fixture
def part(services):
    """Фабрика схваленої позиції каталогу комплектації: part("Гвинт") -> id.

    Пише напряму в репозиторій, без перевірки прав: тестам специфікації
    потрібна лише готова назва з каталогу (з 18.12.2026 інакше рядок не додати).
    Повторний виклик з тією ж назвою повертає ту саму позицію.
    """
    from toolspec.models import PART_APPROVED

    def make(name: str, **fields) -> int:
        for existing in services.repos.parts.list():
            if existing.name == name:
                return existing.id
        return services.repos.parts.add(PART_APPROVED, None, name=name, **fields)

    return make
