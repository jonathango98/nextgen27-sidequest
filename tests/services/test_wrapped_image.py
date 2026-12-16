import io

import pytest
from PIL import Image, ImageDraw

from app.services import churches, wrapped, wrapped_image
from app.services.wrapped import Card

# Fake data only (ENG-047): "Example Friend" stands in for another player's name.
FRIEND = "Example Friend"
VERSE = "John 3:16"
# One player's numbers, with every card filled in (fake data only).
NUMBERS = wrapped.Numbers(
    people_met=12,
    people_churches=4,
    first_friend=FRIEND,
    takeaways=5,
    takeaway_sessions=3,
    play_style="connector",
    boxes_earned=2,
    cross_church_connections=340,
    churches=18,
    players=420,
    church="Example Church A",
    church_average=55,
    church_played=20,
    church_met=9,
    verses_collected=3,
    foods_collected=1,
    top_verse=VERSE,
)


def _cards():
    return wrapped.cards("Test", NUMBERS)


def _open(png: bytes) -> Image.Image:
    return Image.open(io.BytesIO(png))


def _hex(rgb) -> str:
    return "#{:02x}{:02x}{:02x}".format(*rgb[:3])


def test_wrap_033_card_is_a_phone_sized_png():
    image = _open(wrapped_image.render(_cards()[0]))
    assert image.format == "PNG"
    assert image.size == (wrapped_image.WIDTH, wrapped_image.HEIGHT)
    assert wrapped_image.WIDTH * 16 == wrapped_image.HEIGHT * 9  # a 9:16 phone story


def test_wrap_032_screen_lines_never_reach_the_picture():
    # A friend's name or a verse on screen leaves the picture exactly as if it weren't there.
    plain = Card("Example card")
    shown = Card("Example card", lines=(f"Your first friend: {FRIEND}", VERSE))
    assert wrapped_image.render(shown) == wrapped_image.render(plain)


def test_wrap_032_image_lines_are_drawn():
    plain = Card("Example card")
    with_numbers = Card("Example card", image_lines=("12 people from 4 churches",))
    assert wrapped_image.render(with_numbers) != wrapped_image.render(plain)


def test_wrap_032_card_1_puts_only_the_players_own_first_name_in_the_picture():
    assert _cards()[0].image_lines[0] == "Hi, Test."


def test_wrap_032_first_friends_name_stays_off_the_picture():
    people = _cards()[1]
    assert any(FRIEND in line for line in people.lines)  # shown on the player's screen
    assert people.image_lines == ("You met 12 people from 4 churches.",)


def test_wrap_032_top_verse_stays_off_the_picture():
    collection = _cards()[2]
    assert any(VERSE in line for line in collection.lines)
    assert collection.image_lines == (
        "You collected 3 favorite verses and 1 favorite food.",
    )


def test_wrap_032_no_picture_names_anyone_else_or_the_verse():
    for card in _cards():
        words = " ".join((card.title, *card.image_lines))
        assert FRIEND not in words
        assert VERSE not in words


def test_wrap_032_own_numbers_and_card_6_totals_go_in_the_picture():
    cards = _cards()
    assert cards[3].image_lines == cards[3].lines  # journal counts
    assert cards[4].image_lines == cards[4].lines  # own play style and blind boxes
    # DEC-053: card 6 may name the player's own church, since it names no person.
    assert cards[5].image_lines == cards[5].lines
    assert any("Example Church A" in line for line in cards[5].image_lines)


def test_wrap_033_every_card_renders():
    for card in _cards():
        assert _open(wrapped_image.render(card)).size == (
            wrapped_image.WIDTH,
            wrapped_image.HEIGHT,
        )


def test_ui_001_picture_uses_the_main_screen_colors():
    colors = wrapped_image._colors()
    image = _open(wrapped_image.render(_cards()[0])).convert("RGB")
    assert _hex(image.getpixel((0, 0))) == colors["bg"].lower()


