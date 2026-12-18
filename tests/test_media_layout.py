"""Фото і відео на Диску за деревом каталогів: перенесення при змінах і масове (18.12.2026)."""

import pytest

from toolspec.services.permissions import AccessDenied


def _rel(services, file_id):
    return services.repos.files.meta(file_id)["rel_path"]


def _photo_rel(services, rev_id):
    return _rel(services, services.media.list_photos(rev_id)[0].file_id)


@pytest.fixture
def setup(services, admin, photo_file):
    """Виріб «Плата» у Стенди/Електроніка з одним фото."""
    stands = services.folders.create(admin, "Стенди")
    electro = services.folders.create(admin, "Електроніка", stands)
    item = services.catalog.create_item(admin, "ОС-1", "Плата", folder_id=electro)
    rev = services.catalog.current_revision(item.id)
    services.media.add_photo(admin, rev.id, photo_file)
    assert _photo_rel(services, rev.id) == "Стенди/Електроніка/Плата/Плата_1.png"
    return {"stands": stands, "electro": electro, "item": item, "rev": rev}


def _files(services):
    return sorted(p.relative_to(services.media.store.root).as_posix()
                  for p in services.media.store.root.rglob("*") if p.is_file())


def test_rename_item_moves_files(services, admin, setup):
    services.catalog.update_item(admin, setup["item"].id, "ОС-1", "Плата керування", "")
    rel = _photo_rel(services, setup["rev"].id)
    # Ім'я файлу не міняється, лише папка.
    assert rel == "Стенди/Електроніка/Плата керування/Плата_1.png"
    assert _files(services) == [rel]  # стара папка «Плата» прибрана разом з файлом
    assert services.media.photo_bytes(services.media.list_photos(setup["rev"].id)[0])


def test_move_item_and_folder_changes_move_files(services, admin, setup):
    services.folders.move_item(admin, setup["item"].id, setup["stands"])
    assert _photo_rel(services, setup["rev"].id) == "Стенди/Плата/Плата_1.png"
    services.folders.move_item(admin, setup["item"].id, setup["electro"])
    services.folders.rename(admin, setup["stands"], "Стенди 2")
    assert _photo_rel(services, setup["rev"].id) == "Стенди 2/Електроніка/Плата/Плата_1.png"
    # Видалення каталогу: виріб піднімається вище, файли теж.
    services.folders.delete(admin, setup["electro"], force=True)
    assert _photo_rel(services, setup["rev"].id) == "Стенди 2/Плата/Плата_1.png"
    services.folders.move_item(admin, setup["item"].id, None)
    assert _photo_rel(services, setup["rev"].id) == "Без каталогу/Плата/Плата_1.png"
    assert len(_files(services)) == 1


def test_forbidden_characters_in_folder_names(services, admin, photo_file):
    folder = services.folders.create(admin, 'Стенд: "А"/Б')
    item = services.catalog.create_item(admin, "ОС-2", "Кабель*1", folder_id=folder)
    rev = services.catalog.current_revision(item.id)
    services.media.add_photo(admin, rev.id, photo_file)
    assert _photo_rel(services, rev.id) == "Стенд_ _А__Б/Кабель_1/Кабель_1_1.png"


def test_shared_file_stays(services, admin, setup, photo_file):
    """Той самий вміст в іншому виробі: файл спільний, переносити нікуди."""
    other = services.catalog.create_item(admin, "ОС-2", "Інша плата")
    other_rev = services.catalog.current_revision(other.id)
    services.media.add_photo(admin, other_rev.id, photo_file)  # дедуплікація sha256
    services.catalog.update_item(admin, setup["item"].id, "ОС-1", "Плата 2", "")
    assert _photo_rel(services, setup["rev"].id) == "Стенди/Електроніка/Плата/Плата_1.png"
    assert services.layout.misplaced_count() == 0


def test_missing_file_does_not_block_rename(services, admin, setup):
    """Диск ще не синхронізував файл: перейменування проходить, файл лишається."""
    old = _photo_rel(services, setup["rev"].id)
    (services.media.store.root / old).unlink()
    services.catalog.update_item(admin, setup["item"].id, "ОС-1", "Плата 3", "")
    assert services.catalog.get_item(setup["item"].id).name == "Плата 3"
    assert _photo_rel(services, setup["rev"].id) == old
    assert services.layout.misplaced_count() == 1


