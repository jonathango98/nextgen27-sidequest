"""Wrapped unlock and cards (WRAP-002, WRAP-010)."""

import threading

import pytest

from app.db import connect
from app.services import wrapped
from app.services.game_state import set_state
from tests.conftest import seed_fake_players

FAKE_ADMIN_ID = 7  # fake staff id (ENG-047)


@pytest.fixture
def db_path(tmp_path):
    path = tmp_path / "side-quest.db"
    seed_fake_players(path, "testpid01")
    return path


@pytest.fixture
def conn(db_path):
    conn = connect(db_path)
    yield conn
    conn.close()


def _audit_rows(conn):
    return conn.execute(
        "SELECT actor_type, actor_id, action, target_type, target_id FROM audit_log"
        " WHERE action = ?",
        (wrapped.AUDIT_ACTION,),
    ).fetchall()


def test_wrap_002_wrapped_starts_locked(conn):
    assert wrapped.is_unlocked(conn) is False


def test_wrap_002_unlock_saves_the_switch_and_one_audit_row(conn):
    assert wrapped.unlock(conn, FAKE_ADMIN_ID) is True
    assert wrapped.is_unlocked(conn) is True
    rows = _audit_rows(conn)
    assert [tuple(r) for r in rows] == [
        ("admin", FAKE_ADMIN_ID, "wrapped_unlock", "game_state", 1)
    ]
    row = conn.execute("SELECT updated_by FROM game_state").fetchone()
    assert row["updated_by"] == FAKE_ADMIN_ID


def test_wrap_002_second_unlock_saves_nothing(conn):
    wrapped.unlock(conn, FAKE_ADMIN_ID)
    assert wrapped.unlock(conn, FAKE_ADMIN_ID + 1) is False
    assert len(_audit_rows(conn)) == 1


def test_wrap_002_unlock_leaves_the_game_state_alone(conn):
    # Sunday: the game is off and stays off (GAME-104, GAME-108).
    set_state(conn, "off")
    wrapped.unlock(conn, FAKE_ADMIN_ID)
    assert conn.execute("SELECT state FROM game_state").fetchone()[0] == "off"


def test_arch_013_two_admins_at_once_unlock_once(db_path, conn):
    results = []

    def press(admin_id):
        own = connect(db_path)
        try:
            results.append(wrapped.unlock(own, admin_id))
        finally:
            own.close()

    threads = [threading.Thread(target=press, args=(n,)) for n in (7, 8, 9)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(results) == [False, False, True]
    assert len(_audit_rows(conn)) == 1


def test_wrap_010_six_cards_in_order_starting_with_welcome():
    cards = wrapped.cards("Test")
    assert [c.title for c in cards] == [
        "NextGen 2027 Wrapped",
        "People you met",
        "Your collection",
        "Your journal",
        "Your play style",
        "Together we made",
    ]
    assert cards[0].lines == (
        "Hi, Test.",
        "Here's how your weekend at NextGen went.",
    )
