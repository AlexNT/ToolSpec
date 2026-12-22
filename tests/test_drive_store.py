"""Файли прямо з папки на Google Диску (drive_api.py, drive_store.py).

Google підмінено на рівні HTTP: FakeDrive тримає дерево файлів у пам'яті й
відповідає на ті самі адреси, що Drive API v3. Справжній Диск не чіпається.
"""

import hashlib
import json
import re
import sys
import threading
import urllib.parse
from pathlib import Path

import pytest

from toolspec.services import build_services, drive_api
from toolspec.services.drive_api import FOLDER_MIME, DriveApi
from toolspec.services.drive_store import (
    DriveStore, DriveWriteNeeded, folder_id_from, make_store,
)
from toolspec.services.file_store import FileStore, FileStoreError
from toolspec.services.google_auth import (
    DRIVE_WRITE_SCOPE, USERINFO_URL, GoogleAuth, GoogleAuthError, GoogleIdentity, OrgSettings,
    load_org_settings,
)

ROOT_ID = "ROOT"
ME = "ivan@taf-ua.com"


class FakeDrive:
    """HTTP-транспорт з файлами в пам'яті: id -> словник полів файлу."""

    def __init__(self):
        self.files = {ROOT_ID: {"name": "ToolSpec", "folder": True, "parent": None, "data": b""}}
        self.calls = []          # (метод, частина адреси) для підрахунку запитів
        self.valid_token = "AT"
        self.denied = False      # папку людині не відкрито
        self.readonly = False    # роль «Читач»
        self.uploads = {}

    def add(self, parent, name, data=None):
        file_id = f"F{len(self.files)}"
        self.files[file_id] = {"name": name, "folder": data is None, "parent": parent,
                               "data": data or b""}
        return file_id

    def tree(self):
        """Шляхи всіх файлів без кошика, для порівняння в тестах."""
        def path(f):
            parent = self.files[f["parent"]] if f["parent"] else None
            return (path(parent) + "/" if parent and parent["parent"] else "") + f["name"]
        return sorted(path(f) for i, f in self.files.items() if i != ROOT_ID and not f["folder"])

    def folders(self):
        return sorted(f["name"] for i, f in self.files.items()
                      if i != ROOT_ID and f["folder"] and not f.get("trashed"))

    def _meta(self, file_id):
        f = self.files[file_id]
        meta = {"id": file_id, "name": f["name"]}
        if f["folder"]:
            return {**meta, "mimeType": FOLDER_MIME}
        return {**meta, "mimeType": "image/png", "size": str(len(f["data"])),
                "md5Checksum": hashlib.md5(f["data"]).hexdigest()}

    @staticmethod
    def _fail(code, reason):
        return code, {}, json.dumps({"error": {"code": code, "message": reason, "errors": [
            {"reason": reason}]}}).encode()

    def request(self, method, url, token, body=None, headers=None):
        parsed = urllib.parse.urlparse(url)
        query = {k: v[0] for k, v in urllib.parse.parse_qs(parsed.query).items()}
        self.calls.append((method, parsed.path))
        if token != self.valid_token:
            return self._fail(401, "authError")
        if self.denied:
            return self._fail(404, "notFound")
        if method != "GET" and self.readonly:
            return self._fail(403, "insufficientFilePermissions")
        ok = lambda data: (200, {}, json.dumps(data).encode())  # noqa: E731
        if parsed.netloc == "upload.example":
            return self._chunk(parsed.path, body, headers)
        if parsed.path.startswith("/upload/"):
            key = f"/s{len(self.uploads)}"
            self.uploads[key] = {**json.loads(body), "data": b""}
            return 200, {"location": f"https://upload.example{key}"}, b""
        if parsed.path.endswith("/files") and method == "GET":
            parent = re.match(r"'(.+)' in parents", query["q"]).group(1)
            ids = [i for i, f in self.files.items()
                   if f["parent"] == parent and not f.get("trashed")]
            # По два на сторінку, щоб перевірити nextPageToken.
            start = int(query.get("pageToken", 0))
            page = {"files": [self._meta(i) for i in ids[start:start + 2]]}
            if start + 2 < len(ids):
                page["nextPageToken"] = str(start + 2)
            return ok(page)
        if parsed.path.endswith("/files"):
            meta = json.loads(body)
            return ok(self._meta(self.add(meta["parents"][0], meta["name"])))
        file_id = parsed.path.rsplit("/", 1)[-1]
        if method == "PATCH":
            self.files[file_id].update(json.loads(body))
            if "addParents" in query:
                assert self.files[file_id]["parent"] == query["removeParents"]
                self.files[file_id]["parent"] = query["addParents"]
            return ok({"id": file_id})
        if query.get("alt") == "media":
            return 200, {}, self.files[file_id]["data"]
        return ok(self._meta(file_id))

    def _chunk(self, key, body, headers):
        up = self.uploads[key]
        start, end, total = map(int, re.match(r"bytes (\d+)-(\d+)/(\d+)",
                                              headers["Content-Range"]).groups())
        assert start == len(up["data"]) and end - start + 1 == len(body)
        up["data"] += body
        if len(up["data"]) < total:
            return 308, {"range": f"bytes=0-{end}"}, b""
        return 200, {}, json.dumps(self._meta(
            self.add(up["parents"][0], up["name"], up["data"]))).encode()


