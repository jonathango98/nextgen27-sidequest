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
# The test server's database is shared, so each browser gets its own fake numbers.
FAKE_ITEMS = {"chromium": "7001", "webkit": "7002", "firefox": "7003"}


def _fits(page: Page):
    width = CONFIG["ui"]["min_viewport_px"]  # UI-002
    assert page.evaluate("document.documentElement.scrollWidth") <= width


def _add_player(conn, public_id, last_name):
    conn.execute(
        "INSERT INTO player"
        " (public_id, first_name, last_name, church_id, is_under_18, pin_hash)"
        " VALUES (?, 'Test', ?, (SELECT id FROM church WHERE name = ?), 0, ?)",
        (public_id, last_name, CHURCH, FAKE_PIN_HASH),
    )


def _scan(page: Page, public_id):
    # A test camera can't show a real QR code, so the scanner is handed the code directly.
    code = qr.payload(qr.PLAYER_KIND, public_id, time.time(), CONFIG["qr"])
    page.evaluate("code => window.sqScanner.handle(code)", code)


def test_game_043_usher_records_a_hidden_item_at_min_width(
    page: Page, live_server, test_db_path, browser_name, tmp_path
):
    usher = f"test-usher-items-{browser_name}"
    first, second = f"testitem1{browser_name}", f"testitem2{browser_name}"
    number = FAKE_ITEMS[browser_name]
    conn = connect(test_db_path)
    create_account(conn, usher, FAKE_PASSWORD, "usher")
    conn.execute("INSERT OR IGNORE INTO church (name) VALUES (?)", (CHURCH,))
    _add_player(conn, first, f"Items {browser_name}")
    _add_player(conn, second, f"Other {browser_name}")
    conn.execute("INSERT INTO hidden_item (item_number) VALUES (?)", (int(number),))
    set_state(conn, "on")
    conn.close()
    errors = []
    page.on("console", lambda m: m.type == "error" and errors.append(m.text))

    page.goto(f"{live_server}/staff/login")
    page.get_by_label("Username").fill(usher)
    page.get_by_label("Password").fill(FAKE_PASSWORD)
    page.get_by_role("button", name="Log in").click()
    page.wait_for_url(f"{live_server}/usher")
    _fits(page)
    page.screenshot(path=tmp_path / "usher-console.png", full_page=True)

    # GAME-043: the Hidden items button opens the turn-in mode. The booth picker steps aside.
    page.get_by_role("link", name="Hidden items").click()
    page.wait_for_url(f"{live_server}/usher?task=item")
    expect(page.get_by_label("Booth")).to_have_count(0)
    page.get_by_label("Item number").fill(number)
    _fits(page)
    page.screenshot(path=tmp_path / "usher-items.png", full_page=True)

    _scan(page, first)
    points = CONFIG["points"]["hidden_item"]  # AI-013
    expect(page.locator(".booth-saved")).to_have_text(
        f"Saved! Test I. earned {points} points for item {number}."
        " Keep the item at the booth."
    )
    expect(page.locator("[data-player-card]")).to_contain_text(CHURCH)
    # The number is cleared, so the next item needs its own number.
    expect(page.get_by_label("Item number")).to_have_value("")
    _fits(page)
    page.screenshot(path=tmp_path / "usher-items-saved.png", full_page=True)

    # GAME-043 E9: the same number for another player is refused with a clear message.
    page.get_by_role("button", name="Scan again").click()
    page.get_by_label("Item number").fill(number)
    _scan(page, second)
    expect(page.locator('[data-error-code="ITEM_CLAIMED"]')).to_contain_text(
        "This item was already turned in."
    )
    expect(page.get_by_label("Item number")).to_have_value(number)
    _fits(page)
    page.screenshot(path=tmp_path / "usher-items-refused.png", full_page=True)

    page.get_by_role("link", name="Back to booth scans").click()
    page.wait_for_url(f"{live_server}/usher")
    expect(page.get_by_label("Booth")).to_be_visible()
    # The refused second turn-in is a 409, which the browser and HTMX log. Nothing else.
    assert [e for e in errors if "409" not in e] == []
