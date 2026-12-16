import sqlite3

import pytest

from app.config import load_config
from app.db import connect, migrate
from app.services import churches, sessions
from app.services.game_state import current_state, set_state
from app.services.sessions import (
    Details,
    SessionError,
    SessionNotFound,
    add,
    checkin_opens_at,
    checkin_status,
    close_checkin,
    edit,
    end,
    list_all,
    open_checkin,
    read_details,
    seed_preview,
)

TIMEZONE = load_config()["game"]["timezone"]
FAKE_ADMIN_ID = 7  # fake staff id (ENG-047)
# Fake data only (SAFE-031). Times are made up, in the venue's winter time.
FORM = {
    "title": "Example Session 1",
    "starts_at": "2027-03-06T09:30",
    "checkin_open_minutes": "15",
}


@pytest.fixture
def conn(tmp_path):
    conn = connect(tmp_path / "side-quest.db")
    migrate(conn)
    yield conn
    conn.close()


def _add(conn, form=FORM):
    add(conn, read_details(form, TIMEZONE), FAKE_ADMIN_ID)
    return list_all(conn)[-1]


def _row(conn, public_id):
    return conn.execute(
        "SELECT * FROM session WHERE public_id = ?", (public_id,)
    ).fetchone()


def _audit(conn):
    return [
        (r["action"], r["target_type"])
        for r in conn.execute("SELECT action, target_type FROM audit_log ORDER BY id")
    ]


def _player(conn):
    churches.load(conn, ["Example Church A"])
    return conn.execute(
        "INSERT INTO player (public_id, first_name, last_name, church_id, is_under_18,"
        " pin_hash) VALUES ('testplayer01', 'Test', 'Player 1', 1, 0, 'x')"
    ).lastrowid


# DATA-014: what a session holds.


def test_data_014_session_has_no_room_or_place(conn):
    columns = {r["name"] for r in conn.execute("PRAGMA table_info(session)")}
    assert not columns & {"room", "location", "place", "venue"}  # SAFE-037


def test_data_014_start_time_needs_check_in_minutes(conn):
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            "INSERT INTO session (public_id, title, starts_at)"
            " VALUES ('x', 'Example Session 1', '2027-03-06T15:30:00Z')"
        )


@pytest.mark.parametrize("minutes", [0, -5])
def test_data_014_check_in_minutes_are_above_zero(conn, minutes):
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            "INSERT INTO session (public_id, title, starts_at, checkin_open_minutes)"
            " VALUES ('x', 'Example Session 1', '2027-03-06T15:30:00Z', ?)",
            (minutes,),
        )


def test_data_014_title_cannot_be_blank(conn):
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("INSERT INTO session (public_id, title) VALUES ('x', '   ')")


def test_data_014_start_time_is_optional(conn):
    session = _add(conn, {"title": "Example Session 1"})
    assert (session.starts_at, session.checkin_open_minutes) == (None, None)


# DATA-022: once per session, and a clean scan order.


def test_data_022_one_check_in_per_player_per_session(conn):
    player_id = _player(conn)
    session = _add(conn)
    conn.execute(
        "INSERT INTO check_in (player_id, session_id, scan_order) VALUES (?, ?, 1)",
        (player_id, session.id),
    )
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            "INSERT INTO check_in (player_id, session_id, scan_order) VALUES (?, ?, 2)",
            (player_id, session.id),
        )


def test_data_022_scan_order_is_unique_in_a_session(conn):
    player_id = _player(conn)
    other_id = conn.execute(
        "INSERT INTO player (public_id, first_name, last_name, church_id, is_under_18,"
        " pin_hash) VALUES ('testplayer02', 'Test', 'Player 2', 1, 0, 'x')"
    ).lastrowid
    session = _add(conn)
    conn.execute(
        "INSERT INTO check_in (player_id, session_id, scan_order) VALUES (?, ?, 1)",
        (player_id, session.id),
    )
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            "INSERT INTO check_in (player_id, session_id, scan_order) VALUES (?, ?, 1)",
            (other_id, session.id),
        )


# GAME-021, GAME-105: the form an admin fills in.


