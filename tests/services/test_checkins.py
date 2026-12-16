import threading
from datetime import UTC, datetime

import pytest

from app.config import load_config
from app.db import connect
from app.services import checkins, qr, sessions
from app.services.checkins import ScanRefused
from app.services.game_state import GameNotOn, set_state
from app.services.sessions import Details
from tests.conftest import seed_fake_players

CONFIG = load_config()
CHECKIN = CONFIG["checkin"]  # AI-013: tiers come from game-config.yaml
FAKE_QR_KEY = "test-only-fake-signing-key"  # never a real key (SAFE-030)
FAKE_NOW = 1_800_000_000  # fixed clock, not a game number
FAKE_ADMIN_ID = 7  # fake staff id (ENG-047)
# Enough fake players to reach the second tier, whatever tier_size is.
PLAYERS = tuple(f"testpid{n:02d}" for n in range(1, CHECKIN["tier_size"] + 3))


def _utc(seconds: float) -> str:
    return datetime.fromtimestamp(seconds, UTC).strftime(sessions.UTC_FORMAT)


@pytest.fixture(autouse=True)
def qr_key(monkeypatch):
    monkeypatch.setenv(qr.KEY_ENV, FAKE_QR_KEY)


@pytest.fixture
def db_path(tmp_path):
    return tmp_path / "side-quest.db"


@pytest.fixture
def ids(db_path):
    return seed_fake_players(db_path, *PLAYERS)


@pytest.fixture
def conn(db_path, ids):
    conn = connect(db_path)
    set_state(conn, "on")
    yield conn
    conn.close()


def _session(conn, title="Example Session 1", starts_at=None, minutes=None):
    sessions.add(conn, Details(title, starts_at, minutes), FAKE_ADMIN_ID)
    return next(s for s in sessions.list_all(conn) if s.title == title)


@pytest.fixture
def opened(conn):
    """Example Session 1 with no start time, opened by hand (GAME-027)."""
    session = _session(conn)
    sessions.open_checkin(conn, session.public_id, FAKE_ADMIN_ID, _utc(FAKE_NOW - 60))
    return session


def _code(session, now=FAKE_NOW):
    return qr.payload(qr.SESSION_KIND, session.public_id, now, CONFIG["qr"])


def _check_in(conn, session, player="testpid01", payload=None, now=FAKE_NOW):
    return checkins.check_in(
        conn,
        player_public_id=player,
        payload=_code(session, now) if payload is None else payload,
        now=now,
        config=CONFIG,
    )


def _refused(call) -> ScanRefused:
    with pytest.raises(ScanRefused) as refused:
        call()
    return refused.value


def _score(conn, player_id):
    return conn.execute(
        "SELECT coalesce(sum(amount), 0) FROM point_ledger WHERE player_id = ?",
        (player_id,),
    ).fetchone()[0]


def test_game_022_first_check_in_gets_tier_1_points(conn, opened, ids):
    result = _check_in(conn, opened)
    first = CHECKIN["tier_points"][0]
    assert result == checkins.CheckIn("Example Session 1", 1, first)
    assert _score(conn, ids["testpid01"]) == first
    row = conn.execute("SELECT * FROM check_in").fetchone()
    assert (row["player_id"], row["session_id"], row["scan_order"]) == (
        ids["testpid01"],
        opened.id,
        1,
    )
    ledger = conn.execute("SELECT * FROM point_ledger").fetchone()
    assert (ledger["reason_code"], ledger["source_type"], ledger["source_id"]) == (
        "checkin",
        "session",
        opened.id,
    )


def test_game_025_eleventh_checkin_gets_tier_2(conn, opened, ids):
    size = CHECKIN["tier_size"]
    for public_id in PLAYERS[: size + 1]:
        result = _check_in(conn, opened, public_id)
    # The (tier_size + 1)th saved check-in, the 11th with today's config, starts tier 2.
    assert result.scan_order == size + 1
    assert result.earned == CHECKIN["tier_points"][1]
    assert _score(conn, ids[PLAYERS[size - 1]]) == CHECKIN["tier_points"][0]


