"""Права ролей. Сервіси перевіряють їх перед кожною зміною, інтерфейс
використовує ті самі функції, щоб ховати кнопки, недоступні ролі.

Перевірка в сервісі обов'язкова навіть при схованих кнопках: інакше
помилка в інтерфейсі відкрила б перегляду можливість правити дані.
"""

from __future__ import annotations

from ..models import ROLE_ADMIN, ROLE_DESIGNER, Item, User


class AccessDenied(PermissionError):
    """Дія недоступна ролі поточного користувача."""


def can_edit(user: User) -> bool:
    """Створювати і правити вироби, ревізії, специфікації."""
    return user.role in (ROLE_ADMIN, ROLE_DESIGNER)


def can_manage_users(user: User) -> bool:
    return user.role == ROLE_ADMIN


def can_edit_item(user: User, item: Item) -> bool:
    """Чи може користувач правити конкретний виріб і його ревізії.

    Адміністратор може завжди. Конструктор лише свій виріб (created_by) і
    лише поки адміністратор не закрив редагування. Вироби без автора
    (created_by NULL) правити може лише адміністратор.
    """
    if user.role == ROLE_ADMIN:
        return True
    if user.role == ROLE_DESIGNER:
        return item.created_by == user.id and not item.edit_locked
    return False


def require_edit_item(user: User, item: Item) -> None:
    if can_edit_item(user, item):
        return
    require_edit(user)  # спершу пояснення для ролі «Перегляд»
    if item.edit_locked:
        raise AccessDenied(f"Редагування виробу {item.code} закрито адміністратором")
    raise AccessDenied(f"Виріб {item.code} створив інший користувач, правити його не можна")


def require_edit(user: User) -> None:
    if not can_edit(user):
        raise AccessDenied("Роль «Перегляд» не може змінювати дані")


def require_admin(user: User) -> None:
    if not can_manage_users(user):
        raise AccessDenied("Керувати користувачами може лише адміністратор")