def test_game_105_start_time_is_typed_in_venue_time_and_saved_in_utc(conn):
    session = _add(conn)
    # Houston is UTC-6 in March before the clocks change (DATA-004).
    assert session.starts_at == "2027-03-06T15:30:00Z"
    assert sessions.to_local(session.starts_at, TIMEZONE).strftime("%H:%M") == "09:30"


def test_game_021_check_in_minutes_are_saved_with_the_start_time(conn):
    assert _add(conn).checkin_open_minutes == 15


@pytest.mark.parametrize(
    ("form", "message"),
    [
        ({"title": "  "}, "Please give the session a title."),
        ({"title": "x" * (sessions.TITLE_MAX_CHARS + 1)}, "characters"),
        ({"title": "Example Session 1", "starts_at": "soon", "checkin_open_minutes": "5"},
         "Please pick a start date and time."),
        ({"title": "Example Session 1", "starts_at": "2027-03-06T09:30"},
         "how many minutes before the start"),
        ({**FORM, "checkin_open_minutes": "0"}, "whole number above 0"),
        ({**FORM, "checkin_open_minutes": "ten"}, "whole number above 0"),
        ({"title": "Example Session 1", "checkin_open_minutes": "5"},
         "Check-in minutes need a start time too."),
    ],
)  # fmt: skip
def test_game_021_bad_form_is_refused_with_a_message(form, message):
    with pytest.raises(SessionError) as caught:
        read_details(form, TIMEZONE)
    assert message in str(caught.value)


def test_data_014_title_spaces_are_tidied():
    details = read_details({"title": "  Example   Session 1 "}, TIMEZONE)
    assert details.title == "Example Session 1"


def test_data_014_list_is_in_program_order_then_untimed(conn):
    _add(conn, {"title": "Example Session C"})
    _add(conn, {**FORM, "title": "Example Session B", "starts_at": "2027-03-06T13:00"})
    _add(conn, {**FORM, "title": "Example Session A"})
    titles = [s.title for s in list_all(conn)]
    assert titles == ["Example Session A", "Example Session B", "Example Session C"]


# GAME-110, ARCH-050: admins manage sessions, and every change is audited.


def test_arch_050_adding_a_session_writes_an_audit_row(conn):
    session = _add(conn)
    row = conn.execute(
        "SELECT actor_type, actor_id, target_id FROM audit_log"
    ).fetchone()
    assert tuple(row) == ("admin", FAKE_ADMIN_ID, session.id)
    assert _audit(conn) == [("session_add", "session")]


def test_game_110_admin_edits_a_session(conn):
    session = _add(conn)
    new = read_details({"title": "Example Session 1b"}, TIMEZONE)
    assert edit(conn, session.public_id, new, FAKE_ADMIN_ID) is True
    row = _row(conn, session.public_id)
    assert (row["title"], row["starts_at"], row["checkin_open_minutes"]) == (
        "Example Session 1b",
        None,
        None,
    )
    assert _audit(conn)[-1] == ("session_edit", "session")


def test_arch_050_saving_the_same_details_writes_nothing(conn):
    session = _add(conn)
    assert (
        edit(conn, session.public_id, read_details(FORM, TIMEZONE), FAKE_ADMIN_ID)
        is False
    )
    assert _audit(conn) == [("session_add", "session")]


def test_game_110_editing_an_unknown_session_is_refused(conn):
    with pytest.raises(SessionNotFound):
        edit(conn, "nosuchsession", Details("Example", None, None), FAKE_ADMIN_ID)


# GAME-026, OPS-002: End session.


def test_game_026_end_session_resumes_and_opens_takeaways(conn):
    session = _add(conn)
    set_state(conn, "paused")
    result = end(conn, session.public_id, FAKE_ADMIN_ID)
    assert (result.ended, result.resumed) == (True, True)
    assert current_state(conn) == "on"
    assert _row(conn, session.public_id)["ended_at"]  # GAME-036: takeaways open
    assert _audit(conn)[-2:] == [("session_end", "session"), ("game_on", "game_state")]


def test_game_024_end_session_closes_check_in(conn):
    session = _add(conn)
    end(conn, session.public_id, FAKE_ADMIN_ID)
    row = _row(conn, session.public_id)
    assert row["checkin_closed_at"] == row["ended_at"]