@pytest.mark.parametrize("scan_order", [1, 10, 11, 25, 41, 500])
def test_game_022_tier_points_follow_the_config_table(scan_order):
    tiers, size = CHECKIN["tier_points"], CHECKIN["tier_size"]
    expected = tiers[min((scan_order - 1) // size, len(tiers) - 1)]
    assert checkins.tier_points(scan_order, CHECKIN) == expected


def test_game_022_last_tier_applies_after_the_table_runs_out():
    cfg = {"tier_size": 2, "tier_points": [9, 4]}  # made-up table, not the game's
    assert [checkins.tier_points(n, cfg) for n in range(1, 7)] == [9, 9, 4, 4, 4, 4]


def test_game_023_second_check_in_is_refused(conn, opened, ids):
    _check_in(conn, opened)
    refused = _refused(lambda: _check_in(conn, opened))
    assert (refused.status, refused.code, refused.message) == (
        409,
        "ALREADY_DONE",
        "You already checked in to this session.",
    )
    assert _score(conn, ids["testpid01"]) == CHECKIN["tier_points"][0]
    assert conn.execute("SELECT count(*) FROM check_in").fetchone()[0] == 1


def test_game_023_another_session_still_counts(conn, opened, ids):
    other = _session(conn, "Example Session 2")
    sessions.open_checkin(conn, other.public_id, FAKE_ADMIN_ID, _utc(FAKE_NOW - 60))
    _check_in(conn, opened)
    assert _check_in(conn, other).scan_order == 1  # each session counts from 1
    assert _score(conn, ids["testpid01"]) == 2 * CHECKIN["tier_points"][0]


def test_game_020_old_photo_of_the_code_is_refused(conn, opened, ids):
    steps = CONFIG["qr"]["accepted_previous_steps"] + 1
    old = FAKE_NOW - CONFIG["qr"]["rotation_seconds"] * steps
    refused = _refused(lambda: _check_in(conn, opened, payload=_code(opened, old)))
    assert (refused.status, refused.code) == (410, "CODE_EXPIRED")
    assert _score(conn, ids["testpid01"]) == 0


@pytest.mark.parametrize(
    "payload", ["not a code", "SQ1.S.nosuchsession.123456", "SQ1.X.abc.123456"]
)
def test_arch_026_bad_session_codes_save_nothing(conn, opened, payload):
    refused = _refused(lambda: _check_in(conn, opened, payload=payload))
    assert refused.code in ("NOT_A_CODE", "CODE_EXPIRED")
    assert conn.execute("SELECT count(*) FROM check_in").fetchone()[0] == 0


def test_arch_026_a_my_code_is_not_a_check_in(conn, opened):
    my_code = qr.payload(qr.PLAYER_KIND, "testpid02", FAKE_NOW, CONFIG["qr"])
    assert _refused(lambda: _check_in(conn, opened, payload=my_code)).code == (
        "NOT_A_CODE"
    )


def test_arch_026_unknown_session_is_not_found(conn, opened):
    ghost = sessions.Session(0, "nosuchsession", "", None, None, None, None, None)
    assert _refused(lambda: _check_in(conn, opened, payload=_code(ghost))).status == 404


@pytest.mark.parametrize(
    "case", ["not opened", "scheduled", "past start", "closed by hand", "ended"]
)
def test_game_024_check_in_refused_unless_open(conn, ids, case):
    minutes = 15  # made-up check-in minutes for this test
    if case == "not opened":
        session = _session(conn)
    elif case == "scheduled":
        session = _session(conn, starts_at=_utc(FAKE_NOW + 3600), minutes=minutes)
    elif case == "past start":
        session = _session(conn, starts_at=_utc(FAKE_NOW - 60), minutes=minutes)
    else:
        session = _session(conn)
        sessions.open_checkin(
            conn, session.public_id, FAKE_ADMIN_ID, _utc(FAKE_NOW - 120)
        )
        if case == "closed by hand":
            sessions.close_checkin(
                conn, session.public_id, FAKE_ADMIN_ID, _utc(FAKE_NOW - 60)
            )
        else:
            sessions.end(conn, session.public_id, FAKE_ADMIN_ID)
            set_state(conn, "on")
    refused = _refused(lambda: _check_in(conn, session))
    assert (refused.status, refused.code) == (409, "CHECKIN_CLOSED")
    assert _score(conn, ids["testpid01"]) == 0


def test_game_021_open_on_its_own_before_the_start(conn, ids):
    session = _session(conn, starts_at=_utc(FAKE_NOW + 60), minutes=15)
    assert _check_in(conn, session).scan_order == 1


@pytest.mark.parametrize(("state", "code"), [("paused", "PAUSED"), ("off", "GAME_OFF")])
def test_game_102_check_in_refused_unless_game_is_on(conn, opened, ids, state, code):
    set_state(conn, state)
    with pytest.raises(GameNotOn) as refused:
        _check_in(conn, opened)
    assert refused.value.error_code == code
    assert conn.execute("SELECT count(*) FROM check_in").fetchone()[0] == 0
    assert _score(conn, ids["testpid01"]) == 0


def test_game_025_phones_at_once_get_clean_scan_orders(db_path, conn, opened):
    results, errors = [], []

    def scan(public_id):
        own = connect(db_path)
        try:
            results.append(_check_in(own, opened, public_id).scan_order)
        except Exception as error:  # noqa: BLE001 - reported below
            errors.append(error)
        finally:
            own.close()

    threads = [threading.Thread(target=scan, args=(p,)) for p in PLAYERS[:6]]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert errors == []
    assert sorted(results) == [1, 2, 3, 4, 5, 6]


def test_game_024_check_in_refused_after_the_hall_link_close_time(conn, opened, ids):
    # DEC-088: the hall link's close time closes check-in. One second before, it still counts.
    sessions.make_hall_link(
        conn, opened.public_id, _utc(FAKE_NOW + 60), FAKE_ADMIN_ID, _utc(FAKE_NOW)
    )
    assert _check_in(conn, opened, now=FAKE_NOW + 59).scan_order == 1
    refused = _refused(lambda: _check_in(conn, opened, "testpid02", now=FAKE_NOW + 60))
    assert (refused.status, refused.code) == (409, "CHECKIN_CLOSED")
    assert _score(conn, ids["testpid02"]) == 0
