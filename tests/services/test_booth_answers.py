"""Booth questions (GAME-046, DEC-082, SAFE-045, DATA-033).

Uses the fake example set only (ENG-047). Real sets come from Jonathan (SAFE-045).
"""

import copy
import sqlite3

import pytest

from app.config import load_config
from app.db import connect
from app.services import booths
from app.services.booths import (
    EXAMPLE_QUESTION_SETS,
    EXAMPLE_SET,
    BoothRefused,
    QuestionSetError,
)
from app.services.game_state import GameNotOn, set_state
from app.services.staff import create_account
from tests.conftest import seed_fake_players

PLAYERS = ("testpid01", "testpid02")  # fake data (ENG-047)
NOW = 1_800_000_000  # fixed clock, not a game number
ANSWERS = {"example_q1": "Example answer B", "example_q2": "Example answer A"}


@pytest.fixture(autouse=True)
def session_key(monkeypatch):
    monkeypatch.setenv("SQ_SESSION_KEY", "test-only-fake-session-key")


@pytest.fixture
def cfg():
    config = load_config()
    config["booth_questions"] = copy.deepcopy(EXAMPLE_QUESTION_SETS)
    return config


@pytest.fixture
def db_path(tmp_path):
    return tmp_path / "side-quest.db"


@pytest.fixture
def ids(db_path):
    return seed_fake_players(db_path, *PLAYERS)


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
def asking(conn, admin, cfg):
    booth = booths.add_booth(conn, "Example Booth A", admin)
    booths.set_question_set(conn, booth, EXAMPLE_SET, admin, cfg)
    return booth


def _refused(call) -> BoothRefused:
    with pytest.raises(BoothRefused) as refused:
        call()
    return refused.value


def _visit(conn, booth, usher, cfg, answers=None, public_id="testpid01"):
    return booths.record_visit(
        conn,
        booth_id=booth,
        public_id=public_id,
        staff_id=usher,
        config=cfg,
        answers=answers,
    )


def _count(conn, table):
    return conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0]


def _actions(conn):
    return [
        r["action"] for r in conn.execute("SELECT action FROM audit_log ORDER BY id")
    ]


# The table (DATA-033)


def test_data_033_one_answer_per_question_per_visit(conn, asking, usher, cfg):
    _visit(conn, asking, usher, cfg, ANSWERS)
    visit = conn.execute("SELECT id FROM booth_visit").fetchone()["id"]
    with pytest.raises(sqlite3.IntegrityError, match="UNIQUE"):
        conn.execute(
            "INSERT INTO booth_answer (booth_visit_id, question_id, answer, updated_by)"
            " VALUES (?, 'example_q1', 'Example answer A', ?)",
            (visit, usher),
        )


def test_game_046_question_set_key_is_a_plain_code(conn, admin):
    booth = booths.add_booth(conn, "Example Booth B", admin)
    with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
        conn.execute(
            "UPDATE booth SET question_set = 'Not A Key' WHERE id = ?", (booth,)
        )


# Question sets in the config (GAME-046, SAFE-045)


def test_safe_045_example_set_is_fixed_lists_only():
    booths.check_question_sets(EXAMPLE_QUESTION_SETS)
    for questions in EXAMPLE_QUESTION_SETS.values():
        for q in questions:
            assert all(a.startswith("Example") for a in q["answers"])  # obviously fake


def test_game_046_real_config_starts_empty():
    # DEC-082: real sets come later from Jonathan. Tests and previews use the fake one.
    assert booths.question_sets(load_config()) == {}


@pytest.mark.parametrize(
    "sets",
    [
        [],
        {"Bad Key": [{"id": "q1", "question": "Example?", "answers": ["A", "B"]}]},
        {"set": []},
        {"set": [{"id": "q1", "question": "Example?", "answers": ["A"]}]},
        {"set": [{"id": "q1", "question": "Example?", "answers": ["A", "A"]}]},
        {"set": [{"id": "q1", "question": "Example?", "answers": "free text"}]},
        {"set": [{"id": "q1", "question": "", "answers": ["A", "B"]}]},
        {
            "set": [
                {"id": "q1", "question": "Example?", "answers": ["A", "B"]},
                {"id": "q1", "question": "Example 2?", "answers": ["A", "B"]},
            ]
        },
    ],
)
def test_safe_045_badly_shaped_sets_are_refused(sets):
    with pytest.raises(QuestionSetError):
        booths.check_question_sets(sets)