class FakeAuth:
    """Те з GoogleAuth, що потрібно DriveApi."""

    def __init__(self, http, write=True):
        self.http = http
        self.granted_scopes = {DRIVE_WRITE_SCOPE} if write else set()
        self.asked = 0

    def refresh_access_token(self):
        return self.http.valid_token

    def grant_drive_write(self, email):
        self.asked += 1
        self.granted_scopes = {DRIVE_WRITE_SCOPE}
        return self.http.valid_token


def _store(drive, tmp_path, write=True):
    return DriveStore(DriveApi(FakeAuth(drive, write), GoogleIdentity(ME, "Іван", "AT")),
                      ROOT_ID, tmp_path / "cache")


@pytest.fixture
def drive():
    return FakeDrive()


@pytest.fixture
def cloud(drive, tmp_path):
    """Програма на комп'ютері без локальної папки: усе через Диск."""
    svc = build_services(f"sqlite:///{(tmp_path / 'c.db').as_posix()}",
                         drive=_store(drive, tmp_path))
    yield svc
    svc.close()


@pytest.fixture
def photo(tmp_path):
    path = tmp_path / "фото.png"
    path.write_bytes(b"\x89PNG first")
    return path


def test_folder_id_from_link():
    link = "https://drive.google.com/drive/folders/1R0K-ahNkV3Aa_7OG?usp=sharing"
    assert folder_id_from(link) == "1R0K-ahNkV3Aa_7OG"
    assert folder_id_from(" 1R0K-ahN ") == "1R0K-ahN"


def test_bundled_settings_have_common_folder():
    org = load_org_settings(Path(__file__).resolve().parent.parent / "resources")
    assert folder_id_from(org.files_folder_id)


def test_read_uses_cache(drive, tmp_path):
    folder = drive.add(drive.add(ROOT_ID, "Стенди"), "ОС-1")
    for i in range(1, 6):  # більше за сторінку переліку
        drive.add(folder, f"Плата_{i}.jpg", b"photo%d" % i)
    store = _store(drive, tmp_path)
    assert store.read("Стенди/ОС-1/Плата_5.jpg", 6) == b"photo5"
    assert store.path("Стенди/ОС-1/Плата_5.jpg").name == "Плата_5.jpg"
    before = len(drive.calls)
    assert store.read("Стенди/ОС-1/Плата_5.jpg", 6) == b"photo5"
    assert len(drive.calls) == before  # ні переліку, ні завантаження вдруге


def test_new_and_changed_files_are_seen(drive, tmp_path):
    folder = drive.add(ROOT_ID, "А")
    file_id = drive.add(folder, "А_1.png", b"old")
    store = _store(drive, tmp_path)
    assert store.read("А/А_1.png") == b"old"
    drive.add(folder, "А_2.png", b"new")  # додали на іншому комп'ютері
    assert store.read("А/А_2.png", 3) == b"new"
    drive.files[file_id]["data"] = b"longer"
    assert store.read("А/А_1.png", 6) == b"longer"
    with pytest.raises(FileStoreError, match="немає в папці"):
        store.read("А/А_9.png")
    with pytest.raises(FileStoreError, match="інший розмір"):
        store.read("А/А_2.png", 99)


def test_duplicate_names_on_drive(drive, tmp_path):
    """Дві однакові папки й два однакові файли: береться файл потрібного розміру."""
    drive.add(drive.add(ROOT_ID, "А"), "А_1.png", b"one")
    drive.add(drive.add(ROOT_ID, "А"), "А_1.png", b"second")
    assert _store(drive, tmp_path).read("А/А_1.png", 6) == b"second"