def test_game_024_end_session_keeps_an_earlier_check_in_close(conn):
    session = _add(conn)
    conn.execute(
        "UPDATE session SET checkin_closed_at = '2027-03-06T15:30:00Z' WHERE id = ?",
        (session.id,),
    )
    end(conn, session.public_id, FAKE_ADMIN_ID)
    assert _row(conn, session.public_id)["checkin_closed_at"] == "2027-03-06T15:30:00Z"


def test_game_026_end_session_does_not_open_check_in(conn):
    session = _add(conn, {"title": "Example Session 1"})
    end(conn, session.public_id, FAKE_ADMIN_ID)
    assert _row(conn, session.public_id)["checkin_opened_at"] is None


def test_game_026_end_session_while_on_keeps_the_game_on(conn):
    session = _add(conn)
    result = end(conn, session.public_id, FAKE_ADMIN_ID)
    assert (result.ended, result.resumed) == (True, False)
    assert current_state(conn) == "on"
    assert _audit(conn)[-1] == ("session_end", "session")


def test_game_026_end_session_while_off_keeps_the_game_off(conn):
    # Like GAME-107, End session never wakes an off game. Takeaways still open.
    session = _add(conn)
    set_state(conn, "off")
    result = end(conn, session.public_id, FAKE_ADMIN_ID)
    assert (result.ended, result.resumed) == (True, False)
    assert current_state(conn) == "off"
    assert _row(conn, session.public_id)["ended_at"]


def test_game_026_end_session_twice_changes_nothing(conn):
    session = _add(conn)
    set_state(conn, "paused")
    end(conn, session.public_id, FAKE_ADMIN_ID)
    first = _row(conn, session.public_id)["ended_at"]
    audit_rows = _audit(conn)
    # Paused again by hand: a second press must not resume it.
    set_state(conn, "paused")
    result = end(conn, session.public_id, FAKE_ADMIN_ID)
    assert (result.ended, result.resumed) == (False, False)
    assert current_state(conn) == "paused"
    assert _row(conn, session.public_id)["ended_at"] == first
    assert _audit(conn) == audit_rows


def test_game_026_ending_an_unknown_session_is_refused(conn):
    set_state(conn, "paused")
    with pytest.raises(SessionNotFound):
        end(conn, "nosuchsession", FAKE_ADMIN_ID)
    assert current_state(conn) == "paused"


def test_arch_040_end_session_saves_all_or_nothing(conn, monkeypatch):
    session = _add(conn)
    set_state(conn, "paused")

    def broken_change(*args, **kwargs):
        raise RuntimeError("game state write failed")

    monkeypatch.setattr(sessions.game_state, "change_in_transaction", broken_change)
    with pytest.raises(RuntimeError):
        end(conn, session.public_id, FAKE_ADMIN_ID)
    # The resume failed, so the session is not ended and no audit row stays.
    assert _row(conn, session.public_id)["ended_at"] is None
    assert current_state(conn) == "paused"
    assert _audit(conn) == [("session_add", "session")]


# GAME-021, GAME-024, GAME-027: check-in opens and closes. FORM starts 09:30 venue time, which is
# 15:30 UTC, and check-in opens 15 minutes before.
START = "2027-03-06T15:30:00Z"
BEFORE_OPEN = "2027-03-06T15:14:59Z"
OPENS = "2027-03-06T15:15:00Z"
JUST_BEFORE_START = "2027-03-06T15:29:59Z"
UNTIMED = {"title": "Example Session 2"}


def _fresh(conn, public_id):
    return next(s for s in list_all(conn) if s.public_id == public_id)


def test_game_021_check_in_opens_the_set_minutes_before_the_start(conn):
    session = _add(conn)
    assert session.starts_at == START
    assert checkin_opens_at(session) == OPENS
    assert checkin_status(session, BEFORE_OPEN) == sessions.SCHEDULED
    assert checkin_status(session, OPENS) == sessions.OPEN
    assert checkin_status(session, JUST_BEFORE_START) == sessions.OPEN


def test_game_024_check_in_closes_on_its_own_at_the_start_time(conn):
    session = _add(conn)
    assert checkin_status(session, START) == sessions.CLOSED
    assert checkin_status(session, "2027-03-06T18:00:00Z") == sessions.CLOSED


