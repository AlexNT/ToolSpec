"""Запити до Google Drive API v3 за правами людини, яка увійшла.

Тонкий шар над HTTP: перелік папки, завантаження, запис, перенесення. Що і
де лежить, вирішує drive_store.py; вхід і токени дає google_auth.py.

Дозволи Google. Звичайний вхід просить лише drive.readonly, його досить
для перегляду. Для запису потрібен повний scope drive: вужчий drive.file не
бачить папку, яку створила не ця програма. Тому дозвіл на запис питається
окремо, коли людина вперше додає файл без локальної папки Диска
(DriveApi.request_write).

Токен доступу живе близько години, тому на відповідь 401 він один раз
оновлюється і запит повторюється. Методи можна кликати з різних потоків.
"""

from __future__ import annotations

import json
import threading
import time
import urllib.parse
from dataclasses import dataclass

from .file_store import FileStoreError
from .google_auth import (
    DRIVE_FILE_URL, DRIVE_WRITE_SCOPE, GoogleAuth, GoogleAuthError, GoogleIdentity,
    parse_google_error,
)

FILES_URL = "https://www.googleapis.com/drive/v3/files"
UPLOAD_URL = "https://www.googleapis.com/upload/drive/v3/files"
FOLDER_MIME = "application/vnd.google-apps.folder"
# Частина файлу в одному запиті запису. Google вимагає кратність 256 КБ;
# частинами, бо тайм-аут сокета в Python діє на всю відправку тіла запиту,
# і відео на 200 МБ одним запитом не вкладалось би.
CHUNK_BYTES = 8 * 1024 * 1024
# Скільки разів пробувати читання, коли Google тимчасово відмовляє.
_READ_ATTEMPTS = 3
_BUSY_REASONS = {"rateLimitExceeded", "userRateLimitExceeded"}


@dataclass(frozen=True)
class DriveEntry:
    """Файл або папка на Диску. md5 і size порожні для папок."""

    id: str
    name: str
    is_folder: bool
    size: int
    md5: str


def _entry(data: dict) -> DriveEntry:
    return DriveEntry(id=data["id"], name=data.get("name", ""),
                      is_folder=data.get("mimeType") == FOLDER_MIME,
                      size=int(data.get("size", 0)), md5=data.get("md5Checksum", ""))


_ENTRY_FIELDS = "id,name,mimeType,size,md5Checksum"


