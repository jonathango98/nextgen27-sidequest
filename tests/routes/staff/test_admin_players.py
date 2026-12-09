from dataclasses import fields

import pytest
from fastapi.testclient import TestClient

from app.auth import csrf, pin, session, signup
from app.config import load_config
from app.db import connect
from app.main import create_app
from app.services import admin_players, qr
from app.services.game_state import set_state
from app.services.staff import create_account
from tests.conftest import make_fake_pin

# Fake data only (ENG-047, SAFE-030).
FAKE_SESSION_KEY = "test-only-fake-session-key"
FAKE_QR_KEY = "test-only-fake-signing-key"
ADMIN = ("test-admin-1", "test password only 1")
USHER = ("test-usher-1", "test password only 2")
CHURCHES = ("Example Church A", "Example Church B", "Example Church C")
PAGE = "/admin/players"


@pytest.fixture
def db_path(tmp_path):
    return tmp_path / "admin-players.db"


@pytest.fixture
def new_pin(cfg_auth):
    return make_fake_pin(cfg_auth["pin_digits"], start=7)


@pytest.fixture
def client(monkeypatch, db_path, fake_pin):
    monkeypatch.setenv("SQ_DB_PATH", str(db_path))
    monkeypatch.setenv(session.KEY_ENV, FAKE_SESSION_KEY)
    monkeypatch.setenv(qr.KEY_ENV, FAKE_QR_KEY)
    with TestClient(
        create_app(), base_url="https://testserver", follow_redirects=False
    ) as c:
        conn = connect(db_path)
        create_account(conn, *ADMIN, "admin")
        create_account(conn, *USHER, "usher")
        ids = [
            conn.execute("INSERT INTO church (name) VALUES (?)", (n,)).lastrowid
            for n in CHURCHES
        ]
        conn.execute("UPDATE church SET is_hidden = 1 WHERE id = ?", (ids[2],))
        for first, last, church in (
            ("Test", "Player 1", ids[0]),
            ("Test", "Player 1", ids[1]),  # same name at another church (DATA-016)
        ):
            details = signup.Details(first, last, church, True)  # under 18, never shown
            signup.create_player(conn, details, fake_pin, load_config())
        conn.close()
        c.get("/staff/login")  # sets the CSRF cookie
        yield c


def _log_in(client, account=ADMIN):
    username, password = account
    response = client.post(
        "/staff/login",
        data={
            "username": username,
            "password": password,
            "csrf_token": client.cookies[csrf.COOKIE],
        },
    )
    assert response.status_code == 303


def _db(db_path, sql, params=()):
    conn = connect(db_path)
    try:
        return conn.execute(sql, params).fetchall()
    finally:
        conn.close()


def _player(db_path, church="Example Church A"):
    return _db(
        db_path,
        "SELECT p.* FROM player p JOIN church c ON c.id = p.church_id WHERE c.name = ?"
        " ORDER BY p.id LIMIT 1",
        (church,),
    )[0]


def _church_id(db_path, name):
    return _db(db_path, "SELECT id FROM church WHERE name = ?", (name,))[0]["id"]


def _post(client, path, data):
    return client.post(path, data={**data, "csrf_token": client.cookies[csrf.COOKIE]})


def _reset(client, public_id, pin_text, again=None):
    return _post(
        client,
        f"{PAGE}/{public_id}/reset-pin",
        {"pin": pin_text, "pin_again": pin_text if again is None else again},
    )


def _move(client, public_id, church_id):
    return _post(client, f"{PAGE}/{public_id}/church", {"church_id": str(church_id)})


def _lock(db_path, cfg_auth):
    conn = connect(db_path)
    conn.execute(
        "UPDATE player SET failed_pin_attempts = ?,"
        " locked_at = strftime('%Y-%m-%dT%H:%M:%SZ', 'now')",
        (cfg_auth["pin_max_attempts"],),
    )
    conn.close()


