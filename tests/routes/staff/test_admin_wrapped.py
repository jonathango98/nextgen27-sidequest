"""POST /admin/wrapped/unlock (WRAP-002, GAME-110, ARCH-050)."""

import pytest
from fastapi.testclient import TestClient

from app.auth import csrf, session
from app.db import connect
from app.main import create_app
from app.services import qr, wrapped
from app.services.staff import create_account

# Fake data only (ENG-047, SAFE-030).
FAKE_SESSION_KEY = "test-only-fake-session-key"
FAKE_QR_KEY = "test-only-fake-signing-key"
ADMIN = ("test-admin-1", "test password only 1")
USHER = ("test-usher-1", "test password only 2")


@pytest.fixture
def db_path(tmp_path):
    return tmp_path / "admin-wrapped.db"


@pytest.fixture
def client(monkeypatch, db_path):
    monkeypatch.setenv("SQ_DB_PATH", str(db_path))
    monkeypatch.setenv(session.KEY_ENV, FAKE_SESSION_KEY)
    monkeypatch.setenv(qr.KEY_ENV, FAKE_QR_KEY)
    with TestClient(
        create_app(), base_url="https://testserver", follow_redirects=False
    ) as c:
        conn = connect(db_path)
        create_account(conn, *ADMIN, "admin")
        create_account(conn, *USHER, "usher")
        conn.close()
        c.get("/staff/login")  # sets the CSRF cookie
        yield c


def _log_in(client, account=ADMIN):
    username, password = account
    response = client.post(
        "/staff/login",
        data={
            "username": username,
            "password": password,
            "csrf_token": client.cookies[csrf.COOKIE],
        },
    )
    assert response.status_code == 303


def _unlock(client, htmx=True, token=None):
    return client.post(
        "/admin/wrapped/unlock",
        data={"csrf_token": client.cookies[csrf.COOKIE] if token is None else token},
        headers={"HX-Request": "true"} if htmx else {},
    )


def _state(db_path):
    conn = connect(db_path)
    try:
        audits = conn.execute(
            "SELECT count(*) FROM audit_log WHERE action = ?", (wrapped.AUDIT_ACTION,)
        ).fetchone()[0]
        return wrapped.is_unlocked(conn), audits
    finally:
        conn.close()


def test_wrap_002_admin_console_shows_the_locked_panel(client):
    _log_in(client)
    page = client.get("/admin").text
    assert 'id="wrapped"' in page
    assert ">Unlock Wrapped</button>" in page
    assert "can&#39;t be undone" in page or "can't be undone" in page


def test_wrap_002_admin_unlocks_wrapped_once(client, db_path):
    _log_in(client)
    response = _unlock(client)
    assert response.status_code == 200
    assert 'id="wrapped"' in response.text  # HTMX gets only the panel
    assert "Wrapped is open." in response.text
    assert (
        ">Unlock Wrapped</button>" not in response.text
    )  # no lock-again, no second unlock
    assert _state(db_path) == (True, 1)
    _unlock(client)
    assert _state(db_path) == (True, 1)


def test_api_007_unlock_works_without_javascript(client, db_path):
    _log_in(client)
    response = _unlock(client, htmx=False)
    assert (response.status_code, response.headers["location"]) == (303, "/admin")
    assert _state(db_path) == (True, 1)


def test_wrap_002_usher_cannot_unlock(client, db_path):
    _log_in(client, USHER)
    assert _unlock(client).status_code in (303, 403)
    assert _state(db_path) == (False, 0)


def test_wrap_002_logged_out_cannot_unlock(client, db_path):
    # API-002: HTMX is sent to the staff login instead.
    response = _unlock(client)
    assert (response.status_code, response.headers["HX-Redirect"]) == (
        204,
        "/staff/login",
    )
    assert _state(db_path) == (False, 0)


def test_arch_038_unlock_needs_the_csrf_token(client, db_path):
    _log_in(client)
    assert _unlock(client, token="not-the-token").status_code == 400
    assert _state(db_path) == (False, 0)
