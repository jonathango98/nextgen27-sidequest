"""Wrapped in a real browser at 360px (WRAP-002, WRAP-010, WRAP-033, UI-055, ENG-045)."""

import pytest
from PIL import Image
from playwright.sync_api import Page, expect

from app.config import load_config
from app.db import connect
from app.services import wrapped, wrapped_image
from app.services.staff import create_account

CONFIG = load_config()
FAKE_PASSWORD = "test password only 1"  # fake data (ENG-047)
NOTE = "Your Wrapped unlocks on Sunday."


@pytest.fixture
def locked_again(test_db_path):
    """The test server's database is shared, so Wrapped is locked again for the other tests."""
    yield
    conn = connect(test_db_path)
    conn.execute("UPDATE game_state SET wrapped_unlocked = 0 WHERE id = 1")
    conn.close()


def _fits(page: Page):
    width = CONFIG["ui"]["min_viewport_px"]  # UI-002
    assert page.evaluate("document.documentElement.scrollWidth") <= width


def _problems(page: Page):
    found = []
    page.on("console", lambda m: found.append(m.text) if m.type == "error" else None)
    page.on("pageerror", lambda e: found.append(str(e)))
    return found


def _card(page: Page, n: int):
    return page.locator(f"#card-{n}")


def _settled_on(page: Page, n: int):
    # The slide takes --motion-enter, so wait until card n sits square in the deck.
    page.wait_for_function(
        "n => Math.abs(document.querySelector('#card-' + n).getBoundingClientRect().left"
        " - document.querySelector('[data-wrapped]').getBoundingClientRect().left) < 1",
        arg=n,
    )


def _swipe(page: Page, dx: int):
    box = page.locator("[data-deck]").bounding_box()
    x, y = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
    page.mouse.move(x, y)
    page.mouse.down()
    page.mouse.move(x + dx, y, steps=5)
    page.mouse.up()


def test_wrap_002_admin_unlocks_and_player_swipes_the_cards_at_min_width(
    page: Page, live_server, test_db_path, browser_name, tmp_path, locked_again
):
    problems = _problems(page)

    # WRAP-002: locked, the link shows only the note, even at a card's address.
    page.goto(f"{live_server}/wrapped?open=1")
    expect(page.get_by_text(NOTE)).to_be_visible()
    _fits(page)
    page.screenshot(path=tmp_path / "wrapped-locked.png", full_page=True)
    page.goto(f"{live_server}/wrapped?open=1#card-3")
    expect(page.get_by_text(NOTE)).to_be_visible()
    expect(page.locator(".wrapped-card")).to_have_count(0)

    # WRAP-002, GAME-110: the admin unlocks it, after a confirm. HTMX swaps the panel.
    admin = f"test-admin-wrapped-{browser_name}"
    conn = connect(test_db_path)
    create_account(conn, admin, FAKE_PASSWORD, "admin")
    conn.close()
    page.goto(f"{live_server}/staff/login")
    page.get_by_label("Username").fill(admin)
    page.get_by_label("Password").fill(FAKE_PASSWORD)
    page.get_by_role("button", name="Log in").click()
    page.wait_for_url(f"{live_server}/admin")
    panel = page.locator("#wrapped")
    expect(panel).to_contain_text("Locked.")
    _fits(page)
    page.screenshot(path=tmp_path / "admin-wrapped-locked.png", full_page=True)
    page.once("dialog", lambda dialog: dialog.accept())
    panel.get_by_role("button", name="Unlock Wrapped").click()
    expect(page.locator("#wrapped")).to_contain_text("Wrapped is open.")
    expect(page.get_by_role("button", name="Unlock Wrapped")).to_have_count(0)
    _fits(page)
    page.screenshot(path=tmp_path / "admin-wrapped-open.png", full_page=True)

    # WRAP-010: the player lands on the Welcome card.
    page.goto(f"{live_server}/wrapped?open=1")
    expect(_card(page, 1)).to_contain_text("NextGen 2027 Wrapped")
    expect(_card(page, 1)).to_contain_text("Hi, Test.")
    expect(_card(page, 1)).to_be_in_viewport()
    expect(page.get_by_role("button", name="Back")).to_be_disabled()
    _fits(page)
    page.screenshot(path=tmp_path / "wrapped-welcome.png", full_page=True)

    # Swipe left for the next card, right to go back. Next, Back, and the arrow keys work too.
    _swipe(page, -150)
    expect(_card(page, 2)).to_be_in_viewport()
    expect(page.locator("[data-count]")).to_have_text("2 of 6")
    assert page.evaluate("location.hash") == "#card-2"
    _swipe(page, 150)
    expect(page.locator("[data-count]")).to_have_text("1 of 6")
    page.get_by_role("button", name="Next").click()
    page.keyboard.press("ArrowRight")
    expect(page.locator("[data-count]")).to_have_text("3 of 6")
    _settled_on(page, 3)
    expect(_card(page, 3)).to_contain_text("Your collection")
    _fits(page)
    page.screenshot(path=tmp_path / "wrapped-card-3.png", full_page=True)

    # A reload stays on the same card, and the last card has no Next.
    page.goto(f"{live_server}/wrapped?open=1#card-6")
    page.reload()
    expect(page.locator("[data-count]")).to_have_text("6 of 6")
    expect(page.get_by_role("button", name="Next")).to_be_disabled()

    # The slide uses the --motion-enter token (07 section 2), read from the page, not typed here.
    duration = page.evaluate(
        "getComputedStyle(document.querySelector('[data-deck]')).transitionDuration"
    )
    token = page.evaluate(
        "getComputedStyle(document.documentElement).getPropertyValue('--motion-enter').trim()"
    )
    assert duration == f"{int(token.removesuffix('ms')) / 1000:g}s"
    assert problems == []


