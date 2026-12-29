"""Wrapped unlock and cards (WRAP-002, WRAP-010 to WRAP-017, WRAP-030, WRAP-031)."""

import itertools
import sqlite3
import threading

import pytest

from app.config import load_config
from app.db import connect
from app.services import leaderboards, recap, wrapped
from app.services.game_state import set_state
from tests.conftest import seed_fake_players

CONFIG = load_config()
FAKE_ADMIN_ID = 7  # fake staff id (ENG-047)
# Fake players (ENG-047): 01 and 02 in Example Church A, 03 and 04 in Example Church B.
PLAYERS = ("testpid01", "testpid02", "testpid03", "testpid04")
SECRET_WORDS = "Example private takeaway words that must never show"
_source_ids = itertools.count(1000)


@pytest.fixture
def db_path(tmp_path):
    path = tmp_path / "side-quest.db"
    seed_fake_players(path, *PLAYERS)
    conn = connect(path)
    conn.execute("INSERT INTO church (name) VALUES ('Example Church B')")
    conn.execute(
        "UPDATE player SET church_id = (SELECT id FROM church WHERE name = 'Example Church B')"
        " WHERE public_id IN ('testpid03', 'testpid04')"
    )
    conn.close()
    return path


@pytest.fixture
def ids(conn):
    return {
        r["public_id"]: r["id"]
        for r in conn.execute("SELECT id, public_id FROM player").fetchall()
    }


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


def _meet(conn, ids, a, b):
    low, high = sorted((ids[a], ids[b]))
    churches = conn.execute(
        "SELECT count(DISTINCT church_id) FROM player WHERE id IN (?, ?)", (low, high)
    ).fetchone()[0]
    conn.execute(
        "INSERT INTO connection (player_low_id, player_high_id, scanner_id, is_same_church)"
        " VALUES (?, ?, ?, ?)",
        (low, high, ids[a], int(churches == 1)),
    )


def _earn(conn, player_id, reason, amount, manual=False):
    # Test rows straight into the ledger. Amounts are made up, not game numbers.
    if manual:
        conn.execute(
            "INSERT INTO point_ledger (player_id, amount, reason_code, note, created_by)"
            " VALUES (?, ?, ?, 'test note', ?)",
            (player_id, amount, reason, FAKE_ADMIN_ID),
        )
    else:
        conn.execute(
            "INSERT INTO point_ledger (player_id, amount, reason_code, source_type, source_id)"
            " VALUES (?, ?, ?, 'test', ?)",
            (player_id, amount, reason, next(_source_ids)),
        )


def _note(conn, player_id, session_title):
    conn.execute(
        "INSERT OR IGNORE INTO session (public_id, title) VALUES (?, ?)",
        (f"pub-{session_title}", session_title),
    )
    conn.execute(
        "INSERT INTO takeaway (player_id, session_id, text)"
        " SELECT ?, id, ? FROM session WHERE title = ?",
        (player_id, SECRET_WORDS, session_title),
    )


def _numbers(conn, ids, player="testpid01", config=CONFIG):
    return wrapped.numbers(conn, ids[player], config)


def _lines(cards):
    return [line for card in cards for line in (card.title, *card.lines)]


def test_wrap_010_six_cards_in_order_starting_with_welcome(conn, ids):
    cards = wrapped.cards("Test", _numbers(conn, ids))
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


def test_wrap_011_people_card_counts_people_churches_and_first_friend(conn, ids):
    _meet(conn, ids, "testpid03", "testpid01")  # scanned by the friend: still counts
    _meet(conn, ids, "testpid01", "testpid02")
    n = _numbers(conn, ids)
    assert (n.people_met, n.people_churches, n.first_friend) == (2, 2, "Test")
    assert wrapped.cards("Test", n)[1].lines == (
        "You met 2 people from 2 churches.",
        "Test was your first new friend.",
    )


