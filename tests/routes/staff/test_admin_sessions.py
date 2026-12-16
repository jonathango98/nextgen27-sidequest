import copy
import re
from html import unescape

import pytest
from fastapi.testclient import TestClient

from app.auth import csrf, session
from app.db import connect
from app.main import create_app
from app.services import qr, sessions
from app.services.game_state import current_state, set_state
from app.services.staff import create_account

# Fake data only (ENG-047, SAFE-030).
FAKE_SESSION_KEY = "test-only-fake-session-key"
FAKE_QR_KEY = "test-only-fake-signing-key"
ADMIN = ("test-admin-1", "test password only 1")
USHER = ("test-usher-1", "test password only 2")
FORM = {
    "title": "Example Session 1",
    "starts_at": "2027-03-06T09:30",
    "checkin_open_minutes": "15",
}


@pytest.fixture
def db_path(tmp_path):
    return tmp_path / "admin-sessions.db"


@pytest.fixture
def client(monkeypatch, db_path):
    monkeypatch.setenv("SQ_DB_PATH", str(db_path))
    monkeypatch.setenv(session.KEY_ENV, FAKE_SESSION_KEY)
    monkeypatch.setenv(qr.KEY_ENV, FAKE_QR_KEY)
    with TestClient(
        create_app(), base_url="https://testserver", follow_redirects=False
    ) as c:
        conn = connect(db_path)
        create_account(conn, *ADMIN, "admin")
        create_account(conn, *USHER, "usher")
        conn.close()
        c.get("/staff/login")  # sets the CSRF cookie
        yield c


def _log_in(client, username, password):
    response = client.post(
        "/staff/login",
        data={
            "username": username,
            "password": password,
            "csrf_token": client.cookies[csrf.COOKIE],
        },
    )
    assert response.status_code == 303


def _post(client, path, data=None, **headers):
    return client.post(
        path,
        data={**(data or {}), "csrf_token": client.cookies[csrf.COOKIE]},
        headers=headers,
    )


def _db(db_path, sql, params=()):
    conn = connect(db_path)
    try:
        return conn.execute(sql, params).fetchall()
    finally:
        conn.close()


def _sessions(db_path):
    return _db(db_path, "SELECT * FROM session ORDER BY id")


def _set(db_path, state):
    conn = connect(db_path)
    try:
        set_state(conn, state)
    finally:
        conn.close()


def _state(db_path):
    conn = connect(db_path)
    try:
        return current_state(conn)
    finally:
        conn.close()


def _added(client, db_path, form=FORM):
    assert _post(client, "/admin/sessions", form).status_code == 303
    return _sessions(db_path)[-1]


def test_game_110_admin_adds_a_session_and_sees_it_after_refresh(client, db_path):
    _log_in(client, *ADMIN)
    response = _post(client, "/admin/sessions", FORM)
    # Back to the list, so a refresh can't add it twice.
    assert (response.status_code, response.headers["location"]) == (
        303,
        "/admin/sessions",
    )
    html = client.get("/admin/sessions").text
    assert "Example Session 1" in html
    # GAME-105: shown back in venue time, and the form is filled for editing.
    assert "Starts Sat Mar 6, 9:30 AM. Check-in opens 15 min before." in html
    assert 'value="2027-03-06T09:30"' in html
    assert len(_sessions(db_path)) == 1


def test_game_110_admin_edits_a_session_title(client, db_path):
    _log_in(client, *ADMIN)
    row = _added(client, db_path)
    response = _post(
        client,
        "/admin/sessions",
        {**FORM, "title": "Example Session 1b", "session": row["public_id"]},
    )
    assert response.status_code == 303
    rows = _sessions(db_path)
    assert [r["title"] for r in rows] == ["Example Session 1b"]
    assert "Example Session 1b" in client.get("/admin/sessions").text