def _audit(db_path):
    return [
        tuple(r)
        for r in _db(
            db_path,
            "SELECT actor_type, action, target_type, target_id, reason FROM audit_log"
            " WHERE action IN ('pin_reset', 'church_fix') ORDER BY id",
        )
    ]


def test_game_110_admin_console_links_to_players(client):
    _log_in(client)
    assert f'href="{PAGE}"' in client.get("/admin").text


def test_safe_004_admin_search_shows_full_last_name(client):
    _log_in(client)
    response = client.get(PAGE, params={"q": "Test Pl"})
    assert response.status_code == 200
    assert "Test Player 1 · Example Church A" in response.text
    assert "Test Player 1 · Example Church B" in response.text
    assert response.headers["cache-control"] == "no-store"


def test_game_110_search_with_no_query_lists_nobody(client):
    _log_in(client)
    assert "?player=" not in client.get(PAGE).text


def test_game_110_picked_player_shows_details_score_and_lock(client, db_path, cfg_auth):
    _log_in(client)
    player = _player(db_path)
    page = client.get(PAGE, params={"player": player["public_id"]}).text
    assert "<h2>Test Player 1</h2>" in page
    assert "Example Church A" in page
    assert "Locked" not in page
    _lock(db_path, cfg_auth)
    assert "Locked" in client.get(PAGE, params={"player": player["public_id"]}).text


def test_game_110_picked_player_shows_their_score(client, db_path):
    _log_in(client)
    player = _player(db_path)
    score = _db(
        db_path,
        "SELECT coalesce(sum(amount), 0) AS s FROM point_ledger WHERE player_id = ?",
        (player["id"],),
    )[0]["s"]
    page = client.get(PAGE, params={"player": player["public_id"]}).text
    assert f"{score} points" in page


def test_safe_022_admin_page_says_unlocked_once_the_wait_is_over(
    client, db_path, cfg_auth
):
    _log_in(client)
    conn = connect(db_path)
    conn.execute(
        "UPDATE player SET locked_at = strftime('%Y-%m-%dT%H:%M:%SZ', 'now', ?)",
        (f"-{cfg_auth['auto_unlock_minutes'] + 1} minutes",),
    )
    conn.close()
    page = client.get(PAGE, params={"player": _player(db_path)["public_id"]}).text
    assert "Locked" not in page


def test_safe_028_admin_view_never_reads_the_under_18_answer_or_pin():
    names = {f.name for f in fields(admin_players.PlayerForAdmin)}
    assert not names & {"is_under_18", "pin_hash", "failed_pin_attempts", "locked_at"}


def test_safe_028_admin_page_never_shows_the_pin_hash(client, db_path):
    _log_in(client)
    player = _player(db_path)
    page = client.get(PAGE, params={"player": player["public_id"]}).text
    assert player["pin_hash"] not in page


def test_game_110_unknown_player_is_not_found(client):
    _log_in(client)
    response = client.get(PAGE, params={"player": "nobody"})
    assert response.status_code == 404
    assert 'data-error-code="NOT_FOUND"' in response.text


def test_safe_023_reset_pin_unlocks_and_the_new_pin_logs_in(
    client, db_path, cfg_auth, fake_pin, new_pin
):
    _lock(db_path, cfg_auth)
    _log_in(client)
    player = _player(db_path)
    response = _reset(client, player["public_id"], new_pin)
    assert response.status_code == 303
    assert response.headers["location"].startswith(f"{PAGE}?player=")
    after = _player(db_path)
    assert (after["locked_at"], after["failed_pin_attempts"]) == (None, 0)
    assert pin.verify_pin(new_pin, after["pin_hash"])
    assert not pin.verify_pin(fake_pin, after["pin_hash"])
    # The other player with the same name is untouched.
    assert pin.verify_pin(fake_pin, _player(db_path, "Example Church B")["pin_hash"])
    assert "New PIN saved." in client.get(response.headers["location"]).text


