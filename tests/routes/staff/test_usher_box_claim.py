import pytest
from fastapi.testclient import TestClient

from app.auth import csrf, session
from app.config import load_config
from app.db import connect
from app.main import create_app
from app.routes.staff import usher
from app.services import points, qr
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
STEP = CONFIG["blind_box"]["milestone_points"]  # AI-013


@pytest.fixture
def db_path(tmp_path):
    return tmp_path / "usher-box.db"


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


def _give(db_path, amount):
    conn = connect(db_path)
    try:
        player = conn.execute(
            "SELECT id FROM player WHERE public_id = ?", (PUBLIC_ID,)
        ).fetchone()["id"]
        points.award(
            conn,
            player_id=player,
            reason_code="test_award",
            amount=amount,
            source_type="test",
            source_id=amount,
        )
    finally:
        conn.close()


def _set_state(db_path, state):
    conn = connect(db_path)
    set_state(conn, state)
    conn.close()


def _claims(db_path):
    conn = connect(db_path)
    try:
        return conn.execute("SELECT count(*) FROM box_claim").fetchone()[0]
    finally:
        conn.close()


def _scan(client, payload=None):
    code = payload or qr.payload(qr.PLAYER_KIND, PUBLIC_ID, FAKE_NOW, CONFIG["qr"])
    return client.post(
        "/usher/box-claim",
        data={"payload": code, "csrf_token": client.cookies[csrf.COOKIE]},
        headers={"HX-Request": "true"},
    )


def test_game_073_scan_hands_over_a_box(client, db_path):
    _give(db_path, 2 * STEP)
    _log_in(client)
    response = _scan(client)
    assert response.status_code == 200
    assert "Handed over! Test P. got blind box 1." in response.text
    assert "1 more ready, scan again for the next one." in response.text
    assert "Example Church A" in response.text
    assert response.headers["cache-control"] == "no-store"
    second = _scan(client)
    assert "got blind box 2." in second.text and "more ready" not in second.text
    assert _claims(db_path) == 2


def test_data_029_nothing_ready_is_refused(client, db_path):
    _log_in(client)
    response = _scan(client)
    assert response.status_code == 409
    assert 'data-error-code="NOTHING_TO_CLAIM"' in response.text
    assert "Keep playing to unlock your next box." in response.text
    assert _claims(db_path) == 0


def test_game_075_refused_while_paused(client, db_path):
    _give(db_path, STEP)
    _set_state(db_path, "paused")
    _log_in(client)
    response = _scan(client)
    assert response.status_code == 423
    assert 'data-error-code="PAUSED"' in response.text
    assert _claims(db_path) == 0


def test_game_075_open_while_the_game_is_off(client, db_path):
    _give(db_path, STEP)
    _set_state(db_path, "off")
    _log_in(client)
    assert _scan(client).status_code == 200
    assert _claims(db_path) == 1


def test_arch_026_server_checks_the_code(client, db_path):
    _give(db_path, STEP)
    _log_in(client)
    response = _scan(client, "not a code")
    assert (response.status_code, _claims(db_path)) == (400, 0)


def test_game_112_admins_can_hand_over_boxes_too(client, db_path):
    _give(db_path, STEP)
    _log_in(client, ADMIN)
    assert _scan(client).status_code == 200


def test_game_112_logged_out_is_refused(client, db_path):
    _give(db_path, STEP)
    assert _scan(client).status_code in (204, 303)
    assert _claims(db_path) == 0


def test_game_073_console_has_a_blind_box_choice(client):
    _log_in(client)
    page = client.get("/usher").text
    assert '<option value="box">Game booth: blind box claims</option>' in page
    page = client.get("/usher?booth=box").text
    assert '<option value="box" selected>' in page
    assert 'hx-post="/usher/box-claim"' in page
    assert "Handing out blind boxes." in page


def test_game_077_no_boxes_left_count_on_the_usher_page(client, db_path):
    _give(db_path, STEP)
    _log_in(client)
    page = client.get("/usher?booth=box").text + _scan(client).text
    assert "left" not in page.lower()


def _switch(db_path, sql):
    conn = connect(db_path)
    try:
        conn.execute(sql)
    finally:
        conn.close()


def test_game_076_scan_refused_while_ran_out(client, db_path):
    _give(db_path, STEP)
    _switch(db_path, "UPDATE game_state SET blind_boxes_out = 1")
    _log_in(client)
    response = _scan(client)
    assert response.status_code == 409
    assert 'data-error-code="OUT_OF_STOCK"' in response.text
    assert "All the blind boxes are gone." in response.text
    assert _claims(db_path) == 0


def test_game_078_scan_refused_after_close(client, db_path):
    _give(db_path, STEP)
    _set_state(db_path, "off")
    _switch(
        db_path, "UPDATE game_state SET redemption_closed_at = '2027-03-07T17:00:00Z'"
    )
    _log_in(client)
    response = _scan(client)
    assert response.status_code == 423
    assert 'data-error-code="GAME_OFF"' in response.text
    assert "Blind box collecting has closed." in response.text
    assert _claims(db_path) == 0
