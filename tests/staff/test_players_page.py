from playwright.sync_api import Page, expect

from app.auth import signup
from app.config import load_config
from app.db import connect
from app.services.staff import create_account
from tests.conftest import make_fake_pin

FAKE_PASSWORD = "test password only 1"  # fake data (ENG-047)


def _fits(page: Page):
    width = load_config()["ui"]["min_viewport_px"]  # UI-002
    assert page.evaluate("document.documentElement.scrollWidth") <= width


def _shot(page: Page, path):
    _fits(page)
    # A full-page screenshot draws the pinned top bar where the scroll left it, so start at the top.
    page.evaluate("window.scrollTo(0, 0)")
    page.screenshot(path=path, full_page=True)


def test_game_110_admin_resets_a_pin_and_fixes_a_church_at_min_width(
    page: Page, live_server, test_db_path, browser_name, tmp_path
):
    # The test server's database is shared, so each browser gets its own admin and player.
    config = load_config()
    digits = config["auth"]["pin_digits"]
    old_pin, new_pin = make_fake_pin(digits), make_fake_pin(digits, start=7)
    admin = f"test-admin-players-{browser_name}"
    last = f"Player {browser_name}"
    conn = connect(test_db_path)
    create_account(conn, admin, FAKE_PASSWORD, "admin")
    church_a, church_b = (
        conn.execute(
            "INSERT INTO church (name) VALUES (?)"
            " ON CONFLICT (name) DO UPDATE SET name = name RETURNING id",
            (name,),
        ).fetchone()[0]
        for name in ("Example Church A", "Example Church B")
    )
    signup.create_player(
        conn, signup.Details("Test", last, church_a, False), old_pin, config
    )
    # SAFE-022: locked, as if they typed the wrong PIN too many times.
    conn.execute(
        "UPDATE player SET locked_at = strftime('%Y-%m-%dT%H:%M:%SZ', 'now')"
        " WHERE last_name = ?",
        (last,),
    )
    conn.close()
    errors = []
    page.on("console", lambda m: m.type == "error" and errors.append(m.text))

    page.goto(f"{live_server}/staff/login")
    page.get_by_label("Username").fill(admin)
    page.get_by_label("Password").fill(FAKE_PASSWORD)
    page.get_by_role("button", name="Log in").click()
    page.wait_for_url(f"{live_server}/admin")
    _shot(page, tmp_path / "admin-console.png")

    # GAME-110: the Players tile. HTMX shows matches while typing.
    page.get_by_role("link", name="Players").click()
    page.wait_for_url(f"{live_server}/admin/players")
    page.evaluate("window.noReload = true")
    page.get_by_label("Name").press_sequentially(f"Test {last}")
    found = page.get_by_role("link", name=f"Test {last} · Example Church A")
    expect(found).to_be_visible()
    assert page.evaluate("window.noReload === true")
    _shot(page, tmp_path / "players-search.png")

    # SAFE-004: the admin sees the full last name, and that the account is locked.
    found.click()
    expect(page.get_by_role("heading", name=f"Test {last}")).to_be_visible()
    card = page.locator("[data-player-card]")
    expect(card.locator(".chip", has_text="Locked")).to_be_visible()
    _shot(page, tmp_path / "player-locked.png")

    # SAFE-023, SAFE-044: the player types the new PIN twice on the admin's phone.
    page.get_by_text("Reset PIN", exact=True).click()
    page.get_by_label("New PIN").fill(new_pin)
    page.get_by_label("PIN again").fill(new_pin)
    _shot(page, tmp_path / "player-reset-pin.png")
    page.get_by_role("button", name="Save PIN").click()
    expect(page.get_by_role("status")).to_have_text("New PIN saved.")
    expect(card.locator(".chip", has_text="Locked")).to_have_count(0)

    # DATA-012: the admin fixes the church.
    page.get_by_text("Change church", exact=True).click()
    page.get_by_label("Church").select_option(str(church_b))
    _shot(page, tmp_path / "player-change-church.png")
    page.get_by_role("button", name="Save church").click()
    expect(page.get_by_role("status")).to_have_text("Church changed.")
    expect(card).to_contain_text("Example Church B")
    _shot(page, tmp_path / "player-fixed.png")

    # The player logs in with the new PIN at the new church.
    page.context.clear_cookies()
    page.goto(f"{live_server}/login")
    page.get_by_label("First name").fill("Test")
    page.get_by_label("Last name").fill(last)
    page.get_by_label("Church").select_option(str(church_b))
    page.get_by_label("PIN").fill(new_pin)
    page.get_by_role("button", name="Log in").click()
    page.wait_for_url(f"{live_server}/")
    # UI-036: the settings menu shows the player's first name and church (DATA-012). The test
    # server always serves Test Player 1's Home, so this checks the menu, not this player.
    page.get_by_label("Settings").click()
    expect(page.locator(".menu-label")).to_contain_text("Test · Example Church")
    _shot(page, tmp_path / "home-menu.png")

    assert errors == []


