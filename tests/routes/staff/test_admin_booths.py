import re

import pytest
from fastapi.testclient import TestClient

from app.auth import csrf, session
from app.db import connect
from app.main import create_app
from app.services import qr
from app.services.staff import create_account

# Fake data only (ENG-047, SAFE-030).
FAKE_SESSION_KEY = "test-only-fake-session-key"
FAKE_QR_KEY = "test-only-fake-signing-key"
ADMIN = ("test-admin-1", "test password only 1")
USHER = ("test-usher-1", "test password only 2")


@pytest.fixture
def db_path(tmp_path):
    return tmp_path / "admin-booths.db"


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


def _post(client, path, data, **kwargs):
    return client.post(
        path, data={**data, "csrf_token": client.cookies[csrf.COOKIE]}, **kwargs
    )


def _db(db_path, sql, params=()):
    conn = connect(db_path)
    try:
        return conn.execute(sql, params).fetchall()
    finally:
        conn.close()


def _booth_names(db_path):
    return [r["name"] for r in _db(db_path, "SELECT name FROM booth ORDER BY id")]


def _item_numbers(db_path):
    rows = _db(db_path, "SELECT item_number FROM hidden_item ORDER BY item_number")
    return [r["item_number"] for r in rows]


# Booths


def test_game_110_admin_adds_a_booth(client, db_path):
    _log_in(client)
    response = _post(client, "/admin/booths", {"name": "Example Booth A"})
    # Back to the list, so a refresh can't add the booth twice.
    assert (response.status_code, response.headers["location"]) == (
        303,
        "/admin/booths",
    )
    assert _booth_names(db_path) == ["Example Booth A"]
    assert "Example Booth A" in client.get("/admin/booths").text
    actions = [r["action"] for r in _db(db_path, "SELECT action FROM audit_log")]
    assert "booth_add" in actions  # ARCH-050


def test_game_110_refused_booth_keeps_the_typed_name(client, db_path):
    _log_in(client)
    _post(client, "/admin/booths", {"name": "Example Booth A"})
    response = _post(client, "/admin/booths", {"name": "example booth a"})
    assert response.status_code == 400
    assert 'data-error-code="BAD_INPUT"' in response.text
    assert 'value="example booth a"' in response.text
    assert _booth_names(db_path) == ["Example Booth A"]


def test_game_110_admin_renames_a_booth(client, db_path):
    _log_in(client)
    _post(client, "/admin/booths", {"name": "Example Booth A"})
    booth = _db(db_path, "SELECT id FROM booth")[0]["id"]
    response = _post(
        client, "/admin/booths", {"booth": str(booth), "name": "Example Booth C"}
    )
    assert response.status_code == 303
    assert _booth_names(db_path) == ["Example Booth C"]


@pytest.mark.parametrize("booth", ["999", "abc", "-1"])
def test_game_110_rename_a_missing_booth(client, booth):
    _log_in(client)
    response = _post(client, "/admin/booths", {"booth": booth, "name": "Example"})
    assert response.status_code == 404


# Hidden item numbers


def test_game_110_admin_adds_item_numbers(client, db_path):
    _log_in(client)
    for number in ("12", "3"):
        response = _post(
            client, "/admin/hidden-items", {"action": "add", "number": number}
        )
        assert response.status_code == 303
    assert _item_numbers(db_path) == [3, 12]
    page = client.get("/admin/hidden-items").text
    assert "Item 3" in page and "Item 12" in page


def test_data_025_same_item_number_is_refused(client, db_path):
    _log_in(client)
    _post(client, "/admin/hidden-items", {"action": "add", "number": "7"})
    response = _post(client, "/admin/hidden-items", {"action": "add", "number": "7"})
    assert response.status_code == 400
    assert "Item 7 is already in the list." in response.text
    assert _item_numbers(db_path) == [7]


def test_game_110_admin_removes_an_unclaimed_number(client, db_path):
    _log_in(client)
    _post(client, "/admin/hidden-items", {"action": "add", "number": "7"})
    item = _db(db_path, "SELECT id FROM hidden_item")[0]["id"]
    response = _post(
        client,
        "/admin/hidden-items",
        {"action": "remove", "item": str(item)},
        headers={"HX-Request": "true"},
    )
    assert response.status_code == 200
    assert "Item 7 is out of the list." in response.text
    assert _item_numbers(db_path) == []


def test_game_043_turned_in_item_cannot_be_removed(client, db_path):
    _log_in(client)
    _post(client, "/admin/hidden-items", {"action": "add", "number": "7"})
    conn = connect(db_path)
    try:
        church = conn.execute(
            "INSERT INTO church (name) VALUES ('Example Church A')"
        ).lastrowid
        player = conn.execute(
            "INSERT INTO player"
            " (public_id, first_name, last_name, church_id, is_under_18, pin_hash)"
            " VALUES ('testpid01', 'Test', 'Player 1', ?, 0, 'not-a-real-hash')",
            (church,),
        ).lastrowid
        conn.execute(
            "UPDATE hidden_item SET claimed_by = ?, claimed_at = 'x', recorded_by = 1",
            (player,),
        )
        item = conn.execute("SELECT id FROM hidden_item").fetchone()["id"]
    finally:
        conn.close()
    page = client.get("/admin/hidden-items").text
    assert "Turned in" in page
    response = _post(
        client, "/admin/hidden-items", {"action": "remove", "item": str(item)}
    )
    assert response.status_code == 409
    assert 'data-error-code="ITEM_CLAIMED"' in response.text
    assert _item_numbers(db_path) == [7]


def test_safe_010_item_page_has_no_place_for_a_location(client):
    _log_in(client)
    _post(client, "/admin/hidden-items", {"action": "add", "number": "7"})
    page = client.get("/admin/hidden-items").text
    # Every field on the page, with an item listed so its Remove form shows too.
    fields = set(re.findall(r'<(?:input|select|textarea)[^>]*\bname="([^"]+)"', page))
    assert fields == {"csrf_token", "action", "number", "item"}


# Who may use these pages


@pytest.mark.parametrize("path", ["/admin/booths", "/admin/hidden-items"])
def test_game_110_ushers_are_refused(client, db_path, path):
    _log_in(client, USHER)
    assert client.get(path).status_code == 403
    response = _post(client, path, {"name": "Example Booth A", "number": "1"})
    assert response.status_code == 403
    assert _booth_names(db_path) == [] and _item_numbers(db_path) == []


@pytest.mark.parametrize("path", ["/admin/booths", "/admin/hidden-items"])
def test_game_110_logged_out_goes_to_staff_login(client, path):
    response = client.get(path)
    assert response.status_code == 303
    assert response.headers["location"].startswith("/staff/login")


def test_game_110_console_links_to_both_pages(client):
    _log_in(client)
    page = client.get("/admin").text
    assert 'href="/admin/booths"' in page and 'href="/admin/hidden-items"' in page