def test_game_013_same_pair_counts_once_on_the_people_card(conn, ids):
    _meet(conn, ids, "testpid01", "testpid03")
    with pytest.raises(sqlite3.IntegrityError):  # DATA-020: one row per pair
        _meet(conn, ids, "testpid03", "testpid01")
    assert _numbers(conn, ids).people_met == 1


def test_wrap_011_people_card_names_the_first_friend_by_first_name_only(conn, ids):
    conn.execute(
        "UPDATE player SET first_name = 'Example' WHERE public_id = 'testpid03'"
    )
    _meet(conn, ids, "testpid01", "testpid03")
    lines = _lines(wrapped.cards("Test", _numbers(conn, ids)))
    assert "Example was your first new friend." in lines
    assert not any("Player 3" in line for line in lines)


def test_wrap_013_journal_card_counts_only(conn, ids):
    me = ids["testpid01"]
    _note(conn, me, "Example Session 1")
    _note(conn, me, "Example Session 1")  # DEC-072: a second note for the same session
    _note(conn, me, "Example Session 2")
    _note(
        conn, ids["testpid02"], "Example Session 1"
    )  # someone else's note never counts
    cards = wrapped.cards("Test", _numbers(conn, ids))
    assert cards[3].lines == ("You wrote 3 takeaways for 2 sessions.",)
    assert not any(SECRET_WORDS in line for line in _lines(cards))


@pytest.mark.parametrize(
    ("reasons", "style"),
    [
        (["connect_other_church", "connect_new_church_bonus"], "connector"),
        (["booth_visit", "hidden_item"], "explorer"),
        (["checkin", "journal_takeaway"], "journalist"),
    ],
)
def test_wrap_014_play_style_is_where_most_points_came_from(conn, ids, reasons, style):
    me = ids["testpid01"]
    for reason in reasons:
        _earn(conn, me, reason, 10)
    _earn(conn, me, "connect_same_church", 1)
    _earn(conn, me, "booth_visit", 1)
    _earn(conn, me, "checkin", 1)
    n = _numbers(conn, ids)
    assert n.play_style == style
    name = wrapped.PLAY_STYLES[style][0]
    assert f"You're {name}." in wrapped.cards("Test", n)[4].lines


def test_wrap_014_manual_awards_and_join_skip_play_style(conn, ids):
    me = ids["testpid01"]
    _earn(conn, me, "join", 50)
    _earn(conn, me, "manual_award", 90, manual=True)
    _earn(conn, me, "booth_visit", 5)
    assert _numbers(conn, ids).play_style == "explorer"


def test_wrap_017_tie_goes_by_the_config_order(conn, ids):
    me = ids["testpid01"]
    for reason in ("connect_other_church", "booth_visit", "checkin"):
        _earn(conn, me, reason, 10)
    order = CONFIG["wrapped"]["play_style_tie_order"]
    assert _numbers(conn, ids).play_style == order[0]
    flipped = list(reversed(order))
    assert wrapped.play_style(conn, me, flipped) == flipped[0]


def test_wrap_015_blind_boxes_come_from_score(conn, ids):
    me = ids["testpid01"]
    step = CONFIG["blind_box"]["milestone_points"]
    _earn(conn, me, "booth_visit", step)
    n = _numbers(conn, ids)
    assert n.boxes_earned == 1
    assert "You earned 1 blind box." in wrapped.cards("Test", n)[4].lines


def test_wrap_016_together_card_counts_everyone_without_names(conn, ids):
    _meet(conn, ids, "testpid01", "testpid03")  # across churches
    _meet(conn, ids, "testpid02", "testpid04")  # across churches
    _meet(conn, ids, "testpid01", "testpid02")  # same church: not counted
    n = _numbers(conn, ids)
    assert (n.cross_church_connections, n.churches, n.players) == (2, 2, 4)
    together = wrapped.cards("Test", n)[5].lines
    assert together[0] == "2 connections across 2 churches, among 4 players."
    assert not any("Test" in line or "Player" in line for line in together)


