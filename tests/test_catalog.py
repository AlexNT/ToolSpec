"""Вироби, специфікація, ціни і права на зміни (без ревізій і складу)."""

import pytest

from toolspec.models import KIND_MODULE, KIND_TOOL
from toolspec.services.guards import CatalogError
from toolspec.services.permissions import AccessDenied


def make(services, user, kind, code, discipline="mechanical"):
    return services.catalog.create_item(user, code, f"Виріб {code}")


def first_rev(services, item):
    return services.catalog.current_revision(item.id)


def test_create_item_makes_one_working_revision(services, designer):
    tool = make(services, designer, KIND_TOOL, "ОС-001")
    assert [r.rev_number for r in services.repos.revisions.list_for_item(tool.id)] == [1]
    assert services.catalog.current_revision(tool.id).item_id == tool.id


def test_duplicate_code_rejected(services, designer):
    make(services, designer, KIND_TOOL, "ОС-001")
    with pytest.raises(CatalogError):
        make(services, designer, KIND_MODULE, "ОС-001")


def test_viewer_cannot_edit(services, designer, viewer, part):
    with pytest.raises(AccessDenied):
        make(services, viewer, KIND_TOOL, "ОС-002")
    tool = make(services, designer, KIND_TOOL, "ОС-002")
    with pytest.raises(AccessDenied):
        services.spec.add_line(viewer, first_rev(services, tool).id, part_id=part("Гвинт"))


def test_search_is_case_insensitive_for_cyrillic(services, designer):
    services.catalog.create_item(designer, "ОС-1", "Плита притискна")
    assert len(services.catalog.list_items(text="плита")) == 1
    assert len(services.catalog.list_items(text="шафа")) == 0


def test_price_is_sum_of_spec_lines(services, designer, part):
    tool = make(services, designer, KIND_TOOL, "ОС-1")
    rev = first_rev(services, tool)
    spec = services.spec
    # 4 гвинти по 2,50 = 10,00 грн; 1,5 м кабелю по 3,33 = 4,995 -> 5,00 грн
    screw = spec.add_line(designer, rev.id, part_id=part("Гвинт М3"), quantity=4,
                          unit_price_cents=250,
                          url="https://example.com/m3")
    spec.add_line(designer, rev.id, part_id=part("Кабель"), quantity=1.5, unit="м",
                  unit_price_cents=333)
    assert services.catalog.compute_price(tool.id) == 1500
    # Фіксації немає: дорожчий гвинт одразу змінює ціну.
    spec.update_line(designer, screw, unit_price_cents=500)
    assert services.catalog.compute_price(tool.id) == 2500


def test_price_ignores_old_composition(services, designer, part):
    """Давній запис складу в базі не додає ціну вкладеного виробу."""
    module = make(services, designer, KIND_MODULE, "М-1")
    tool = make(services, designer, KIND_TOOL, "ОС-1")
    services.spec.add_line(designer, first_rev(services, module).id, part_id=part("Плата"),
                           unit_price_cents=700)
    services.repos.revisions.add_component(first_rev(services, tool).id,
                                           first_rev(services, module).id, 2)
    assert services.catalog.compute_price(tool.id) == 0


def test_notes_belong_to_item(services, designer, viewer):
    item = make(services, designer, KIND_TOOL, "ОС-1")
    services.catalog.update_notes(designer, item.id, "Перевірити кріплення")
    assert services.catalog.current_revision(item.id).notes == "Перевірити кріплення"
    with pytest.raises(AccessDenied):
        services.catalog.update_notes(viewer, item.id, "Чужі примітки")


def test_line_validation(services, designer, part):
    rev = first_rev(services, make(services, designer, KIND_MODULE, "М-1"))
    with pytest.raises(CatalogError):
        services.spec.add_line(designer, rev.id)  # без позиції каталогу
    with pytest.raises(CatalogError):
        services.spec.add_line(designer, rev.id, part_id=part("Гвинт"), url="ftp://x")
    with pytest.raises(CatalogError):
        services.spec.add_line(designer, rev.id, part_id=part("Гвинт"), quantity=0)


def test_delete_item_with_old_composition_links(services, designer):
    """Виріб, що колись стояв у складі іншого, видаляється разом з тими записами."""
    module = make(services, designer, KIND_MODULE, "М-1")
    tool = make(services, designer, KIND_TOOL, "ОС-1")
    services.repos.revisions.add_component(first_rev(services, tool).id,
                                           first_rev(services, module).id, 1)
    services.catalog.delete_item(designer, module.id)
    assert [i.code for i in services.catalog.list_items()] == ["ОС-1"]
    assert services.repos.revisions.list_components(first_rev(services, tool).id) == []
    services.catalog.delete_item(designer, tool.id)
    assert services.catalog.list_items() == []


def test_accounting_flag_on_spec_line(services, designer, part):
    rev = first_rev(services, make(services, designer, KIND_MODULE, "М-1"))
    spec = services.spec
    bought = spec.add_line(designer, rev.id, part_id=part("Датчик"), unit_price_cents=900)
    own = spec.add_line(designer, rev.id, part_id=part("Кронштейн"), to_accounting=False)
    flags = {line.name: line.to_accounting for line in spec.list_lines(rev.id)}
    assert flags == {"Датчик": True, "Кронштейн": False}  # за замовчуванням так
    spec.update_line(designer, bought, to_accounting=False)
    spec.update_line(designer, own, to_accounting=True)
    flags = {line.name: line.to_accounting for line in spec.list_lines(rev.id)}
    assert flags == {"Датчик": False, "Кронштейн": True}