@pytest.mark.parametrize("bad", ["short", "mismatch"])
def test_safe_021_reset_refuses_a_bad_pin_and_keeps_the_old_one(
    client, db_path, cfg_auth, fake_pin, new_pin, bad
):
    _log_in(client)
    player = _player(db_path)
    if bad == "short":
        response = _reset(client, player["public_id"], new_pin[:-1])
    else:
        response = _reset(client, player["public_id"], new_pin, again=fake_pin)
    assert response.status_code == 400
    assert 'data-error-code="BAD_INPUT"' in response.text
    assert new_pin not in response.text  # never sent back (SAFE-021)
    assert _player(db_path)["pin_hash"] == player["pin_hash"]
    assert _audit(db_path) == []


def test_safe_023_resetting_an_unknown_player_is_not_found(client, db_path, new_pin):
    _log_in(client)
    assert _reset(client, "nobody", new_pin).status_code == 404
    assert _audit(db_path) == []


def test_data_012_admin_changes_a_church(client, db_path):
    _log_in(client)
    player = _player(db_path)
    church_c = _church_id(db_path, "Example Church C")
    conn = connect(db_path)
    conn.execute("UPDATE church SET is_hidden = 0 WHERE id = ?", (church_c,))
    conn.close()
    response = _move(client, player["public_id"], church_c)
    assert response.status_code == 303
    rows = _db(db_path, "SELECT church_id FROM player WHERE id = ?", (player["id"],))
    assert rows[0]["church_id"] == church_c
    assert "Church changed." in client.get(response.headers["location"]).text


def test_data_012_player_sees_the_new_church_in_the_home_menu(
    client, db_path, fake_pin
):
    _log_in(client)
    player = _player(db_path)
    church_c = _church_id(db_path, "Example Church C")
    conn = connect(db_path)
    conn.execute("UPDATE church SET is_hidden = 0 WHERE id = ?", (church_c,))
    conn.close()
    _move(client, player["public_id"], church_c)
    logged_in = _post(
        client,
        "/login",
        {
            "first_name": "Test",
            "last_name": "Player 1",
            "church_id": str(church_c),
            "pin": fake_pin,
        },
    )
    assert logged_in.status_code == 303
    assert '<p class="menu-label">Test · Example Church C</p>' in client.get("/").text


def test_data_016_church_change_refuses_a_name_already_at_that_church(client, db_path):
    _log_in(client)
    player = _player(db_path)
    response = _move(
        client, player["public_id"], _church_id(db_path, "Example Church B")
    )
    assert response.status_code == 400
    assert "already at that church" in response.text
    assert _player(db_path)["church_id"] == player["church_id"]
    assert _audit(db_path) == []


@pytest.mark.parametrize("church", ["Example Church C", "unknown", "text"])
def test_game_110_church_change_refuses_a_hidden_or_unknown_church(
    client, db_path, church
):
    _log_in(client)
    player = _player(db_path)
    church_id = {
        "Example Church C": _church_id(db_path, "Example Church C"),
        "unknown": 999,
        "text": "abc",
    }[church]
    response = _move(client, player["public_id"], church_id)
    assert response.status_code == 400
    assert "Please pick a church from the list." in response.text
    assert _player(db_path)["church_id"] == player["church_id"]


def test_data_012_same_church_changes_nothing(client, db_path):
    _log_in(client)
    player = _player(db_path)
    assert _move(client, player["public_id"], player["church_id"]).status_code == 303
    assert _audit(db_path) == []


def test_arch_050_reset_and_church_change_write_audit_rows(client, db_path, new_pin):
    _log_in(client)
    player = _player(db_path)
    church_c = _church_id(db_path, "Example Church C")
    conn = connect(db_path)
    conn.execute("UPDATE church SET is_hidden = 0 WHERE id = ?", (church_c,))
    conn.close()
    _reset(client, player["public_id"], new_pin)
    _move(client, player["public_id"], church_c)
    assert _audit(db_path) == [
        ("admin", "pin_reset", "player", player["id"], None),
        ("admin", "church_fix", "player", player["id"], None),
    ]