def test_wrap_030_church_recap_counts_who_played_and_churches_met(conn, ids):
    _earn(conn, ids["testpid01"], "join", 10)
    _earn(conn, ids["testpid02"], "join", 10)  # joined only: not counted as played
    _earn(conn, ids["testpid01"], "booth_visit", 10)
    _meet(conn, ids, "testpid02", "testpid03")  # a teammate met Church B
    n = _numbers(conn, ids)
    assert (n.church_played, n.church_met) == (1, 1)
    assert (
        "1 from Example Church A played and met 1 other church."
        in wrapped.cards("Test", n)[5].lines
    )


def test_wrap_030_church_recap_off_in_config_shows_no_church_lines(conn, ids):
    _earn(conn, ids["testpid01"], "booth_visit", 10)
    off = {**CONFIG, "wrapped": {**CONFIG["wrapped"], "church_recap": False}}
    n = _numbers(conn, ids, config=off)
    assert (n.church_average, n.church_played, n.church_met) == (None, None, None)
    assert len(wrapped.cards("Test", n)[5].lines) == 1


def test_wrap_033_cards_1_to_5_need_no_church_totals(conn, ids):
    _earn(conn, ids["testpid01"], "booth_visit", 10)
    _meet(conn, ids, "testpid01", "testpid03")
    me = ids["testpid01"]
    full = wrapped.numbers(conn, me, CONFIG)
    short = wrapped.numbers(conn, me, CONFIG, church=False)
    assert wrapped.cards("Test", short)[:5] == wrapped.cards("Test", full)[:5]


def test_game_089_church_average_matches_the_main_screen(conn, ids):
    for player, amount in (("testpid01", 40), ("testpid02", 10), ("testpid03", 70)):
        _earn(conn, ids[player], "booth_visit", amount)
    board = {
        row.church: row.score
        for row in leaderboards.top_churches(conn, CONFIG["leaderboard"])
    }
    n = _numbers(conn, ids)
    assert n.church_average == board["Example Church A"]
    assert (
        f"Example Church A's average: {n.church_average} points."
        in wrapped.cards("Test", n)[5].lines
    )


def test_game_082_church_with_no_active_players_has_no_average(conn, ids):
    _earn(conn, ids["testpid03"], "booth_visit", 10)  # only Church B played
    assert _numbers(conn, ids).church_average is None


def test_wrap_031_new_player_gets_friendly_cards(conn, ids):
    # Try it step 6: a brand new player with no points, friends, or notes.
    n = _numbers(conn, ids)
    assert n.play_style is None
    lines = _lines(wrapped.cards("Test", n))
    assert "Your first new friend is still out there." in lines
    assert "Your journal is ready for the next time you write." in lines
    assert "Your play style is still taking shape." in lines
    assert not any(line.startswith("0 ") or " 0 " in line for line in lines)
    assert not any("None" in line for line in lines)


def _answer(conn, ids, typer, friend, category, text):
    """A connection between typer and friend on `category`, with typer's typed answer (GAME-015)."""
    low, high = sorted((ids[typer], ids[friend]))
    row = conn.execute(
        "SELECT id FROM connection WHERE player_low_id = ? AND player_high_id = ?",
        (low, high),
    ).fetchone()
    if row is None:
        connection_id = conn.execute(
            "INSERT INTO connection"
            " (player_low_id, player_high_id, scanner_id, question_category, is_same_church)"
            " VALUES (?, ?, ?, ?, 0)",
            (low, high, ids[typer], category),
        ).lastrowid
    else:
        connection_id = row["id"]
    conn.execute(
        "INSERT INTO icebreaker_answer"
        " (connection_id, about_player_id, typed_by_player_id, answer_text)"
        " VALUES (?, ?, ?, ?)",
        (connection_id, ids[friend], ids[typer], text),
    )


def _collection_card(conn, ids, player="testpid01"):
    return wrapped.cards("Test", _numbers(conn, ids, player))[2]


