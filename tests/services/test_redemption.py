"""Close redemption and Blind boxes ran out (GAME-076, GAME-078, GAME-108, DATA-029, DEC-078).

Every number is built from game-config.yaml, never hardcoded (AI-013).
"""

import sqlite3

import pytest

from app.config import load_config
from app.db import connect
from app.services import blind_boxes, points
from app.services.blind_boxes import ClaimRefused, claim_box, claimed_count
from app.services.game_state import GameNotOn, set_state
from app.services.staff import create_account
from tests.conftest import seed_fake_players

BOX = load_config()["blind_box"]
STEP = BOX["milestone_points"]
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
def admin(conn):
    return create_account(conn, "test-admin", "example-password-1", "admin")


@pytest.fixture
def usher(conn):
    return create_account(conn, "test-usher", "example-password-2", "usher")


@pytest.fixture
def earned_box(conn, ids):
    points.award(
        conn,
        player_id=ids[PLAYER],
        reason_code="test_award",
        amount=STEP,
        source_type="test",
        source_id=1,
    )


def _claim(conn, usher):
    return claim_box(
        conn, public_id=PLAYER, staff_id=usher, staff_role="usher", cfg=BOX
    )


def _refused(call) -> ClaimRefused:
    with pytest.raises(ClaimRefused) as refused:
        call()
    return refused.value


def _actions(conn):
    return [
        r["action"] for r in conn.execute("SELECT action FROM audit_log ORDER BY id")
    ]


def test_dec_078_switches_start_open_and_in_stock(conn):
    status = blind_boxes.redemption(conn)
    assert (status.closed, status.out) == (False, False)


def test_dec_078_blind_boxes_out_is_zero_or_one(conn):
    with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
        conn.execute("UPDATE game_state SET blind_boxes_out = 2")


# GAME-078: Close redemption


def test_game_078_claims_work_while_off_until_redemption_closes(
    conn, usher, earned_box
):
    set_state(conn, "off")
    assert _claim(conn, usher).number == 1


def test_game_078_close_refuses_claims_with_game_off(conn, admin, usher, earned_box):
    set_state(conn, "off")
    assert blind_boxes.close_redemption(conn, admin)
    refused = _refused(lambda: _claim(conn, usher))
    assert (refused.status, refused.code) == (423, "GAME_OFF")
    assert refused.message == "Blind box collecting has closed."
    assert claimed_count(conn, PLAYER) == 0


def test_game_078_closed_stays_closed_even_if_the_game_starts_again(
    conn, admin, usher, earned_box
):
    blind_boxes.close_redemption(conn, admin)
    set_state(conn, "on")
    assert _refused(lambda: _claim(conn, usher)).code == "GAME_OFF"


def test_game_078_close_is_one_way_and_audited_once(conn, admin):
    assert blind_boxes.close_redemption(conn, admin)
    first = blind_boxes.redemption(conn).closed_at
    assert not blind_boxes.close_redemption(conn, admin)
    assert blind_boxes.redemption(conn).closed_at == first
    assert _actions(conn) == ["redemption_close"]


def test_game_108_points_still_refused_while_off(conn, ids):
    # GAME-078 opens claims only. Nothing earns points while the game is off.
    set_state(conn, "off")
    with pytest.raises(GameNotOn) as refused:
        points.award(
            conn,
            player_id=ids[PLAYER],
            reason_code="test_award",
            amount=STEP,
            source_type="test",
            source_id=2,
        )
    assert refused.value.error_code == "GAME_OFF"


def test_game_075_pause_is_checked_before_close(conn, admin, usher, earned_box):
    blind_boxes.close_redemption(conn, admin)
    set_state(conn, "paused")
    with pytest.raises(GameNotOn):
        _claim(conn, usher)


# GAME-076: Blind boxes ran out, Back in stock


def test_game_076_ran_out_refuses_claims_with_out_of_stock(
    conn, admin, usher, earned_box
):
    assert blind_boxes.set_out(conn, True, admin)
    refused = _refused(lambda: _claim(conn, usher))
    assert (refused.status, refused.code) == (409, "OUT_OF_STOCK")
    assert refused.message == "All the blind boxes are gone."
    assert claimed_count(conn, PLAYER) == 0


def test_game_076_back_in_stock_lets_claims_work_again(conn, admin, usher, earned_box):
    blind_boxes.set_out(conn, True, admin)
    assert blind_boxes.set_out(conn, False, admin)
    assert _claim(conn, usher).number == 1


def test_dec_078_each_press_writes_one_audit_row(conn, admin):
    blind_boxes.set_out(conn, True, admin)
    assert not blind_boxes.set_out(conn, True, admin)  # already out: nothing written
    blind_boxes.set_out(conn, False, admin)
    assert _actions(conn) == ["blind_boxes_out", "blind_boxes_back"]
    row = conn.execute(
        "SELECT actor_type, actor_id, target_type FROM audit_log"
    ).fetchone()
    assert tuple(row) == ("admin", admin, "game_state")


def test_game_077_switches_hold_no_stock_count():
    assert set(blind_boxes.Redemption.__dataclass_fields__) == {"closed_at", "out"}
