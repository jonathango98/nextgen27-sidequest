import re
from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient

from app.auth import hall_link, screen_key, session
from app.config import load_config
from app.db import connect
from app.main import create_app
from app.routes.screen import checkin
from app.services import qr, sessions
from app.services.game_state import set_state
from app.services.sessions import Details

# Fake data only (ENG-047, SAFE-030).
FAKE_SESSION_KEY = "test-only-fake-session-key"
FAKE_QR_KEY = "test-only-fake-signing-key"
FAKE_SCREEN_KEY = "test-only-screen-key"
FAKE_ADMIN_ID = 7
FAKE_NOW = 1_800_000_000  # fixed clock, not a game number
QR = load_config()["qr"]  # AI-013


def _utc(seconds: float) -> str:
    return datetime.fromtimestamp(seconds, UTC).strftime(sessions.UTC_FORMAT)


@pytest.fixture
def db_path(tmp_path):
    return tmp_path / "hall-checkin.db"


@pytest.fixture
def clock():
    return {"now": FAKE_NOW}


@pytest.fixture
def client(monkeypatch, db_path, clock):
    monkeypatch.setenv("SQ_DB_PATH", str(db_path))
    monkeypatch.setenv(session.KEY_ENV, FAKE_SESSION_KEY)
    monkeypatch.setenv(qr.KEY_ENV, FAKE_QR_KEY)
    monkeypatch.setenv(screen_key.KEY_ENV, FAKE_SCREEN_KEY)
    app = create_app()
    app.dependency_overrides[checkin.current_time] = lambda: clock["now"]
    with TestClient(app, base_url="https://testserver", follow_redirects=False) as c:
        yield c


def _conn(db_path):
    return connect(db_path)


def _session(db_path, *, opened=True, closes_in=600, state="on", starts_at=None):
    """Example Session 1, opened by hand, with a hall link closing `closes_in` seconds from now."""
    conn = _conn(db_path)
    try:
        set_state(conn, "on")
        minutes = 15 if starts_at else None
        sessions.add(
            conn, Details("Example Session 1", starts_at, minutes), FAKE_ADMIN_ID
        )
        s = sessions.list_all(conn)[-1]
        if opened and starts_at is None:
            sessions.open_checkin(conn, s.public_id, FAKE_ADMIN_ID, _utc(FAKE_NOW - 60))
        sessions.make_hall_link(
            conn,
            s.public_id,
            _utc(FAKE_NOW + closes_in),
            FAKE_ADMIN_ID,
            _utc(FAKE_NOW - 30),
        )
        set_state(conn, state)
        return sessions.find(conn, s.public_id)
    finally:
        conn.close()


def _get(client, s, token=None, **headers):
    t = hall_link.token(s) if token is None else token
    return client.get(
        f"/screen/checkin/{s.public_id}", params={hall_link.PARAM: t}, headers=headers
    )


def _view(html):
    return re.search(r'data-hall="([a-z]+)"', html).group(1)


def test_game_028_hall_page_shows_the_code_and_countdown(client, db_path):
    s = _session(db_path)
    response = _get(client, s)
    assert response.status_code == 200
    assert _view(response.text) == "open"
    assert 'class="hall-qr"><svg' in response.text
    assert "Example Session 1" in response.text
    assert 'data-seconds="600"' in response.text
    assert ">10:00</p>" in response.text
    assert "hall-countdown.js" in response.text


def test_game_020_hall_code_is_the_sessions_rotating_code(client, db_path, monkeypatch):
    # The page draws the SQ1 session payload for this moment (ARCH-020), so it changes each window.
    s = _session(db_path)
    drawn = []
    monkeypatch.setattr(checkin, "_qr_svg", lambda payload: drawn.append(payload) or "")
    _get(client, s)
    assert drawn == [qr.payload(qr.SESSION_KIND, s.public_id, FAKE_NOW, QR)]
    assert qr.verify(
        qr.SESSION_KIND, s.public_id, drawn[0].split(".")[-1], FAKE_NOW, QR
    )