def test_game_021_opening_on_its_own_writes_nothing(conn):
    # Worked out from stored times, so no row changes and no audit row at the open time.
    session = _add(conn)
    checkin_status(session, OPENS)
    row = _row(conn, session.public_id)
    assert (row["checkin_opened_at"], row["checkin_closed_at"]) == (None, None)
    assert _audit(conn) == [("session_add", "session")]


def test_game_027_no_start_time_means_no_automatic_check_in(conn):
    session = _add(conn, UNTIMED)
    assert checkin_opens_at(session) is None
    assert checkin_status(session, OPENS) == sessions.NOT_OPENED


def test_game_027_admin_opens_check_in_by_hand(conn):
    session = _add(conn, UNTIMED)
    change = open_checkin(conn, session.public_id, FAKE_ADMIN_ID, now=OPENS)
    assert (change.title, change.result) == ("Example Session 2", sessions.OPENED)
    assert _row(conn, session.public_id)["checkin_opened_at"] == OPENS
    # GAME-027: it stays open, however late it gets, until someone closes it.
    later = "2027-03-08T23:00:00Z"
    assert checkin_status(_fresh(conn, session.public_id), later) == sessions.OPEN
    assert _audit(conn)[-1] == ("checkin_open", "session")


def test_game_027_opening_twice_changes_nothing(conn):
    session = _add(conn, UNTIMED)
    open_checkin(conn, session.public_id, FAKE_ADMIN_ID, now=OPENS)
    audit_rows = _audit(conn)
    change = open_checkin(conn, session.public_id, FAKE_ADMIN_ID, now=START)
    assert change.result == sessions.ALREADY_OPEN
    assert _row(conn, session.public_id)["checkin_opened_at"] == OPENS
    assert _audit(conn) == audit_rows


def test_game_027_a_session_with_a_start_time_is_not_opened_by_hand(conn):
    session = _add(conn)
    change = open_checkin(conn, session.public_id, FAKE_ADMIN_ID, now=BEFORE_OPEN)
    assert change.result == sessions.OPENS_ON_ITS_OWN
    assert _row(conn, session.public_id)["checkin_opened_at"] is None
    assert _audit(conn) == [("session_add", "session")]


def test_game_024_admin_closes_check_in_early(conn):
    session = _add(conn)
    change = close_checkin(conn, session.public_id, FAKE_ADMIN_ID, now=OPENS)
    assert change.result == sessions.CLOSED_NOW
    assert _row(conn, session.public_id)["checkin_closed_at"] == OPENS
    fresh = _fresh(conn, session.public_id)
    assert checkin_status(fresh, JUST_BEFORE_START) == sessions.CLOSED
    assert _audit(conn)[-1] == ("checkin_close", "session")


def test_game_024_admin_closes_check_in_before_it_opens(conn):
    # "Whenever they choose": closed before the window, it never opens.
    session = _add(conn)
    close_checkin(conn, session.public_id, FAKE_ADMIN_ID, now=BEFORE_OPEN)
    fresh = _fresh(conn, session.public_id)
    assert checkin_status(fresh, OPENS) == sessions.CLOSED


def test_game_027_admin_closes_hand_opened_check_in(conn):
    session = _add(conn, UNTIMED)
    open_checkin(conn, session.public_id, FAKE_ADMIN_ID, now=OPENS)
    close_checkin(conn, session.public_id, FAKE_ADMIN_ID, now=START)
    fresh = _fresh(conn, session.public_id)
    assert checkin_status(fresh, START) == sessions.CLOSED


@pytest.mark.parametrize("closed_by", ["admin", "end"])
def test_game_027_closed_check_in_does_not_open_again(conn, closed_by):
    # GAME-025: a second opening would muddle the first-come order.
    session = _add(conn, UNTIMED)
    open_checkin(conn, session.public_id, FAKE_ADMIN_ID, now=OPENS)
    if closed_by == "admin":
        close_checkin(conn, session.public_id, FAKE_ADMIN_ID, now=START)
    else:
        end(conn, session.public_id, FAKE_ADMIN_ID)
    audit_rows = _audit(conn)
    change = open_checkin(conn, session.public_id, FAKE_ADMIN_ID)
    assert change.result == sessions.CANT_REOPEN
    assert _row(conn, session.public_id)["checkin_opened_at"] == OPENS
    assert _audit(conn) == audit_rows


