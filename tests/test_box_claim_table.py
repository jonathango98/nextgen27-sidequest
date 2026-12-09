import sqlite3

import pytest

from app.db import connect, migrate
from app.services.staff import create_account

FAKE_PIN_HASH = "not-a-real-hash"  # fake data (ENG-047)


@pytest.fixture
def conn(tmp_path):
    conn = connect(tmp_path / "side-quest.db")
    migrate(conn)
    yield conn
    conn.close()


@pytest.fixture
def player(conn):
    church = conn.execute(
        "INSERT INTO church (name) VALUES ('Example Church A')"
    ).lastrowid
    return conn.execute(
        "INSERT INTO player (public_id, first_name, last_name, church_id, is_under_18, pin_hash)"
        " VALUES ('pub-1', 'Test', 'Player 1', ?, 0, ?)",
        (church, FAKE_PIN_HASH),
    ).lastrowid


@pytest.fixture
def usher(conn):
    return create_account(conn, "test-usher", "example-password-1", "usher")


def _claim(conn, player, number, usher):
    conn.execute(
        "INSERT INTO box_claim (player_id, claim_number, recorded_by) VALUES (?, ?, ?)",
        (player, number, usher),
    )


def test_data_026_same_claim_number_twice_is_refused(conn, player, usher):
    _claim(conn, player, 1, usher)
    with pytest.raises(sqlite3.IntegrityError, match="UNIQUE"):
        _claim(conn, player, 1, usher)
    _claim(conn, player, 2, usher)  # the next box is a new number


def test_data_026_claim_number_starts_at_one(conn, player, usher):
    with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
        _claim(conn, player, 0, usher)


def test_game_073_claim_saves_the_usher_who_handed_it_over(conn, player):
    with pytest.raises(sqlite3.IntegrityError, match="NOT NULL"):
        conn.execute(
            "INSERT INTO box_claim (player_id, claim_number) VALUES (?, 1)", (player,)
        )


def test_game_076_no_stock_column_anywhere(conn):
    # GAME-076, GAME-077: the server never counts how many boxes are left.
    columns = {r["name"] for r in conn.execute("PRAGMA table_info(box_claim)")}
    assert columns == {"id", "player_id", "claim_number", "recorded_by", "created_at"}
