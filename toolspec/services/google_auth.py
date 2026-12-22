"""Вхід через Google-акаунт організації і читання файлу з Google Диска.

Навіщо: людина входить своєю робочою поштою (@taf-ua.com), пошта стає її
ідентифікатором у базі (AuthService.login_google), а файл підключення до
бази програма бере з Диска за правами цієї людини, без синхронізованої
папки. Доступ до файлу дає адміністратор на Диску.

Як працює (OAuth 2.0 для настільних програм, developers.google.com/identity/protocols/oauth2/native-app):
1. Програма відкриває браузер на сторінці входу Google з PKCE (одноразовий
   секрет verifier, у запиті лише його SHA-256) і state проти підміни.
2. Google повертає браузер на http://127.0.0.1:<порт> цього комп'ютера,
   де програма коротко слухає порт і забирає code.
3. code міняється на токени. Токен оновлення (refresh token) зберігається
   в DPAPI (secret_store.py), тож наступного разу браузер не потрібен.
4. Пошта і ім'я беруться з userinfo. Пошта має бути підтверджена Google
   і належати домену організації.

Права (scopes): openid, email, profile і drive.readonly (лише читання тих
файлів, до яких людина й так має доступ). Дозвіл на запис (scope drive)
питається окремо, коли людина вперше додає файл без локальної папки Диска
(grant_drive_write, drive_store.py). Застосунок у Google Cloud типу
Internal: увійти можуть лише акаунти Workspace taf-ua.com.

Налаштування організації лежать у resources/google_client.json (клієнт
OAuth, завантажений з Google Cloud) і resources/organization.json (домен,
id файлу підключення і id папки ToolSpec на Диску). Обидва лежать у git і вбудовуються в exe.

Для читання Диска в проєкті Google Cloud має бути увімкнено Google Drive
API; інакше Google відповідає 403 accessNotConfigured навіть власнику файлу.

Мережа йде через HttpTransport, щоб тести могли підставити свою.
"""

from __future__ import annotations

import base64
import hashlib
import http.client
import http.server
import json
import secrets
import threading
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from . import secret_store

SCOPES = [
    "openid",
    "https://www.googleapis.com/auth/userinfo.email",
    "https://www.googleapis.com/auth/userinfo.profile",
    "https://www.googleapis.com/auth/drive.readonly",
]
# Запис на Диск. Включає і читання.
DRIVE_WRITE_SCOPE = "https://www.googleapis.com/auth/drive"
USERINFO_URL = "https://openidconnect.googleapis.com/v1/userinfo"
DRIVE_FILE_URL = "https://www.googleapis.com/drive/v3/files/{file_id}"
TOKEN_FILE = "google_token.dpapi"
# Скільки чекати, поки людина пройде вхід у браузері, секунд.
LOGIN_TIMEOUT = 300


class GoogleAuthError(Exception):
    """Вхід через Google не вдався; текст для людини."""


@dataclass(frozen=True)
class OrgSettings:
    """Налаштування організації: клієнт OAuth, дозволений домен, файл підключення."""

    client_id: str
    client_secret: str
    auth_uri: str
    token_uri: str
    domain: str
    connection_file_id: str
    # Папка ToolSpec на Диску (id або посилання), одна для всіх. Порожньо:
    # фото і відео лише з локальної копії папки.
    files_folder_id: str = ""


def load_org_settings(resources: Path) -> OrgSettings | None:
    """None, якщо файлів немає (збірка без входу через Google).

    Помилки: GoogleAuthError, якщо файли є, але неповні.
    """
    client_path = resources / "google_client.json"
    org_path = resources / "organization.json"
    if not client_path.is_file() or not org_path.is_file():
        return None
    try:
        client = json.loads(client_path.read_text(encoding="utf-8"))["installed"]
        org = json.loads(org_path.read_text(encoding="utf-8"))
        return OrgSettings(
            client_id=client["client_id"],
            client_secret=client.get("client_secret", ""),
            auth_uri=client.get("auth_uri", "https://accounts.google.com/o/oauth2/auth"),
            token_uri=client.get("token_uri", "https://oauth2.googleapis.com/token"),
            domain=org["domain"].lower(),
            connection_file_id=org["connection_file_id"],
            files_folder_id=str(org.get("files_folder_id", "")),
        )
    except (ValueError, KeyError, TypeError) as exc:
        raise GoogleAuthError(f"Файли входу Google у {resources} неповні: {exc}") from exc