@pytest.mark.parametrize("now", [START, "2027-03-06T18:00:00Z"])
def test_game_024_closing_already_closed_check_in_changes_nothing(conn, now):
    session = _add(conn)
    change = close_checkin(conn, session.public_id, FAKE_ADMIN_ID, now=now)
    assert change.result == sessions.ALREADY_CLOSED
    assert _row(conn, session.public_id)["checkin_closed_at"] is None
    assert _audit(conn) == [("session_add", "session")]


def test_game_024_ended_session_check_in_is_closed(conn):
    session = _add(conn)
    end(conn, session.public_id, FAKE_ADMIN_ID)
    fresh = _fresh(conn, session.public_id)
    assert checkin_status(fresh, OPENS) == sessions.CLOSED
    change = close_checkin(conn, session.public_id, FAKE_ADMIN_ID, now=OPENS)
    assert change.result == sessions.ALREADY_CLOSED


@pytest.mark.parametrize("press", [open_checkin, close_checkin])
def test_game_110_check_in_press_on_unknown_session_is_refused(conn, press):
    with pytest.raises(SessionNotFound):
        press(conn, "nosuchsession", FAKE_ADMIN_ID)
    assert _audit(conn) == []


def test_arch_040_check_in_press_saves_all_or_nothing(conn, monkeypatch):
    session = _add(conn, UNTIMED)

    def broken_audit(*args, **kwargs):
        raise RuntimeError("audit write failed")

    monkeypatch.setattr(sessions, "_audit", broken_audit)
    with pytest.raises(RuntimeError):
        open_checkin(conn, session.public_id, FAKE_ADMIN_ID, now=OPENS)
    assert _row(conn, session.public_id)["checkin_opened_at"] is None


# ENG-113: the PR preview seed.


def test_eng_113_preview_seed_adds_two_fake_sessions_once(conn):
    both = [sessions.PREVIEW_SESSION, sessions.PREVIEW_ENDED_SESSION]
    assert seed_preview(conn) == both
    assert seed_preview(conn) == []
    by_title = {s.title: s for s in list_all(conn)}
    assert sorted(by_title) == sorted(both)
    # Only the second one has ended, so takeaways are open for it (GAME-036).
    assert by_title[sessions.PREVIEW_SESSION].ended_at is None
    assert by_title[sessions.PREVIEW_ENDED_SESSION].ended_at is not None


# GAME-028, DEC-070, DEC-088: the hall check-in link and its close time.

CLOSES = "2027-03-06T15:25:00Z"  # 5 minutes before START, after OPENS
LATER_CLOSE = "2027-03-06T15:28:00Z"


def _link(conn, session, closes_at=CLOSES, now=BEFORE_OPEN):
    return sessions.make_hall_link(
        conn, session.public_id, closes_at, FAKE_ADMIN_ID, now=now
    )


def test_game_028_admin_makes_the_hall_link_with_a_close_time(conn):
    session = _add(conn)
    change = _link(conn, session)
    assert (change.title, change.result) == ("Example Session 1", sessions.LINK_MADE)
    assert _row(conn, session.public_id)["checkin_closes_at"] == CLOSES
    assert _audit(conn)[-1] == ("checkin_hall_link", "session")


def test_game_024_check_in_closes_at_the_hall_link_close_time(conn):
    # DEC-088 (1a): once a link is made, its close time closes check-in, not the start time.
    session = _add(conn)
    _link(conn, session)
    fresh = _fresh(conn, session.public_id)
    assert checkin_status(fresh, "2027-03-06T15:24:59Z") == sessions.OPEN
    assert checkin_status(fresh, CLOSES) == sessions.CLOSED
    assert checkin_status(fresh, START) == sessions.CLOSED


def test_game_024_without_a_link_check_in_still_closes_at_the_start_time(conn):
    session = _add(conn)
    assert sessions.checkin_closes(session) == START
    assert checkin_status(session, "2027-03-06T15:25:00Z") == sessions.OPEN


def test_game_027_making_the_link_does_not_open_check_in(conn):
    # DEC-088 (3a): opening works as before. A session with no start time still needs the press.
    session = _add(conn, UNTIMED)
    _link(conn, session, now=OPENS)
    fresh = _fresh(conn, session.public_id)
    assert checkin_status(fresh, OPENS) == sessions.NOT_OPENED
    open_checkin(conn, session.public_id, FAKE_ADMIN_ID, now=OPENS)
    fresh = _fresh(conn, session.public_id)
    assert checkin_status(fresh, "2027-03-06T15:24:59Z") == sessions.OPEN
    assert checkin_status(fresh, CLOSES) == sessions.CLOSED