def test_ui_055_reduce_motion_changes_cards_with_no_slide(
    page: Page, live_server, test_db_path, tmp_path, locked_again
):
    conn = connect(test_db_path)
    conn.execute("UPDATE game_state SET wrapped_unlocked = 1 WHERE id = 1")
    conn.close()
    problems = _problems(page)
    page.emulate_media(reduced_motion="reduce")
    page.goto(f"{live_server}/wrapped?open=1")
    deck = page.locator("[data-deck]")
    assert deck.evaluate("d => getComputedStyle(d).transitionDuration") == "0s"
    page.get_by_role("button", name="Next").click()
    # With no slide, the card is in place at once: no waiting for an animation.
    assert page.evaluate(
        "document.querySelector('#card-2').getBoundingClientRect().left"
    ) == pytest.approx(page.locator("[data-wrapped]").bounding_box()["x"], abs=1)
    _fits(page)
    page.screenshot(path=tmp_path / "wrapped-reduce-motion.png", full_page=True)
    assert problems == []


def test_wrap_010_stat_cards_show_the_players_numbers_at_min_width(
    page: Page, live_server, test_db_path, browser_name, tmp_path, locked_again
):
    # The test server's Test Player 1 met Test Player 2 first (connection 1, tests/player/conftest.py).
    # Other browser tests share this database and may add friends, so count what is there.
    conn = connect(test_db_path)
    conn.execute("UPDATE game_state SET wrapped_unlocked = 1 WHERE id = 1")
    met = conn.execute(
        "SELECT count(*) FROM connection c JOIN player p ON p.public_id = 'testpid01'"
        " WHERE p.id IN (c.player_low_id, c.player_high_id)"
    ).fetchone()[0]
    conn.close()
    problems = _problems(page)
    page.goto(f"{live_server}/wrapped?open=1#card-2")
    expect(page.locator("[data-count]")).to_have_text("2 of 6")
    people = "1 person" if met == 1 else f"{met} people"
    expect(_card(page, 2)).to_contain_text(f"You met {people} from ")
    expect(_card(page, 2)).to_contain_text("Test was your first new friend.")
    for n in (2, 4, 5, 6):
        page.goto(f"{live_server}/wrapped?open=1#card-{n}")
        page.reload()
        _settled_on(page, n)
        # WRAP-031: every card says something, and never a zero or a blank.
        text = _card(page, n).inner_text()
        assert text.count("\n") >= 1, text
        assert " 0 " not in text and "None" not in text, text
        _fits(page)
        page.screenshot(path=tmp_path / f"wrapped-{browser_name}-card-{n}.png")
    assert problems == []


