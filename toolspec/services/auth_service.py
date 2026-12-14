"""Вхід у програму і керування користувачами.

Перший запуск: користувачів немає, тому інтерфейс просить створити
адміністратора через create_first_admin. Коли хоч один користувач є,
цей шлях закритий і нових користувачів додає лише адміністратор.
"""

from __future__ import annotations

from ..db import Repositories
from ..models import ROLE_ADMIN, ROLE_LABELS, User
from .passwords import hash_password, verify_password
from .permissions import require_admin

MIN_PASSWORD_LEN = 6


class AuthError(Exception):
    """Невдалий вхід або неприпустимі дані користувача."""


def _check_password(password: str) -> None:
    if len(password) < MIN_PASSWORD_LEN:
        raise AuthError(f"Пароль має бути не коротший за {MIN_PASSWORD_LEN} символів")


def _check_login(login: str) -> str:
    login = login.strip()
    if not login:
        raise AuthError("Логін не може бути порожнім")
    return login


class AuthService:
    def __init__(self, repos: Repositories):
        self.repos = repos

    def has_users(self) -> bool:
        return self.repos.users.count() > 0

    def create_first_admin(self, login: str, full_name: str, password: str) -> User:
        if self.has_users():
            raise AuthError("Адміністратор уже створений")
        login = _check_login(login)
        _check_password(password)
        user_id = self.repos.users.add(login, full_name, hash_password(password), ROLE_ADMIN)
        return self.repos.users.get(user_id)

    def login(self, login: str, password: str) -> User:
        """Повертає користувача або кидає AuthError.

        Текст помилки однаковий для «немає логіна» і «не той пароль», щоб
        не підказувати, які логіни існують.
        """
        found = self.repos.users.get_with_hash(login.strip())
        if found is None or not verify_password(password, found[1]):
            raise AuthError("Невірний логін або пароль")
        user = found[0]
        if not user.is_active:
            raise AuthError("Обліковий запис вимкнений")
        return user

    # ---- керування користувачами (лише адміністратор) ----

    def list_users(self, actor: User) -> list[User]:
        require_admin(actor)
        return self.repos.users.list_all()

    def add_user(self, actor: User, login: str, full_name: str,
                 password: str, role: str) -> User:
        require_admin(actor)
        login = _check_login(login)
        _check_password(password)
        if role not in ROLE_LABELS:
            raise AuthError(f"Невідома роль: {role}")
        if self.repos.users.get_with_hash(login) is not None:
            raise AuthError(f"Логін «{login}» уже зайнятий")
        user_id = self.repos.users.add(login, full_name, hash_password(password), role)
        return self.repos.users.get(user_id)

    def update_user(self, actor: User, user_id: int, full_name: str,
                    role: str, is_active: bool) -> None:
        require_admin(actor)
        if role not in ROLE_LABELS:
            raise AuthError(f"Невідома роль: {role}")
        target = self.repos.users.get(user_id)
        if target is None:
            raise AuthError("Користувача не знайдено")
        # Не даємо прибрати останнього активного адміністратора, інакше
        # керувати користувачами стане нікому без правки бази руками.
        losing_admin = target.role == ROLE_ADMIN and target.is_active and (
            role != ROLE_ADMIN or not is_active
        )
        if losing_admin and self.repos.users.count_active_admins() <= 1:
            raise AuthError("Має лишитися хоча б один активний адміністратор")
        self.repos.users.update(user_id, full_name, role, is_active)

    def set_password(self, actor: User, user_id: int, password: str) -> None:
        """Адміністратор міняє пароль будь-кому, інші лише собі."""
        if actor.id != user_id:
            require_admin(actor)
        _check_password(password)
        self.repos.users.set_password_hash(user_id, hash_password(password))