@pytest.mark.parametrize(
    ("form", "message"),
    [
        ({"title": ""}, "Please give the session a title."),
        ({**FORM, "checkin_open_minutes": ""}, "how many minutes before the start"),
    ],
)
def test_api_005_bad_session_form_is_refused_and_keeps_what_was_typed(
    client, db_path, form, message
):
    _log_in(client, *ADMIN)
    response = _post(client, "/admin/sessions", form)
    assert response.status_code == 400
    assert 'data-error-code="BAD_INPUT"' in response.text
    assert message in response.text
    if form["title"]:
        assert 'id="add-title" name="title" value="Example Session 1"' in response.text
    assert _sessions(db_path) == []


def test_api_005_editing_an_unknown_session_is_not_found(client, db_path):
    _log_in(client, *ADMIN)
    response = _post(client, "/admin/sessions", {**FORM, "session": "nosuchsession"})
    assert response.status_code == 404
    assert 'data-error-code="NOT_FOUND"' in response.text
    assert _sessions(db_path) == []


def test_game_026_end_session_turns_a_paused_game_on(client, db_path):
    _log_in(client, *ADMIN)
    row = _added(client, db_path)
    _set(db_path, "paused")
    response = _post(client, f"/admin/sessions/{row['public_id']}/end")
    assert response.status_code == 200
    assert "Example Session 1 has ended. The game is on again" in response.text
    assert 'data-state="on"' in response.text
    assert _state(db_path) == "on"
    assert _sessions(db_path)[0]["ended_at"]


def test_game_026_end_session_twice_changes_nothing(client, db_path):
    _log_in(client, *ADMIN)
    row = _added(client, db_path)
    _set(db_path, "paused")
    path = f"/admin/sessions/{row['public_id']}/end"
    _post(client, path)
    _set(db_path, "paused")
    response = _post(client, path)
    assert response.status_code == 200
    assert "Example Session 1 had already ended. Nothing changed." in response.text
    assert _state(db_path) == "paused"
    actions = [r[0] for r in _db(db_path, "SELECT action FROM audit_log ORDER BY id")]
    assert actions == ["session_add", "session_end", "game_on"]


def test_game_026_end_session_while_off_says_the_game_is_still_off(client, db_path):
    _log_in(client, *ADMIN)
    row = _added(client, db_path)
    _set(db_path, "off")
    response = _post(client, f"/admin/sessions/{row['public_id']}/end")
    assert "The game is still off." in response.text
    assert _state(db_path) == "off"


def test_api_002_htmx_end_session_gets_the_page_with_the_list(client, db_path):
    _log_in(client, *ADMIN)
    row = _added(client, db_path)
    response = _post(
        client, f"/admin/sessions/{row['public_id']}/end", **{"HX-Request": "true"}
    )
    assert response.status_code == 200
    assert '<section id="sessions"' in response.text  # hx-select picks this out


def test_game_026_end_session_asks_first(client, db_path):
    _log_in(client, *ADMIN)
    _added(client, db_path)
    forms = re.findall(r"<form [^>]*/end\"[^>]*>", client.get("/admin/sessions").text)
    assert len(forms) == 1
    assert "hx-confirm=" in forms[0]


def test_api_005_ending_an_unknown_session_is_not_found(client, db_path):
    _log_in(client, *ADMIN)
    _set(db_path, "paused")
    response = _post(client, "/admin/sessions/nosuchsession/end")
    assert response.status_code == 404
    assert 'data-error-code="NOT_FOUND"' in response.text
    assert _state(db_path) == "paused"


def test_data_014_page_has_no_room_or_place_field(client):
    _log_in(client, *ADMIN)
    html = client.get("/admin/sessions").text
    names = set(re.findall(r'<input [^>]*name="([a-z_]+)"', html))
    assert names <= {
        "csrf_token",
        "session",
        "title",
        "starts_at",
        "checkin_open_minutes",
    }