@pytest.fixture
def longest_verse(test_db_path):
    """Test Player 1 typed Esther 8:9, the longest verse in the Bible, for two new friends.

    The friends are made here and removed after, so no other test's pairs get in the way, and two
    answers make it the top verse even if other tests added one verse each.
    """
    conn = connect(test_db_path)
    me, church = conn.execute(
        "SELECT id, church_id FROM player WHERE public_id = 'testpid01'"
    ).fetchone()
    friends = []
    for n in (1, 2):
        friend = conn.execute(
            "INSERT INTO player (public_id, first_name, last_name, church_id, is_under_18,"
            " pin_hash) VALUES (?, 'Test', ?, ?, 0, 'not-a-real-hash')",
            (f"testverse{n}", f"Verse Friend {n}", church),
        ).lastrowid
        low, high = sorted((me, friend))
        connection_id = conn.execute(
            "INSERT INTO connection"
            " (player_low_id, player_high_id, scanner_id, question_category, is_same_church)"
            " VALUES (?, ?, ?, 'verse', 1)",
            (low, high, me),
        ).lastrowid
        conn.execute(
            "INSERT INTO icebreaker_answer"
            " (connection_id, about_player_id, typed_by_player_id, answer_text)"
            " VALUES (?, ?, ?, 'Esther 8:9')",
            (connection_id, friend, me),
        )
        friends.append((friend, connection_id))
    conn.close()
    yield me
    conn = connect(test_db_path)
    for friend, connection_id in friends:
        conn.execute(
            "DELETE FROM icebreaker_answer WHERE connection_id = ?", (connection_id,)
        )
        conn.execute("DELETE FROM connection WHERE id = ?", (connection_id,))
        conn.execute("DELETE FROM player WHERE id = ?", (friend,))
    conn.close()


def test_wrap_012_collection_card_fits_the_longest_verse_at_min_width(
    page: Page,
    live_server,
    test_db_path,
    browser_name,
    tmp_path,
    locked_again,
    longest_verse,
):
    conn = connect(test_db_path)
    conn.execute("UPDATE game_state SET wrapped_unlocked = 1 WHERE id = 1")
    conn.close()
    problems = _problems(page)
    page.goto(f"{live_server}/wrapped?open=1#card-3")
    _settled_on(page, 3)
    card = _card(page, 3)
    # Other browser tests share this database, so the counts come from it (WRAP-012).
    conn = connect(test_db_path)
    verses, _, top = wrapped.collection(
        conn, longest_verse, CONFIG["icebreaker"]["categories"]
    )
    conn.close()
    assert top == "Esther 8:9" and verses >= 2
    expect(card).to_contain_text(f"You collected {verses} favorite verses")
    expect(card).to_contain_text(f"Your top verse: {top}")
    quote = card.locator(".wrapped-quote")
    expect(quote).to_be_visible()
    assert quote.evaluate("q => getComputedStyle(q).fontStyle") == "italic"
    # The title is not hidden under the sticky top bar after the jump to #card-3.
    bar = page.locator(".top-bar").bounding_box()
    title = card.get_by_role("heading", name="Your collection").bounding_box()
    assert title["y"] >= bar["y"] + bar["height"]
    # Nothing of the card spills past its border or off the screen.
    box, inner = card.bounding_box(), quote.bounding_box()
    assert inner["y"] + inner["height"] <= box["y"] + box["height"]
    _fits(page)
    page.screenshot(
        path=tmp_path / f"wrapped-{browser_name}-collection.png", full_page=True
    )
    assert problems == []


