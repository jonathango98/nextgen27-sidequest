import re

import pytest
from fastapi.testclient import TestClient

from app.auth import csrf, session
from app.config import load_config
from app.db import connect
from app.main import create_app
from app.routes.staff import console
from app.services import audit, qr
from app.services.staff import create_account
from tests.conftest import seed_fake_players

# Fake data only (ENG-047, SAFE-030).
FAKE_SESSION_KEY = "test-only-fake-session-key"
FAKE_QR_KEY = "test-only-fake-signing-key"
ADMIN = ("test-admin-1", "test password only 1")
PLAYER_ID = "testpid01"
SIDE = '<div class="admin-side" hidden>'
SHEET = "/static/css/admin-desktop.css"
PAGES = ("/admin", "/admin/sessions", "/admin/players", "/admin/audit")


@pytest.fixture
def db_path(tmp_path):
    return tmp_path / "admin-desktop.db"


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
        conn.close()
        c.get("/staff/login")  # sets the CSRF cookie
        yield c


@pytest.fixture
def conn(client, db_path):
    c = connect(db_path)
    yield c
    c.close()


def _log_in(client):
    response = client.post(
        "/staff/login",
        data={
            "username": ADMIN[0],
            "password": ADMIN[1],
            "csrf_token": client.cookies[csrf.COOKIE],
        },
    )
    assert response.status_code == 303


def _link(html, href):
    """The menu link to `href`, as its opening tag."""
    menu = html[html.index(SIDE) :]
    return re.search(rf'<a href="{re.escape(href)}"[^>]*>', menu).group(0)


def test_ui_060_admin_pages_get_the_menu_and_laptop_styles(client):
    _log_in(client)
    width = load_config()["ui"]["admin_desktop_min_px"]
    for page in PAGES:
        html = client.get(page).text
        assert SIDE in html, page
        assert re.search(r"<body[^>]*admin-frame", html), page
        assert re.search(
            rf'<link rel="stylesheet" media="\(min-width: {width}px\)"'
            rf' href="{SHEET}\?v=',
            html,
        ), page
    # The menu lists every admin page.
    html = client.get("/admin").text
    for href in (
        "/admin",
        "/admin/review",
        "/admin/sessions",
        "/admin/players",
        "/admin/audit",
        "/admin/staff",
        "/admin/churches",
        "/admin/booths",
        "/admin/hidden-items",
        "/admin#main-screen",
        "/usher",
    ):
        assert f'<a href="{href}"' in html, href


def test_ui_060_current_page_is_marked(client):
    _log_in(client)
    current = 'aria-current="page"'
    assert current in _link(client.get("/admin/sessions").text, "/admin/sessions")
    assert current not in _link(client.get("/admin/sessions").text, "/admin")
    assert current in _link(client.get("/admin").text, "/admin")
    activity = client.get("/admin/activity").text
    assert current in _link(activity, "/admin/audit")
    assert current in _link(client.get("/admin/audit").text, "/admin/audit")


def test_ui_060_usher_console_and_player_pages_get_no_menu(client, db_path):
    _log_in(client)
    seed_fake_players(db_path, PLAYER_ID)
    pages = [client.get("/usher")]
    client.cookies.delete(session.COOKIE)
    pages.append(client.get("/staff/login"))
    client.cookies.set(
        session.COOKIE, f"{PLAYER_ID}.{session.sign('session', PLAYER_ID)}"
    )
    pages.append(client.get("/quests"))
    pages.append(client.get("/no-such-page"))  # an error page
    for response in pages:
        assert "admin-side" not in response.text, response.url
        assert SHEET not in response.text, response.url
        assert "admin-frame" not in response.text, response.url
    assert pages[0].status_code == 200 and pages[2].status_code == 200


def test_ui_060_review_count_only_on_dashboard(client, conn, db_path):
    ids = list(seed_fake_players(db_path, "pub-1").values())
    s = conn.execute(
        "INSERT INTO session (public_id, title, ended_at)"
        " VALUES ('pub-s1', 'Example Session 1', '2027-03-05T10:00:00Z')"
    ).lastrowid
    conn.execute(
        "INSERT INTO takeaway (public_id, player_id, session_id, text, visibility, review_status)"
        " VALUES ('note-1', ?, ?, 'Example takeaway from Test Player 1.', 'shared_named', 'pending')",
        (ids[0], s),
    )
    _log_in(client)
    assert 'class="admin-side-count"' in client.get("/admin").text
    assert 'class="admin-side-count"' not in client.get("/admin/sessions").text
    assert 'class="admin-side-count"' not in client.get("/admin/review").text


