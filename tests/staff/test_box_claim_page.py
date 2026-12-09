import time

from playwright.sync_api import Page, expect

from app.config import load_config
from app.db import connect
from app.services import points, qr
from app.services.game_state import set_state
from app.services.staff import create_account

# Fake data only (ENG-047, SAFE-030).
FAKE_PASSWORD = "test password only 1"
FAKE_PIN_HASH = "not-a-real-hash"
CHURCH = "Example Church A"
CONFIG = load_config()


def _fits(page: Page):
    width = CONFIG["ui"]["min_viewport_px"]  # UI-002
    assert page.evaluate("document.documentElement.scrollWidth") <= width


def test_game_073_usher_hands_over_a_blind_box_at_min_width(
    page: Page, live_server, test_db_path, browser_name, tmp_path
):
    # The test server's database is shared, so each browser gets its own usher and player.
    usher = f"test-usher-box-{browser_name}"
    public_id = f"testbox{browser_name}"
    conn = connect(test_db_path)
    create_account(conn, usher, FAKE_PASSWORD, "usher")
    conn.execute("INSERT OR IGNORE INTO church (name) VALUES (?)", (CHURCH,))
    player = conn.execute(
        "INSERT INTO player"
        " (public_id, first_name, last_name, church_id, is_under_18, pin_hash)"
        " VALUES (?, 'Test', ?, (SELECT id FROM church WHERE name = ?), 0, ?)",
        (public_id, f"Box {browser_name}", CHURCH, FAKE_PIN_HASH),
    ).lastrowid
    set_state(conn, "on")
    # One box earned (GAME-070), from config (AI-013).
    points.award(
        conn,
        player_id=player,
        reason_code="test_award",
        amount=CONFIG["blind_box"]["milestone_points"],
        source_type="test",
        source_id=player,
    )
    conn.close()
    errors = []
    page.on("console", lambda m: m.type == "error" and errors.append(m.text))

    page.goto(f"{live_server}/staff/login")
    page.get_by_label("Username").fill(usher)
    page.get_by_label("Password").fill(FAKE_PASSWORD)
    page.get_by_role("button", name="Log in").click()
    page.wait_for_url(f"{live_server}/usher")

    # GAME-073: pick blind box claims at the game booth.
    page.get_by_label("Booth").select_option(value="box")
    page.get_by_role("button", name="Use this booth").click()
    expect(page.get_by_text("Handing out blind boxes.")).to_be_visible()
    _fits(page)
    page.screenshot(path=tmp_path / "usher-box-picked.png", full_page=True)

    # A test camera can't show a real QR code, so the scanner is handed the code directly.
    code = qr.payload(qr.PLAYER_KIND, public_id, time.time(), CONFIG["qr"])
    page.evaluate("code => window.sqScanner.handle(code)", code)
    expect(page.locator(".booth-saved")).to_have_text(
        "Handed over! Test B. got blind box 1."
    )
    expect(page.locator("[data-player-card]")).to_contain_text(CHURCH)
    _fits(page)
    page.screenshot(path=tmp_path / "usher-box-handed.png", full_page=True)

    # DATA-029: one box earned, so a second scan is refused.
    page.evaluate("code => window.sqScanner.handle(code)", code)
    expect(page.locator('[data-error-code="NOTHING_TO_CLAIM"]')).to_have_text(
        "Keep playing to unlock your next box."
    )
    expect(page.get_by_role("button", name="Scan again")).to_be_visible()
    _fits(page)
    page.screenshot(path=tmp_path / "usher-box-nothing.png", full_page=True)
    # GAME-077: never a "boxes left" count.
    assert "left" not in page.locator("main").inner_text().lower()
    # The refused second scan is a 409, which the browser and HTMX log. Nothing else.
    assert [e for e in errors if "409" not in e] == []
