"""Вхід через Google і запити на доступ. Мережа Google підмінена, справжній вхід не робиться."""

import json
import sys
import urllib.parse
import urllib.request

import pytest

from toolspec.services.auth_service import AuthError
from toolspec.services.google_auth import (
    DRIVE_FILE_URL, USERINFO_URL, GoogleAuth, GoogleAuthError, OrgSettings, load_org_settings,
    wait_for_code,
)

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="токен зберігається через DPAPI")

ORG = OrgSettings(client_id="cid", client_secret="csecret", auth_uri="https://auth.example/a",
                  token_uri="https://auth.example/token", domain="taf-ua.com",
                  connection_file_id="FILE1")


class FakeGoogle:
    """Відповідає як Google: токени, userinfo, файл Диска."""

    def __init__(self, email="ivan@taf-ua.com", verified=True, file_status=200):
        self.email, self.verified, self.file_status = email, verified, file_status
        self.posts = []
        self.revoked = False

    def post_form(self, url, fields):
        self.posts.append(fields)
        if fields["grant_type"] == "refresh_token" and self.revoked:
            return 400, b'{"error": "invalid_grant"}'
        body = {"access_token": "AT", "refresh_token": "RT"}
        return 200, json.dumps(body).encode()

    def get(self, url, token):
        assert token == "AT"
        if url == USERINFO_URL:
            return 200, json.dumps({"email": self.email, "email_verified": self.verified,
                                    "name": "Іван Петренко"}).encode()
        if url.startswith(DRIVE_FILE_URL.format(file_id="FILE1")):
            return self.file_status, b'{"database_url": "postgresql://a:b@h/db"}'
        return 404, b""


def _auth(tmp_path, fake, codes):
    """GoogleAuth, де «браузер» одразу повертає code, а відкриті адреси пишуться в codes."""
    def wait(open_url, auth_url_for, state):
        url = auth_url_for("http://127.0.0.1:5555")
        codes.append(urllib.parse.parse_qs(urllib.parse.urlparse(url).query))
        return "CODE", "http://127.0.0.1:5555"

    return GoogleAuth(ORG, tmp_path, transport=fake, wait=wait)


def test_first_sign_in_then_silent(tmp_path):
    fake, opened = FakeGoogle(), []
    auth = _auth(tmp_path, fake, opened)
    assert auth.sign_in(interactive=False) is None  # входу ще не було, браузер не відкривався
    identity = auth.sign_in()
    assert identity.email == "ivan@taf-ua.com" and identity.full_name == "Іван Петренко"
    query = opened[0]
    assert query["code_challenge_method"] == ["S256"] and query["hd"] == ["taf-ua.com"]
    assert "drive.readonly" in query["scope"][0]
    assert fake.posts[0]["code_verifier"][0:1]  # PKCE передано при обміні code
    assert b"RT" not in (tmp_path / "google_token.dpapi").read_bytes()  # токен зашифрований
    # Наступний запуск: без браузера, за токеном оновлення.
    assert auth.sign_in(interactive=False).email == "ivan@taf-ua.com"
    assert len(opened) == 1


def test_revoked_token_falls_back_to_browser(tmp_path):
    fake, opened = FakeGoogle(), []
    auth = _auth(tmp_path, fake, opened)
    auth.sign_in()
    fake.revoked = True
    assert auth.sign_in(interactive=False) is None
    assert not (tmp_path / "google_token.dpapi").exists()


def test_foreign_domain_and_unverified_rejected(tmp_path):
    with pytest.raises(GoogleAuthError, match="@taf-ua.com"):
        _auth(tmp_path, FakeGoogle(email="ivan@gmail.com"), []).sign_in()
    assert not (tmp_path / "google_token.dpapi").exists()
    with pytest.raises(GoogleAuthError, match="не підтверджена"):
        _auth(tmp_path, FakeGoogle(verified=False), []).sign_in()
    # Схожий, але інший домен.
    with pytest.raises(GoogleAuthError):
        _auth(tmp_path, FakeGoogle(email="x@evil-taf-ua.com"), []).sign_in()


