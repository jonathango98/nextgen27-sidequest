from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from playwright.sync_api import Browser, Page, expect

from app.auth import hall_link
from app.config import load_config
from app.db import connect
from app.services import sessions
from app.services.game_state import set_state
from app.services.sessions import Details
from app.services.staff import create_account

FAKE_PASSWORD = "test password only 1"  # fake data (ENG-047)
FAKE_ADMIN_ID = 7
CFG = load_config()
HD = {"width": 1920, "height": 1080}  # UI-041 states its sizes at 1920x1080
TIMEZONE = CFG["game"]["timezone"]


@pytest.fixture(autouse=True)
def game_on(test_db_path):
    _set(test_db_path, "on")
    yield
    _set(test_db_path, "on")


def _set(test_db_path, state):
    conn = connect(test_db_path)
    try:
        set_state(conn, state)
    finally:
        conn.close()


def _errors(page: Page):
    errors = []
    page.on("console", lambda m: m.type == "error" and errors.append(m.text))
    page.on("pageerror", lambda e: errors.append(str(e)))
    return errors


def _fits(page: Page):
    width = CFG["ui"]["min_viewport_px"]  # UI-002
    assert page.evaluate("document.documentElement.scrollWidth") <= width


def _opened_session(test_db_path, title):
    # A session with no start time, opened by hand (GAME-027), so check-in is open now.
    conn = connect(test_db_path)
    try:
        sessions.add(conn, Details(title, None, None), FAKE_ADMIN_ID)
        s = next(x for x in sessions.list_all(conn) if x.title == title)
        sessions.open_checkin(conn, s.public_id, FAKE_ADMIN_ID)
        return s
    finally:
        conn.close()


def _venue_minutes_from_now(minutes):
    local = datetime.now(ZoneInfo(TIMEZONE)) + timedelta(minutes=minutes)
    return local.strftime(sessions.LOCAL_INPUT_FORMAT)


def test_game_028_admin_makes_the_hall_link_and_the_hall_page_counts_down(
    page: Page, browser: Browser, live_server, test_db_path, browser_name, tmp_path
):
    # The test server's database is shared, so each browser gets its own admin and session.
    username = f"test-admin-hall-{browser_name}"
    title = f"Example Session 1 hall {browser_name}"
    conn = connect(test_db_path)
    create_account(conn, username, FAKE_PASSWORD, "admin")
    conn.close()
    _opened_session(test_db_path, title)
    errors = _errors(page)

    # GAME-028: on the Sessions page at 360px, make the link with a close time.
    page.goto(f"{live_server}/staff/login")
    page.get_by_label("Username").fill(username)
    page.get_by_label("Password").fill(FAKE_PASSWORD)
    page.get_by_role("button", name="Log in").click()
    page.wait_for_url(f"{live_server}/admin")
    page.goto(f"{live_server}/admin/sessions")
    card = page.locator("article", has=page.get_by_role("heading", name=title))
    card.get_by_text("Make hall link").click()
    _fits(page)
    page.screenshot(path=tmp_path / "sessions-hall-form.png", full_page=True)
    card.get_by_label("Check-in closes at (venue time)").fill(
        _venue_minutes_from_now(20)
    )
    card.get_by_role("button", name="Make link").click()
    expect(page.get_by_role("status")).to_contain_text(
        f"The hall check-in link for {title} is ready."
    )
    link = card.locator("[data-hall-link]")
    expect(link).to_be_visible()
    expect(card).to_contain_text("It closes at")
    expect(card.locator("[data-hall-closes]")).to_have_count(0)  # said once, not twice
    _fits(page)
    page.screenshot(path=tmp_path / "sessions-hall-link.png", full_page=True)
    hall_url = link.get_attribute("href")
    assert hall_url.startswith(f"{live_server}/screen/checkin/")
    assert errors == []

    # The hall page at 1920x1080: the code and a countdown that ticks down by itself.
    context = browser.new_context(viewport=HD, ignore_https_errors=True)
    hall = context.new_page()
    hall_errors = _errors(hall)
    try:
        hall.goto(hall_url)
        view = hall.locator("#hall-checkin")
        expect(view).to_have_attribute("data-hall", "open")
        expect(hall.locator(".hall-qr svg")).to_be_visible()
        countdown = hall.locator("[data-countdown]")
        first = countdown.inner_text()
        expect(countdown).not_to_have_text(first, timeout=3000)
        background = hall.locator("body").evaluate(
            "e => getComputedStyle(e).backgroundColor"
        )
        assert background == "rgb(0, 0, 0)"  # UI-042
        size = float(
            countdown.evaluate("e => getComputedStyle(e).fontSize").removesuffix("px")
        )
        assert size >= CFG["main_screen"]["min_text_px_1080p"]  # UI-041
        # The QR fits on the screen, beside the countdown.
        box = hall.locator(".hall-qr").bounding_box()
        assert box["y"] + box["height"] <= HD["height"]
        hall.screenshot(path=tmp_path / "hall-1080.png")
        # GAME-020: a new code comes in by itself when this one changes.
        code = hall.locator(".hall-qr").inner_html()
        wait_ms = (CFG["qr"]["rotation_seconds"] + 5) * 1000
        hall.wait_for_function(
            "old => document.querySelector('.hall-qr')"
            " && document.querySelector('.hall-qr').innerHTML !== old",
            arg=code,
            timeout=wait_ms,
        )
        # The new code is at full strength straight away, never fading up from nothing.
        assert view.evaluate("e => getComputedStyle(e).opacity") == "1"
        expect(countdown).to_be_visible()
        assert hall_errors == []
    finally:
        context.close()

    # UI-002: the hall page also fits the smallest phone.
    errors = _errors(page)
    page.goto(hall_url)
    expect(page.locator("#hall-checkin")).to_have_attribute("data-hall", "open")
    _fits(page)
    page.screenshot(path=tmp_path / "hall-360.png", full_page=True)
    assert errors == []


def test_game_102_hall_page_hides_the_code_while_paused(
    page: Page, live_server, test_db_path, browser_name, tmp_path
):
    title = f"Example Session 1 paused {browser_name}"
    s = _opened_session(test_db_path, title)
    conn = connect(test_db_path)
    try:
        closes = (datetime.now(ZoneInfo("UTC")) + timedelta(minutes=20)).strftime(
            sessions.UTC_FORMAT
        )
        sessions.make_hall_link(conn, s.public_id, closes, FAKE_ADMIN_ID)
        s = sessions.find(conn, s.public_id)
    finally:
        conn.close()
    page.goto(f"{live_server}{hall_link.path(s)}")
    expect(page.locator("#hall-checkin")).to_have_attribute("data-hall", "open")
    _set(test_db_path, "paused")
    # The page asks again by itself at the next code, and the code goes away.
    wait_ms = (CFG["qr"]["rotation_seconds"] + 5) * 1000
    expect(page.locator("#hall-checkin")).to_have_attribute(
        "data-hall", "paused", timeout=wait_ms
    )
    expect(page.locator(".hall-qr")).to_have_count(0)
    expect(page.get_by_text("The game is paused.")).to_be_visible()
    view = page.locator("#hall-checkin")
    assert view.evaluate("e => getComputedStyle(e).opacity") == "1"
    page.screenshot(path=tmp_path / "hall-paused.png", full_page=True)
