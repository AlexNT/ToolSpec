"""Вироби, ревізії, склад, ціни і права на зміни."""

import pytest

from toolspec.models import KIND_MODULE, KIND_TOOL
from toolspec.services.guards import CatalogError
from toolspec.services.permissions import AccessDenied


def make(services, user, kind, code, discipline="mechanical"):
    return services.catalog.create_item(user, code, f"Виріб {code}", revision_name="А")


def first_rev(services, item):
    return services.catalog.list_revisions(item.id)[0]


def test_create_item_makes_first_draft(services, designer):
    tool = make(services, designer, KIND_TOOL, "ОС-001")
    revs = services.catalog.list_revisions(tool.id)
    assert [r.rev_number for r in revs] == [1]
    assert not revs[0].is_released


def test_duplicate_code_rejected(services, designer):
    make(services, designer, KIND_TOOL, "ОС-001")
    with pytest.raises(CatalogError):
        make(services, designer, KIND_MODULE, "ОС-001")


def test_viewer_cannot_edit(services, designer, viewer):
    with pytest.raises(AccessDenied):
        make(services, viewer, KIND_TOOL, "ОС-002")
    tool = make(services, designer, KIND_TOOL, "ОС-002")
    with pytest.raises(AccessDenied):
        services.composition.add_line(viewer, first_rev(services, tool).id, name="Гвинт")


def test_search_is_case_insensitive_for_cyrillic(services, designer):
    services.catalog.create_item(designer, "ОС-1", "Плита притискна", revision_name="А")
    assert len(services.catalog.list_items(text="плита")) == 1
    assert len(services.catalog.list_items(text="шафа")) == 0


def test_module_shared_between_tools_and_tree(services, designer):
    module = make(services, designer, KIND_MODULE, "М-1", "electronic")
    sub = make(services, designer, KIND_MODULE, "М-2")
    tool_a = make(services, designer, KIND_TOOL, "ОС-A", "mixed")
    tool_b = make(services, designer, KIND_TOOL, "ОС-B")
    m_rev, s_rev = first_rev(services, module), first_rev(services, sub)
    comp = services.composition
    comp.add_component(designer, m_rev.id, s_rev.id, 2)
    comp.add_component(designer, first_rev(services, tool_a).id, m_rev.id, 1)
    comp.add_component(designer, first_rev(services, tool_b).id, m_rev.id, 3)

    used_in = {row["code"] for row in services.catalog.where_used(module.id)}
    assert used_in == {"ОС-A", "ОС-B"}

    tree = services.catalog.build_tree(first_rev(services, tool_b).id)
    assert tree.children[0].item.code == "М-1"
    assert tree.children[0].quantity == 3
    assert tree.children[0].children[0].item.code == "М-2"
    assert tree.children[0].children[0].quantity == 2


def test_cycle_rejected_any_item_can_be_component(services, designer):
    m1 = make(services, designer, KIND_MODULE, "М-1")
    m2 = make(services, designer, KIND_MODULE, "М-2")
    other = make(services, designer, KIND_TOOL, "ОС-1")
    r1, r2 = first_rev(services, m1), first_rev(services, m2)
    services.composition.add_component(designer, r1.id, r2.id)
    with pytest.raises(CatalogError):
        services.composition.add_component(designer, r2.id, r1.id)
    with pytest.raises(CatalogError):
        services.composition.add_component(designer, r1.id, r1.id)
    # Поділу на оснастки й модулі немає: будь-який виріб іде в склад.
    services.composition.add_component(designer, r1.id, first_rev(services, other).id)


