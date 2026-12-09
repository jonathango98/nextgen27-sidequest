import time
from datetime import UTC, datetime

import pytest
from playwright.sync_api import Page, expect

from app.config import load_config
from app.db import connect
from app.services import qr, sessions
from app.services.game_state import set_state
from app.services.sessions import Details

CONFIG = load_config()
TIERS = CONFIG["checkin"]["tier_points"]  # AI-013
FAKE_ADMIN_ID = 7  # fake staff id (ENG-047)
# Chromium's test camera: a moving test picture instead of a real one, allowed without a prompt.
FAKE_CAMERA = ["--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream"]


@pytest.fixture
def hall_session(live_server, test_db_path, browser_name):
    """A fake session with check-in open, removed again afterwards with its points."""
    title = f"Example Hall Session {browser_name}"
    conn = connect(test_db_path)
    set_state(conn, "on")
    sessions.add(conn, Details(title, None, None), FAKE_ADMIN_ID)
    session = next(s for s in sessions.list_all(conn) if s.title == title)
    now = datetime.now(UTC).strftime(sessions.UTC_FORMAT)
    sessions.open_checkin(conn, session.public_id, FAKE_ADMIN_ID, now)
    conn.close()
    yield session
    conn = connect(test_db_path)
    conn.execute(
        "DELETE FROM point_ledger WHERE source_type = 'session' AND source_id = ?",
        (session.id,),
    )
    conn.execute("DELETE FROM check_in WHERE session_id = ?", (session.id,))
    conn.close()


@pytest.fixture
def scan_page(playwright, live_server, browser_context_args, browser_name):
    # The fake camera flags are Chromium only. WebKit (iPhone Safari's engine) runs without a
    # camera: the code is handed to the scanner directly either way.
    if browser_name == "chromium":
        browser = playwright.chromium.launch(args=FAKE_CAMERA)
    else:
        browser = getattr(playwright, browser_name).launch()
    context = browser.new_context(**browser_context_args)
    page = context.new_page()
    page.problems = []
    page.on(
        "console", lambda m: page.problems.append(m.text) if m.type == "error" else None
    )
    page.on("pageerror", lambda e: page.problems.append(str(e)))
    yield page
    context.close()
    browser.close()


def _wait_for_camera(page: Page, browser_name):
    if browser_name == "chromium":
        page.wait_for_function(
            "document.querySelector('video').readyState >= 2", timeout=5000
        )


def _fits(page: Page):
    width = CONFIG["ui"]["min_viewport_px"]  # UI-002
    assert page.evaluate("document.documentElement.scrollWidth") <= width


def test_game_020_player_checks_in_from_the_scan_page_at_min_width(
    scan_page, live_server, hall_session, tmp_path, browser_name
):
    scan_page.goto(f"{live_server}/scan")
    _wait_for_camera(scan_page, browser_name)
    # A test camera can't show a real QR code, so the scanner is handed the hall code directly.
    code = qr.payload(
        qr.SESSION_KIND, hall_session.public_id, time.time(), CONFIG["qr"]
    )
    scan_page.evaluate("code => window.sqScanner.handle(code)", code)
    expect(scan_page.locator(".checked-in")).to_have_text(
        f"Checked in to {hall_session.title}! You earned {TIERS[0]} points."
    )
    expect(scan_page.get_by_role("button", name="Scan again")).to_be_visible()
    _fits(scan_page)
    scan_page.screenshot(path=tmp_path / "checked-in.png", full_page=True)

    # GAME-023: once per session.
    if browser_name == "chromium":
        scan_page.get_by_role("button", name="Scan again").click()
    _wait_for_camera(scan_page, browser_name)
    scan_page.evaluate("code => window.sqScanner.handle(code)", code)
    expect(scan_page.locator('[data-error-code="ALREADY_DONE"]')).to_contain_text(
        "You already checked in to this session."
    )
    _fits(scan_page)
    scan_page.screenshot(path=tmp_path / "checked-in-again.png", full_page=True)
    # The refused second scan is a 409, which the browser logs. Nothing else.
    assert [p for p in scan_page.problems if "409" not in p] == []