def test_game_110_admin_console_links_to_sessions(client):
    _log_in(client, *ADMIN)
    assert 'href="/admin/sessions"' in client.get("/admin").text


def test_ops_001_sessions_page_says_auto_pause_is_only_a_backup(client, monkeypatch):
    _log_in(client, *ADMIN)
    assert "still press Pause" in client.get("/admin/sessions").text
    # A copy, so the cached config other tests read stays as it is.
    config = copy.deepcopy(client.app.state.config)
    config["game"]["auto_pause_schedule"] = False  # GAME-107 switched off
    monkeypatch.setattr(client.app.state, "config", config)
    assert "data-auto-pause" not in client.get("/admin/sessions").text


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("get", "/admin/sessions"),
        ("post", "/admin/sessions"),
        ("post", "/admin/sessions/anything/end"),
        ("post", "/admin/sessions/anything/open-checkin"),
        ("post", "/admin/sessions/anything/close-checkin"),
    ],
)
def test_game_110_usher_is_refused(client, db_path, method, path):
    _log_in(client, *USHER)
    if method == "get":
        response = client.get(path)
    else:
        response = _post(client, path, FORM)
    assert response.status_code == 403
    assert 'data-error-code="WRONG_ROLE"' in response.text
    assert _sessions(db_path) == []


def test_arch_035_logged_out_goes_to_staff_login(client):
    response = client.get("/admin/sessions")
    assert (response.status_code, response.headers["location"]) == (
        303,
        "/staff/login",
    )


def test_arch_038_session_forms_need_csrf(client, db_path):
    _log_in(client, *ADMIN)
    row = _added(client, db_path)
    _set(db_path, "paused")
    assert client.post("/admin/sessions", data=FORM).status_code == 400
    assert client.post(f"/admin/sessions/{row['public_id']}/end").status_code == 400
    for press in ("open-checkin", "close-checkin"):
        path = f"/admin/sessions/{row['public_id']}/{press}"
        assert client.post(path).status_code == 400
    assert _sessions(db_path)[0]["checkin_closed_at"] is None
    assert len(_sessions(db_path)) == 1
    assert _state(db_path) == "paused"


def test_game_026_an_ended_session_has_no_end_button(client, db_path):
    _log_in(client, *ADMIN)
    row = _added(client, db_path)
    _post(client, f"/admin/sessions/{row['public_id']}/end")
    html = client.get("/admin/sessions").text
    assert "/end" not in html
    assert '<span class="chip">Ended</span>' in html


def test_ui_035_only_the_first_open_session_has_the_black_end_button(client, db_path):
    _log_in(client, *ADMIN)
    _added(client, db_path)
    _added(client, db_path, {**FORM, "title": "Example Session 2"})
    html = client.get("/admin/sessions").text
    buttons = re.findall(r'<button class="([^"]+)" type="submit">End session', html)
    assert buttons == ["button", "button button-secondary"]


def test_api_005_refused_add_reopens_the_add_form(client, db_path):
    _log_in(client, *ADMIN)
    response = _post(client, "/admin/sessions", {**FORM, "title": ""})
    assert response.status_code == 400
    assert '<details class="session-edit session-add" open>' in response.text


# GAME-021, GAME-024, GAME-027, OPS-006: check-in on the Sessions page. FORM starts at 09:30 venue
# time (15:30 UTC), and check-in opens 15 minutes before. The server clock is set by hand.
UNTIMED = {"title": "Example Session 2"}


@pytest.fixture
def clock(monkeypatch):
    def set_now(utc):
        monkeypatch.setattr(sessions, "now_utc", lambda: utc)

    return set_now


def _card(html, title):
    # One session's card, so a check on it can't match another card.
    match = re.search(
        rf'<article class="card stack"[^>]*>\s*<div class="title-row">\s*<h3>{title}</h3>'
        r".*?</article>",
        html,
        re.DOTALL,
    )
    assert match, title
    return match.group(0)


