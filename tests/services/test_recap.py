from dataclasses import asdict

import pytest

from app.db import connect, migrate
from app.services import churches, journal, recap

# Fake data only (ENG-047, SAFE-030).
STATUSES = [
    ("private", "not_needed"),
    ("shared_named", "pending"),
    ("shared_anonymous", "pending"),
    ("shared_named", "rejected"),
    ("shared_named", "hidden"),
    ("shared_anonymous", "rejected"),
]


@pytest.fixture
def conn(tmp_path):
    conn = connect(tmp_path / "side-quest.db")
    migrate(conn)
    yield conn
    conn.close()


def _player(conn, n: int, church: str) -> int:
    conn.execute("INSERT OR IGNORE INTO church (name) VALUES (?)", (church,))
    return conn.execute(
        "INSERT INTO player"
        " (public_id, first_name, last_name, church_id, is_under_18, pin_hash)"
        " SELECT ?, ?, ?, id, 0, 'not-a-real-hash' FROM church WHERE name = ?",
        (f"fake-{n}", f"Test{n}", f"Lastname{n}", church),
    ).lastrowid


def _connect(conn, a: int, b: int, category: str = "food") -> int:
    low, high = sorted((a, b))
    return conn.execute(
        "INSERT INTO connection"
        " (player_low_id, player_high_id, scanner_id, question_category, is_same_church)"
        " SELECT ?, ?, ?, ?, lo.church_id = hi.church_id"
        " FROM player AS lo, player AS hi WHERE lo.id = ? AND hi.id = ?",
        (low, high, a, category, low, high),
    ).lastrowid


def _answer(conn, connection: int, typed_by: int, about: int, text: str) -> None:
    conn.execute(
        "INSERT INTO icebreaker_answer"
        " (connection_id, about_player_id, typed_by_player_id, answer_text)"
        " VALUES (?, ?, ?, ?)",
        (connection, about, typed_by, text),
    )


def _session(conn) -> int:
    return conn.execute(
        "INSERT INTO session (public_id, title, ended_at)"
        " VALUES ('pub-s1', 'Example Session 1', '2027-03-05T10:00:00Z')"
    ).lastrowid


def _note(conn, player: int, session: int, visibility: str, status: str, text: str):
    conn.execute(
        "INSERT INTO takeaway (player_id, session_id, text, visibility, review_status)"
        " VALUES (?, ?, ?, ?, ?)",
        (player, session, text, visibility, status),
    )


# WRAP-021


def test_wrap_021_example_from_the_rule_makes_three_pairs(conn):
    # A has met B and C, and B has met C: 3 pairs.
    a, b, c = (_player(conn, n, f"Example Church {x}") for n, x in enumerate("ABC"))
    a2 = _player(conn, 4, "Example Church A")
    for x, y in [
        (a, b),
        (a, c),
        (b, c),
        (a2, b),
    ]:  # A2 and B are the same A-B pair again
        _connect(conn, x, y)
    assert recap.church_pairs(conn) == 3


def test_wrap_021_same_church_connections_make_no_pair(conn):
    a, a2 = _player(conn, 1, "Example Church A"), _player(conn, 2, "Example Church A")
    _connect(conn, a, a2)
    assert recap.church_pairs(conn) == 0
    assert recap.totals(conn).connections == 1


# WRAP-012


def test_wrap_012_most_collected_verse_wins(conn):
    a, b, c = (_player(conn, n, f"Example Church {x}") for n, x in enumerate("ABC"))
    ab, ac = _connect(conn, a, b, "verse"), _connect(conn, a, c, "verse")
    _answer(conn, ab, a, b, "Psalms 23:1")
    _answer(conn, ab, b, a, "John 3:16")
    _answer(conn, ac, c, a, "John 3:16")
    assert recap.top_verse(conn) == "John 3:16"


def test_wrap_012_tie_goes_to_the_verse_collected_first(conn):
    a, b = _player(conn, 1, "Example Church A"), _player(conn, 2, "Example Church B")
    ab = _connect(conn, a, b, "verse")
    _answer(conn, ab, a, b, "Romans 8:28")
    _answer(conn, ab, b, a, "John 3:16")
    assert recap.top_verse(conn) == "Romans 8:28"