class HttpTransport:
    """POST форми і GET з токеном. Повертає (код, тіло)."""

    def post_form(self, url: str, fields: dict) -> tuple[int, bytes]:
        data = urllib.parse.urlencode(fields).encode()
        return self._send(urllib.request.Request(url, data=data, method="POST"))

    def get(self, url: str, access_token: str) -> tuple[int, bytes]:
        request = urllib.request.Request(url, headers={"Authorization": f"Bearer {access_token}"})
        return self._send(request)

    def request(self, method: str, url: str, access_token: str, body: bytes | None = None,
                headers: dict | None = None) -> tuple[int, dict, bytes]:
        """Довільний запит з токеном: (код, заголовки малими літерами, тіло).

        308 (частину файлу прийнято) urllib теж віддає як HTTPError, бо
        адреси для переходу в цій відповіді немає.
        """
        request = urllib.request.Request(
            url, data=body, method=method,
            headers={"Authorization": f"Bearer {access_token}", **(headers or {})})
        try:
            # 120 с, бо сюди входить і відправка частини файлу на 8 МБ.
            with urllib.request.urlopen(request, timeout=120) as response:
                return (response.status, {k.lower(): v for k, v in response.headers.items()},
                        response.read())
        except urllib.error.HTTPError as exc:
            return exc.code, {k.lower(): v for k, v in exc.headers.items()}, exc.read()
        except (OSError, http.client.HTTPException) as exc:
            raise GoogleAuthError(f"Немає зв'язку з Google: {exc}") from exc

    @staticmethod
    def _send(request) -> tuple[int, bytes]:
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                return response.status, response.read()
        except urllib.error.HTTPError as exc:
            return exc.code, exc.read()
        except OSError as exc:
            raise GoogleAuthError(f"Немає зв'язку з Google: {exc}") from exc


@dataclass(frozen=True)
class GoogleIdentity:
    email: str
    full_name: str
    access_token: str


def _pkce() -> tuple[str, str]:
    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest())
    return verifier, challenge.rstrip(b"=").decode()


