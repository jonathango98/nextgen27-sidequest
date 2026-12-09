"""Handing over blind boxes (GAME-073, GAME-074, GAME-075, DATA-026, DATA-029).

Every number is built from game-config.yaml, never hardcoded (AI-013).
"""

import threading

import pytest

from app.config import load_config
from app.db import connect
from app.services import blind_boxes, points
from app.services.blind_boxes import ClaimRefused, claim_box, claimed_count
from app.services.game_state import GameNotOn, set_state
from app.services.staff import create_account
from tests.conftest import seed_fake_players

CFG = load_config()
BOX = CFG["blind_box"]
STEP = BOX["milestone_points"]
MAX = BOX["max_per_player"]
PLAYER = "testpid01"  # fake data (ENG-047)


@pytest.fixture
def db_path(tmp_path):
    return tmp_path / "side-quest.db"


@pytest.fixture
def ids(db_path):
    return seed_fake_players(db_path, PLAYER)


@pytest.fixture
def conn(db_path, ids):
    conn = connect(db_path)
    yield conn
    conn.close()


@pytest.fixture
def usher(conn):
    return create_account(conn, "test-usher", "example-password-1", "usher")


def _give(conn, ids, amount, source_id=1):
    points.award(
        conn,
        player_id=ids[PLAYER],
        reason_code="test_award",
        amount=amount,
        source_type="test",
        source_id=source_id,
    )


def _claim(conn, usher, public_id=PLAYER, role="usher"):
    return claim_box(
        conn, public_id=public_id, staff_id=usher, staff_role=role, cfg=BOX
    )


def _refused(call) -> ClaimRefused:
    with pytest.raises(ClaimRefused) as refused:
        call()
    return refused.value


def test_game_073_usher_hands_over_the_first_box(conn, ids, usher):
    _give(conn, ids, STEP)
    claim = _claim(conn, usher)
    assert (claim.number, claim.ready) == (1, 0)
    assert claimed_count(conn, PLAYER) == 1
    row = conn.execute("SELECT * FROM box_claim").fetchone()
    assert (row["player_id"], row["claim_number"], row["recorded_by"]) == (
        ids[PLAYER],
        1,
        usher,
    )
    audit = conn.execute(
        "SELECT * FROM audit_log WHERE action = 'box_claim'"
    ).fetchone()
    assert (audit["actor_type"], audit["actor_id"], audit["target_id"]) == (
        "usher",
        usher,
        row["id"],
    )


def test_game_074_each_scan_hands_over_the_next_box(conn, ids, usher):
    _give(conn, ids, MAX * STEP)
    claims = [_claim(conn, usher) for _ in range(MAX)]
    assert [c.number for c in claims] == list(range(1, MAX + 1))
    assert [c.ready for c in claims] == list(range(MAX - 1, -1, -1))


def test_data_029_no_box_ready_is_refused(conn, ids, usher):
    _give(conn, ids, STEP - 1)
    refused = _refused(lambda: _claim(conn, usher))
    assert (refused.status, refused.code) == (409, "NOTHING_TO_CLAIM")
    assert claimed_count(conn, PLAYER) == 0


def test_data_029_more_than_earned_is_refused(conn, ids, usher):
    _give(conn, ids, STEP)
    _claim(conn, usher)
    assert _refused(lambda: _claim(conn, usher)).code == "NOTHING_TO_CLAIM"
    assert claimed_count(conn, PLAYER) == 1


def test_data_029_never_more_than_the_max(conn, ids, usher):
    _give(conn, ids, (MAX + 2) * STEP)
    for _ in range(MAX):
        _claim(conn, usher)
    assert _refused(lambda: _claim(conn, usher)).code == "NOTHING_TO_CLAIM"
    assert claimed_count(conn, PLAYER) == MAX


def test_game_074_worked_example_e11_revocation_after_claim(conn, ids, usher):
    # A box handed over stays handed over. After a revocation, nothing new is ready.
    _give(conn, ids, STEP)
    _claim(conn, usher)
    conn.execute(
        "INSERT INTO point_ledger (player_id, amount, reason_code, note, created_by)"
        " VALUES (?, ?, 'manual_revoke', 'Example reason', ?)",
        (ids[PLAYER], -STEP, usher),
    )
    assert _refused(lambda: _claim(conn, usher)).code == "NOTHING_TO_CLAIM"
    assert claimed_count(conn, PLAYER) == 1


def test_game_075_claim_refused_while_paused(conn, ids, usher):
    _give(conn, ids, STEP)
    set_state(conn, "paused")
    with pytest.raises(GameNotOn) as refused:
        _claim(conn, usher)
    assert refused.value.error_code == "PAUSED"
    assert claimed_count(conn, PLAYER) == 0


def test_game_075_claims_stay_open_while_the_game_is_off(conn, ids, usher):
    # GAME-078: on Sunday the game is off, but claims work until redemption closes.
    _give(conn, ids, STEP)
    set_state(conn, "off")
    assert _claim(conn, usher).number == 1


def test_game_073_unknown_player_is_refused(conn, usher):
    assert _refused(lambda: _claim(conn, usher, public_id="nobody")).status == 404


def test_game_112_admin_claim_is_audited_as_admin(conn, ids):
    admin = create_account(conn, "test-admin", "example-password-2", "admin")
    _give(conn, ids, STEP)
    _claim(conn, admin, role="admin")
    audit = conn.execute("SELECT actor_type FROM audit_log WHERE action = 'box_claim'")
    assert audit.fetchone()["actor_type"] == "admin"


def test_data_026_two_ushers_at_once_hand_over_one_box(db_path, conn, ids, usher):
    _give(conn, ids, STEP)
    other = create_account(conn, "test-usher-2", "example-password-3", "usher")
    results = []

    def scan(staff_id):
        own = connect(db_path)
        try:
            results.append(_claim(own, staff_id).number)
        except ClaimRefused as refused:
            results.append(refused.code)
        finally:
            own.close()

    threads = [threading.Thread(target=scan, args=(s,)) for s in (usher, other)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(results, key=str) == [1, "NOTHING_TO_CLAIM"]
    assert claimed_count(conn, PLAYER) == 1


def test_game_077_claim_says_nothing_about_stock():
    # The result is this player's own boxes, never a "boxes left" count.
    assert set(blind_boxes.Claim.__dataclass_fields__) == {"number", "ready"}
