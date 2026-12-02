from datetime import UTC, datetime, timedelta

from playwright.sync_api import Page, expect

from app.config import load_config
from app.db import connect
from app.services import sessions
from app.services.game_state import set_state
from app.services.staff import create_account

FAKE_PASSWORD = "test password only 1"  # fake data (ENG-047)


def _fits(page: Page):
    width = load_config()["ui"]["min_viewport_px"]  # UI-002
    assert page.evaluate("document.documentElement.scrollWidth") <= width


def _set(test_db_path, state):
    conn = connect(test_db_path)
    try:
        set_state(conn, state)
    finally:
        conn.close()


def test_game_026_admin_adds_edits_and_ends_a_session_at_min_width(
    page: Page, live_server, test_db_path, browser_name, tmp_path
):
    # The test server's database is shared, so each browser gets its own admin and session.
    username = f"test-admin-sessions-{browser_name}"
    title = f"Example Session 1 {browser_name}"
    conn = connect(test_db_path)
    create_account(conn, username, FAKE_PASSWORD, "admin")
    conn.close()
    errors = []
    page.on("console", lambda m: m.type == "error" and errors.append(m.text))

    page.goto(f"{live_server}/staff/login")
    page.get_by_label("Username").fill(username)
    page.get_by_label("Password").fill(FAKE_PASSWORD)
    page.get_by_role("button", name="Log in").click()
    page.wait_for_url(f"{live_server}/admin")
    try:
        _fits(page)
        page.screenshot(path=tmp_path / "admin-console.png", full_page=True)
        page.get_by_role("link", name="Sessions").click()
        page.wait_for_url(f"{live_server}/admin/sessions")
        # GAME-107, OPS-001: says the timetable pause is only a backup.
        expect(
            page.get_by_text("This is only a backup: still press Pause.")
        ).to_be_visible()
        _fits(page)
        page.screenshot(path=tmp_path / "sessions-empty.png", full_page=True)

        # Add, with a start time and check-in minutes (DATA-014, GAME-021).
        page.get_by_text("Add", exact=True).click()
        page.locator("#add-title").fill(title)
        page.locator("#add-starts-at").fill("2027-03-06T09:30")
        page.locator("#add-minutes").fill("15")
        page.get_by_role("button", name="Add session").click()
        card = page.locator("article", has=page.get_by_role("heading", name=title))
        expect(card).to_contain_text("Starts Sat Mar 6, 9:30 AM")
        expect(card).to_contain_text("Check-in opens 15 min before.")
        page.reload()
        expect(card).to_be_visible()
        _fits(page)
        page.screenshot(path=tmp_path / "sessions-added.png", full_page=True)

        # Edit the title in place.
        card.get_by_text("Edit").click()
        card.get_by_label("Title").fill(f"{title}b")
        _fits(page)
        page.screenshot(path=tmp_path / "sessions-editing.png", full_page=True)
        card.get_by_role("button", name="Save").click()
        title = f"{title}b"
        card = page.locator("article", has=page.get_by_role("heading", name=title))
        expect(card).to_be_visible()

        # A refused form says why, in text (UI-051), and the add form stays open.
        page.get_by_text("Add", exact=True).click()
        page.locator("#add-title").fill("Example Session 9")
        page.locator("#add-starts-at").fill("2027-03-06T13:00")
        page.get_by_role("button", name="Add session").click()
        expect(page.get_by_role("alert")).to_contain_text("how many minutes")
        expect(page.locator("#add-title")).to_have_value("Example Session 9")
        _fits(page)
        page.screenshot(path=tmp_path / "sessions-error.png", full_page=True)

        # End session while paused: asks first, turns the game on, opens takeaways (GAME-026).
        _set(test_db_path, "paused")
        page.goto(f"{live_server}/admin/sessions")
        expect(page.locator("[data-state]")).to_have_text("Paused")
        page.evaluate("window.noReload = true")
        page.once("dialog", lambda dialog: dialog.accept())
        card.get_by_role("button", name="End session").click()
        expect(page.get_by_role("status")).to_contain_text("The game is on again")
        expect(page.locator("[data-state]")).to_have_text("On")
        expect(card.locator(".chip")).to_have_text("Ended")
        assert page.evaluate("window.noReload === true")  # HTMX swapped the list
        _fits(page)
        page.screenshot(path=tmp_path / "sessions-ended.png", full_page=True)

        # An ended session has nothing left to end (GAME-026).
        expect(card.get_by_role("button", name="End session")).to_have_count(0)
    finally:
        _set(test_db_path, "on")

    # The browser logs the 400 from the refused form this test asks for on purpose. Anything else
    # is a real console error (ENG-045).
    assert [e for e in errors if "status of 400 " not in e] == []
    assert len(errors) <= 1