@pytest.mark.parametrize("action", ["page", "reset", "church"])
def test_safe_023_usher_cannot_open_or_use_the_players_page(
    client, db_path, new_pin, action
):
    _log_in(client, USHER)
    player = _player(db_path)
    response = {
        "page": lambda: client.get(PAGE, params={"q": "Test"}),
        "reset": lambda: _reset(client, player["public_id"], new_pin),
        "church": lambda: _move(
            client, player["public_id"], _church_id(db_path, "Example Church C")
        ),
    }[action]()
    assert response.status_code == 403
    assert 'data-error-code="WRONG_ROLE"' in response.text
    assert "Player 1" not in response.text
    assert tuple(_player(db_path)) == tuple(player)


def test_arch_035_logged_out_goes_to_staff_login(client):
    response = client.get(PAGE)
    assert (response.status_code, response.headers["location"]) == (303, "/staff/login")


def test_arch_038_player_fixes_need_csrf(client, db_path, new_pin):
    _log_in(client)
    player = _player(db_path)
    response = client.post(
        f"{PAGE}/{player['public_id']}/reset-pin",
        data={"pin": new_pin, "pin_again": new_pin},
    )
    assert response.status_code == 400
    assert _player(db_path)["pin_hash"] == player["pin_hash"]


# An amount an admin might type, from config so no game number is hardcoded (AI-013).
AMOUNT = load_config()["points"]["connect_other_church"]


def _score(db_path, player_id):
    return _db(
        db_path,
        "SELECT coalesce(sum(amount), 0) FROM point_ledger WHERE player_id = ?",
        (player_id,),
    )[0][0]


def _points(client, public_id, path, amount, note="Test reason"):
    return _post(
        client, f"{PAGE}/{public_id}/{path}", {"amount": str(amount), "note": note}
    )


def _undo(client, public_id, entry, note=""):
    return _post(
        client, f"{PAGE}/{public_id}/undo", {"entry": str(entry), "note": note}
    )


def _last_entry(db_path, player_id):
    return _db(
        db_path,
        "SELECT * FROM point_ledger WHERE player_id = ? ORDER BY id DESC LIMIT 1",
        (player_id,),
    )[0]


def test_game_111_admin_awards_then_revokes_with_a_reason(client, db_path):
    _log_in(client)
    player = _player(db_path)
    before = _score(db_path, player["id"])
    response = _points(client, player["public_id"], "award", AMOUNT, "paper fallback")
    assert response.status_code == 303
    assert "done=award" in response.headers["location"]
    assert _score(db_path, player["id"]) == before + AMOUNT
    page = client.get(response.headers["location"])
    assert "Points added." in page.text
    assert "paper fallback" in page.text
    response = _points(client, player["public_id"], "revoke", AMOUNT)
    assert "done=revoke" in response.headers["location"]
    assert _score(db_path, player["id"]) == before
    actions = _db(
        db_path,
        "SELECT actor_type, action, reason FROM audit_log"
        " WHERE action LIKE 'manual_%' ORDER BY id",
    )
    assert [tuple(a) for a in actions] == [
        ("admin", "manual_award", "paper fallback"),
        ("admin", "manual_revoke", "Test reason"),
    ]


@pytest.mark.parametrize(
    ("amount", "note"),
    [
        (AMOUNT, ""),
        (AMOUNT, "   "),
        (0, "x"),
        (-AMOUNT, "x"),
        ("ten", "x"),
        ("1234567", "x"),
    ],
)
def test_game_111_award_refuses_no_reason_or_a_bad_amount(
    client, db_path, amount, note
):
    _log_in(client)
    player = _player(db_path)
    before = _score(db_path, player["id"])
    response = _points(client, player["public_id"], "award", amount, note)
    assert response.status_code == 400
    assert 'data-error-code="BAD_INPUT"' in response.text
    assert _score(db_path, player["id"]) == before