def test_no_access_names_email(drive, tmp_path):
    drive.denied = True
    with pytest.raises(FileStoreError, match="404") as info:
        _store(drive, tmp_path).read("А/А_1.png")
    assert ME in str(info.value)


def test_expired_token_is_refreshed(drive, tmp_path):
    drive.add(ROOT_ID, "x.png", b"1")
    store = _store(drive, tmp_path)
    drive.valid_token = "AT2"
    assert store.read("x.png") == b"1"


def test_photo_through_services(cloud, drive, photo):
    admin = cloud.auth.create_first_admin("admin", "Адмін", "admin123")
    folder = cloud.folders.create(admin, "Стенди")
    folder_id = getattr(folder, "id", folder)
    item = cloud.catalog.create_item(admin, "М-1", "Плата")
    cloud.folders.move_item(admin, item.id, folder_id)
    rev = cloud.catalog.current_revision(item.id)
    cloud.media.add_photo(admin, rev.id, photo)
    cloud.media.add_photo_data(admin, rev.id, b"second", ".png")
    assert drive.tree() == ["Стенди/Плата/Плата_1.png", "Стенди/Плата/Плата_2.png"]
    # Перейменування каталогу переносить файли, стара порожня папка йде в кошик.
    cloud.folders.rename(admin, folder_id, "Прилади")
    assert drive.tree() == ["Прилади/Плата/Плата_1.png", "Прилади/Плата/Плата_2.png"]
    assert drive.folders() == ["Плата", "Прилади"]
    photos = cloud.media.list_photos(rev.id)
    assert [cloud.media.photo_bytes(p) for p in photos] == [photo.read_bytes(), b"second"]


def test_failed_database_write_moves_file_back(cloud, drive, photo, monkeypatch):
    admin = cloud.auth.create_first_admin("admin", "Адмін", "admin123")
    item = cloud.catalog.create_item(admin, "М-1", "Плата")
    rev = cloud.catalog.current_revision(item.id)
    cloud.media.add_photo(admin, rev.id, photo)
    before = drive.tree()

    def broken(*_args):
        raise RuntimeError("база недоступна")

    monkeypatch.setattr(cloud.repos.files, "set_location", broken)
    folder = cloud.folders.create(admin, "Стенди")
    cloud.folders.move_item(admin, item.id, getattr(folder, "id", folder))
    assert drive.tree() == before
    assert cloud.media.photo_bytes(cloud.media.list_photos(rev.id)[0]) == photo.read_bytes()


def test_upload_in_chunks(drive, tmp_path, monkeypatch):
    monkeypatch.setattr(drive_api, "CHUNK_BYTES", 4)
    assert _store(drive, tmp_path).save(b"0123456789", ["А"], "А", ".MP4") == "А/А_1.mp4"
    assert [f["data"] for f in drive.files.values() if f["name"] == "А_1.mp4"] == [b"0123456789"]


def test_reader_role_cannot_save(drive, tmp_path):
    drive.readonly = True
    with pytest.raises(FileStoreError, match="Редактор"):
        _store(drive, tmp_path).save(b"1", ["А"], "А", ".png")


def test_big_files_go_through_runner(drive, tmp_path, monkeypatch):
    monkeypatch.setattr("toolspec.services.drive_store.BIG_BYTES", 5)
    drive.add(ROOT_ID, "v.mp4", b"0123456789")
    drive.add(ROOT_ID, "s.png", b"1")
    store, titles = _store(drive, tmp_path), []
    store.runner = lambda work, title: (titles.append(title), work())[1]
    store.path("v.mp4")
    store.path("v.mp4")
    store.path("s.png")
    assert titles == ["Завантаження v.mp4"]


def test_prefetch_takes_only_pictures(drive, tmp_path):
    folder = drive.add(ROOT_ID, "А")
    drive.add(folder, "А_1.png", b"1")
    drive.add(folder, "А_2.mp4", b"2")
    store = _store(drive, tmp_path)
    assert store.prefetch() == 1
    before = len(drive.calls)
    store.read("А/А_1.png")
    assert len(drive.calls) == before
    drive.denied = True
    assert _store(drive, tmp_path / "інший").prefetch() == 0  # помилка не виходить назовні