def test_name_collision_in_target_folder(services, admin, setup):
    target = services.media.store.root / "Стенди" / "Електроніка" / "Плата 4"
    target.mkdir(parents=True)
    (target / "Плата_1.png").write_bytes("інший файл".encode())
    services.catalog.update_item(admin, setup["item"].id, "ОС-1", "Плата 4", "")
    assert _photo_rel(services, setup["rev"].id) == "Стенди/Електроніка/Плата 4/Плата_1 (2).png"
    assert (target / "Плата_1.png").read_bytes() == "інший файл".encode()


def test_relocate_all_old_layout(services, admin, designer, setup):
    """Файл зі старою розкладкою (останньою папкою позначення) масово переноситься."""
    old = "Стенди/Електроніка/ОС-1/Плата_1.png"
    store = services.media.store
    current = _photo_rel(services, setup["rev"].id)
    (store.root / old).parent.mkdir(parents=True)
    (store.root / current).replace(store.root / old)
    file_id = services.media.list_photos(setup["rev"].id)[0].file_id
    services.repos.files.set_location(file_id, old, "Плата_1.png")

    assert services.layout.misplaced_count() == 1
    with pytest.raises(AccessDenied):
        services.layout.relocate_all(designer)
    result = services.layout.relocate_all(admin)
    assert (result.moved, result.shared, result.errors) == (1, 0, [])
    assert _photo_rel(services, setup["rev"].id) == current
    assert services.layout.misplaced_count() == 0
    assert _files(services) == [current]


def test_admin_button_relocates(services, admin, designer, setup, monkeypatch):
    """Кнопка «Розкласти фото і відео»: лише в адміністратора, питає і переносить."""
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication, QMessageBox
    QApplication.instance() or QApplication([])
    from toolspec.ui import media_layout_action
    from toolspec.ui.common import Session
    from toolspec.ui.main_window import MainWindow
    shown = []
    monkeypatch.setattr(QMessageBox, "information", lambda *a, **k: shown.append(a[2]))
    monkeypatch.setattr(media_layout_action, "confirm", lambda parent, text: True)

    assert MainWindow(Session(services, admin), department="").relocate_files_action.isVisible()
    assert not MainWindow(Session(services, designer),
                          department="").relocate_files_action.isVisible()
    window = MainWindow(Session(services, admin), department="")
    assert media_layout_action.relocate_all_files(window, Session(services, admin)) == 0
    assert "вже лежать" in shown[-1]

    # Файл навмисно не на місці: кнопка переносить його.
    store = services.media.store
    current = _photo_rel(services, setup["rev"].id)
    old = "Стенди/ОС-1/Плата_1.png"
    (store.root / old).parent.mkdir(parents=True)
    (store.root / current).replace(store.root / old)
    services.repos.files.set_location(
        services.media.list_photos(setup["rev"].id)[0].file_id, old, "Плата_1.png")
    assert media_layout_action.relocate_all_files(window, Session(services, admin)) == 1
    assert "Перенесено файлів: 1" in shown[-1]
    assert _photo_rel(services, setup["rev"].id) == current


def test_old_folder_with_desktop_ini_is_removed(services, admin, setup):
    """Регресія 18.12.2026: Google Диск кладе desktop.ini у кожну папку, і стара
    папка виробу після перейменування лишалась поруч з новою."""
    root = services.media.store.root
    old_dir = root / "Стенди" / "Електроніка" / "Плата"
    (old_dir / "desktop.ini").write_text("[.ShellClassInfo]")
    (root / "Стенди" / "desktop.ini").write_text("[.ShellClassInfo]")
    services.catalog.update_item(admin, setup["item"].id, "ОС-1", "Плата 5", "")
    assert not old_dir.exists()
    assert (root / "Стенди" / "Електроніка" / "Плата 5" / "Плата_1.png").is_file()
    # Батьківські папки з іншим вмістом лишаються разом зі своїм desktop.ini.
    assert (root / "Стенди" / "desktop.ini").is_file()


def test_folder_with_real_files_is_kept(services, admin, setup):
    """Чужий файл у старій папці не видаляється, папка лишається."""
    root = services.media.store.root
    old_dir = root / "Стенди" / "Електроніка" / "Плата"
    (old_dir / "креслення.pdf").write_bytes(b"%PDF")
    (old_dir / "desktop.ini").write_text("[.ShellClassInfo]")
    services.catalog.update_item(admin, setup["item"].id, "ОС-1", "Плата 6", "")
    assert (old_dir / "креслення.pdf").is_file() and (old_dir / "desktop.ini").is_file()
