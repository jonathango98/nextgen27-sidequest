import pytest
from fastapi.testclient import TestClient

from app.auth import csrf, session
from app.config import load_config
from app.db import connect
from app.main import create_app
from app.routes.staff import usher
from app.services import qr
from app.services.game_state import set_state
from app.services.staff import create_account

# Fake data only (ENG-047, SAFE-030).
FAKE_SESSION_KEY = "test-only-fake-session-key"
FAKE_QR_KEY = "test-only-fake-signing-key"
FAKE_NOW = 1_800_000_000  # fixed clock, not a game number
ADMIN = ("test-admin-1", "test password only 1")
USHER = ("test-usher-1", "test password only 2")
PUBLIC_ID = "testpid01"
CONFIG = load_config()
POINTS = CONFIG["points"]["booth_visit"]  # AI-013


@pytest.fixture
def db_path(tmp_path):
    return tmp_path / "usher-booth.db"


@pytest.fixture
def client(monkeypatch, db_path):
    monkeypatch.setenv("SQ_DB_PATH", str(db_path))
    monkeypatch.setenv(session.KEY_ENV, FAKE_SESSION_KEY)
    monkeypatch.setenv(qr.KEY_ENV, FAKE_QR_KEY)
    app = create_app()
    app.dependency_overrides[usher.current_time] = lambda: FAKE_NOW
    with TestClient(app, base_url="https://testserver", follow_redirects=False) as c:
        conn = connect(db_path)
        create_account(conn, *ADMIN, "admin")
        create_account(conn, *USHER, "usher")
        conn.execute("INSERT INTO church (name) VALUES ('Example Church A')")
        conn.execute(
            "INSERT INTO player"
            " (public_id, first_name, last_name, church_id, is_under_18, pin_hash)"
            " VALUES (?, 'Test', 'Player 1', (SELECT id FROM church), 0, 'not-a-real-hash')",
            (PUBLIC_ID,),
        )
        conn.execute("INSERT INTO booth (name) VALUES ('Example Booth A')")
        conn.execute("INSERT INTO booth (name) VALUES ('Example Booth B')")
        conn.close()
        c.get("/staff/login")  # sets the CSRF cookie
        yield c


def _log_in(client, account=USHER):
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


def _db(db_path, sql, params=()):
    conn = connect(db_path)
    try:
        return conn.execute(sql, params).fetchall()
    finally:
        conn.close()


def _booth(db_path, name):
    return _db(db_path, "SELECT id FROM booth WHERE name = ?", (name,))[0]["id"]


def _code(public_id=PUBLIC_ID, now=FAKE_NOW):
    return qr.payload(qr.PLAYER_KIND, public_id, now, CONFIG["qr"])


def _scan(client, booth, payload=None):
    return client.post(
        "/usher/booth",
        data={
            "booth": str(booth),
            "payload": _code() if payload is None else payload,
            "csrf_token": client.cookies[csrf.COOKIE],
        },
        headers={"HX-Request": "true"},
    )


def _score(db_path):
    return _db(db_path, "SELECT coalesce(sum(amount), 0) AS s FROM point_ledger")[0][
        "s"
    ]


def test_game_041_booth_scan_saves_the_visit_and_points(client, db_path):
    _log_in(client)
    response = _scan(client, _booth(db_path, "Example Booth A"))
    assert response.status_code == 200
    assert f"Saved! Test P. earned {POINTS} points at Example Booth A." in response.text
    assert "Example Church A" in response.text
    assert response.headers["cache-control"] == "no-store"
    assert _score(db_path) == POINTS


def test_data_024_second_scan_at_a_booth_is_refused(client, db_path):
    _log_in(client)
    booth_a = _booth(db_path, "Example Booth A")
    _scan(client, booth_a)
    response = _scan(client, booth_a)
    assert response.status_code == 409
    assert 'data-error-code="ALREADY_DONE"' in response.text
    assert _score(db_path) == POINTS
    # Another booth still works.
    assert _scan(client, _booth(db_path, "Example Booth B")).status_code == 200
    assert _score(db_path) == 2 * POINTS


@pytest.mark.parametrize(("state", "code"), [("paused", "PAUSED"), ("off", "GAME_OFF")])
def test_game_102_booth_scan_refused_unless_game_is_on(client, db_path, state, code):
    _log_in(client)
    conn = connect(db_path)
    set_state(conn, state)
    conn.close()
    response = _scan(client, _booth(db_path, "Example Booth A"))
    assert response.status_code == 423
    assert f'data-error-code="{code}"' in response.text
    assert _score(db_path) == 0


@pytest.mark.parametrize(
    ("kind", "status", "code"),
    [
        ("not a code", 400, "NOT_A_CODE"),
        ("expired", 410, "CODE_EXPIRED"),
        ("unknown player", 404, "NOT_FOUND"),
    ],
)
def test_arch_026_server_checks_the_code(client, db_path, kind, status, code):
    payload = {
        "not a code": "not a code",
        "expired": _code(now=FAKE_NOW - 3600),
        "unknown player": _code(public_id="nobody"),
    }[kind]
    _log_in(client)
    response = _scan(client, _booth(db_path, "Example Booth A"), payload)
    assert response.status_code == status
    assert f'data-error-code="{code}"' in response.text
    assert _score(db_path) == 0


@pytest.mark.parametrize("booth", ["999", "abc", ""])
def test_game_041_missing_booth_is_refused(client, db_path, booth):
    _log_in(client)
    assert _scan(client, booth).status_code == 404
    assert _score(db_path) == 0


def test_game_112_admins_can_record_booth_visits_too(client, db_path):
    _log_in(client, ADMIN)
    assert _scan(client, _booth(db_path, "Example Booth A")).status_code == 200


def test_game_112_logged_out_is_refused(client, db_path):
    response = _scan(client, _booth(db_path, "Example Booth A"))
    assert response.status_code in (204, 303)
    assert _score(db_path) == 0


def test_game_041_console_lists_booths_and_keeps_the_picked_one(client, db_path):
    _log_in(client)
    booth_a = _booth(db_path, "Example Booth A")
    page = client.get("/usher").text
    assert "Example Booth A" in page and "Example Booth B" in page
    assert 'hx-post="/usher/scan"' in page  # no booth: a scan only finds the player
    page = client.get(f"/usher?booth={booth_a}").text
    assert f'<option value="{booth_a}" selected>' in page
    assert 'hx-post="/usher/booth"' in page
    assert f'name="booth" value="{booth_a}"' in page
    assert "Scanning at Example Booth A." in page


@pytest.mark.parametrize("booth", ["999", "abc"])
def test_game_041_console_ignores_a_missing_booth(client, booth):
    _log_in(client)
    page = client.get(f"/usher?booth={booth}").text
    assert 'hx-post="/usher/scan"' in page
