import io

from PIL import Image, ImageDraw

from app.services import wrapped, wrapped_image
from app.services.wrapped import Card

# Fake data only (ENG-047): "Example Friend" stands in for another player's name.
FRIEND = "Example Friend"
VERSE = "John 3:16"


def _open(png: bytes) -> Image.Image:
    return Image.open(io.BytesIO(png))


def _hex(rgb) -> str:
    return "#{:02x}{:02x}{:02x}".format(*rgb[:3])


def test_wrap_033_card_is_a_phone_sized_png():
    image = _open(wrapped_image.render(wrapped.cards("Test")[0]))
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


def test_wrap_032_cards_put_only_the_players_own_first_name_in_the_picture():
    cards = wrapped.cards("Test")
    assert cards[0].image_lines[0] == "Hi, Test."
    # Cards 2 to 6 have no numbers yet (wrapped.stat-cards, wrapped.collection): title only.
    assert all(card.image_lines == () for card in cards[1:])


def test_ui_001_picture_uses_the_main_screen_colors():
    colors = wrapped_image._colors()
    image = _open(wrapped_image.render(wrapped.cards("Test")[0])).convert("RGB")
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