def test_eng_113_previews_get_the_example_set_only_when_empty():
    config = {"booth_questions": {}}
    booths.use_example_sets(config)
    assert set(config["booth_questions"]) == {EXAMPLE_SET}
    real = {"real_set": [{"id": "q1", "question": "Example?", "answers": ["A", "B"]}]}
    config = {"booth_questions": real}
    booths.use_example_sets(config)
    assert config["booth_questions"] is real


# Picking a booth's set (GAME-046, GAME-110)


def test_game_110_admin_picks_a_set_with_an_audit_row(conn, admin, cfg):
    booth = booths.add_booth(conn, "Example Booth A", admin)
    assert booths.set_question_set(conn, booth, EXAMPLE_SET, admin, cfg)
    assert booths.find_booth(conn, booth).question_set == EXAMPLE_SET
    assert _actions(conn)[-1] == "booth_question_set"
    assert not booths.set_question_set(conn, booth, EXAMPLE_SET, admin, cfg)


def test_game_046_unknown_set_is_refused(conn, admin, cfg):
    booth = booths.add_booth(conn, "Example Booth A", admin)
    refused = _refused(lambda: booths.set_question_set(conn, booth, "nope", admin, cfg))
    assert refused.code == "BAD_INPUT"
    assert booths.find_booth(conn, booth).question_set is None


def test_game_046_set_locks_once_the_booth_has_visits(conn, asking, admin, usher, cfg):
    _visit(conn, asking, usher, cfg, ANSWERS)
    refused = _refused(lambda: booths.set_question_set(conn, asking, "", admin, cfg))
    assert (refused.status, refused.code) == (409, "ALREADY_DONE")
    assert booths.find_booth(conn, asking).question_set == EXAMPLE_SET


# Saving a visit with answers (GAME-046, DEC-082)


def test_game_046_visit_points_and_answers_save_together(conn, asking, usher, cfg, ids):
    visit = _visit(conn, asking, usher, cfg, ANSWERS)
    assert visit.earned == cfg["points"]["booth_visit"]  # AI-013
    saved = {
        r["question_id"]: (r["answer"], r["updated_by"])
        for r in conn.execute("SELECT * FROM booth_answer")
    }
    assert saved == {q: (a, usher) for q, a in ANSWERS.items()}
    assert _count(conn, "point_ledger") == 1


@pytest.mark.parametrize(
    "answers",
    [
        None,
        {"example_q1": "Example answer B"},  # one missing
        {"example_q1": "Example answer B", "example_q2": "Not in the list"},
        {"example_q1": "Example answer B", "example_q2": ""},
    ],
)
def test_game_046_no_points_without_every_answer_from_the_list(
    conn, asking, usher, cfg, answers
):
    refused = _refused(lambda: _visit(conn, asking, usher, cfg, answers))
    assert (refused.status, refused.code) == (400, "BAD_INPUT")
    assert (_count(conn, "booth_visit"), _count(conn, "booth_answer")) == (0, 0)
    assert _count(conn, "point_ledger") == 0


def test_game_041_booth_without_a_set_works_as_before(conn, admin, usher, cfg):
    booth = booths.add_booth(conn, "Example Booth B", admin)
    _visit(conn, booth, usher, cfg, {"example_q1": "Example answer A"})
    assert (_count(conn, "booth_visit"), _count(conn, "booth_answer")) == (1, 0)


# The ticket between the scan and Save (ARCH-026)


def test_arch_026_ticket_names_the_scanned_player(asking):
    ticket = booths.make_ticket(asking, "testpid01", NOW)
    assert booths.read_ticket(ticket, asking, NOW + 60) == "testpid01"