def test_wrap_012_answers_to_other_questions_never_count(conn):
    a, b = _player(conn, 1, "Example Church A"), _player(conn, 2, "Example Church B")
    ab = _connect(conn, a, b, "food")
    _answer(conn, ab, a, b, "John 3:16")  # text that looks like a verse, under food
    assert recap.top_verse(conn) is None


def test_wrap_012_one_players_own_answers_for_wrapped(conn):
    a, b, c = (_player(conn, n, f"Example Church {x}") for n, x in enumerate("ABC"))
    ab, ac = _connect(conn, a, b, "verse"), _connect(conn, a, c, "verse")
    _answer(conn, ab, b, a, "John 3:16")
    _answer(conn, ac, c, a, "John 3:16")
    _answer(conn, ab, a, b, "Psalms 23:1")
    assert recap.top_verse(conn, typed_by=a) == "Psalms 23:1"
    assert recap.top_verse(conn) == "John 3:16"


# WRAP-020, WRAP-022, SAFE-018


def test_wrap_020_empty_recap_is_all_zero(conn):
    assert recap.totals(conn) == recap.Recap(0, 0, 0, None)


def test_safe_018_only_approved_shared_notes_count(conn):
    player = _player(conn, 1, "Example Church A")
    session = _session(conn)
    for visibility, status in STATUSES:
        _note(conn, player, session, visibility, status, "Example takeaway text")
    assert recap.totals(conn).takeaways_shared == 0
    _note(conn, player, session, "shared_named", "approved", "Example takeaway text")
    _note(
        conn, player, session, "shared_anonymous", "approved", "Example takeaway text"
    )
    assert recap.totals(conn).takeaways_shared == 2


def test_wrap_022_recap_holds_numbers_and_a_verse_only(conn):
    a, b = _player(conn, 1, "Example Church A"), _player(conn, 2, "Example Church B")
    _answer(conn, _connect(conn, a, b, "verse"), a, b, "John 3:16")
    result = recap.totals(conn)
    assert result == recap.Recap(1, 1, 0, "John 3:16")
    text = repr(asdict(result))
    for name in ("Test1", "Test2", "Lastname1", "Example Church"):
        assert name not in text


# SAFE-018: the takeaway wall


def test_safe_018_wall_never_picks_a_note_that_is_not_approved(conn):
    player = _player(conn, 1, "Example Church A")
    session = _session(conn)
    for visibility, status in STATUSES:
        _note(conn, player, session, visibility, status, "Example hidden from the wall")
    for _ in range(20):
        assert journal.random_approved(conn) is None


def test_safe_018_named_note_shows_first_name_and_church(conn):
    player = _player(conn, 1, "Example Church A")
    _note(conn, player, _session(conn), "shared_named", "approved", "Example named")
    note = journal.random_approved(conn)
    assert (note.text, note.first_name, note.church) == (
        "Example named",
        "Test1",
        "Example Church A",
    )


def test_safe_018_anonymous_note_carries_no_name_or_church(conn):
    player = _player(conn, 1, "Example Church A")
    _note(conn, player, _session(conn), "shared_anonymous", "approved", "Example anon")
    note = journal.random_approved(conn)
    assert (note.text, note.first_name, note.church) == ("Example anon", None, None)


def test_safe_018_wall_picks_among_every_approved_note(conn):
    player = _player(conn, 1, "Example Church A")
    session = _session(conn)
    for n in range(3):
        _note(conn, player, session, "shared_named", "approved", f"Example {n}")
    seen = {journal.random_approved(conn).text for _ in range(200)}
    assert seen == {"Example 0", "Example 1", "Example 2"}


# ENG-113: preview data


def test_eng_113_preview_seed_gives_a_top_verse_once(conn):
    churches.seed_examples(conn)
    assert recap.seed_preview(conn) == len(recap.PREVIEW_VERSES)
    assert recap.seed_preview(conn) == 0  # a restart adds nothing twice
    result = recap.totals(conn)
    assert result.top_verse == "John 3:16"
    assert result.connections == len(recap.PREVIEW_VERSES)
    # No PIN and no points, so nobody logs in as them and no board shows them.
    assert conn.execute("SELECT count(*) FROM point_ledger").fetchone()[0] == 0


def test_eng_113_preview_seed_needs_the_example_churches(conn):
    assert recap.seed_preview(conn) == 0
