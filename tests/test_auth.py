"""Паролі, вхід, ролі й керування користувачами."""

import pytest

from toolspec.models import ROLE_ADMIN, ROLE_VIEWER
from toolspec.services.auth_service import AuthError
from toolspec.services.passwords import hash_password, verify_password
from toolspec.services.permissions import AccessDenied


def test_hash_is_salted_and_verifiable():
    h1, h2 = hash_password("пароль1"), hash_password("пароль1")
    assert h1 != h2  # різна сіль
    assert "пароль1" not in h1
    assert verify_password("пароль1", h1)
    assert not verify_password("пароль2", h1)
    assert not verify_password("пароль1", "зіпсований рядок")


def test_password_stored_only_as_hash(services, admin):
    row = services.repos.db.query_one("SELECT password_hash FROM users WHERE login = 'admin'")
    assert row["password_hash"].startswith("scrypt$")
    assert "admin123" not in row["password_hash"]


def test_first_admin_only_once(services, admin):
    assert admin.role == ROLE_ADMIN
    with pytest.raises(AuthError):
        services.auth.create_first_admin("other", "", "password")


def test_login(services, admin):
    assert services.auth.login("admin", "admin123").id == admin.id
    with pytest.raises(AuthError):
        services.auth.login("admin", "wrong-pass")
    with pytest.raises(AuthError):
        services.auth.login("nobody", "admin123")


def test_inactive_user_cannot_login(services, admin, viewer):
    services.auth.update_user(admin, viewer.id, viewer.full_name, ROLE_VIEWER, False)
    with pytest.raises(AuthError):
        services.auth.login("olya", "secret2")


def test_only_admin_manages_users(services, designer, viewer):
    for actor in (designer, viewer):
        with pytest.raises(AccessDenied):
            services.auth.add_user(actor, "x", "", "password", ROLE_VIEWER)
        with pytest.raises(AccessDenied):
            services.auth.list_users(actor)


def test_duplicate_login_and_short_password(services, admin):
    with pytest.raises(AuthError):
        services.auth.add_user(admin, "admin", "", "password", ROLE_VIEWER)
    with pytest.raises(AuthError):
        services.auth.add_user(admin, "new", "", "123", ROLE_VIEWER)


def test_last_admin_cannot_be_demoted(services, admin):
    with pytest.raises(AuthError):
        services.auth.update_user(admin, admin.id, "", ROLE_VIEWER, True)


def test_user_changes_own_password_only(services, admin, designer, viewer):
    services.auth.set_password(designer, designer.id, "newpass1")
    assert services.auth.login("kostya", "newpass1")
    with pytest.raises(AccessDenied):
        services.auth.set_password(designer, viewer.id, "hacked1")
    services.auth.set_password(admin, viewer.id, "reset12")
    assert services.auth.login("olya", "reset12")