def test_api_030_hall_page_asks_again_when_the_code_changes(client, db_path):
    s = _session(db_path)
    html = _get(client, s).text
    wait = qr.seconds_left(FAKE_NOW, QR)
    assert f'hx-get="{hall_link.path(s)}"' in html
    assert f"load delay:{wait}s" in html


def test_game_024_hall_page_asks_again_right_at_the_close(client, db_path):
    s = _session(db_path, closes_in=5)
    assert "load delay:5s" in _get(client, s).text


def test_api_002_htmx_gets_only_the_view(client, db_path):
    s = _session(db_path)
    response = _get(client, s, **{"HX-Request": "true"})
    assert response.status_code == 200
    assert "<html" not in response.text
    assert 'id="hall-checkin"' in response.text


def test_game_024_hall_page_says_closed_after_the_close_time(client, db_path, clock):
    s = _session(db_path, closes_in=60)
    clock["now"] = FAKE_NOW + 60
    html = _get(client, s).text
    assert _view(html) == "closed"
    assert "Check-in is closed." in html
    assert "<svg" not in html


def test_game_027_hall_page_says_opens_soon_until_check_in_opens(client, db_path):
    # DEC-088 (3a): the link never opens check-in, so no code yet.
    s = _session(db_path, opened=False)
    html = _get(client, s).text
    assert _view(html) == "soon"
    assert "Check-in opens soon." in html
    assert "<svg" not in html


def test_game_021_timed_session_page_asks_again_when_check_in_opens(client, db_path):
    # Starts in 20 minutes, check-in opens 15 before, so in 5 minutes. The link closes at the start.
    s = _session(db_path, starts_at=_utc(FAKE_NOW + 1200), closes_in=1200)
    html = _get(client, s).text
    assert _view(html) == "soon"
    assert f"load delay:{min(QR['rotation_seconds'], 300)}s" in html


@pytest.mark.parametrize(
    ("state", "note"),
    [("paused", "The game is paused."), ("off", "Side Quest is offline.")],
)
def test_game_102_hall_page_shows_no_code_unless_the_game_is_on(
    client, db_path, state, note
):
    # DEC-068, DEC-088: scans are refused then, so no code shows.
    s = _session(db_path, state=state)
    html = _get(client, s).text
    assert _view(html) == state
    assert note in html
    assert "<svg" not in html


@pytest.mark.parametrize("token", ["", "0" * 32, "wrong"])
def test_arch_037_wrong_or_missing_token_is_not_found(client, db_path, token):
    s = _session(db_path)
    response = _get(client, s, token=token)
    assert response.status_code == 404
    assert "hall-qr" not in response.text


def test_game_028_main_screen_key_does_not_open_the_hall_page(client, db_path):
    s = _session(db_path)
    response = client.get(
        f"/screen/checkin/{s.public_id}", params={screen_key.PARAM: FAKE_SCREEN_KEY}
    )
    assert response.status_code == 404


def test_game_028_old_link_stops_working_after_a_new_close_time(client, db_path):
    s = _session(db_path)
    old = hall_link.token(s)
    conn = _conn(db_path)
    try:
        sessions.make_hall_link(
            conn, s.public_id, _utc(FAKE_NOW + 900), FAKE_ADMIN_ID, _utc(FAKE_NOW)
        )
    finally:
        conn.close()
    assert _get(client, s, token=old).status_code == 404


def test_arch_037_unknown_session_is_not_found(client):
    response = client.get(
        "/screen/checkin/nosuchsession", params={hall_link.PARAM: "x"}
    )
    assert response.status_code == 404


def test_arch_037_hall_page_keeps_its_link_private(client, db_path):
    response = _get(client, _session(db_path))
    assert response.headers["Referrer-Policy"] == "no-referrer"
    assert response.headers["X-Robots-Tag"] == "noindex"
    assert response.headers["Cache-Control"] == "no-store"


@pytest.mark.parametrize(
    ("seconds", "label"),
    [(0, "0:00"), (5, "0:05"), (600, "10:00"), (3599, "59:59"), (3725, "1:02:05")],
)
def test_game_028_countdown_label(seconds, label):
    assert checkin.countdown_label(seconds) == label