def test_game_021_page_says_when_check_in_opens_on_its_own(client, db_path, clock):
    clock("2027-03-06T15:00:00Z")
    _log_in(client, *ADMIN)
    _added(client, db_path)
    card = _card(client.get("/admin/sessions").text, "Example Session 1")
    assert "Check-in opens on its own at 9:15 AM." in card
    assert 'data-checkin="scheduled"' in card
    assert "Open check-in" not in card  # GAME-027: a start time needs no button
    assert "Close check-in" in card  # GAME-024: whenever they choose


def test_game_021_page_shows_check_in_open_before_the_start(client, db_path, clock):
    clock("2027-03-06T15:20:00Z")
    _log_in(client, *ADMIN)
    _added(client, db_path)
    card = _card(client.get("/admin/sessions").text, "Example Session 1")
    assert "Check-in is open.</strong> It closes at the start time." in card
    assert "Close check-in" in card


def test_game_024_page_shows_check_in_closed_at_the_start(client, db_path, clock):
    clock("2027-03-06T15:30:00Z")
    _log_in(client, *ADMIN)
    _added(client, db_path)
    card = _card(client.get("/admin/sessions").text, "Example Session 1")
    assert 'data-checkin="closed"' in card
    assert "Check-in is closed." in card
    assert "check-in</button>" not in card  # nothing left to open or close


def test_game_027_admin_opens_check_in_by_hand(client, db_path):
    _log_in(client, *ADMIN)
    row = _added(client, db_path, UNTIMED)
    card = _card(client.get("/admin/sessions").text, "Example Session 2")
    assert "Check-in is not open." in card
    assert "Open check-in" in card and "Close check-in" not in card
    response = _post(client, f"/admin/sessions/{row['public_id']}/open-checkin")
    assert response.status_code == 200
    assert "Check-in for Example Session 2 is open." in response.text
    card = _card(response.text, "Example Session 2")
    assert "It stays open until you close it." in card
    assert "Close check-in" in card and "Open check-in" not in card
    assert _sessions(db_path)[0]["checkin_opened_at"]
    actions = [r[0] for r in _db(db_path, "SELECT action FROM audit_log ORDER BY id")]
    assert actions == ["session_add", "checkin_open"]


def test_game_027_opening_a_timed_session_by_hand_changes_nothing(
    client, db_path, clock
):
    clock("2027-03-06T15:00:00Z")
    _log_in(client, *ADMIN)
    row = _added(client, db_path)
    response = _post(client, f"/admin/sessions/{row['public_id']}/open-checkin")
    assert "check-in opens on its own. Nothing changed." in response.text
    assert _sessions(db_path)[0]["checkin_opened_at"] is None


def test_game_024_admin_closes_check_in_and_it_stays_closed(client, db_path):
    _log_in(client, *ADMIN)
    row = _added(client, db_path, UNTIMED)
    _post(client, f"/admin/sessions/{row['public_id']}/open-checkin")
    response = _post(client, f"/admin/sessions/{row['public_id']}/close-checkin")
    assert response.status_code == 200
    assert "Check-in for Example Session 2 is closed." in response.text
    assert "Check-in is closed." in _card(response.text, "Example Session 2")
    assert _sessions(db_path)[0]["checkin_closed_at"]
    # GAME-025: closed check-in never opens again.
    response = _post(client, f"/admin/sessions/{row['public_id']}/open-checkin")
    assert "has closed and can't open again." in unescape(response.text)
    actions = [r[0] for r in _db(db_path, "SELECT action FROM audit_log ORDER BY id")]
    assert actions == ["session_add", "checkin_open", "checkin_close"]


def test_game_024_close_check_in_asks_first(client, db_path):
    _log_in(client, *ADMIN)
    _added(client, db_path)
    html = client.get("/admin/sessions").text
    forms = re.findall(r'<form [^>]*/close-checkin"[^>]*>', html)
    assert len(forms) == 1
    assert "hx-confirm=" in forms[0]


