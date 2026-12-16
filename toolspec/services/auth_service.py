"""Вхід у програму і керування користувачами.

З 15.12.2026 усі входять через Google (login_google): ідентифікатор
людини це її робоча пошта. Перший, хто увійде в порожню базу, стає
адміністратором. Далі невідома пошта створює запит на доступ, який
адміністратор схвалює в «Користувачі» і призначає роль.

Методи з паролями (create_first_admin, login, add_user, set_password)
інтерфейс більше не викликає; вони лишились для тестів і на випадок
повернення входу паролем. Записи, створені через Google, мають порожній
хеш, тож паролем у них увійти неможливо.
"""

from __future__ import annotations

from ..db import Repositories
import re

from ..models import ROLE_ADMIN, ROLE_LABELS, ROLE_VIEWER, User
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


_EMAIL = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")


def _check_email(email: str) -> str:
    """Пошта в нижньому регістрі; порожня дозволена (вхід лише паролем)."""
    email = email.strip().lower()
    if email and not _EMAIL.fullmatch(email):
        raise AuthError(f"Неправильна пошта: {email}")
    return email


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

    def login_google(self, email: str, full_name: str) -> User:
        """Вхід за поштою, яку вже підтвердив Google (services/google_auth.py).

        Невідома пошта: створюється запит (pending, вимкнений, роль «Перегляд»)
        і кидається AuthError з поясненням, що треба дочекатись адміністратора.
        Повторний вхід до схвалення дає те саме пояснення, без нового запису.
        Успішний вхід записує час (users.last_login_at); відмова його не чіпає,
        бо людина в програму не потрапила.
        """
        email = _check_email(email)
        if not email:
            raise AuthError("Google не повернув пошту")
        user = self.repos.users.get_by_email(email)
        if user is None and not self.has_users():
            # Порожня база: перший вхід створює адміністратора, інакше
            # схвалювати запити не було б кому.
            user_id = self.repos.users.add_pending(email, full_name.strip(), ROLE_ADMIN)
            self.repos.users.update(user_id, full_name.strip(), ROLE_ADMIN, True)
            self.repos.users.touch_last_login(user_id)
            return self.repos.users.get(user_id)
        if user is None:
            self.repos.users.add_pending(email, full_name.strip(), ROLE_VIEWER)
            raise AuthError(
                f"Запит на доступ для {email} надіслано. Адміністратор має схвалити його"
                " і призначити роль, після цього увійдіть знову."
            )
        if user.pending:
            raise AuthError(f"Запит на доступ для {email} ще не схвалено адміністратором.")
        if not user.is_active:
            raise AuthError("Обліковий запис вимкнений")
        self.repos.users.touch_last_login(user.id)
        return self.repos.users.get(user.id)

    def add_user_by_email(self, actor: User, email: str, full_name: str, role: str) -> User:
        """Адміністратор заздалегідь додає людину за поштою: вона одразу зможе увійти."""
        require_admin(actor)
        email = _check_email(email)
        if not email:
            raise AuthError("Вкажіть пошту")
        if role not in ROLE_LABELS:
            raise AuthError(f"Невідома роль: {role}")
        if self.repos.users.get_by_email(email) is not None:
            raise AuthError(f"Пошта {email} уже є в списку")
        user_id = self.repos.users.add_pending(email, full_name.strip(), role)
        self.repos.users.update(user_id, full_name.strip(), role, True)
        return self.repos.users.get(user_id)

    def set_email(self, actor: User, user_id: int, email: str) -> None:
        """Адміністратор прив'язує пошту Google до наявного користувача."""
        require_admin(actor)
        email = _check_email(email)
        if email:
            other = self.repos.users.get_by_email(email)
            if other is not None and other.id != user_id:
                raise AuthError(f"Пошта {email} уже належить користувачу {other.login}")
        self.repos.users.set_email(user_id, email)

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
        # Адміністратора не можна вимкнути (рішення Oleksii 16.12.2026): у вікні
        # галка «Може входити» для нього заблокована, тут та сама заборона для
        # будь-якого іншого шляху виклику. Щоб забрати доступ, спершу міняють роль.
        if role == ROLE_ADMIN and not is_active:
            raise AuthError("Адміністратор завжди може входити. Щоб вимкнути запис,"
                            " спершу змініть роль.")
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