@pytest.mark.parametrize(
    ("change", "later"),
    [
        (lambda t: t, booths.TICKET_SECONDS + 1),  # too old
        (lambda t: t.replace("testpid01", "testpid02"), 0),  # someone else
        (lambda t: t[:-2] + "xx", 0),  # tampered
        (lambda t: "not a ticket", 0),
    ],
)
def test_arch_026_bad_tickets_are_refused(asking, change, later):
    ticket = change(booths.make_ticket(asking, "testpid01", NOW))
    refused = _refused(lambda: booths.read_ticket(ticket, asking, NOW + later))
    assert (refused.status, refused.code) == (410, "CODE_EXPIRED")


def test_arch_026_ticket_is_for_one_booth(asking):
    ticket = booths.make_ticket(asking, "testpid01", NOW)
    assert _refused(lambda: booths.read_ticket(ticket, asking + 1, NOW)).status == 410


# Checks before the answer form shows


def test_data_024_form_refused_for_a_booth_already_visited(conn, asking, usher, cfg):
    _visit(conn, asking, usher, cfg, ANSWERS)
    refused = _refused(
        lambda: booths.check_visit(conn, booth_id=asking, public_id="testpid01")
    )
    assert refused.code == "ALREADY_DONE"


def test_game_102_form_refused_while_paused(conn, asking):
    set_state(conn, "paused")
    with pytest.raises(GameNotOn):
        booths.check_visit(conn, booth_id=asking, public_id="testpid01")


# Seeing and fixing answers (GAME-046, ARCH-050, 03 who-sees-what)


def test_game_046_player_sees_only_their_own_answers(conn, asking, usher, cfg):
    _visit(conn, asking, usher, cfg, ANSWERS)
    mine = booths.player_answers(conn, "testpid01", cfg)
    assert [(a.booth_name, a.question, a.answer) for a in mine] == [
        ("Example Booth A", "Example question 1", "Example answer B"),
        ("Example Booth A", "Example question 2", "Example answer A"),
    ]
    assert booths.player_answers(conn, "testpid02", cfg) == []


def test_game_046_admin_fixes_an_answer_from_the_list(conn, asking, admin, usher, cfg):
    _visit(conn, asking, usher, cfg, ANSWERS)
    answer = booths.player_answers(conn, "testpid01", cfg)[0]
    assert booths.fix_answer(
        conn,
        public_id="testpid01",
        answer_id=answer.id,
        answer="Example answer C",
        admin_id=admin,
        config=cfg,
    )
    fixed = booths.player_answers(conn, "testpid01", cfg)[0]
    assert fixed.answer == "Example answer C"
    row = conn.execute("SELECT updated_by FROM booth_answer WHERE id = ?", (answer.id,))
    assert row.fetchone()["updated_by"] == admin
    assert _actions(conn)[-1] == "booth_answer_fix"  # ARCH-050


def test_safe_045_fix_refuses_an_answer_not_in_the_list(
    conn, asking, admin, usher, cfg
):
    _visit(conn, asking, usher, cfg, ANSWERS)
    answer = booths.player_answers(conn, "testpid01", cfg)[0]
    refused = _refused(
        lambda: booths.fix_answer(
            conn,
            public_id="testpid01",
            answer_id=answer.id,
            answer="Free text",
            admin_id=admin,
            config=cfg,
        )
    )
    assert refused.code == "BAD_INPUT"


def test_game_046_fix_needs_the_answer_to_be_that_players(
    conn, asking, admin, usher, cfg
):
    _visit(conn, asking, usher, cfg, ANSWERS)
    answer = booths.player_answers(conn, "testpid01", cfg)[0]
    refused = _refused(
        lambda: booths.fix_answer(
            conn,
            public_id="testpid02",
            answer_id=answer.id,
            answer="Example answer C",
            admin_id=admin,
            config=cfg,
        )
    )
    assert refused.status == 404