def wait_for_code(open_url: Callable[[str], object], auth_url_for: Callable[[str], str],
                  state: str, timeout: float = LOGIN_TIMEOUT) -> tuple[str, str]:
    """Слухає 127.0.0.1 на вільному порту, відкриває браузер і чекає code.

    auth_url_for(redirect_uri) будує адресу входу. Повертає (code, redirect_uri).
    """
    result: dict = {}

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802 (ім'я задає http.server)
            query = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            if query.get("state", [""])[0] != state:
                self.send_response(400)
                self.end_headers()
                return
            result["code"] = query.get("code", [""])[0]
            result["error"] = query.get("error", [""])[0]
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write("Вхід завершено, вкладку можна закрити і повернутись у ToolSpec."
                             .encode("utf-8"))

        def log_message(self, *_args):  # без виводу в консоль
            pass

    server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
    server.timeout = 1
    redirect_uri = f"http://127.0.0.1:{server.server_address[1]}"
    try:
        open_url(auth_url_for(redirect_uri))
        waited = 0.0
        while "code" not in result and waited < timeout:
            server.handle_request()
            waited += 1
    finally:
        server.server_close()
    if result.get("error"):
        raise GoogleAuthError(f"Google відхилив вхід: {result['error']}")
    if not result.get("code"):
        raise GoogleAuthError("Вхід через Google не завершено за відведений час")
    return result["code"], redirect_uri


class GoogleAuth:
    """Вхід, оновлення токена і завантаження файлу з Диска.

    data_dir: де лежить токен оновлення (DPAPI). transport, open_url і
    wait: підміняються в тестах.
    """

    def __init__(self, org: OrgSettings, data_dir: Path, transport: HttpTransport | None = None,
                 open_url: Callable[[str], object] = webbrowser.open,
                 wait: Callable = wait_for_code):
        self.org = org
        self.data_dir = Path(data_dir)
        self.http = transport or HttpTransport()
        self.open_url = open_url
        self.wait = wait
        # Дозволи останнього отриманого токена, як їх перелічив Google.
        self.granted_scopes: set[str] = set()

    # ---- токени ----

    def _token_request(self, fields: dict) -> dict:
        fields = {"client_id": self.org.client_id, "client_secret": self.org.client_secret, **fields}
        status, body = self.http.post_form(self.org.token_uri, fields)
        try:
            data = json.loads(body or b"{}")
        except ValueError:
            data = {}
        if status != 200 or "access_token" not in data:
            raise GoogleAuthError(f"Google не видав токен: {data.get('error', status)}")
        self.granted_scopes = set(str(data.get("scope", "")).split())
        return data

    def _interactive(self, scopes: list[str] = SCOPES, login_hint: str = "") -> dict:
        verifier, challenge = _pkce()
        state = secrets.token_urlsafe(16)

        def auth_url(redirect_uri: str) -> str:
            query = {
                "client_id": self.org.client_id, "redirect_uri": redirect_uri,
                "response_type": "code", "scope": " ".join(scopes), "state": state,
                "code_challenge": challenge, "code_challenge_method": "S256",
                # offline і consent: щоб Google видав токен оновлення.
                "access_type": "offline", "prompt": "consent",
                # hd підказує Google показати лише акаунти організації.
                "hd": self.org.domain,
            }
            if login_hint:
                query["login_hint"] = login_hint
            return self.org.auth_uri + "?" + urllib.parse.urlencode(query)

        code, redirect_uri = self.wait(self.open_url, auth_url, state)
        return self._token_request({
            "code": code, "code_verifier": verifier, "redirect_uri": redirect_uri,
            "grant_type": "authorization_code",
        })

    def _access_token(self, interactive: bool) -> str | None:
        refresh = secret_store.load_secret(self.data_dir, TOKEN_FILE)
        if refresh:
            try:
                return self._token_request({"refresh_token": refresh,
                                            "grant_type": "refresh_token"})["access_token"]
            except GoogleAuthError:
                # Токен відкликано чи прострочено: забуваємо і входимо заново.
                secret_store.forget_secret(self.data_dir, TOKEN_FILE)
        if not interactive:
            return None
        tokens = self._interactive()
        if tokens.get("refresh_token"):
            secret_store.save_secret(self.data_dir, TOKEN_FILE, tokens["refresh_token"])
        return tokens["access_token"]

    # ---- публічне ----

    def sign_in(self, interactive: bool = True) -> GoogleIdentity | None:
        """Хто увійшов. None, якщо interactive=False і збереженого входу немає.

        Помилки: GoogleAuthError (немає зв'язку, чужий домен, непідтверджена пошта).
        """
        token = self._access_token(interactive)
        if token is None:
            return None
        status, body = self.http.get(USERINFO_URL, token)
        if status != 200:
            raise GoogleAuthError(f"Google не віддав дані акаунта (код {status})")
        info = json.loads(body)
        email = str(info.get("email", "")).lower()
        if not info.get("email_verified"):
            raise GoogleAuthError(f"Пошта {email} не підтверджена в Google")
        if not email.endswith("@" + self.org.domain):
            secret_store.forget_secret(self.data_dir, TOKEN_FILE)
            raise GoogleAuthError(
                f"Увійдіть робочим акаунтом @{self.org.domain}, а не {email}"
            )
        return GoogleIdentity(email=email, full_name=str(info.get("name", "")), access_token=token)

    def refresh_access_token(self) -> str:
        """Новий токен доступу за збереженим входом, без браузера.

        На відміну від _access_token збережений вхід не забувається: серед
        роботи помилка частіше означає обрив зв'язку, ніж відкликаний токен.
        """
        refresh = secret_store.load_secret(self.data_dir, TOKEN_FILE)
        if not refresh:
            raise GoogleAuthError("Вхід Google на цьому комп'ютері забуто, перезапустіть ToolSpec")
        return self._token_request({"refresh_token": refresh,
                                    "grant_type": "refresh_token"})["access_token"]

    def grant_drive_write(self, email: str) -> str:
        """Питає в браузері дозвіл змінювати файли на Диску і повертає новий токен.

        email: хто працює в програмі. Дозвіл від іншого акаунта відхиляється,
        щоб файли не записувались від чужого імені. Збережений вхід
        замінюється новим, тож наступні запуски вже мають цей дозвіл.
        """
        before = self.granted_scopes
        try:
            tokens = self._interactive([*SCOPES, DRIVE_WRITE_SCOPE], email)
            if DRIVE_WRITE_SCOPE not in self.granted_scopes:
                raise GoogleAuthError("Дозвіл змінювати файли на Google Диску не надано (на"
                                      " сторінці Google лишилась знятою галочка)")
            status, body = self.http.get(USERINFO_URL, tokens["access_token"])
            got = str(json.loads(body).get("email", "")).lower() if status == 200 else ""
            if got != email.lower():
                raise GoogleAuthError(f"Дозвіл треба дати акаунтом {email}, а не {got or '?'}")
        except GoogleAuthError:
            self.granted_scopes = before
            raise
        if tokens.get("refresh_token"):
            secret_store.save_secret(self.data_dir, TOKEN_FILE, tokens["refresh_token"])
        return tokens["access_token"]

    def sign_out(self) -> None:
        """Забуває збережений вхід на цьому комп'ютері."""
        secret_store.forget_secret(self.data_dir, TOKEN_FILE)

    def download(self, identity: GoogleIdentity, file_id: str) -> bytes:
        """Вміст файлу з Диска за правами людини.

        Помилки: GoogleAuthError з поясненням, що саме відповів Google (див.
        drive_error_message). Якщо токену бракує дозволу на Диск, збережений
        вхід забувається, щоб наступний запуск знову спитав згоду.
        """
        url = DRIVE_FILE_URL.format(file_id=urllib.parse.quote(file_id))
        url += "?alt=media&supportsAllDrives=true"
        status, body = self.http.get(url, identity.access_token)
        if status == 200:
            return body
        reason, _text, _link = parse_google_error(body)
        if reason in _SCOPE_REASONS:
            secret_store.forget_secret(self.data_dir, TOKEN_FILE)
        raise GoogleAuthError(drive_error_message(status, body, identity.email, file_id))


# Причини (поле reason у відповіді Google), за якими розрізняємо помилки Диска.
# Google кладе причину у два місця: errors[].reason (старий формат Drive v3)
# і details[].reason з ErrorInfo (новий формат), тому перелічено обидва варіанти.
_API_DISABLED_REASONS = {"accessNotConfigured", "SERVICE_DISABLED"}
_SCOPE_REASONS = {"insufficientPermissions", "ACCESS_TOKEN_SCOPE_INSUFFICIENT"}
_NOT_FOUND_REASONS = {"notFound"}


def parse_google_error(body: bytes) -> tuple[str, str, str]:
    """Розбирає JSON помилки Google API: (причина, текст, посилання на увімкнення API).

    Порожні рядки, якщо тіло не JSON або поля немає. Секретів у такій
    відповіді немає: Google повертає лише опис помилки і номер проєкту.
    """
    try:
        error = json.loads(body or b"{}").get("error", {})
    except (ValueError, AttributeError):
        return "", "", ""
    if not isinstance(error, dict):
        return "", "", ""
    reason, link = "", ""
    for detail in error.get("details") or []:
        if isinstance(detail, dict) and detail.get("reason"):
            reason = reason or str(detail["reason"])
            link = link or str((detail.get("metadata") or {}).get("activationUrl", ""))
    for item in error.get("errors") or []:
        # errors[].reason точніший для Диска (notFound, insufficientPermissions),
        # тому має перевагу над загальним SERVICE_DISABLED/PERMISSION_DENIED.
        if isinstance(item, dict) and item.get("reason"):
            reason = str(item["reason"])
            break
    return reason, str(error.get("message", "")), link


def drive_error_message(status: int, body: bytes, email: str, file_id: str) -> str:
    """Текст для людини про невдале читання файлу налаштувань з Диска.

    Завжди закінчується рядком з кодом відповіді, причиною, id файлу і
    поштою, щоб з копії повідомлення було видно, що саме сталося.
    """
    reason, text, link = parse_google_error(body)
    if reason in _API_DISABLED_REASONS:
        head = ("У проєкті Google Cloud, через який ToolSpec входить, вимкнено Google Drive"
                " API, тому програма не може прочитати жоден файл з Диска, навіть власний."
                " Адміністратору: відкрити " + (link or "console.cloud.google.com, APIs & Services")
                + ", натиснути Enable і за кілька хвилин запустити ToolSpec знову.")
    elif reason in _SCOPE_REASONS:
        head = ("Під час входу Google не дав програмі дозволу читати Диск (галочка «Перегляд"
                " файлів Google Диска» на сторінці згоди). Запустіть ToolSpec ще раз, увійдіть"
                " і залиште цю галочку.")
    elif status == 404 or reason in _NOT_FOUND_REASONS:
        head = (f"Файл налаштувань ToolSpec не знайдено на Google Диску для {email}: або"
                " адміністратор ще не відкрив вам доступ, або файл видалено чи замінено"
                " новим (тоді в програмі старий id файлу).")
    elif status == 403:
        head = ("Немає доступу до файлу налаштувань ToolSpec на Google Диску. Попросіть"
                " адміністратора відкрити вам доступ і спробуйте ще раз.")
    else:
        head = "Google Диск не віддав файл налаштувань."
    details = f"Код відповіді Google: {status}"
    if reason:
        details += f", причина: {reason}"
    details += f". Файл: {file_id}, акаунт: {email}."
    if text and reason not in _API_DISABLED_REASONS:
        details += f"\nGoogle: {text[:300]}"
    return head + "\n\n" + details
