"""Спільні фікстури тестів: чиста база в тимчасовій папці і три користувачі."""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

# Корінь проєкту в sys.path, щоб `import toolspec` працював без встановлення пакета.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
# Qt без вікна на екрані: тести інтерфейсу мають іти і без дисплея.
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from toolspec.models import ROLE_DESIGNER, ROLE_VIEWER  # noqa: E402
from toolspec.services import build_services  # noqa: E402


@pytest.fixture
def services(tmp_path):
    svc = build_services(f"sqlite:///{(tmp_path / 'test.db').as_posix()}", tmp_path / "files")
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