def test_ui_060_dashboard_lists_recent_log_waiting_notes_and_busy_players(
    client, conn, db_path
):
    for n in range(console.DASH_LOG_ROWS + 2):
        audit.record(conn, actor_type="system", actor_id=None, action=f"test_act_{n}")
    ids = list(
        seed_fake_players(
            db_path, *(f"pub-{n}" for n in range(console.DASH_BUSY + 2))
        ).values()
    )
    hub = ids[0]
    for other in ids[1:]:
        low, high = sorted((hub, other))
        conn.execute(
            "INSERT INTO connection (player_low_id, player_high_id, scanner_id, is_same_church, created_at)"
            " VALUES (?, ?, ?, 1, '2027-03-05T10:00:00Z')",
            (low, high, hub),
        )
    s = conn.execute(
        "INSERT INTO session (public_id, title, ended_at)"
        " VALUES ('pub-s1', 'Example Session 1', '2027-03-05T10:00:00Z')"
    ).lastrowid
    waiting = console.DASH_NOTES + 2
    for n in range(waiting):
        conn.execute(
            "INSERT INTO takeaway (public_id, player_id, session_id, text, visibility, review_status)"
            " VALUES (?, ?, ?, ?, 'shared_named', 'pending')",
            (f"note-{n}", hub, s, f"Example takeaway {n} from Test Player 1."),
        )
    _log_in(client)
    html = client.get("/admin").text
    dash = html[html.index('<div class="dash" hidden>') :]
    assert len(re.findall(r"<li data-entry=", dash)) == console.DASH_LOG_ROWS
    assert len(re.findall(r"<li data-note=", dash)) == console.DASH_NOTES
    assert len(re.findall(r"<li data-busy>", dash)) == console.DASH_BUSY
    assert f"<strong>{waiting}</strong> waiting" in dash
    # Newest log entry first (ARCH-050): the last one written is on the list, the first is not.
    assert f"test act {console.DASH_LOG_ROWS + 1}" in dash
    assert "test act 0<" not in dash
    # SAFE-007: the oldest waiting note comes first.
    assert dash.index('data-note="note-0"') < dash.index('data-note="note-1"')


def test_ui_060_htmx_game_switch_returns_panel_without_dashboard(client):
    _log_in(client)
    response = client.post(
        "/admin/game-state",
        data={"state": "paused", "csrf_token": client.cookies[csrf.COOKIE]},
        headers={"HX-Request": "true"},
    )
    assert response.status_code == 200
    assert '<section id="game-state"' in response.text
    assert "dash" not in response.text.replace("dashboard", "")
    assert "admin-side" not in response.text


def test_ui_060_log_pages_have_log_out(client):
    _log_in(client)
    for page in ("/admin/audit", "/admin/activity"):
        html = client.get(page).text
        menu = html[html.index(SIDE) : html.index('<main class="content"')]
        assert 'action="/logout"' in menu, page
        assert "Log out" in menu, page


def test_ui_060_players_search_stays_beside_picked_player(client, conn, db_path):
    from app.auth import signup
    from tests.conftest import make_fake_pin

    cfg = load_config()
    church = conn.execute(
        "INSERT INTO church (name) VALUES ('Example Church A')"
    ).lastrowid
    pin = make_fake_pin(cfg["auth"]["pin_digits"])
    signup.create_player(
        conn, signup.Details("Test", "Player 1", church, False), pin, cfg
    )
    public_id = conn.execute("SELECT public_id FROM player").fetchone()[0]
    _log_in(client)
    # Nobody picked: the search shows.
    plain = client.get("/admin/players", params={"q": "Test"}).text
    assert 'class="player-search stack" aria-label="Find a player">' in plain
    assert "player-detail" not in plain
    # Picked: both sit on the page, the search hidden on phones' flow, links keep the query.
    page = client.get("/admin/players", params={"player": public_id, "q": "Test"}).text
    assert re.search(r'<section class="player-search[^>]*\bhidden>', page)
    assert '<section class="player-detail' in page
    link = re.search(rf'<a href="([^"]*player={public_id}[^"]*)"[^>]*>', page).group(0)
    assert "q=Test" in link
    assert 'aria-current="page"' in link


def test_ui_060_dashboard_is_never_cached(client):
    # Waiting notes and names show here, so Back after Log out on a shared laptop must not show them.
    _log_in(client)
    assert client.get("/admin").headers["cache-control"] == "no-store"


def test_ui_060_menu_has_a_skip_link_to_the_page(client):
    _log_in(client)
    html = client.get("/admin/sessions").text
    assert '<a class="admin-skip" href="#page">' in html
    assert '<main class="content" id="page">' in html