class DriveApi:
    """Диск очима людини identity. Помилки: FileStoreError з поясненням."""

    def __init__(self, auth: GoogleAuth, identity: GoogleIdentity):
        self.auth = auth
        self.email = identity.email
        self._token = identity.access_token
        self._lock = threading.Lock()

    # ---- запити ----

    def _refresh(self, used: str) -> None:
        """Новий токен замість used. Якщо інший потік уже оновив, нічого не робить."""
        with self._lock:
            if self._token != used:
                return
            try:
                self._token = self.auth.refresh_access_token()
            except GoogleAuthError as exc:
                raise FileStoreError(f"Google Диск недоступний. {exc}") from exc

    def _send(self, method: str, url: str, params: dict | None = None,
              body: bytes | None = None, headers: dict | None = None):
        """Один запит з оновленням токена. Повертає (код, заголовки, тіло)."""
        if params is not None:
            url += "?" + urllib.parse.urlencode({"supportsAllDrives": "true", **params})
        attempts = _READ_ATTEMPTS if method == "GET" else 1
        refreshed = False
        while True:
            token = self._token
            try:
                status, answer, data = self.auth.http.request(method, url, token, body, headers)
            except GoogleAuthError as exc:
                raise FileStoreError(f"Google Диск недоступний. {exc}") from exc
            if status == 401 and not refreshed:
                refreshed = True
                self._refresh(token)
                continue
            busy = status in (429, 500, 502, 503, 504) or (
                status == 403 and parse_google_error(data)[0] in _BUSY_REASONS)
            attempts -= 1
            if busy and attempts > 0:
                time.sleep(_READ_ATTEMPTS - attempts)  # 1 с, потім 2 с
                continue
            return status, answer, data

    def _json(self, method: str, url: str, params: dict, what: str,
              payload: dict | None = None) -> dict:
        """Запит з відповіддю JSON; what: що робили, для тексту помилки."""
        body = headers = None
        if payload is not None:
            body = json.dumps(payload).encode("utf-8")
            headers = {"Content-Type": "application/json; charset=UTF-8"}
        status, _answer, data = self._send(method, url, params, body, headers)
        if status not in (200, 201):
            raise self._error(status, data, what)
        return json.loads(data)

    def _error(self, status: int, body: bytes, what: str) -> FileStoreError:
        reason, text, _link = parse_google_error(body)
        hint = ""
        if status in (403, 404):
            hint = (f" Перевірте, що папку ToolSpec на Google Диску відкрито для {self.email}"
                    " (для додавання файлів потрібна роль «Редактор»).")
        return FileStoreError(f"{what}: Google Диск відмовив.{hint}"
                              f" Код {status}{', ' + reason if reason else ''}. {text[:200]}".rstrip())

    # ---- читання ----

    def children(self, folder_id: str) -> list[DriveEntry]:
        """Вміст папки без кошика, усі сторінки."""
        found: list[DriveEntry] = []
        params = {"q": f"'{folder_id}' in parents and trashed = false", "pageSize": "1000",
                  "fields": f"nextPageToken,files({_ENTRY_FIELDS})",
                  "includeItemsFromAllDrives": "true"}
        while True:
            data = self._json("GET", FILES_URL, params, "Папку не прочитано")
            found += [_entry(f) for f in data.get("files", [])]
            if not data.get("nextPageToken"):
                return found
            params = {**params, "pageToken": data["nextPageToken"]}

    def get(self, file_id: str) -> DriveEntry:
        return _entry(self._json("GET", self._url(file_id), {"fields": _ENTRY_FIELDS},
                                 "Папку ToolSpec не відкрито"))

    def download(self, file_id: str) -> bytes:
        status, _answer, data = self._send("GET", self._url(file_id), {"alt": "media"})
        if status != 200:
            raise self._error(status, data, "Файл не завантажено")
        return data

    @staticmethod
    def _url(file_id: str) -> str:
        return DRIVE_FILE_URL.format(file_id=urllib.parse.quote(file_id))

    # ---- запис ----

    @property
    def can_write(self) -> bool:
        """Чи дала людина програмі дозвіл змінювати файли на Диску."""
        return DRIVE_WRITE_SCOPE in self.auth.granted_scopes

    def request_write(self) -> None:
        """Відкриває в браузері згоду Google на запис. Блокує до відповіді людини."""
        try:
            token = self.auth.grant_drive_write(self.email)
        except GoogleAuthError as exc:
            raise FileStoreError(str(exc)) from exc
        with self._lock:
            self._token = token

    def create_folder(self, parent_id: str, name: str) -> DriveEntry:
        return _entry(self._json("POST", FILES_URL, {"fields": _ENTRY_FIELDS},
                                 f"Папку «{name}» не створено",
                                 {"name": name, "mimeType": FOLDER_MIME, "parents": [parent_id]}))

    def upload(self, parent_id: str, name: str, data: bytes) -> DriveEntry:
        """Записує новий файл частинами (resumable upload)."""
        what = f"Файл «{name}» не записано"
        meta = json.dumps({"name": name, "parents": [parent_id]}).encode("utf-8")
        status, answer, body = self._send(
            "POST", UPLOAD_URL, {"uploadType": "resumable", "fields": _ENTRY_FIELDS}, meta,
            {"Content-Type": "application/json; charset=UTF-8",
             "X-Upload-Content-Length": str(len(data))})
        location = answer.get("location", "")
        if status != 200 or not location:
            raise self._error(status, body, what)
        start = 0
        while True:
            chunk = data[start:start + CHUNK_BYTES]
            status, answer, body = self._send("PUT", location, None, chunk, {
                "Content-Type": "application/octet-stream",
                "Content-Range": f"bytes {start}-{start + len(chunk) - 1}/{len(data)}"})
            if status in (200, 201):
                return _entry(json.loads(body))
            # 308: прийнято частину. Скільки саме, каже Range («bytes=0-42»);
            # без нього Google не отримав нічого, і повтор міг би бути вічним.
            received = answer.get("range", "")
            if status != 308 or not received:
                raise self._error(status, body, what)
            following = int(received.rsplit("-", 1)[1]) + 1
            if following <= start:
                raise self._error(status, body, what)
            start = following

    def move(self, file_id: str, old_parent: str, new_parent: str, name: str) -> None:
        """Переносить файл між папками і ставить йому ім'я name; id не змінюється."""
        self._json("PATCH", self._url(file_id),
                   {"addParents": new_parent, "removeParents": old_parent, "fields": "id"},
                   f"Файл «{name}» не перенесено", {"name": name})

    def trash(self, file_id: str) -> None:
        """У кошик Диска (власник може відновити 30 днів), не остаточне видалення."""
        self._json("PATCH", self._url(file_id), {"fields": "id"}, "Папку не прибрано",
                   {"trashed": True})