def test_api_002_htmx_check_in_press_gets_the_page_with_the_list(client, db_path):
    _log_in(client, *ADMIN)
    row = _added(client, db_path, UNTIMED)
    response = _post(
        client,
        f"/admin/sessions/{row['public_id']}/open-checkin",
        **{"HX-Request": "true"},
    )
    assert response.status_code == 200
    assert '<section id="sessions"' in response.text


@pytest.mark.parametrize("press", ["open-checkin", "close-checkin"])
def test_api_005_check_in_on_an_unknown_session_is_not_found(client, press):
    _log_in(client, *ADMIN)
    response = _post(client, f"/admin/sessions/nosuchsession/{press}")
    assert response.status_code == 404
    assert 'data-error-code="NOT_FOUND"' in response.text


@pytest.mark.parametrize("state", ["paused", "off"])
def test_ops_006_open_check_in_warns_when_the_game_is_not_on(client, db_path, state):
    _log_in(client, *ADMIN)
    row = _added(client, db_path, UNTIMED)
    _post(client, f"/admin/sessions/{row['public_id']}/open-checkin")
    assert "data-checkin-warning" not in client.get("/admin/sessions").text
    _set(db_path, state)
    html = client.get("/admin/sessions").text
    assert f"The game is {state}, so check-in scans are refused." in html


# GAME-028, DEC-070, DEC-088: the hall check-in link. FORM starts at 09:30 venue time.
CLOSE_FORM = {"checkin_closes_at": "2027-03-06T09:25"}


def _hall_link(client, row, form=CLOSE_FORM, **headers):
    return _post(
        client, f"/admin/sessions/{row['public_id']}/hall-link", form, **headers
    )


def test_game_028_admin_makes_the_hall_link(client, db_path, clock):
    clock("2027-03-06T15:00:00Z")
    _log_in(client, *ADMIN)
    row = _added(client, db_path)
    card = _card(client.get("/admin/sessions").text, "Example Session 1")
    assert "Make hall link" in card
    assert "data-hall-link" not in card
    response = _hall_link(client, row)
    assert response.status_code == 200
    assert "The hall check-in link for Example Session 1 is ready." in response.text
    assert _sessions(db_path)[-1]["checkin_closes_at"] == "2027-03-06T15:25:00Z"
    card = _card(response.text, "Example Session 1")
    assert "Hall check-in closes Sat Mar 6, 9:25 AM." in card
    link = re.search(r'href="([^"]+)"[^>]*data-hall-link', card).group(1)
    assert link.startswith(f"https://testserver/screen/checkin/{row['public_id']}?t=")
    assert 'rel="noreferrer"' in card  # ARCH-037: the link never leaks to another site
    assert "Change close time" in card


def test_game_028_page_says_check_in_closes_at_the_link_time(client, db_path, clock):
    clock("2027-03-06T15:20:00Z")
    _log_in(client, *ADMIN)
    row = _added(client, db_path)
    _hall_link(client, row)
    card = _card(client.get("/admin/sessions").text, "Example Session 1")
    assert "Check-in is open.</strong> It closes at Sat Mar 6, 9:25 AM." in card


def test_game_027_making_the_link_does_not_open_check_in_on_the_page(
    client, db_path, clock
):
    clock("2027-03-06T15:00:00Z")
    _log_in(client, *ADMIN)
    row = _added(client, db_path, UNTIMED)
    _hall_link(client, row)
    card = _card(client.get("/admin/sessions").text, "Example Session 2")
    assert 'data-checkin="not_opened"' in card
    assert "Open check-in" in card