def test_drive_download_and_no_access(tmp_path):
    auth = _auth(tmp_path, FakeGoogle(), [])
    identity = auth.sign_in()
    assert b"postgresql://" in auth.download(identity, "FILE1")
    denied = _auth(tmp_path, FakeGoogle(file_status=404), [])
    with pytest.raises(GoogleAuthError, match="Немає доступу"):
        denied.download(denied.sign_in(), "FILE1")


def test_loopback_receives_code():
    """Справжній локальний сервер: «браузер» звертається на redirect_uri з code і state."""
    def open_url(url):
        query = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
        redirect = query["redirect_uri"][0]
        target = f"{redirect}/?state=S1&code=XYZ"
        import threading
        threading.Thread(target=lambda: urllib.request.urlopen(target, timeout=5).read()).start()

    def auth_url_for(redirect_uri):
        return "https://auth.example/a?" + urllib.parse.urlencode({"redirect_uri": redirect_uri})

    code, redirect = wait_for_code(open_url, auth_url_for, "S1", timeout=10)
    assert code == "XYZ" and redirect.startswith("http://127.0.0.1:")


def test_org_settings_files(tmp_path):
    assert load_org_settings(tmp_path) is None
    (tmp_path / "google_client.json").write_text(json.dumps({"installed": {
        "client_id": "cid", "client_secret": "s"}}))
    (tmp_path / "organization.json").write_text(json.dumps({
        "domain": "TAF-UA.com", "connection_file_id": "F"}))
    org = load_org_settings(tmp_path)
    assert org.domain == "taf-ua.com" and org.token_uri.startswith("https://oauth2.googleapis.com")
    (tmp_path / "organization.json").write_text("{}")
    with pytest.raises(GoogleAuthError):
        load_org_settings(tmp_path)


# ---- запити на доступ у базі ----

def test_google_login_creates_request_until_approved(services, admin):
    auth = services.auth
    with pytest.raises(AuthError, match="надіслано"):
        auth.login_google("Ivan@TAF-UA.com", "Іван")
    with pytest.raises(AuthError, match="ще не схвалено"):
        auth.login_google("ivan@taf-ua.com", "Іван")
    request = [u for u in auth.list_users(admin) if u.pending][0]
    assert request.email == "ivan@taf-ua.com" and not request.is_active
    # Адміністратор схвалює і дає роль.
    auth.update_user(admin, request.id, "Іван Петренко", "designer", True)
    user = auth.login_google("ivan@taf-ua.com", "Іван")
    assert user.role == "designer" and not user.pending
    # Запис запиту не має пароля: увійти паролем не вийде.
    with pytest.raises(AuthError):
        auth.login("ivan@taf-ua.com", "")


def test_existing_user_linked_by_email(services, admin):
    auth = services.auth
    auth.set_email(admin, admin.id, "Oleksii@taf-ua.com")
    assert auth.login_google("oleksii@taf-ua.com", "").id == admin.id
    other = auth.add_user(admin, "kostya", "Костя", "secret1", "designer")
    with pytest.raises(AuthError, match="уже належить"):
        auth.set_email(admin, other.id, "oleksii@taf-ua.com")
    with pytest.raises(AuthError, match="Неправильна"):
        auth.set_email(admin, other.id, "не пошта")


def test_first_google_login_becomes_admin(services):
    user = services.auth.login_google("boss@taf-ua.com", "Бос")
    assert user.role == "admin" and user.is_active and not user.pending
    with pytest.raises(AuthError, match="надіслано"):
        services.auth.login_google("next@taf-ua.com", "Наступний")


def test_admin_adds_user_by_email(services, admin):
    user = services.auth.add_user_by_email(admin, "Olya@taf-ua.com", "Оля", "viewer")
    assert services.auth.login_google("olya@taf-ua.com", "").id == user.id
    with pytest.raises(AuthError, match="уже є"):
        services.auth.add_user_by_email(admin, "olya@taf-ua.com", "", "viewer")
