"""Права ролей. Сервіси перевіряють їх перед кожною зміною, інтерфейс
використовує ті самі функції, щоб ховати кнопки, недоступні ролі.

Перевірка в сервісі обов'язкова навіть при схованих кнопках: інакше
помилка в інтерфейсі відкрила б перегляду можливість правити дані.
"""

from __future__ import annotations

from ..models import ROLE_ADMIN, ROLE_DESIGNER, Comment, Item, User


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


def can_moderate_parts(user: User) -> bool:
    """Схвалювати, правити й видаляти позиції каталогу комплектації."""
    return user.role == ROLE_ADMIN


def require_admin(user: User) -> None:
    if not can_manage_users(user):
        raise AccessDenied("Керувати користувачами може лише адміністратор")


# ---- коментарі й оцінки ----
# Писати коментарі й ставити оцінки може кожен схвалений користувач, і роль
# «Перегляд» теж: відгук про оснастку частіше дають ті, хто нею працює, а не
# ті, хто її проєктує. Новий коментар і першу оцінку можна дати й закритому
# виробу. А от змінити чи видалити свій коментар і змінити чи прибрати свою
# оцінку на закритому виробі (edit_locked) автор не може, лише адміністратор
# (рішення Oleksii 15.12.2026): після закриття відгуки фіксуються разом з виробом.


def can_edit_comment(user: User, comment: Comment, item: Item) -> bool:
    """Змінювати текст може лише автор: чужі слова не переписуємо навіть адміністратором.

    На закритому виробі свій коментар змінює лише адміністратор.
    """
    own = comment.user_id is not None and comment.user_id == user.id
    return own and (user.role == ROLE_ADMIN or not item.edit_locked)


def can_delete_comment(user: User, comment: Comment, item: Item) -> bool:
    """Видалити може автор, поки виріб відкритий, а адміністратор будь-який і завжди."""
    return user.role == ROLE_ADMIN or can_edit_comment(user, comment, item)


def can_change_rating(user: User, item: Item, has_rating: bool) -> bool:
    """Чи можна поставити або змінити оцінку.

    Першу оцінку можна дати завжди; змінити чи прибрати наявну на закритому
    виробі може лише адміністратор.
    """
    return not has_rating or user.role == ROLE_ADMIN or not item.edit_locked
