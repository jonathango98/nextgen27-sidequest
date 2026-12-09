from playwright.sync_api import Page, expect

from app.config import load_config
from app.db import connect
from app.services.staff import create_account

FAKE_PASSWORD = "test password only 1"  # fake data (ENG-047)


def _admin_dashboard(page: Page, live_server, test_db_path, browser_name, width):
    # Each test and browser gets its own admin, since usernames are unique (ARCH-036).
    admin = f"test-admin-desktop-{width}-{browser_name}"
    conn = connect(test_db_path)
    create_account(conn, admin, FAKE_PASSWORD, "admin")
    conn.close()
    errors = []
    page.on("console", lambda m: m.type == "error" and errors.append(m.text))
    page.set_viewport_size({"width": width, "height": 800})
    page.goto(f"{live_server}/staff/login")
    page.get_by_label("Username").fill(admin)
    page.get_by_label("Password").fill(FAKE_PASSWORD)
    page.get_by_role("button", name="Log in").click()
    page.wait_for_url(f"{live_server}/admin")
    return errors


def _no_sideways_scroll(page: Page, width):
    assert page.evaluate("document.documentElement.scrollWidth") <= width


def test_ui_060_laptop_shows_menu_and_dashboard(
    page: Page, live_server, test_db_path, browser_name, tmp_path
):
    width = load_config()["ui"]["admin_desktop_min_px"]
    errors = _admin_dashboard(page, live_server, test_db_path, browser_name, width)
    expect(page.locator(".admin-side")).to_be_visible()
    expect(page.locator(".top-bar")).to_be_hidden()
    expect(page.locator(".tile-grid")).to_be_hidden()
    expect(page.locator(".dash-log")).to_be_visible()
    _no_sideways_scroll(page, width)
    page.screenshot(path=tmp_path / "admin-laptop.png", full_page=True)
    assert errors == []


def test_ui_002_phone_keeps_tiles_and_top_bar(
    page: Page, live_server, test_db_path, browser_name, tmp_path
):
    width = load_config()["ui"]["min_viewport_px"]
    errors = _admin_dashboard(page, live_server, test_db_path, browser_name, width)
    expect(page.locator(".admin-side")).to_be_hidden()
    expect(page.locator(".dash")).to_be_hidden()
    expect(page.locator(".tile-grid")).to_be_visible()
    expect(page.locator(".top-bar")).to_be_visible()
    _no_sideways_scroll(page, width)
    page.screenshot(path=tmp_path / "admin-phone.png", full_page=True)
    assert errors == []
