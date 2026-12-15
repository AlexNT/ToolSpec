"""Коментарі до виробу та оцінка зірками: права, одна оцінка від людини, середнє."""

import pytest

from toolspec.services.guards import CatalogError
from toolspec.services.permissions import AccessDenied


@pytest.fixture
def item(services, designer):
    return services.catalog.create_item(designer, "ОС-1", "Стенд")


def test_any_role_comments_author_edits_admin_deletes(services, admin, designer, viewer, item):
    fb = services.feedback
    mine = fb.add_comment(viewer, item.id, "  Затискач слабкий  ")
    other = fb.add_comment(designer, item.id, "Посилимо в наступній партії")
    comments = fb.list_comments(item.id)
    assert [c.body for c in comments] == ["Затискач слабкий", "Посилимо в наступній партії"]
    assert comments[0].author == "Перегляд" and comments[0].updated_at is None

    fb.update_comment(viewer, mine, "Затискач слабкий, тріснув на 3-й зміні")
    assert fb.list_comments(item.id)[0].updated_at is not None
    # Чужий коментар не правиться навіть адміністратором і не видаляється конструктором.
    with pytest.raises(AccessDenied):
        fb.update_comment(admin, mine, "Інший текст")
    with pytest.raises(AccessDenied):
        fb.delete_comment(designer, mine)
    fb.delete_comment(admin, mine)
    fb.delete_comment(designer, other)
    assert fb.list_comments(item.id) == []


def test_comment_validation(services, designer, item):
    fb = services.feedback
    with pytest.raises(CatalogError, match="порожній"):
        fb.add_comment(designer, item.id, "   ")
    with pytest.raises(CatalogError, match="довший"):
        fb.add_comment(designer, item.id, "x" * 4001)
    with pytest.raises(CatalogError, match="не знайдено"):
        fb.add_comment(designer, 9999, "Текст")
    with pytest.raises(CatalogError, match="не знайдено"):
        fb.delete_comment(designer, 9999)


def test_locked_item_takes_new_feedback(services, admin, designer, item):
    services.catalog.set_edit_locked(admin, item.id, True)
    services.feedback.add_comment(designer, item.id, "Працює")
    services.feedback.set_rating(designer, item.id, 4)  # першу оцінку дати можна
    assert services.feedback.rating_summary(item.id).count == 1


def test_locked_item_freezes_authors_feedback(services, admin, designer, viewer, item):
    """Після «Закрити редагування» автор не змінює і не видаляє свої відгуки, адміністратор може."""
    fb = services.feedback
    mine = fb.add_comment(viewer, item.id, "Затискач слабкий")
    admins = fb.add_comment(admin, item.id, "Перевірю")
    fb.set_rating(viewer, item.id, 2)
    fb.set_rating(admin, item.id, 5)
    services.catalog.set_edit_locked(admin, item.id, True)

    comment = fb.list_comments(item.id)[0]
    assert not fb.can_edit_comment(viewer, comment)
    assert not fb.can_delete_comment(viewer, comment)
    assert not fb.can_change_rating(viewer, item.id)
    for action in (
        lambda: fb.update_comment(viewer, mine, "Інший текст"),
        lambda: fb.delete_comment(viewer, mine),
        lambda: fb.set_rating(viewer, item.id, 5),
        lambda: fb.remove_rating(viewer, item.id),
    ):
        with pytest.raises(AccessDenied, match="закрито"):
            action()
    assert fb.my_rating(viewer, item.id) == 2

    # Адміністратор править свої відгуки і видаляє чужі.
    fb.update_comment(admin, admins, "Перевірив, усе гаразд")
    fb.set_rating(admin, item.id, 4)
    fb.delete_comment(admin, mine)
    # Відкрили виріб: автор знову керує своїми відгуками.
    services.catalog.set_edit_locked(admin, item.id, False)
    fb.set_rating(viewer, item.id, 3)
    fb.remove_rating(viewer, item.id)


def test_one_rating_per_user_and_average(services, admin, designer, viewer, item):
    fb = services.feedback
    fb.set_rating(designer, item.id, 5)
    fb.set_rating(designer, item.id, 3)  # повторна оцінка замінює попередню
    fb.set_rating(viewer, item.id, 4)
    assert fb.my_rating(designer, item.id) == 3
    assert fb.my_rating(admin, item.id) is None
    summary = fb.rating_summary(item.id)
    assert (summary.average, summary.count) == (3.5, 2)
    assert summary.text == "3,5 ★ (2)"

    fb.remove_rating(designer, item.id)
    assert fb.rating_summary(item.id).count == 1
    other = services.catalog.create_item(designer, "ОС-2", "Без оцінок")
    summaries = fb.rating_summaries()
    assert set(summaries) == {item.id}
    assert other.id not in summaries
    assert fb.rating_summary(other.id).text == "-"


@pytest.mark.parametrize("stars", [0, 6, -1, 2.5, "5", True])
def test_rating_out_of_range_rejected(services, designer, item, stars):
    with pytest.raises(CatalogError, match="від 1 до 5"):
        services.feedback.set_rating(designer, item.id, stars)


def test_delete_item_removes_feedback(services, designer, viewer, item):
    services.feedback.add_comment(viewer, item.id, "Коментар")
    services.feedback.set_rating(viewer, item.id, 2)
    services.catalog.delete_item(designer, item.id)
    assert services.feedback.rating_summaries() == {}
    assert services.repos.db.query_one("SELECT COUNT(*) AS n FROM item_comments")["n"] == 0