def test_price_release_and_history(services, designer):
    module = make(services, designer, KIND_MODULE, "М-1")
    tool = make(services, designer, KIND_TOOL, "ОС-1")
    m_rev, t_rev = first_rev(services, module), first_rev(services, tool)
    comp = services.composition
    # 4 гвинти по 2,50 = 10,00 грн; 1,5 м кабелю по 3,33 = 4,995 -> 5,00 грн
    comp.add_line(designer, m_rev.id, name="Гвинт М3", quantity=4, unit_price_cents=250,
                  url="https://example.com/m3")
    comp.add_line(designer, m_rev.id, name="Кабель", quantity=1.5, unit="м", unit_price_cents=333)
    comp.add_component(designer, t_rev.id, m_rev.id, 2)
    comp.add_line(designer, t_rev.id, name="Корпус", unit_price_cents=10000)
    assert services.catalog.compute_price(m_rev.id) == 1500
    assert services.catalog.compute_price(t_rev.id) == 10000 + 2 * 1500

    # Оснастку не можна зафіксувати, поки модуль чернетка.
    with pytest.raises(CatalogError):
        services.catalog.release_revision(designer, t_rev.id)
    services.catalog.release_revision(designer, m_rev.id)
    released = services.catalog.release_revision(designer, t_rev.id)
    assert released.is_released and released.assembly_price_cents == 13000

    # Зафіксовану ревізію правити не можна.
    with pytest.raises(CatalogError):
        comp.add_line(designer, m_rev.id, name="Шайба")

    # Нова ревізія модуля з дорожчим гвинтом не змінює стару ціну оснастки.
    m_rev2 = services.catalog.new_revision(designer, module.id, "Б")
    assert m_rev2.rev_number == 2
    lines = comp.list_lines(m_rev2.id)
    assert [line.name for line in lines] == ["Гвинт М3", "Кабель"]
    comp.update_line(designer, lines[0].id, unit_price_cents=500)
    assert services.catalog.compute_price(m_rev2.id) == 2500
    assert services.catalog.get_revision(t_rev.id).assembly_price_cents == 13000
    assert [line.unit_price_cents for line in comp.list_lines(m_rev.id)][0] == 250


def test_line_validation(services, designer):
    rev = first_rev(services, make(services, designer, KIND_MODULE, "М-1"))
    with pytest.raises(CatalogError):
        services.composition.add_line(designer, rev.id, name="  ")
    with pytest.raises(CatalogError):
        services.composition.add_line(designer, rev.id, name="Гвинт", url="ftp://x")
    with pytest.raises(CatalogError):
        services.composition.add_line(designer, rev.id, name="Гвинт", quantity=0)


def test_cannot_delete_used_module(services, designer):
    module = make(services, designer, KIND_MODULE, "М-1")
    tool = make(services, designer, KIND_TOOL, "ОС-1")
    services.composition.add_component(
        designer, first_rev(services, tool).id, first_rev(services, module).id
    )
    with pytest.raises(CatalogError):
        services.catalog.delete_item(designer, module.id)
    services.catalog.delete_item(designer, tool.id)
    services.catalog.delete_item(designer, module.id)
    assert services.catalog.list_items() == []


def test_revision_name_is_manual_required_and_editable_until_release(services, designer):
    with pytest.raises(CatalogError, match="назву ревізії"):
        services.catalog.create_item(designer, "ОС-9", "Без назви ревізії")
    with pytest.raises(CatalogError, match="назву ревізії"):
        services.catalog.create_item(designer, "ОС-9", "Пробіли", revision_name="   ")
    item = services.catalog.create_item(designer, "ОС-9", "Стенд", revision_name="Дослідний")
    rev = first_rev(services, item)
    assert rev.label == "Дослідний"
    with pytest.raises(CatalogError, match="назву ревізії"):
        services.catalog.new_revision(designer, item.id, "")
    with pytest.raises(CatalogError, match="вже є"):
        services.catalog.new_revision(designer, item.id, "дослідний")
    services.catalog.rename_revision(designer, rev.id, "Дослідний 1")
    assert services.catalog.get_revision(rev.id).label == "Дослідний 1"
    services.catalog.release_revision(designer, rev.id)
    with pytest.raises(CatalogError, match="зафіксована"):
        services.catalog.rename_revision(designer, rev.id, "Інша")
    rev2 = services.catalog.new_revision(designer, item.id, "Серійний")
    assert [r.label for r in services.catalog.list_revisions(item.id)] == ["Дослідний 1", "Серійний"]
    assert rev2.rev_number == 2  # номер лишається для порядку, але не підставляється в назву