def test_game_028_new_close_time_changes_the_link(client, db_path, clock):
    clock("2027-03-06T15:00:00Z")
    _log_in(client, *ADMIN)
    row = _added(client, db_path)
    first = re.search(
        r'href="([^"]+)"[^>]*data-hall-link', _hall_link(client, row).text
    )
    response = _hall_link(client, row, {"checkin_closes_at": "2027-03-06T09:28"})
    assert "The old hall link no longer works." in response.text
    second = re.search(r'href="([^"]+)"[^>]*data-hall-link', response.text)
    assert first.group(1) != second.group(1)


@pytest.mark.parametrize(
    ("form", "message"),
    [
        ({}, "Please pick the time check-in closes."),
        ({"checkin_closes_at": "2027-03-06T09:31"}, "no later than the start time"),
        ({"checkin_closes_at": "2027-03-06T08:00"}, "later than now"),
    ],
)
def test_api_005_bad_close_time_is_refused_and_keeps_what_was_typed(
    client, db_path, clock, form, message
):
    clock("2027-03-06T15:00:00Z")
    _log_in(client, *ADMIN)
    row = _added(client, db_path)
    response = _hall_link(client, row, form)
    assert response.status_code == 400
    assert 'data-error-code="BAD_INPUT"' in response.text
    assert message in unescape(response.text)
    assert _sessions(db_path)[-1]["checkin_closes_at"] is None
    card = _card(response.text, "Example Session 1")
    assert (
        '<details class="session-edit" open>' in card
    )  # the hall link form stays open
    if form:
        assert f'value="{form["checkin_closes_at"]}"' in card
    # The Add form stays shut: this was not an add.
    assert '<details class="session-edit session-add">' in response.text


def test_game_028_no_hall_link_once_check_in_closed(client, db_path, clock):
    clock("2027-03-06T15:30:00Z")
    _log_in(client, *ADMIN)
    row = _added(client, db_path)
    card = _card(client.get("/admin/sessions").text, "Example Session 1")
    assert "Make hall link" not in card
    response = _hall_link(client, row)
    assert "has closed, so it has no hall link." in response.text
    assert _sessions(db_path)[-1]["checkin_closes_at"] is None


def test_api_002_htmx_hall_link_gets_the_page_with_the_list(client, db_path, clock):
    clock("2027-03-06T15:00:00Z")
    _log_in(client, *ADMIN)
    row = _added(client, db_path)
    response = _hall_link(client, row, **{"HX-Request": "true"})
    assert response.status_code == 200
    assert 'id="sessions"' in response.text


def test_api_005_hall_link_for_an_unknown_session_is_not_found(client):
    _log_in(client, *ADMIN)
    response = _post(client, "/admin/sessions/nosuchsession/hall-link", CLOSE_FORM)
    assert response.status_code == 404
    assert 'data-error-code="NOT_FOUND"' in response.text


def test_game_028_usher_cannot_make_a_hall_link(client, db_path):
    _log_in(client, *ADMIN)
    row = _added(client, db_path)
    client.cookies.clear()
    client.get("/staff/login")
    _log_in(client, *USHER)
    assert _hall_link(client, row).status_code == 403
    assert _sessions(db_path)[-1]["checkin_closes_at"] is None


def test_arch_038_hall_link_needs_csrf(client, db_path):
    _log_in(client, *ADMIN)
    row = _added(client, db_path)
    response = client.post(
        f"/admin/sessions/{row['public_id']}/hall-link", data=CLOSE_FORM
    )
    assert response.status_code == 400
    assert _sessions(db_path)[-1]["checkin_closes_at"] is None


def test_arch_023_no_signing_key_says_the_link_cant_be_made(
    client, db_path, clock, monkeypatch
):
    clock("2027-03-06T15:00:00Z")
    _log_in(client, *ADMIN)
    row = _added(client, db_path)
    _hall_link(client, row)
    monkeypatch.delenv(qr.KEY_ENV)
    card = _card(client.get("/admin/sessions").text, "Example Session 1")
    assert "data-hall-link" not in card
    assert "Ask Jonathan to set the QR signing key" in card