def test_wrap_012_collection_counts_verses_and_foods_i_typed(conn, ids):
    _answer(conn, ids, "testpid01", "testpid02", "verse", "John 3:16")
    _answer(conn, ids, "testpid01", "testpid03", "food", "Example food A")
    _answer(
        conn, ids, "testpid01", "testpid04", "game", "Example game A"
    )  # not counted
    card = _collection_card(conn, ids)
    assert card.lines[0] == "You collected 1 favorite verse and 1 favorite food."
    assert card.lines[1] == "Your top verse: John 3:16"


def test_wrap_012_top_verse_is_the_one_that_came_up_most(conn, ids):
    _answer(conn, ids, "testpid01", "testpid02", "verse", "Romans 8:28")
    _answer(conn, ids, "testpid01", "testpid03", "verse", "John 3:16")
    _answer(conn, ids, "testpid01", "testpid04", "verse", "John 3:16")
    n = _numbers(conn, ids)
    assert (n.verses_collected, n.top_verse) == (3, "John 3:16")


def test_wrap_012_top_verse_tie_goes_to_first_collected(conn, ids):
    _answer(conn, ids, "testpid01", "testpid02", "verse", "Romans 8:28")
    _answer(conn, ids, "testpid01", "testpid03", "verse", "John 3:16")
    assert _numbers(conn, ids).top_verse == "Romans 8:28"


def test_wrap_012_top_verse_shows_its_words(conn, ids):
    _answer(conn, ids, "testpid01", "testpid02", "verse", "John 3:16")
    card = _collection_card(conn, ids)
    assert card.quote == wrapped.verse_words("John 3:16")
    assert card.quote and "God" in card.quote


def test_safe_006_friends_answers_about_me_never_count(conn, ids):
    # Test Player 2 typed Test Player 1's verse: that is Test Player 2's collection, not mine.
    _answer(conn, ids, "testpid02", "testpid01", "verse", "Psalms 23:1")
    _answer(
        conn, ids, "testpid03", "testpid04", "verse", "John 3:16"
    )  # a pair I'm not in
    n = _numbers(conn, ids)
    assert (n.verses_collected, n.top_verse) == (0, None)
    other = _numbers(conn, ids, "testpid02")
    assert (other.verses_collected, other.top_verse) == (1, "Psalms 23:1")


def test_wrap_012_food_answers_are_counted_never_shown(conn, ids):
    _answer(conn, ids, "testpid01", "testpid02", "food", SECRET_WORDS)
    card = _collection_card(conn, ids)
    assert card.lines == ("You collected 1 favorite food.",)
    assert card.quote is None
    assert not any(
        SECRET_WORDS in line
        for line in _lines(wrapped.cards("Test", _numbers(conn, ids)))
    )


def test_wrap_031_empty_collection_is_friendly(conn, ids):
    card = _collection_card(conn, ids)
    assert card.lines == ("Your collection starts with your next new friend.",)
    assert card.quote is None


def test_eng_113_preview_collector_has_typed_answers(conn, monkeypatch):
    monkeypatch.setenv("SQ_PREVIEW_PLAYER_PIN", "0" * CONFIG["auth"]["pin_digits"])
    for church in ("Example Church B", "Example Church C"):
        conn.execute("INSERT OR IGNORE INTO church (name) VALUES (?)", (church,))
    recap.seed_preview(conn)
    first = wrapped.seed_preview(conn, CONFIG)
    assert first == 3  # Test Player 7 is not on this database, so no food answer
    assert wrapped.seed_preview(conn, CONFIG) == 0  # once only
    me = conn.execute(
        "SELECT id FROM player WHERE first_name = 'Test' AND last_name = 'Player 8'"
    ).fetchone()["id"]
    n = wrapped.numbers(conn, me, CONFIG)
    assert (n.verses_collected, n.top_verse) == (2 + 1, "John 3:16")
    # The seed gives no points beyond joining, so no board changes.
    reasons = {
        r[0]
        for r in conn.execute(
            "SELECT reason_code FROM point_ledger WHERE player_id = ?", (me,)
        )
    }
    assert reasons <= {"join"}
