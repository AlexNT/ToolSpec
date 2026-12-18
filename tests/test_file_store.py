"""Фото і відео у спільній папці (Google Диск): розкладка, імена, помилки синхронізації."""

import pytest

from toolspec.services import build_services
from toolspec.services.file_store import FileStore, FileStoreError, safe_part


@pytest.fixture
def rev(services, designer):
    folder = services.folders.create(designer, "Стенди")
    sub = services.folders.create(designer, "Електроніка", folder)
    item = services.catalog.create_item(designer, "ОС:1", "Плата: керування", folder_id=sub)
    return services.catalog.current_revision(item.id)


def _rel(services, file_id):
    return services.repos.files.meta(file_id)["rel_path"]


def test_files_laid_out_by_catalog_with_unique_names(services, designer, rev, photo_file):
    media = services.media
    media.add_photo(designer, rev.id, photo_file, "Перше")
    photo = media.list_photos(rev.id)[0]
    rel = _rel(services, photo.file_id)
    # Остання папка назва виробу (з 18.12.2026, раніше позначення), двокрапка
    # в ній заборонена у Windows і замінена. Ім'я: назва виробу і номер.
    assert rel == "Стенди/Електроніка/Плата_ керування/Плата_ керування_1.png"
    assert photo.file_name == rel.rsplit("/", 1)[1]
    assert (media.store.root / rel).read_bytes() == photo_file.read_bytes()
    # У базі вмісту немає, лише шлях.
    row = services.repos.db.query_one("SELECT content FROM files WHERE id = ?", (photo.file_id,))
    assert len(bytes(row["content"])) == 0
    # Той самий вміст удруге не пишеться.
    media.add_photo(designer, rev.id, photo_file, "Друге")
    assert len([p for p in media.store.root.rglob("*") if p.is_file()]) == 1
    # Інший вміст з тим самим ім'ям отримує інше ім'я, без перезапису.
    photo_file.write_bytes(photo_file.read_bytes() + b"\x00")
    media.add_photo(designer, rev.id, photo_file, "Третє")
    names = {p.name for p in media.store.root.rglob("*.png")}
    assert names == {"Плата_ керування_1.png", "Плата_ керування_2.png"}
    assert not list(media.store.root.rglob("*.part"))  # тимчасових файлів не лишилось


def test_item_without_folder(services, designer, photo_file):
    item = services.catalog.create_item(designer, "М-1", "Модуль")
    rev = services.catalog.current_revision(item.id)
    services.media.add_photo(designer, rev.id, photo_file)
    rel = _rel(services, services.media.list_photos(rev.id)[0].file_id)
    assert rel.startswith("Без каталогу/Модуль/")


def test_not_synced_yet_gives_clear_error(services, designer, rev, photo_file, tmp_path):
    services.media.add_photo(designer, rev.id, photo_file)
    photo = services.media.list_photos(rev.id)[0]
    path = services.media.store.root / _rel(services, photo.file_id)
    # Файл ще синхронізується: розмір не той.
    path.write_bytes(b"12")
    with pytest.raises(FileStoreError, match="синхронізується"):
        services.media.photo_bytes(photo)
    # Файлу ще немає на цьому комп'ютері.
    path.unlink()
    with pytest.raises(FileStoreError, match="не синхронізував"):
        services.media.photo_bytes(photo)


def test_folder_not_set_or_missing(services, designer, rev, photo_file, tmp_path):
    services.media.store = FileStore(None)
    # Папку не знайдено автоматично (drive_folder) і вручну не вказано:
    # текст має підказати, де її шукають і що зробити.
    with pytest.raises(FileStoreError, match="не знайдено") as info:
        services.media.add_photo(designer, rev.id, photo_file)
    assert "підключення.json" in str(info.value) and "ярлик" in str(info.value)
    services.media.store = FileStore(tmp_path / "нема")
    with pytest.raises(FileStoreError, match="недоступна"):
        services.media.add_photo(designer, rev.id, photo_file)
    assert services.media.list_photos(rev.id) == []  # запису без файлу не з'явилось


def test_old_files_in_database_still_readable(tmp_path, photo_file):
    """Фото, додані до версії 6, лежать у базі і читаються навіть без папки."""
    url = f"sqlite:///{(tmp_path / 'a.db').as_posix()}"
    svc = build_services(url)
    admin = svc.auth.create_first_admin("admin", "Адмін", "admin123")
    item = svc.catalog.create_item(admin, "М-1", "Модуль")
    rev = svc.catalog.current_revision(item.id)
    file_id = svc.repos.files.add("old.png", ".png", photo_file.read_bytes())
    svc.repos.media.add_photo(rev.id, file_id, "Старе", None)
    assert svc.media.photo_bytes(svc.media.list_photos(rev.id)[0]) == photo_file.read_bytes()
    svc.close()


def test_safe_part():
    assert safe_part('a<b>c:"d') == "a_b_c__d"
    assert safe_part("  кінець. ") == "кінець"
    assert safe_part("CON") == "_CON"
    assert safe_part("") == "_"
    assert len(safe_part("я" * 200)) == 60


def test_name_is_item_name_and_next_number(tmp_path):
    store = FileStore(tmp_path)
    parts = ["Стенди", "ОС-1"]
    first = store.save(b"1", parts, 'Плата "нова": v2', ".JPG")
    assert first == "Стенди/ОС-1/Плата _нова__ v2_1.jpg"
    # Фото і відео нумеруються разом.
    assert store.save(b"2", parts, 'Плата "нова": v2', ".mp4").endswith("v2_2.mp4")
    folder = tmp_path / "Стенди" / "ОС-1"
    # Видалений файл не звільняє номер, бо береться наступний після найбільшого;
    # конфліктна копія Диска «_7 (1)» теж займає номер 7.
    (folder / "Плата _нова__ v2_1.jpg").unlink()
    (folder / "Плата _нова__ v2_7 (1).jpg").write_bytes(b"x")
    assert store.save(b"3", parts, 'Плата "нова": v2', ".png").endswith("v2_8.png")
    assert (tmp_path / "Стенди/ОС-1/Плата _нова__ v2_2.mp4").read_bytes() == b"2"
    # Інший виріб у тій самій папці має свою нумерацію.
    assert store.save(b"4", parts, "Корпус", ".png") == "Стенди/ОС-1/Корпус_1.png"
    # Порожня назва (самі пробіли) не дає порожнього імені.
    assert store.save(b"5", ["x"], "   ", ".png") == "x/файл_1.png"


def test_taken_name_is_never_overwritten(tmp_path, monkeypatch):
    """Якщо номер раптом зайнятий (файл щойно з'явився), береться наступний."""
    store = FileStore(tmp_path)
    (tmp_path / "x").mkdir()
    (tmp_path / "x" / "А_1.png").write_bytes(b"old")
    monkeypatch.setattr(FileStore, "_last_number", staticmethod(lambda folder, stem: 0))
    assert store.save(b"new", ["x"], "А", ".png") == "x/А_2.png"
    assert (tmp_path / "x" / "А_1.png").read_bytes() == b"old"
