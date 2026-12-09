"""POST /scan with a hall check-in code (GAME-020, GAME-022, GAME-023, GAME-025)."""

import re
from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient

from app.auth import csrf
from app.auth.current import CurrentPlayer, get_current_player
from app.config import load_config
from app.db import connect
from app.main import create_app
from app.routes.player import scan
from app.services import qr, sessions
from app.services.game_state import set_state
from app.services.sessions import Details
from tests.conftest import seed_fake_players

FAKE_KEY = "test-only-fake-signing-key"  # never a real key (SAFE-030)
FAKE_NOW = 1_800_000_000.0  # fixed clock, not a game number
FAKE_ADMIN_ID = 7  # fake staff id (ENG-047)
PLAYER = "testpid01"  # Test Player 1, fake data (ENG-047)
CONFIG = load_config()
TIERS = CONFIG["checkin"]["tier_points"]  # AI-013


def _utc(seconds: float) -> str:
    return datetime.fromtimestamp(seconds, UTC).strftime(sessions.UTC_FORMAT)


@pytest.fixture
def db(monkeypatch, tmp_path):
    monkeypatch.setenv(qr.KEY_ENV, FAKE_KEY)
    app = create_app()
    app.state.db_path = tmp_path / "checkin.db"
    seed_fake_players(app.state.db_path, PLAYER, "testpid02")
    conn = connect(app.state.db_path)
    set_state(conn, "on")
    sessions.add(conn, Details("Example Session 1", None, None), FAKE_ADMIN_ID)
    session = sessions.list_all(conn)[-1]
    sessions.open_checkin(conn, session.public_id, FAKE_ADMIN_ID, _utc(FAKE_NOW - 60))
    conn.close()
    app.dependency_overrides[get_current_player] = lambda: CurrentPlayer(PLAYER, 0)
    app.dependency_overrides[scan.current_time] = lambda: FAKE_NOW
    c = TestClient(app, base_url="https://testserver")
    c.get("/scan")  # sets the CSRF cookie
    return c, session


def _post(c, payload, token=True):
    data = {"payload": payload}
    if token:
        data["csrf_token"] = c.cookies.get(csrf.COOKIE)
    return c.post("/scan", data=data, headers={"HX-Request": "true"})


def _hall_code(session, now=FAKE_NOW):
    return qr.payload(qr.SESSION_KIND, session.public_id, now, CONFIG["qr"])


def _score(c, public_id=PLAYER):
    conn = connect(c.app.state.db_path)
    try:
        return conn.execute(
            "SELECT coalesce(sum(l.amount), 0) FROM point_ledger l"
            " JOIN player p ON p.id = l.player_id WHERE p.public_id = ?",
            (public_id,),
        ).fetchone()[0]
    finally:
        conn.close()


def test_game_020_scanning_the_hall_code_checks_in(db):
    c, session = db
    response = _post(c, _hall_code(session))
    assert response.status_code == 200
    assert (
        f"Checked in to Example Session 1! You earned {TIERS[0]} points."
        in response.text
    )
    assert _score(c) == TIERS[0]


def test_game_023_scanning_again_gives_no_new_points(db):
    c, session = db
    _post(c, _hall_code(session))
    response = _post(c, _hall_code(session))
    assert response.status_code == 409
    assert 'data-error-code="ALREADY_DONE"' in response.text
    assert "You already checked in to this session." in response.text
    assert _score(c) == TIERS[0]


def test_game_020_old_photo_of_the_hall_code_is_refused(db):
    c, session = db
    old = FAKE_NOW - 10 * CONFIG["qr"]["rotation_seconds"]
    response = _post(c, _hall_code(session, old))
    assert response.status_code == 410
    assert 'data-error-code="CODE_EXPIRED"' in response.text
    assert _score(c) == 0


def test_game_024_scan_after_check_in_closes_is_refused(db):
    c, session = db
    conn = connect(c.app.state.db_path)
    sessions.close_checkin(conn, session.public_id, FAKE_ADMIN_ID, _utc(FAKE_NOW - 1))
    conn.close()
    response = _post(c, _hall_code(session))
    assert response.status_code == 409
    assert 'data-error-code="CHECKIN_CLOSED"' in response.text
    assert _score(c) == 0


@pytest.mark.parametrize(("state", "code"), [("paused", "PAUSED"), ("off", "GAME_OFF")])
def test_api_020_check_in_while_game_not_on_is_423(db, state, code):
    c, session = db
    conn = connect(c.app.state.db_path)
    set_state(conn, state)
    conn.close()
    response = _post(c, _hall_code(session))
    assert response.status_code == 423
    assert f'data-error-code="{code}"' in response.text
    assert _score(c) == 0


def test_arch_038_check_in_needs_csrf_token(db):
    c, session = db
    response = _post(c, _hall_code(session), token=False)
    assert response.status_code == 400
    assert _score(c) == 0


def test_game_017_my_code_scans_still_open_the_icebreaker(db):
    c, _ = db
    friend = qr.payload(qr.PLAYER_KIND, "testpid02", FAKE_NOW, CONFIG["qr"])
    response = _post(c, friend)
    assert response.status_code == 204
    assert re.fullmatch(r"/connections/\d+", response.headers["hx-redirect"])


def test_game_023_quests_count_check_ins(db):
    c, session = db
    progress = re.compile(r"Session check-in.*?quest-progress\">([^<]+)<", re.DOTALL)
    assert progress.search(c.get("/quests").text).group(1) == "0 done"
    _post(c, _hall_code(session))
    assert progress.search(c.get("/quests").text).group(1) == "1 done"