def test_game_027_admin_opens_and_closes_check_in_at_min_width(
    page: Page, live_server, test_db_path, browser_name, tmp_path
):
    # The test server's database is shared, so each browser gets its own admin and sessions.
    username = f"test-admin-checkin-{browser_name}"
    untimed = f"Example Session 2 {browser_name}"
    timed = f"Example Session 3 {browser_name}"
    scheduled = f"Example Session 4 {browser_name}"
    now = datetime.now(UTC)
    conn = connect(test_db_path)
    admin_id = create_account(conn, username, FAKE_PASSWORD, "admin")
    sessions.add(conn, sessions.Details(untimed, None, None), admin_id)
    # Starts in 2 hours with check-in 3 hours before, so it is open for the whole test run
    # without reaching the start time, which would pause the shared test server (GAME-107).
    start = (now + timedelta(hours=2)).strftime(sessions.UTC_FORMAT)
    sessions.add(conn, sessions.Details(timed, start, 180), admin_id)
    later = (now + timedelta(days=2)).strftime(sessions.UTC_FORMAT)
    sessions.add(conn, sessions.Details(scheduled, later, 15), admin_id)
    conn.close()
    errors = []
    page.on("console", lambda m: m.type == "error" and errors.append(m.text))

    page.goto(f"{live_server}/staff/login")
    page.get_by_label("Username").fill(username)
    page.get_by_label("Password").fill(FAKE_PASSWORD)
    page.get_by_role("button", name="Log in").click()
    page.wait_for_url(f"{live_server}/admin")
    page.goto(f"{live_server}/admin/sessions")

    def card(title):
        return page.locator("article", has=page.get_by_role("heading", name=title))

    # GAME-021: a timed session opens on its own, and says when.
    expect(card(timed).locator("[data-checkin]")).to_have_text(
        "Check-in is open. It closes at the start time."
    )
    expect(card(scheduled).locator("[data-checkin]")).to_contain_text(
        "Check-in opens on its own at"
    )
    expect(card(scheduled).get_by_role("button", name="Open check-in")).to_have_count(0)
    _fits(page)
    page.screenshot(path=tmp_path / "checkin-list.png", full_page=True)

    # GAME-027: no start time, so an admin opens it by hand. HTMX swaps the list in place.
    page.evaluate("window.noReload = true")
    card(untimed).get_by_role("button", name="Open check-in").click()
    expect(page.get_by_role("status")).to_contain_text(
        f"Check-in for {untimed} is open."
    )
    expect(card(untimed).locator("[data-checkin]")).to_have_text(
        "Check-in is open. It stays open until you close it."
    )
    assert page.evaluate("window.noReload === true")
    _fits(page)
    page.screenshot(path=tmp_path / "checkin-opened.png", full_page=True)

    # GAME-024: closing asks first, and it stays closed.
    page.once("dialog", lambda dialog: dialog.accept())
    card(untimed).get_by_role("button", name="Close check-in").click()
    expect(card(untimed).locator("[data-checkin]")).to_have_text("Check-in is closed.")
    expect(card(untimed).get_by_role("button", name="Open check-in")).to_have_count(0)
    _fits(page)
    page.screenshot(path=tmp_path / "checkin-closed.png", full_page=True)

    # OPS-006: open check-in while paused warns that scans are refused.
    _set(test_db_path, "paused")
    try:
        page.goto(f"{live_server}/admin/sessions")
        expect(card(timed).locator("[data-checkin-warning]")).to_have_text(
            "The game is paused, so check-in scans are refused."
        )
        _fits(page)
        page.screenshot(path=tmp_path / "checkin-paused.png", full_page=True)
    finally:
        _set(test_db_path, "on")

    assert errors == []
