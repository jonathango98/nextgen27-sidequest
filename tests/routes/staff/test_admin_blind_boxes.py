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
    return tmp_path / "admin-blind-boxes.db"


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


def _post(client, path, data=None, htmx=True):
    return client.post(
        path,
        data={**(data or {}), "csrf_token": client.cookies[csrf.COOKIE]},
        headers={"HX-Request": "true"} if htmx else {},
    )


def _switches(db_path):
    conn = connect(db_path)
    try:
        row = conn.execute(
            "SELECT redemption_closed_at, blind_boxes_out FROM game_state"
        ).fetchone()
        return row["redemption_closed_at"], row["blind_boxes_out"]
    finally:
        conn.close()


def test_game_076_admin_marks_ran_out_and_back_in_stock(client, db_path):
    _log_in(client)
    response = _post(client, "/admin/blind-box/out", {"out": "1"})
    assert response.status_code == 200
    assert 'id="blind-boxes"' in response.text  # HTMX gets only the panel
    assert "Marked ran out." in response.text
    assert ">Back in stock</button>" in response.text
    assert _switches(db_path)[1] == 1
    response = _post(client, "/admin/blind-box/out", {"out": "0"})
    assert ">Blind boxes ran out</button>" in response.text
    assert _switches(db_path)[1] == 0


def test_game_076_ran_out_asks_first_but_back_in_stock_does_not(client):
    _log_in(client)
    page = client.get("/admin").text
    assert 'hx-confirm="Mark the blind boxes as ran out?' in page
    panel = _post(client, "/admin/blind-box/out", {"out": "1"}).text
    out_form = panel[panel.index('action="/admin/blind-box/out"') :].split(">")[0]
    assert "hx-confirm" not in out_form


@pytest.mark.parametrize("value", ["", "yes", "2"])
def test_game_076_unknown_value_changes_nothing(client, db_path, value):
    _log_in(client)
    response = _post(client, "/admin/blind-box/out", {"out": value})
    assert response.status_code == 400
    assert _switches(db_path)[1] == 0


def test_game_078_admin_closes_redemption_once(client, db_path):
    _log_in(client)
    page = client.get("/admin").text
    assert "can&#39;t be undone" in page or "can't be undone" in page
    response = _post(client, "/admin/redemption/close")
    assert response.status_code == 200
    assert "Collecting closed" in response.text
    assert (
        ">Close redemption</button>" not in response.text
    )  # no reopen, no second close
    assert _switches(db_path)[0] is not None


def test_api_007_buttons_work_without_javascript(client, db_path):
    _log_in(client)
    response = _post(client, "/admin/blind-box/out", {"out": "1"}, htmx=False)
    assert (response.status_code, response.headers["location"]) == (303, "/admin")
    response = _post(client, "/admin/redemption/close", htmx=False)
    assert (response.status_code, response.headers["location"]) == (303, "/admin")
    assert _switches(db_path)[0] is not None and _switches(db_path)[1] == 1


@pytest.mark.parametrize(
    ("path", "data"),
    [("/admin/blind-box/out", {"out": "1"}), ("/admin/redemption/close", {})],
)
def test_game_110_ushers_cannot_press_the_buttons(client, db_path, path, data):
    _log_in(client, USHER)
    assert _post(client, path, data).status_code == 403
    assert _switches(db_path) == (None, 0)


def test_game_110_usher_console_has_no_blind_box_switches(client):
    _log_in(client, USHER)
    page = client.get("/usher").text
    assert "/admin/blind-box/out" not in page and "/admin/redemption/close" not in page


def test_game_077_panel_never_counts_boxes(client):
    _log_in(client)
    panel = _post(client, "/admin/blind-box/out", {"out": "1"}).text
    assert "left" not in panel.lower()