def test_local_folder_first_then_drive(drive, tmp_path):
    local = tmp_path / "local"
    (local / "А").mkdir(parents=True)
    (local / "А" / "А_1.png").write_bytes(b"local")
    folder = drive.add(ROOT_ID, "А")
    drive.add(folder, "А_1.png", b"drive")
    drive.add(folder, "А_2.png", b"other")
    remote = _store(drive, tmp_path)
    store = make_store(local, remote)
    assert isinstance(store, FileStore)
    assert store.read("А/А_1.png", 5) == b"local"
    assert drive.calls == []
    assert store.read("А/А_2.png", 5) == b"other"  # ще не синхронізований файл
    with pytest.raises(FileStoreError, match="Прямо з Диска теж"):
        store.read("А/А_3.png")
    assert make_store(None, remote) is remote
    assert make_store(tmp_path / "нема", remote) is remote


def test_write_consent_asked_once_then_retried(drive, tmp_path, photo, monkeypatch):
    """Перше додавання питає дозвіл Google, після згоди фото додається без повтору людиною."""
    from PySide6.QtWidgets import QApplication

    from toolspec.ui import common

    app = QApplication.instance() or QApplication([])  # noqa: F841
    store = _store(drive, tmp_path, write=False)
    svc = build_services(f"sqlite:///{(tmp_path / 'w.db').as_posix()}", drive=store)
    admin = svc.auth.create_first_admin("admin", "Адмін", "admin123")
    rev = svc.catalog.current_revision(svc.catalog.create_item(admin, "М-1", "Плата").id)

    def add():
        return svc.media.add_photo(admin, rev.id, photo)

    with pytest.raises(DriveWriteNeeded):
        add()
    with pytest.raises(DriveWriteNeeded):  # масове розкладання теж питає, а не мовчить
        svc.layout.relocate_all(admin)
    monkeypatch.setattr(common, "confirm", lambda *_: False)
    assert common.guarded(None, add) == (False, None)
    assert store.api.auth.asked == 0 and svc.media.list_photos(rev.id) == []
    monkeypatch.setattr(common, "confirm", lambda *_: True)
    assert common.guarded(None, add)[0]
    assert store.api.auth.asked == 1 and len(svc.media.list_photos(rev.id)) == 1
    assert drive.tree() == ["Без каталогу/Плата/Плата_1.png"]
    svc.close()


def test_progress_runs_in_thread_and_passes_error():
    from PySide6.QtWidgets import QApplication

    from toolspec.ui.drive_progress import run_with_progress

    app = QApplication.instance() or QApplication([])  # noqa: F841
    assert run_with_progress(threading.get_ident, "Проба") != threading.get_ident()

    def fail():
        raise FileStoreError("обрив")

    with pytest.raises(FileStoreError, match="обрив"):
        run_with_progress(fail, "Проба")


# ---- дозвіл на запис у GoogleAuth ----

ORG = OrgSettings("cid", "s", "https://auth.example/a", "https://auth.example/t", "taf-ua.com", "F")


class _Consent:
    """Сторінка згоди: який акаунт відповів і чи поставив галочку запису."""

    def __init__(self, email=ME, write=True):
        self.email, self.write = email, write

    def post_form(self, _url, _fields):
        scope = "openid " + (DRIVE_WRITE_SCOPE if self.write else "")
        return 200, json.dumps({"access_token": "NEW", "refresh_token": "RT2",
                                "scope": scope}).encode()

    def get(self, url, _token):
        assert url == USERINFO_URL
        return 200, json.dumps({"email": self.email}).encode()


def _consent(tmp_path, page, urls):
    def wait(_open, auth_url, _state):
        urls.append(urllib.parse.parse_qs(urllib.parse.urlparse(auth_url("http://x")).query))
        return "CODE", "http://x"
    return GoogleAuth(ORG, tmp_path, transport=page, wait=wait)


@pytest.mark.skipif(sys.platform != "win32", reason="токен зберігається через DPAPI")
def test_grant_drive_write(tmp_path):
    urls = []
    auth = _consent(tmp_path, _Consent(), urls)
    assert auth.grant_drive_write(ME) == "NEW"
    assert DRIVE_WRITE_SCOPE in urls[0]["scope"][0].split() and urls[0]["login_hint"] == [ME]
    assert DRIVE_WRITE_SCOPE in auth.granted_scopes
    assert auth.refresh_access_token() == "NEW"  # новий вхід збережено


@pytest.mark.parametrize("page, text", [
    (_Consent(write=False), "не надано"), (_Consent(email="petro@taf-ua.com"), "petro"),
])
def test_grant_refused_keeps_old_state(tmp_path, page, text):
    auth = _consent(tmp_path, page, [])
    with pytest.raises(GoogleAuthError, match=text):
        auth.grant_drive_write(ME)
    assert auth.granted_scopes == set()
    assert not (tmp_path / "google_token.dpapi").exists()
