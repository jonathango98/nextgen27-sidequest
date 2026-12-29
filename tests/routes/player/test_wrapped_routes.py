"""GET /wrapped and the card pictures, before and after the unlock (WRAP-002, WRAP-010, WRAP-033)."""

import io
import re

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.auth.current import CurrentPlayer, get_current_player
from app.db import connect
from app.main import create_app
from app.routes.player.wrapped import OPENED_COOKIE
from app.services import wrapped, wrapped_image
from app.services.game_state import set_state
from app.services.wrapped import Card
from tests.conftest import seed_fake_players

FAKE_PLAYER = CurrentPlayer(public_id="testpid01", score=0)  # fake data (ENG-047)
FAKE_ADMIN_ID = 7
NOTE = "Your Wrapped unlocks on Sunday."


@pytest.fixture
def db_path(tmp_path):
    path = tmp_path / "wrapped.db"
    # testpid02 is Test Player 2, whose name must never show on Test Player 1's Wrapped.
    seed_fake_players(path, FAKE_PLAYER.public_id, "testpid02")
    return path


@pytest.fixture
def client(db_path):
    app = create_app()
    app.dependency_overrides[get_current_player] = lambda: FAKE_PLAYER
    with TestClient(app) as c:
        app.state.db_path = db_path
        # A phone that has opened Wrapped before, so it goes straight to the cards (WRAP-034).
        c.cookies.set(OPENED_COOKIE, "1")
        yield c


def _unlock(db_path):
    conn = connect(db_path)
    wrapped.unlock(conn, FAKE_ADMIN_ID)
    conn.close()


def test_wrap_002_locked_wrapped_shows_only_the_note(client):
    html = client.get("/wrapped").text
    assert NOTE in html
    assert "wrapped-card" not in html
    assert "NextGen 2027 Wrapped" not in html
    assert "wrapped.js" not in html


def test_wrap_002_typed_card_address_still_shows_only_the_note(client):
    # The part after # never reaches the server, and ?card= is not a thing: the page is the note.
    for path in ("/wrapped#card-2", "/wrapped?card=2"):
        html = client.get(path).text
        assert NOTE in html
        assert "People you met" not in html


def test_wrap_010_unlocked_wrapped_shows_six_cards_starting_with_welcome(
    client, db_path
):
    _unlock(db_path)
    html = client.get("/wrapped").text
    assert NOTE not in html
    assert html.count('<li class="wrapped-card') == 6
    welcome = html.index('id="card-1"')
    assert welcome < html.index('id="card-2"') < html.index('id="card-6"')
    assert "NextGen 2027 Wrapped" in html
    assert "Hi, Test." in html
    assert "wrapped.js" in html


def test_wrap_032_cards_name_no_one_else(client, db_path):
    _unlock(db_path)
    html = client.get("/wrapped").text
    assert "Player 2" not in html
    assert "Player 1" not in html  # first name only, never the last name


@pytest.mark.parametrize("state", ["on", "paused", "off"])
def test_game_108_wrapped_opens_whatever_the_game_state(client, db_path, state):
    _unlock(db_path)
    conn = connect(db_path)
    set_state(conn, state)
    conn.close()
    assert "NextGen 2027 Wrapped" in client.get("/wrapped").text


def test_wrap_002_logged_out_goes_to_login():
    response = TestClient(create_app()).get("/wrapped", follow_redirects=False)
    assert (response.status_code, response.headers["location"]) == (303, "/login")


def test_wrap_013_page_shows_journal_counts_never_the_words(client, db_path):
    words = "Example takeaway words that stay private on Wrapped"
    conn = connect(db_path)
    conn.execute(
        "INSERT INTO session (public_id, title) VALUES ('pub-s1', 'Example Session 1')"
    )
    conn.execute(
        "INSERT INTO takeaway (player_id, session_id, text)"
        " SELECT p.id, s.id, ? FROM player p, session s WHERE p.public_id = ?",
        (words, FAKE_PLAYER.public_id),
    )
    conn.close()
    _unlock(db_path)
    html = client.get("/wrapped").text
    assert "You wrote 1 takeaway for 1 session." in html
    assert words not in html


def test_wrap_031_new_player_page_has_friendly_cards(client, db_path):
    _unlock(db_path)
    html = client.get("/wrapped").text
    assert "Your first new friend is still out there." in html
    assert "Your play style is still taking shape." in html
    # Card 6 with nobody active yet: who took part, and no church average (GAME-082).
    assert "1 church and 2 players took part." in html
    assert "average" not in html
    assert "Player 2" not in html


