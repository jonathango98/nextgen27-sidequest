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
OTHER_ID = "testpid02"
CONFIG = load_config()
POINTS = CONFIG["points"]["hidden_item"]  # AI-013


@pytest.fixture
def db_path(tmp_path):
    return tmp_path / "usher-hidden-item.db"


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
        conn.execute(
            "INSERT INTO player"
            " (public_id, first_name, last_name, church_id, is_under_18, pin_hash)"
            " VALUES (?, 'Test', 'Player 2', (SELECT id FROM church), 0, 'not-a-real-hash')",
            (OTHER_ID,),
        )
        conn.execute("INSERT INTO booth (name) VALUES ('Example Booth A')")
        # Fake item numbers only (SAFE-010).
        conn.execute("INSERT INTO hidden_item (item_number) VALUES (1), (2)")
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


def _code(public_id=PUBLIC_ID, now=FAKE_NOW):
    return qr.payload(qr.PLAYER_KIND, public_id, now, CONFIG["qr"])


def _turn_in(client, number="1", payload=None, csrf_token=None):
    return client.post(
        "/usher/hidden-item",
        data={
            "item_number": number,
            "payload": _code() if payload is None else payload,
            "csrf_token": client.cookies[csrf.COOKIE]
            if csrf_token is None
            else csrf_token,
        },
        headers={"HX-Request": "true"},
    )


def _score(db_path, public_id=PUBLIC_ID):
    return _db(
        db_path,
        "SELECT coalesce(sum(l.amount), 0) AS s FROM point_ledger l"
        " JOIN player p ON p.id = l.player_id WHERE p.public_id = ?",
        (public_id,),
    )[0]["s"]


def test_game_043_turn_in_saves_the_claim_and_points(client, db_path):
    _log_in(client)
    response = _turn_in(client)
    assert response.status_code == 200
    assert f"Saved! Test P. earned {POINTS} points for item 1." in response.text
    assert "Example Church A" in response.text
    assert response.headers["cache-control"] == "no-store"
    # The number field is swapped back in empty, so the next item needs its own number.
    assert 'id="item-number"' in response.text and 'hx-swap-oob="true"' in response.text
    assert _score(db_path) == POINTS


def test_game_043_second_turn_in_of_an_item_is_refused(client, db_path):
    _log_in(client)
    _turn_in(client)
    response = _turn_in(client, payload=_code(OTHER_ID))
    assert response.status_code == 409
    assert 'data-error-code="ITEM_CLAIMED"' in response.text
    assert "This item was already turned in." in response.text
    assert _score(db_path, OTHER_ID) == 0
    # Another item still works for that player.
    assert _turn_in(client, "2", _code(OTHER_ID)).status_code == 200
    assert _score(db_path, OTHER_ID) == POINTS


@pytest.mark.parametrize(
    ("number", "status", "code"),
    [("", 400, "BAD_INPUT"), ("abc", 400, "BAD_INPUT"), ("3", 404, "NOT_FOUND")],
)
def test_game_043_bad_or_unknown_number_is_refused(
    client, db_path, number, status, code
):
    _log_in(client)
    response = _turn_in(client, number)
    assert response.status_code == status
    assert f'data-error-code="{code}"' in response.text
    assert _score(db_path) == 0


@pytest.mark.parametrize(("state", "code"), [("paused", "PAUSED"), ("off", "GAME_OFF")])
def test_game_102_turn_in_refused_unless_game_is_on(client, db_path, state, code):
    _log_in(client)
    conn = connect(db_path)
    set_state(conn, state)
    conn.close()
    response = _turn_in(client)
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
    response = _turn_in(client, payload=payload)
    assert response.status_code == status
    assert f'data-error-code="{code}"' in response.text
    assert (
        _db(db_path, "SELECT claimed_by FROM hidden_item WHERE item_number = 1")[0][0]
        is None
    )


def test_game_112_admins_can_record_turn_ins_too(client, db_path):
    _log_in(client, ADMIN)
    assert _turn_in(client).status_code == 200


def test_game_112_logged_out_is_refused(client, db_path):
    response = _turn_in(client)
    assert response.status_code in (204, 303)
    assert _score(db_path) == 0


def test_game_043_turn_in_without_csrf_token_is_refused(client, db_path):
    _log_in(client)
    response = _turn_in(client, csrf_token="wrong")
    assert response.status_code >= 400
    assert _score(db_path) == 0


def test_game_043_console_item_mode_posts_turn_ins(client, db_path):
    _log_in(client)
    page = client.get("/usher").text
    assert 'href="/usher?task=item"' in page  # the Hidden items button
    page = client.get("/usher?task=item").text
    assert 'hx-post="/usher/hidden-item"' in page
    assert 'hx-include="#item-number"' in page
    assert 'id="item-number" name="item_number"' in page
    assert 'id="booth"' not in page  # the booth picker steps aside
    assert 'href="/usher">Back to booth scans' in page


def test_game_043_console_item_mode_keeps_the_picked_booth(client, db_path):
    _log_in(client)
    booth = _db(db_path, "SELECT id FROM booth")[0]["id"]
    page = client.get(f"/usher?booth={booth}").text
    assert f'href="/usher?task=item&amp;booth={booth}"' in page
    page = client.get(f"/usher?task=item&booth={booth}").text
    assert f'href="/usher?booth={booth}">Back to booth scans' in page


def test_game_043_console_item_mode_keeps_box_claims(client):
    # GAME-073: hidden items come in at the game booth too, so box claims mode comes along.
    _log_in(client)
    page = client.get("/usher?booth=box").text
    assert 'href="/usher?task=item&amp;booth=box"' in page
    page = client.get("/usher?task=item&booth=box").text
    assert 'hx-post="/usher/hidden-item"' in page
    assert 'href="/usher?booth=box">Back to booth scans' in page
