import time

from playwright.sync_api import Page, expect

from app.config import load_config
from app.db import connect
from app.services import booths, qr
from app.services.game_state import set_state
from app.services.staff import create_account

# Fake data only (ENG-047, SAFE-030). The question set is the fake example (SAFE-045).
FAKE_PASSWORD = "test password only 1"
FAKE_PIN_HASH = "not-a-real-hash"
CHURCH = "Example Church A"
CONFIG = load_config()


def _fits(page: Page):
    width = CONFIG["ui"]["min_viewport_px"]  # UI-002
    assert page.evaluate("document.documentElement.scrollWidth") <= width


def test_game_046_usher_records_booth_answers_at_min_width(
    page: Page, live_server, test_db_path, browser_name, tmp_path
):
    # The test server's database is shared, so each browser gets its own usher, player and booth.
    usher = f"test-usher-answers-{browser_name}"
    booth = f"Example Booth Q {browser_name}"
    public_id = f"testanswers{browser_name}"
    conn = connect(test_db_path)
    create_account(conn, usher, FAKE_PASSWORD, "usher")
    conn.execute("INSERT OR IGNORE INTO church (name) VALUES (?)", (CHURCH,))
    conn.execute(
        "INSERT INTO player"
        " (public_id, first_name, last_name, church_id, is_under_18, pin_hash)"
        " VALUES (?, 'Test', ?, (SELECT id FROM church WHERE name = ?), 0, ?)",
        (public_id, f"Answers {browser_name}", CHURCH, FAKE_PIN_HASH),
    )
    conn.execute(
        "INSERT INTO booth (name, question_set) VALUES (?, ?)",
        (booth, booths.EXAMPLE_SET),
    )
    set_state(conn, "on")
    conn.close()
    errors = []
    page.on("console", lambda m: m.type == "error" and errors.append(m.text))

    page.goto(f"{live_server}/staff/login")
    page.get_by_label("Username").fill(usher)
    page.get_by_label("Password").fill(FAKE_PASSWORD)
    page.get_by_role("button", name="Log in").click()
    page.wait_for_url(f"{live_server}/usher")
    page.get_by_label("Booth").select_option(label=booth)
    page.get_by_role("button", name="Use this booth").click()
    expect(page.get_by_text(f"Scanning at {booth}.")).to_be_visible()

    # A test camera can't show a real QR code, so the scanner is handed the code directly.
    code = qr.payload(qr.PLAYER_KIND, public_id, time.time(), CONFIG["qr"])
    page.evaluate("code => window.sqScanner.handle(code)", code)
    form = page.locator(".booth-questions")
    expect(form.get_by_label("Example question 1")).to_be_visible()
    save = form.get_by_role("button", name="Save")
    # GAME-046: Save stays off until every question has an answer.
    off = save.evaluate("b => getComputedStyle(b).pointerEvents")
    assert off == "none"
    _fits(page)
    page.screenshot(path=tmp_path / "usher-questions.png", full_page=True)

    form.get_by_label("Example question 1").select_option("Example answer B")
    assert save.evaluate("b => getComputedStyle(b).pointerEvents") == "none"
    form.get_by_label("Example question 2").select_option("Example answer A")
    assert save.evaluate("b => getComputedStyle(b).pointerEvents") != "none"
    save.click()
    points = CONFIG["points"]["booth_visit"]  # AI-013
    expect(page.locator(".booth-saved")).to_have_text(
        f"Saved! Test A. earned {points} points at {booth}."
    )
    # 03 who-sees-what: after Save the usher no longer sees the answers.
    expect(page.get_by_text("Example answer B")).to_have_count(0)
    _fits(page)
    page.screenshot(path=tmp_path / "usher-answers-saved.png", full_page=True)
    assert errors == []