def test_wrap_012_page_shows_top_verse_and_never_food_text(client, db_path):
    food = "Example food answer that stays private"
    conn = connect(db_path)
    # A third fake player, so Test Player 1 has two friends: one verse pair, one food pair.
    conn.execute(
        "INSERT INTO player (public_id, first_name, last_name, church_id, is_under_18,"
        " pin_hash) SELECT 'testpid03', 'Test', 'Player 3', church_id, 0,"
        " 'not-a-real-hash' FROM player WHERE public_id = 'testpid02'"
    )
    me = conn.execute(
        "SELECT id FROM player WHERE public_id = ?", (FAKE_PLAYER.public_id,)
    ).fetchone()[0]
    for friend_public_id, category, text in (
        ("testpid02", "verse", "John 3:16"),
        ("testpid03", "food", food),
    ):
        friend = conn.execute(
            "SELECT id FROM player WHERE public_id = ?", (friend_public_id,)
        ).fetchone()[0]
        low, high = sorted((me, friend))
        connection_id = conn.execute(
            "INSERT INTO connection (player_low_id, player_high_id, scanner_id,"
            " question_category, is_same_church) VALUES (?, ?, ?, ?, 1)",
            (low, high, me, category),
        ).lastrowid
        # GAME-015: Test Player 1 typed the friend's answer.
        conn.execute(
            "INSERT INTO icebreaker_answer (connection_id, about_player_id,"
            " typed_by_player_id, answer_text) VALUES (?, ?, ?, ?)",
            (connection_id, friend, me, text),
        )
    conn.close()
    _unlock(db_path)
    html = client.get("/wrapped").text
    assert "You collected 1 favorite verse and 1 favorite food." in html
    assert "Your top verse: John 3:16" in html
    assert 'class="wrapped-quote"' in html
    assert food not in html


# WRAP-033, DEC-086: Save as image


def _png(response) -> Image.Image:
    return Image.open(io.BytesIO(response.content))


def test_wrap_002_locked_wrapped_has_no_pictures(client):
    for n in range(1, 7):
        assert client.get(f"/wrapped/card/{n}.png").status_code == 404


def test_wrap_033_each_card_downloads_as_a_png(client, db_path):
    _unlock(db_path)
    for n in range(1, 7):
        response = client.get(f"/wrapped/card/{n}.png")
        assert response.status_code == 200
        assert response.headers["content-type"] == "image/png"
        assert response.headers["content-disposition"] == (
            f'attachment; filename="side-quest-wrapped-{n}.png"'
        )
        # The player's own numbers: never kept in a shared cache.
        assert response.headers["cache-control"] == "no-store"
        assert _png(response).size == (wrapped_image.WIDTH, wrapped_image.HEIGHT)


@pytest.mark.parametrize("path", ["0.png", "7.png", "-1.png", "one.png", "1.jpg"])
def test_wrap_033_only_cards_1_to_6_exist(client, db_path, path):
    _unlock(db_path)
    assert client.get(f"/wrapped/card/{path}").status_code == 404


def test_wrap_033_logged_out_goes_to_login():
    response = TestClient(create_app()).get(
        "/wrapped/card/1.png", follow_redirects=False
    )
    assert (response.status_code, response.headers["location"]) == (303, "/login")


def test_wrap_033_every_card_has_a_save_link(client, db_path):
    _unlock(db_path)
    html = client.get("/wrapped").text
    assert html.count(">Save as image</a>") == 6
    for n in range(1, 7):
        assert f'href="/wrapped/card/{n}.png"' in html


def test_wrap_032_picture_leaves_out_the_first_friends_name(client, db_path):
    conn = connect(db_path)
    me, friend = (
        conn.execute("SELECT id FROM player WHERE public_id = ?", (p,)).fetchone()[0]
        for p in (FAKE_PLAYER.public_id, "testpid02")
    )
    low, high = sorted((me, friend))
    conn.execute(
        "INSERT INTO connection (player_low_id, player_high_id, scanner_id,"
        " question_category, is_same_church) VALUES (?, ?, ?, 'food', 1)",
        (low, high, me),
    )
    conn.close()
    _unlock(db_path)
    assert "Test was your first new friend." in client.get("/wrapped").text
    # The picture is drawn from exactly the count line: no friend's name.
    expected = wrapped_image.render(
        Card("People you met", image_lines=("You met 1 person from 1 church.",))
    )
    assert client.get("/wrapped/card/2.png").content == expected


def test_wrap_034_first_open_gets_a_loading_screen_then_the_cards(client, db_path):
    _unlock(db_path)
    client.cookies.clear()
    cfg = client.app.state.config["wrapped"]
    waits = set()
    for _ in range(20):
        html = client.get("/wrapped").text
        assert "wrapping things up for you" in html
        assert "Hi, Test." not in html  # no cards yet
        wait = int(re.search(r"load delay:(\d+)ms", html)[1])
        low, high = cfg["loading_min_seconds"], cfg["loading_max_seconds"]
        assert low * 1000 <= wait <= high * 1000
        waits.add(wait)
    assert len(waits) > 1  # phones spread out

    cards = client.get("/wrapped", headers={"HX-Request": "true"})
    assert cards.text.count('<li class="wrapped-card') == 6
    assert "<html" not in cards.text  # API-002: only the cards
    assert OPENED_COOKIE in cards.headers["set-cookie"]


def test_wrap_034_link_without_javascript_opens_the_cards(client, db_path):
    _unlock(db_path)
    client.cookies.clear()
    assert 'href="/wrapped?open=1"' in client.get("/wrapped").text
    assert "Hi, Test." in client.get("/wrapped?open=1").text


def test_wrap_002_locked_has_no_loading_screen_and_is_not_remembered(client):
    client.cookies.clear()
    assert "wrapping things up" not in client.get("/wrapped").text
    for headers in ({}, {"HX-Request": "true"}):
        response = client.get("/wrapped?open=1", headers=headers)
        assert NOTE in response.text
        assert "set-cookie" not in response.headers