def test_wrap_033_save_as_image_downloads_the_card_on_screen(
    page: Page, live_server, test_db_path, browser_name, tmp_path, locked_again
):
    conn = connect(test_db_path)
    conn.execute("UPDATE game_state SET wrapped_unlocked = 1 WHERE id = 1")
    conn.close()
    problems = _problems(page)
    page.goto(f"{live_server}/wrapped?open=1")
    save = page.get_by_role("link", name="Save as image")
    # Only the card on screen can be tapped (the others are inert), so one link at a time.
    expect(save).to_have_count(1)
    expect(save).to_be_visible()
    _fits(page)
    page.screenshot(path=tmp_path / f"wrapped-{browser_name}-save.png", full_page=True)
    for n in (1, 2):
        if n == 2:
            page.get_by_role("button", name="Next").click()
            _settled_on(page, 2)
        with page.expect_download() as caught:
            save.click()
        download = caught.value
        assert download.suggested_filename == f"side-quest-wrapped-{n}.png"
        path = tmp_path / download.suggested_filename
        download.save_as(path)
        with Image.open(path) as image:
            assert (image.format, image.size) == (
                "PNG",
                (wrapped_image.WIDTH, wrapped_image.HEIGHT),
            )
    # Tapping Save is a tap, not a swipe: the deck stays on card 2.
    expect(page.locator("[data-count]")).to_have_text("2 of 6")
    # A swipe that starts on the button still moves the deck, and drags no link.
    box = save.bounding_box()
    x, y = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
    page.mouse.move(x, y)
    page.mouse.down()
    page.mouse.move(x - 150, y, steps=5)
    page.mouse.up()
    expect(page.locator("[data-count]")).to_have_text("3 of 6")
    assert problems == []


@pytest.mark.parametrize("motion", ["no-preference", "reduce"])
def test_wrap_034_loading_screen_plays_then_a_tap_opens_the_cards(
    page: Page, live_server, test_db_path, browser_name, tmp_path, locked_again, motion
):
    conn = connect(test_db_path)
    conn.execute("UPDATE game_state SET wrapped_unlocked = 1 WHERE id = 1")
    conn.close()
    problems = _problems(page)
    page.emulate_media(reduced_motion=motion)
    page.goto(f"{live_server}/wrapped")
    expect(
        page.get_by_role("heading", name="wrapping things up for you")
    ).to_be_visible()
    button = page.get_by_role("button", name="Open Wrapped")
    expect(button).to_have_count(0)  # hidden until the cards are here
    moving = page.locator(".wrapped-loading-fill").evaluate(
        "e => e.getAnimations().length"
    )
    assert (moving > 0) == (motion == "no-preference")  # UI-055
    dots = page.locator(".wrapped-dots")
    clips = set()
    for _ in range(15):  # one full round of one, two, three dots
        clips.add(dots.evaluate("e => getComputedStyle(e).clipPath"))
        page.wait_for_timeout(100)
    assert len(clips) == (3 if motion == "no-preference" else 1)
    line = page.locator("[data-wrapped-line]")
    first = line.inner_text()
    expect(line).not_to_have_text(first)
    _fits(page)
    page.screenshot(path=tmp_path / f"loading-{browser_name}-{motion}.png")

    longest = (CONFIG["wrapped"]["loading_max_seconds"] + 5) * 1000
    expect(button).to_be_visible(timeout=longest)
    assert _card(page, 1).is_hidden()  # still a surprise until the tap
    _fits(page)
    page.screenshot(path=tmp_path / f"loading-{browser_name}-{motion}-ready.png")
    button.click()
    expect(_card(page, 1)).to_contain_text("Hi, Test.")
    expect(_card(page, 1)).to_be_in_viewport()
    page.get_by_role("button", name="Next").click()
    expect(page.locator("[data-count]")).to_have_text("2 of 6")
    _fits(page)
    assert problems == []


def test_wrap_034_a_failed_try_is_repeated(
    page: Page, live_server, test_db_path, locked_again
):
    conn = connect(test_db_path)
    conn.execute("UPDATE game_state SET wrapped_unlocked = 1 WHERE id = 1")
    conn.close()
    tries = []

    def fail_once(route):
        if "hx-request" not in route.request.headers:
            return route.continue_()
        tries.append(1)
        return route.fulfill(status=503) if len(tries) == 1 else route.continue_()

    page.route("**/wrapped", fail_once)
    page.goto(f"{live_server}/wrapped")
    button = page.get_by_role("button", name="Open Wrapped")
    retry = CONFIG["qr"]["poll_retry_seconds"]
    longest = (CONFIG["wrapped"]["loading_max_seconds"] + retry + 5) * 1000
    expect(button).to_be_visible(timeout=longest)
    assert len(tries) == 2
