"""Фото і відео в базі: збереження, спільні файли між ревізіями, ліміти,
перенос фото версії 1 з диска, вставка з буфера обміну."""

import pytest

from toolspec.db import open_database
from toolspec.models import KIND_MODULE
from toolspec.services import build_services
from toolspec.services import media_limits
from toolspec.services.media_limits import MediaError


@pytest.fixture
def rev(services, designer):
    item = services.catalog.create_item(designer, "М-1", "Модуль", revision_name="А")
    return services.catalog.list_revisions(item.id)[0]


@pytest.fixture
def video_file(tmp_path):
    # Справжнє відео тут не потрібне: перевіряється збереження байтів, не декодування.
    path = tmp_path / "test.mp4"
    path.write_bytes(b"\x00\x00\x00\x18ftypmp42" + bytes(range(256)) * 40)
    return path


def test_photo_stored_in_database(services, designer, rev, photo_file, tmp_path):
    media = services.media
    line_id = services.composition.add_line(designer, rev.id, name="Плата")
    media.add_photo(designer, rev.id, photo_file, "Загальний вигляд")
    media.add_photo(designer, rev.id, photo_file, "Плата", spec_line_id=line_id)
    photos = media.list_photos(rev.id)
    assert len(photos) == 2
    assert all(media.photo_bytes(p) == photo_file.read_bytes() for p in photos)
    # Однаковий вміст зберігається один раз.
    assert services.repos.files.count() == 1
    # Файл на диску більше не потрібен.
    photo_file.unlink()
    assert media.photo_bytes(photos[0])
    assert not (tmp_path / "files").exists()


def test_photos_and_videos_shared_with_new_revision(services, designer, rev, photo_file, video_file):
    media = services.media
    media.add_photo(designer, rev.id, photo_file)
    media.add_video(designer, rev.id, video_file, "Робота стенда")
    rev2 = services.catalog.new_revision(designer, rev.item_id, "Б")
    assert len(media.list_photos(rev2.id)) == 1
    assert [v.caption for v in media.list_videos(rev2.id)] == ["Робота стенда"]
    assert services.repos.files.count() == 2  # не скопійовано, а спільне

    # Видалення з нової ревізії лишає файли старій.
    media.delete_photo(designer, media.list_photos(rev2.id)[0].id)
    media.delete_video(designer, media.list_videos(rev2.id)[0].id)
    assert services.repos.files.count() == 2
    # Видалення останніх посилань прибирає файли з бази.
    media.delete_photo(designer, media.list_photos(rev.id)[0].id)
    media.delete_video(designer, media.list_videos(rev.id)[0].id)
    assert services.repos.files.count() == 0


def test_delete_revision_and_item_clean_files(services, designer, rev, photo_file, video_file):
    media = services.media
    rev2 = services.catalog.new_revision(designer, rev.item_id, "Б")
    media.add_video(designer, rev2.id, video_file)
    services.catalog.delete_revision(designer, rev2.id)
    assert services.repos.files.count() == 0
    media.add_photo(designer, rev.id, photo_file)
    services.catalog.delete_item(designer, rev.item_id)
    assert services.repos.files.count() == 0


def test_video_export_for_player(services, designer, rev, video_file, tmp_path):
    svc = build_services(services.repos.db.url, temp_dir=tmp_path / "tmp")
    svc.media.add_video(designer, rev.id, video_file)
    video = svc.media.list_videos(rev.id)[0]
    path = svc.media.export_video(video)
    assert path.suffix == ".mp4" and path.read_bytes() == video_file.read_bytes()
    svc.close()


def test_formats_and_size_limits(services, designer, rev, tmp_path, monkeypatch):
    txt = tmp_path / "notes.txt"
    txt.write_text("x")
    with pytest.raises(MediaError, match="Непідтримуваний"):
        services.media.add_photo(designer, rev.id, txt)
    with pytest.raises(MediaError, match="Непідтримуваний"):
        services.media.add_video(designer, rev.id, txt)
    # Ліміт зменшено, щоб не створювати в тесті файл на 200 МБ.
    monkeypatch.setattr(media_limits, "MAX_VIDEO_BYTES", 1000)
    big = tmp_path / "big.mp4"
    big.write_bytes(b"0" * 2000)
    with pytest.raises(MediaError, match="завеликий"):
        services.media.add_video(designer, rev.id, big)
    with pytest.raises(MediaError, match="порожній"):
        services.media.add_photo_data(designer, rev.id, b"", ".png")


def test_photo_from_memory(services, designer, rev, photo_file):
    services.media.add_photo_data(designer, rev.id, photo_file.read_bytes(), ".png", "буфер")
    photo = services.media.list_photos(rev.id)[0]
    assert photo.caption == "буфер"
    assert services.media.photo_bytes(photo) == photo_file.read_bytes()


def test_legacy_photos_moved_into_database(tmp_path, photo_file):
    """База версії 1: фото на диску в files_dir, у photos лише шлях."""
    url = f"sqlite:///{(tmp_path / 'old.db').as_posix()}"
    files_dir = tmp_path / "files"
    (files_dir / "1").mkdir(parents=True)
    (files_dir / "1" / "a.png").write_bytes(photo_file.read_bytes())
    repos = open_database(url)
    db = repos.db
    db.execute("INSERT INTO items (kind, code, name, discipline, created_at)"
               " VALUES ('tool', 'ОС-1', 'Стара', 'mechanical', 'x')")
    db.execute("INSERT INTO item_revisions (item_id, rev_number, created_at) VALUES (1, 1, 'x')")
    for path in ("1/a.png", "1/missing.png"):
        db.execute("INSERT INTO photos (revision_id, file_path, created_at) VALUES (1, ?, 'x')", (path,))
    db.close()

    svc = build_services(url, files_dir)
    photos = svc.media.list_photos(1)
    moved = [p for p in photos if p.file_id is not None]
    assert len(moved) == 1 and svc.media.photo_bytes(moved[0]) == photo_file.read_bytes()
    lost = [p for p in photos if p.file_id is None]
    assert lost[0].legacy_path == "1/missing.png"  # запис не втрачено
    assert (files_dir / "1" / "a.png").exists()     # диск не чіпаємо
    svc.close()