def test_game_114_revoke_refuses_more_than_the_player_has(client, db_path):
    _log_in(client)
    player = _player(db_path)
    before = _score(db_path, player["id"])
    response = _points(client, player["public_id"], "revoke", before + 1)
    assert response.status_code == 400
    assert f"They only have {before} points." in response.text
    assert _score(db_path, player["id"]) == before


@pytest.mark.parametrize("state", ["paused", "off"])
def test_game_103_admin_changes_points_while_paused_or_off(client, db_path, state):
    _log_in(client)
    conn = connect(db_path)
    set_state(conn, state)
    conn.close()
    player = _player(db_path)
    before = _score(db_path, player["id"])
    assert _points(client, player["public_id"], "award", AMOUNT).status_code == 303
    assert _points(client, player["public_id"], "revoke", AMOUNT).status_code == 303
    entry = _last_entry(db_path, player["id"])["id"]
    assert _undo(client, player["public_id"], entry).status_code == 303
    assert _score(db_path, player["id"]) == before + AMOUNT


def test_dec_085_admin_undoes_one_entry_once(client, db_path):
    _log_in(client)
    player = _player(db_path)
    before = _score(db_path, player["id"])
    _points(client, player["public_id"], "award", AMOUNT)
    entry = _last_entry(db_path, player["id"])["id"]
    response = _undo(client, player["public_id"], entry)
    assert "done=undo" in response.headers["location"]
    assert _score(db_path, player["id"]) == before
    page = client.get(response.headers["location"])
    assert "Entry undone." in page.text
    assert f"Undo of entry {entry}" in page.text
    assert "Undone" in page.text
    again = _undo(client, player["public_id"], entry)
    assert again.status_code == 400
    assert "already undone" in again.text
    assert _score(db_path, player["id"]) == before


@pytest.mark.parametrize("entry", ["", "abc", "9" * 30, "999999"])
def test_dec_085_undo_refuses_a_bad_or_unknown_entry(client, db_path, entry):
    _log_in(client)
    player = _player(db_path)
    before = _score(db_path, player["id"])
    response = _undo(client, player["public_id"], entry)
    assert response.status_code == 400
    assert 'data-error-code="BAD_INPUT"' in response.text
    assert _score(db_path, player["id"]) == before


def test_dec_085_undo_refuses_another_players_entry(client, db_path):
    _log_in(client)
    player = _player(db_path)
    other = _player(db_path, "Example Church B")
    _points(client, other["public_id"], "award", AMOUNT)
    entry = _last_entry(db_path, other["id"])["id"]
    other_before = _score(db_path, other["id"])
    assert _undo(client, player["public_id"], entry).status_code == 400
    assert _score(db_path, other["id"]) == other_before


@pytest.mark.parametrize("path", ["award", "revoke", "undo"])
def test_game_110_usher_cannot_change_points(client, db_path, path):
    _log_in(client, USHER)
    player = _player(db_path)
    before = _score(db_path, player["id"])
    response = _post(
        client,
        f"{PAGE}/{player['public_id']}/{path}",
        {"amount": str(AMOUNT), "note": "x", "entry": "1"},
    )
    assert response.status_code == 403
    assert _score(db_path, player["id"]) == before


def test_arch_038_points_changes_need_csrf(client, db_path):
    _log_in(client)
    player = _player(db_path)
    before = _score(db_path, player["id"])
    response = client.post(
        f"{PAGE}/{player['public_id']}/award", data={"amount": str(AMOUNT), "note": "x"}
    )
    assert response.status_code == 400
    assert _score(db_path, player["id"]) == before