def test_wrap_033_long_text_wraps_inside_the_margins():
    draw = ImageDraw.Draw(Image.new("RGB", (1, 1)))
    font = wrapped_image._font(
        wrapped_image.TEXT_FONT, wrapped_image.TEXT_SIZE, wrapped_image.TEXT_WEIGHT
    )
    room = wrapped_image.WIDTH - 2 * wrapped_image.MARGIN
    lines = wrapped_image._wrap(draw, "Example words that go on " * 10, font, room)
    assert len(lines) > 1
    assert all(draw.textlength(line, font=font) <= room for line in lines)


# WRAP-033: names the font files can't draw. Sign-up takes any name (fake names only, ENG-047).


def _text_font():
    return wrapped_image._font(
        wrapped_image.TEXT_FONT, wrapped_image.TEXT_SIZE, wrapped_image.TEXT_WEIGHT
    )


@pytest.mark.parametrize(
    ("typed", "drawn"),
    [
        ("Hi, José.", "Hi, José."),  # the font has é: kept as typed
        ("Hi, Zoë O'Neil-Æsa.", "Hi, Zoë O'Neil-Æsa."),
        ("Hi, Nguyễn Đức.", "Hi, Nguyen Duc."),  # no ễ or Đ in the font: plain letters
        ("Hi, Test😊.", "Hi, Test."),  # emoji left out
        ("Hi, 李.", "Hi."),  # nothing of the name can be drawn
        ("Hi, Test 李 Example.", "Hi, Test Example."),
    ],
)
def test_wrap_033_picture_never_shows_a_missing_letter_box(typed, drawn):
    assert wrapped_image._drawable(typed, _text_font()) == drawn


def test_wrap_033_a_name_the_font_lacks_draws_like_its_plain_letters():
    def greet(name):
        return wrapped_image.render(Card("Example card", image_lines=(f"Hi, {name}.",)))

    assert greet("Nguyễn Đức") == greet("Nguyen Duc")
    assert greet("Test😊") == greet("Test")


def test_wrap_033_longest_church_name_stays_clear_of_the_footer():
    church = ("Example Church of the Longest Name " * 4)[: churches.NAME_MAX_CHARS]
    together = Card(
        "Together we made",
        image_lines=(
            "340 connections across 18 churches, among 420 players.",
            f"{church}'s average: 55 points.",
            f"20 from {church} played and met 9 other churches.",
        ),
    )
    image = _open(wrapped_image.render(together)).convert("RGB")
    bg = tuple(int(wrapped_image._colors()["bg"][i : i + 2], 16) for i in (1, 3, 5))
    # Between the last words' room and the footer, nothing but the background.
    gap = image.crop(
        (
            0,
            wrapped_image.BOTTOM,
            wrapped_image.WIDTH,
            wrapped_image.HEIGHT - 2 * wrapped_image.MARGIN,
        )
    )
    assert gap.getcolors() == [(gap.width * gap.height, bg)]


def test_wrap_033_short_cards_start_a_third_of_the_way_down():
    rows = wrapped_image._rows(
        ImageDraw.Draw(Image.new("RGB", (1, 1))), _cards()[0], wrapped_image.TEXT_SIZE
    )
    assert (
        wrapped_image.HEIGHT // 3 + wrapped_image._height(rows) <= wrapped_image.BOTTOM
    )


def test_wrap_033_a_word_longer_than_a_line_is_split_to_fit():
    draw = ImageDraw.Draw(Image.new("RGB", (1, 1)))
    room = wrapped_image.WIDTH - 2 * wrapped_image.MARGIN
    word = "ExampleChurch" * 10
    lines = wrapped_image._wrap(draw, f"20 from {word} played.", _text_font(), room)
    assert "".join(lines).replace(" ", "") == f"20from{word}played."
    assert all(draw.textlength(line, font=_text_font()) <= room for line in lines)
