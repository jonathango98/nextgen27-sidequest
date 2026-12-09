from playwright.sync_api import Page, expect

from app.config import load_config
from app.db import connect
from app.services.staff import create_account

FAKE_PASSWORD = "test password only 1"  # fake data (ENG-047)
CONFIG = load_config()


def _fits(page: Page):
    width = CONFIG["ui"]["min_viewport_px"]  # UI-002
    assert page.evaluate("document.documentElement.scrollWidth") <= width


def _set_out(db_path, value):
    conn = connect(db_path)
    try:
        conn.execute("UPDATE game_state SET blind_boxes_out = ?", (value,))
    finally:
        conn.close()


def test_game_076_admin_marks_ran_out_and_back_at_min_width(
    page: Page, live_server, test_db_path, browser_name, tmp_path
):
    admin = f"test-admin-boxes-{browser_name}"
    conn = connect(test_db_path)
    create_account(conn, admin, FAKE_PASSWORD, "admin")
    conn.close()
    errors = []
    page.on("console", lambda m: m.type == "error" and errors.append(m.text))
    page.goto(f"{live_server}/staff/login")
    page.get_by_label("Username").fill(admin)
    page.get_by_label("Password").fill(FAKE_PASSWORD)
    page.get_by_role("button", name="Log in").click()
    page.wait_for_url(f"{live_server}/admin")
    panel = page.locator("#blind-boxes")
    expect(panel).to_contain_text("In stock.")
    _fits(page)
    page.screenshot(path=tmp_path / "admin-blind-boxes.png", full_page=True)

    try:
        # GAME-076: ran out asks first, then HTMX swaps the panel.
        page.evaluate("window.noReload = true")
        page.once("dialog", lambda dialog: dialog.accept())
        panel.get_by_role("button", name="Blind boxes ran out").click()
        expect(page.locator("#blind-boxes")).to_contain_text("Marked ran out.")
        assert page.evaluate("window.noReload") is True
        _fits(page)
        page.screenshot(path=tmp_path / "admin-blind-boxes-out.png", full_page=True)
        page.locator("#blind-boxes").get_by_role("button", name="Back in stock").click()
        expect(page.locator("#blind-boxes")).to_contain_text("In stock.")

        # GAME-078: Close asks first. Cancel it, since it can't be undone on the shared test server.
        seen = []
        page.once(
            "dialog", lambda dialog: (seen.append(dialog.message), dialog.dismiss())
        )
        page.locator("#blind-boxes").get_by_role(
            "button", name="Close redemption"
        ).click()
        expect(page.locator("#blind-boxes")).to_contain_text(
            "Close it when the service starts."
        )
        assert seen and "can't be undone" in seen[0]
    finally:
        _set_out(test_db_path, 0)
    assert errors == []


def test_game_076_player_sees_ran_out_at_min_width(
    page: Page, live_server, test_db_path, tmp_path
):
    errors = []
    page.on("console", lambda m: m.type == "error" and errors.append(m.text))
    # Home's rows fade in (UI-059). Reduce Motion shows them at once, so the screenshot isn't blank.
    page.emulate_media(reduced_motion="reduce")
    _set_out(test_db_path, 1)
    try:
        page.goto(f"{live_server}/box")
        expect(page.locator("[data-box-note]")).to_have_text("The blind boxes ran out")
        expect(page.locator(".box-tile")).to_have_count(0)
        _fits(page)
        page.screenshot(path=tmp_path / "box-ran-out.png", full_page=True)
        page.goto(f"{live_server}/")
        expect(page.get_by_text("Blind boxes ran out")).to_be_visible()
        expect(page.locator(".progress-track")).to_have_count(0)
        _fits(page)
        page.screenshot(path=tmp_path / "home-ran-out.png", full_page=True)
    finally:
        _set_out(test_db_path, 0)
    assert errors == []