def test_game_021_making_the_link_does_not_open_a_timed_session_early(conn):
    session = _add(conn)
    _link(conn, session)
    fresh = _fresh(conn, session.public_id)
    assert checkin_status(fresh, BEFORE_OPEN) == sessions.SCHEDULED


@pytest.mark.parametrize(
    ("closes_at", "message"),
    [
        (BEFORE_OPEN, "later than now"),  # now
        ("2027-03-06T15:00:00Z", "later than now"),  # the past
        (OPENS, "after check-in opens"),
        ("2027-03-06T15:30:01Z", "no later than the start time"),
    ],
)
def test_game_028_bad_close_time_is_refused(conn, closes_at, message):
    # DEC-088 (2a): later than now, and no later than the start time.
    session = _add(conn)
    with pytest.raises(SessionError, match=message):
        _link(conn, session, closes_at=closes_at)
    assert _row(conn, session.public_id)["checkin_closes_at"] is None
    assert _audit(conn) == [("session_add", "session")]


def test_game_028_close_time_can_be_the_start_time(conn):
    session = _add(conn)
    assert _link(conn, session, closes_at=START).result == sessions.LINK_MADE


def test_game_028_untimed_session_takes_any_future_close_time(conn):
    session = _add(conn, UNTIMED)
    far = "2027-03-08T23:00:00Z"
    assert _link(conn, session, closes_at=far).result == sessions.LINK_MADE


def test_game_028_new_close_time_replaces_the_old_one(conn):
    session = _add(conn)
    _link(conn, session)
    change = _link(conn, session, closes_at=LATER_CLOSE)
    assert change.result == sessions.LINK_CHANGED
    assert _row(conn, session.public_id)["checkin_closes_at"] == LATER_CLOSE
    assert _audit(conn).count(("checkin_hall_link", "session")) == 2


def test_game_028_same_close_time_again_changes_nothing(conn):
    session = _add(conn)
    _link(conn, session)
    audit_rows = _audit(conn)
    assert _link(conn, session).result == sessions.LINK_SAME
    assert _audit(conn) == audit_rows


@pytest.mark.parametrize("closed_by", ["admin", "end", "close time"])
def test_game_028_no_link_once_check_in_has_closed(conn, closed_by):
    session = _add(conn, UNTIMED)
    if closed_by == "admin":
        close_checkin(conn, session.public_id, FAKE_ADMIN_ID, now=OPENS)
    elif closed_by == "end":
        end(conn, session.public_id, FAKE_ADMIN_ID)
    else:
        _link(conn, session, now=OPENS)
    audit_rows = _audit(conn)
    change = _link(conn, session, closes_at=LATER_CLOSE, now="2027-03-06T15:26:00Z")
    assert change.result == sessions.CANT_LINK
    assert _audit(conn) == audit_rows


def test_game_028_link_for_an_unknown_session_is_refused(conn):
    with pytest.raises(SessionNotFound):
        sessions.make_hall_link(conn, "nosuchsession", CLOSES, FAKE_ADMIN_ID)
    assert _audit(conn) == []


def test_arch_040_hall_link_saves_all_or_nothing(conn, monkeypatch):
    session = _add(conn)

    def broken_audit(*args, **kwargs):
        raise RuntimeError("audit write failed")

    monkeypatch.setattr(sessions, "_audit", broken_audit)
    with pytest.raises(RuntimeError):
        _link(conn, session)
    assert _row(conn, session.public_id)["checkin_closes_at"] is None


def test_game_105_close_time_is_typed_in_venue_time_and_saved_in_utc():
    local = "2027-03-06T09:25"  # START is 09:30 venue time
    assert sessions.read_close_time({"checkin_closes_at": local}, TIMEZONE) == CLOSES


@pytest.mark.parametrize("value", ["", "  ", "not a time"])
def test_game_028_close_time_form_needs_a_time(value):
    with pytest.raises(SessionError):
        sessions.read_close_time({"checkin_closes_at": value}, TIMEZONE)