def test_game_111_admin_adds_removes_and_undoes_points_at_min_width(
    page: Page, live_server, test_db_path, browser_name, tmp_path
):
    config = load_config()
    amount = config["points"]["connect_other_church"]  # AI-013
    admin = f"test-admin-points-{browser_name}"
    last = f"Points {browser_name}"
    conn = connect(test_db_path)
    create_account(conn, admin, FAKE_PASSWORD, "admin")
    church = conn.execute(
        "INSERT INTO church (name) VALUES ('Example Church A')"
        " ON CONFLICT (name) DO UPDATE SET name = name RETURNING id"
    ).fetchone()[0]
    signup.create_player(
        conn,
        signup.Details("Test", last, church, False),
        make_fake_pin(config["auth"]["pin_digits"]),
        config,
    )
    public_id, start = conn.execute(
        "SELECT p.public_id, coalesce(sum(l.amount), 0) FROM player p"
        " LEFT JOIN point_ledger l ON l.player_id = p.id WHERE p.last_name = ?",
        (last,),
    ).fetchone()
    conn.close()
    errors = []
    page.on("console", lambda m: m.type == "error" and errors.append(m.text))

    page.goto(f"{live_server}/staff/login")
    page.get_by_label("Username").fill(admin)
    page.get_by_label("Password").fill(FAKE_PASSWORD)
    page.get_by_role("button", name="Log in").click()
    page.wait_for_url(f"{live_server}/admin")
    page.goto(f"{live_server}/admin/players?player={public_id}")
    card = page.locator("[data-player-card]")
    expect(card).to_contain_text(f"{start} points")

    # GAME-111: add points with a reason, like a paper backup entry (ARCH-081).
    add = page.locator("details", has_text="Add points")
    add.get_by_text("Add points", exact=True).click()
    add.get_by_label("Points").fill(str(amount))
    add.get_by_label("Reason").fill("paper fallback")
    _shot(page, tmp_path / "points-add.png")
    add.get_by_role("button", name="Add").click()
    expect(page.get_by_role("status")).to_have_text("Points added.")
    expect(card).to_contain_text(f"{start + amount} points")

    # GAME-114: removing more than they have is refused.
    remove = page.locator("details", has_text="Remove points")
    remove.get_by_text("Remove points", exact=True).click()
    remove.get_by_label("Points").fill(str(start + amount + 1))
    remove.get_by_label("Reason").fill("Test reason")
    remove.get_by_role("button", name="Remove").click()
    expect(page.locator("[data-error-code=BAD_INPUT]")).to_be_visible()
    _shot(page, tmp_path / "points-refused.png")

    # DEC-085: undo the award with no reason. It shows Undone and has no Undo button.
    award = page.locator("article", has_text="paper fallback")
    award.get_by_text("Undo", exact=True).click()
    _shot(page, tmp_path / "points-undo-open.png")
    award.get_by_role("button", name="Undo entry").click()
    expect(page.get_by_role("status")).to_have_text("Entry undone.")
    expect(card).to_contain_text(f"{start} points")
    award = page.locator("article", has_text="paper fallback")
    expect(award.locator(".chip", has_text="Undone")).to_be_visible()
    expect(award.get_by_text("Undo", exact=True)).to_have_count(0)
    expect(page.get_by_text("manual undo")).to_be_visible()
    _shot(page, tmp_path / "points-history.png")

    # The refused remove above answers 400 on purpose (API-005).
    assert [e for e in errors if "status of 400 " not in e] == []
