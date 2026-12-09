import time

from playwright.sync_api import Page, expect

from app.config import load_config
from app.db import connect
from app.services import qr
from app.services.game_state import set_state
from app.services.staff import create_account

# Fake data only (ENG-047, SAFE-030). Item numbers here are made up, never the real list (SAFE-010).
FAKE_PASSWORD = "test password only 1"
FAKE_PIN_HASH = "not-a-real-hash"
CHURCH = "Example Church A"
CONFIG = load_config()


def _fits(page: Page):
    width = CONFIG["ui"]["min_viewport_px"]  # UI-002
    assert page.evaluate("document.documentElement.scrollWidth") <= width


def _log_in(page: Page, live_server, username, landing):
    page.goto(f"{live_server}/staff/login")
    page.get_by_label("Username").fill(username)
    page.get_by_label("Password").fill(FAKE_PASSWORD)
    page.get_by_role("button", name="Log in").click()
    page.wait_for_url(f"{live_server}{landing}")


def test_game_110_admin_adds_booths_and_item_numbers_at_min_width(
    page: Page, live_server, test_db_path, browser_name, tmp_path
):
    # The test server's database is shared, so each browser gets its own admin and names.
    admin = f"test-admin-booths-{browser_name}"
    booth = f"Example Booth A {browser_name}"
    renamed = f"Example Booth C {browser_name}"
    numbers = {"chromium": ("101", "102"), "webkit": ("201", "202")}.get(
        browser_name, ("301", "302")
    )
    conn = connect(test_db_path)
    create_account(conn, admin, FAKE_PASSWORD, "admin")
    conn.close()
    errors = []
    page.on("console", lambda m: m.type == "error" and errors.append(m.text))

    _log_in(page, live_server, admin, "/admin")
    _fits(page)
    page.screenshot(path=tmp_path / "admin-console.png", full_page=True)
    page.get_by_role("link", name="Booths").click()
    page.wait_for_url(f"{live_server}/admin/booths")

    # GAME-110: add a booth, then rename it.
    page.get_by_text("Add", exact=True).click()
    page.locator("#add-name").fill(booth)
    page.get_by_role("button", name="Add booth").click()
    card = page.locator("article", has=page.get_by_role("heading", name=booth))
    expect(card).to_be_visible()
    _fits(page)
    page.screenshot(path=tmp_path / "booths-added.png", full_page=True)

    page.get_by_text("Add", exact=True).click()
    page.locator("#add-name").fill(booth.upper())
    page.get_by_role("button", name="Add booth").click()
    expect(page.get_by_role("alert")).to_contain_text("already in the list")
    expect(page.locator("#add-name")).to_have_value(booth.upper())
    _fits(page)
    page.screenshot(path=tmp_path / "booths-error.png", full_page=True)

    page.goto(f"{live_server}/admin/booths")
    card.get_by_text("Rename").click()
    card.get_by_label("New name").fill(renamed)
    card.get_by_role("button", name="Save", exact=True).click()
    expect(
        page.locator("article", has=page.get_by_role("heading", name=renamed))
    ).to_be_visible()

    # SAFE-010: item numbers only. The form has one field, the number.
    page.goto(f"{live_server}/admin")
    page.get_by_role("link", name="Hidden items").click()
    page.wait_for_url(f"{live_server}/admin/hidden-items")
    for number in numbers:
        page.get_by_label("Item number").fill(number)
        page.get_by_role("button", name="Add number").click()
        expect(page.locator(f'[data-item="{number}"]')).to_be_visible()
    expect(page.locator("form input:not([type=hidden])")).to_have_count(1)
    _fits(page)
    page.screenshot(path=tmp_path / "hidden-items.png", full_page=True)

    # Remove asks first, and HTMX swaps the list.
    page.evaluate("window.noReload = true")
    page.once("dialog", lambda dialog: dialog.accept())
    page.get_by_role("button", name=f"Remove item {numbers[0]}").click()
    expect(page.get_by_role("status")).to_contain_text(
        f"Item {numbers[0]} is out of the list."
    )
    expect(page.locator(f'[data-item="{numbers[0]}"]')).to_have_count(0)
    assert page.evaluate("window.noReload") is True
    _fits(page)
    page.screenshot(path=tmp_path / "hidden-items-removed.png", full_page=True)
    # The refused look-alike name is a 400 page load, which the browser logs. Nothing else.
    assert [e for e in errors if "status of 400 " not in e] == []
    assert len(errors) <= 1


def test_game_041_usher_records_a_booth_visit_at_min_width(
    page: Page, live_server, test_db_path, browser_name, tmp_path
):
    usher = f"test-usher-booths-{browser_name}"
    booth = f"Example Booth B {browser_name}"
    public_id = f"testbooth{browser_name}"
    conn = connect(test_db_path)
    create_account(conn, usher, FAKE_PASSWORD, "usher")
    conn.execute("INSERT OR IGNORE INTO church (name) VALUES (?)", (CHURCH,))
    conn.execute(
        "INSERT INTO player"
        " (public_id, first_name, last_name, church_id, is_under_18, pin_hash)"
        " VALUES (?, 'Test', ?, (SELECT id FROM church WHERE name = ?), 0, ?)",
        (public_id, f"Booth {browser_name}", CHURCH, FAKE_PIN_HASH),
    )
    conn.execute("INSERT INTO booth (name) VALUES (?)", (booth,))
    set_state(conn, "on")
    conn.close()
    errors = []
    page.on("console", lambda m: m.type == "error" and errors.append(m.text))

    _log_in(page, live_server, usher, "/usher")
    # GAME-041: pick the booth once. It stays in the address, so a reload keeps it.
    page.get_by_label("Booth").select_option(label=booth)
    page.get_by_role("button", name="Use this booth").click()
    expect(page.get_by_text(f"Scanning at {booth}.")).to_be_visible()
    page.reload()
    expect(page.get_by_label("Booth")).to_have_value(
        page.locator("option", has_text=booth).get_attribute("value")
    )
    _fits(page)
    page.screenshot(path=tmp_path / "usher-booth-picked.png", full_page=True)

    # A test camera can't show a real QR code, so the scanner is handed the code directly.
    code = qr.payload(qr.PLAYER_KIND, public_id, time.time(), CONFIG["qr"])
    page.evaluate("code => window.sqScanner.handle(code)", code)
    points = CONFIG["points"]["booth_visit"]  # AI-013
    expect(page.locator(".booth-saved")).to_have_text(
        f"Saved! Test B. earned {points} points at {booth}."
    )
    expect(page.locator("[data-player-card]")).to_contain_text(CHURCH)
    _fits(page)
    page.screenshot(path=tmp_path / "usher-booth-saved.png", full_page=True)

    # DATA-024: the same player at the same booth is refused.
    page.evaluate("code => window.sqScanner.handle(code)", code)
    expect(page.locator('[data-error-code="ALREADY_DONE"]')).to_be_visible()
    expect(page.get_by_role("button", name="Scan again")).to_be_visible()
    _fits(page)
    page.screenshot(path=tmp_path / "usher-booth-again.png", full_page=True)
    # The refused second scan is a 409, which the browser and HTMX log. Nothing else.
    assert [e for e in errors if "409" not in e] == []
