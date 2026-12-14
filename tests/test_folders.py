"""Каталоги: дерево, фільтр виробів з підкаталогами, права, видалення без втрат."""

import pytest

from toolspec.services.guards import CatalogError
from toolspec.services.permissions import AccessDenied


def test_tree_and_filter_with_subfolders(services, designer):
    folders = services.folders
    stands = folders.create(designer, "Стенди")
    electro = folders.create(designer, "Електроніка", stands)
    other = folders.create(designer, "Інше")
    a = services.catalog.create_item(designer, "ОС-1", "Стенд", folder_id=stands, revision_name="А")
    b = services.catalog.create_item(designer, "ОС-2", "Плата", folder_id=electro, revision_name="А")
    services.catalog.create_item(designer, "ОС-3", "Поза каталогом", revision_name="А")

    tree = folders.tree()
    assert [n.folder.name for n in tree] == ["Інше", "Стенди"]
    assert tree[1].children[0].folder.name == "Електроніка"

    codes = lambda ids: {i.code for i in services.catalog.list_items(folder_ids=ids)}
    assert codes(folders.descendant_ids(stands)) == {"ОС-1", "ОС-2"}
    assert codes(folders.descendant_ids(electro)) == {"ОС-2"}
    assert codes(folders.descendant_ids(other)) == set()
    assert len(services.catalog.list_items()) == 3  # «Усі вироби»
    assert folders.path(electro) == "Стенди / Електроніка"
    assert services.catalog.get_item(a.id).folder_id == stands
    assert b.folder_id == electro


def test_rename_and_duplicate_names(services, designer):
    folder = services.folders.create(designer, "Стенди")
    with pytest.raises(CatalogError):
        services.folders.create(designer, "стенди")
    with pytest.raises(CatalogError):
        services.folders.create(designer, "  ")
    services.folders.rename(designer, folder, "Стенди перевірки")
    assert services.folders.tree()[0].folder.name == "Стенди перевірки"


def test_delete_keeps_items_and_subfolders(services, designer):
    folders = services.folders
    top = folders.create(designer, "Верх")
    mid = folders.create(designer, "Середній", top)
    folders.create(designer, "Низ", mid)
    item = services.catalog.create_item(designer, "ОС-1", "Стенд", folder_id=mid, revision_name="А")
    with pytest.raises(CatalogError, match="не порожній"):
        folders.delete(designer, mid)
    folders.delete(designer, mid, force=True)
    # Вміст піднявся на рівень вище.
    assert services.catalog.get_item(item.id).folder_id == top
    assert [n.folder.name for n in folders.tree()[0].children] == ["Низ"]
    empty = folders.create(designer, "Порожній")
    folders.delete(designer, empty)


def test_move_item_rights(services, admin, designer, viewer):
    folder = services.folders.create(designer, "Стенди")
    with pytest.raises(AccessDenied):
        services.folders.create(viewer, "Мій")
    item = services.catalog.create_item(designer, "ОС-1", "Стенд", revision_name="А")
    services.folders.move_item(designer, item.id, folder)
    assert services.catalog.get_item(item.id).folder_id == folder
    services.catalog.set_edit_locked(admin, item.id, True)
    with pytest.raises(AccessDenied):
        services.folders.move_item(designer, item.id, None)
    services.folders.move_item(admin, item.id, None)
    assert services.catalog.get_item(item.id).folder_id is None
