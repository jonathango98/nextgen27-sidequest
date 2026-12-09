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


@pytest.fixture
def booth(conn):
    return conn.execute("INSERT INTO booth (name) VALUES ('Example Booth A')").lastrowid


def _visit(conn, player, booth, usher):
    return conn.execute(
        "INSERT INTO booth_visit (player_id, booth_id, recorded_by) VALUES (?, ?, ?)",
        (player, booth, usher),
    ).lastrowid


def _claim(conn, item_id, player, usher):
    conn.execute(
        "UPDATE hidden_item SET claimed_by = ?, recorded_by = ?,"
        " claimed_at = strftime('%Y-%m-%dT%H:%M:%SZ', 'now') WHERE id = ?",
        (player, usher, item_id),
    )


def test_data_024_booth_visit_is_once_per_booth(conn, player, booth, usher):
    _visit(conn, player, booth, usher)
    with pytest.raises(sqlite3.IntegrityError, match="UNIQUE"):
        _visit(conn, player, booth, usher)


def test_data_024_another_booth_still_counts(conn, player, booth, usher):
    other = conn.execute(
        "INSERT INTO booth (name) VALUES ('Example Booth B')"
    ).lastrowid
    _visit(conn, player, booth, usher)
    _visit(conn, player, other, usher)
    assert conn.execute("SELECT count(*) FROM booth_visit").fetchone()[0] == 2


def test_game_041_booth_names_ignore_case(conn, booth):
    with pytest.raises(sqlite3.IntegrityError, match="UNIQUE"):
        conn.execute("INSERT INTO booth (name) VALUES ('example booth a')")


def test_game_041_booth_name_cannot_be_blank(conn):
    with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
        conn.execute("INSERT INTO booth (name) VALUES ('   ')")


def test_data_025_item_number_is_unique(conn):
    conn.execute("INSERT INTO hidden_item (item_number) VALUES (1)")
    with pytest.raises(sqlite3.IntegrityError, match="UNIQUE"):
        conn.execute("INSERT INTO hidden_item (item_number) VALUES (1)")


def test_data_025_item_number_is_positive(conn):
    with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
        conn.execute("INSERT INTO hidden_item (item_number) VALUES (0)")


def test_data_025_claim_saves_who_when_and_which_usher_together(conn, player):
    item = conn.execute("INSERT INTO hidden_item (item_number) VALUES (1)").lastrowid
    with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
        conn.execute(
            "UPDATE hidden_item SET claimed_by = ? WHERE id = ?", (player, item)
        )


def test_data_025_claimed_item_never_changes(conn, player, usher):
    item = conn.execute("INSERT INTO hidden_item (item_number) VALUES (1)").lastrowid
    _claim(conn, item, player, usher)
    other = conn.execute(
        "INSERT INTO player (public_id, first_name, last_name, church_id, is_under_18, pin_hash)"
        " VALUES ('pub-2', 'Test', 'Player 2', 1, 0, ?)",
        (FAKE_PIN_HASH,),
    ).lastrowid
    with pytest.raises(sqlite3.IntegrityError, match="already claimed"):
        _claim(conn, item, other, usher)
    with pytest.raises(sqlite3.IntegrityError, match="already claimed"):
        conn.execute("UPDATE hidden_item SET item_number = 2 WHERE id = ?", (item,))
    row = conn.execute("SELECT claimed_by FROM hidden_item").fetchone()
    assert row["claimed_by"] == player


def test_safe_010_hidden_item_has_no_place_for_a_location(conn):
    columns = {r["name"] for r in conn.execute("PRAGMA table_info(hidden_item)")}
    assert columns == {
        "id",
        "item_number",
        "claimed_by",
        "claimed_at",
        "recorded_by",
        "created_at",
    }
