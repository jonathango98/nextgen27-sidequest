"""Wrapped "Save as image": one card as a PNG, made on the server with Pillow (WRAP-033, DEC-048).

The picture is drawn only from what it is handed: a card's title and its image lines. It never
reads the database, so it cannot pick up anyone else's name or answers (WRAP-032). What goes in
the image lines is decided in `app/services/wrapped.py`.

The look follows the main screen (07 section 2): the screen colors from tokens.css, Outfit
titles, Inter text, and the white K mark. The fonts are the same files the pages use.
"""

import io
import re
import unicodedata
from functools import cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from app.services.wrapped import Card

STATIC = Path(__file__).resolve().parent.parent / "static"
TOKENS = STATIC / "css" / "tokens.css"
TITLE_FONT = STATIC / "fonts" / "outfit-latin.woff2"
TEXT_FONT = STATIC / "fonts" / "inter-latin.woff2"
K_MARK = STATIC / "img" / "k-mark-white.webp"

# Layout, in pixels of the picture. A phone story is 9:16 (not game numbers, AI-013).
WIDTH, HEIGHT = 1080, 1920
MARGIN = 96
TITLE_SIZE = 120
TEXT_SIZE = 56
BRAND_SIZE = 48
LINE_GAP = 24
K_MARK_HEIGHT = 110
BRAND = "Side Quest"
FOOTER = "NextGen 2027 Wrapped"
TITLE_WEIGHT = 700  # --font-weight-title
TEXT_WEIGHT = 400
# Words sit between the top bar and the footer, a line's height clear of each. Text that doesn't
# fit, like a 120-letter church name twice on card 6, moves up, then shrinks a step at a time.
TOP = MARGIN + K_MARK_HEIGHT + TEXT_SIZE
BOTTOM = HEIGHT - MARGIN - BRAND_SIZE - TEXT_SIZE
TEXT_MIN_SIZE = 32
TEXT_STEP = 4
# A character no font has: what the font draws for it is its "missing letter" box.
NOTDEF = "\uffff"
# Letters Unicode gives no plain form, mapped by hand. The rest come from NFKD (ễ to e).
SIMILAR = {"Đ": "D", "đ": "d", "Ø": "O", "ø": "o", "Ł": "L", "ł": "l"}


@cache
def _colors() -> dict[str, str]:
    """UI-001: the main screen colors from tokens.css, so the picture matches the screen."""
    css = TOKENS.read_text()
    wanted = ("bg", "text", "muted", "accent")
    return {
        name: re.search(rf"--color-screen-{name}:\s*(#[0-9a-fA-F]{{6}})", css).group(1)
        for name in wanted
    }


def _font(path: Path, size: int, weight: int) -> ImageFont.FreeTypeFont:
    font = ImageFont.truetype(str(path), size)
    font.set_variation_by_axes([weight])
    return font


def _drawable(text: str, font: ImageFont.FreeTypeFont) -> str:
    """The text with only characters the font can draw, so no "missing letter" box shows.

    Sign-up takes any name, but the font files have Latin letters only. A letter with marks the
    font lacks becomes its plain letter (Nguyễn to Nguyen). Anything else, like an emoji or a
    Chinese character, is left out, and "Hi, ." becomes "Hi.".
    """
    missing = font.getmask(NOTDEF)
    box = (missing.size, bytes(missing))

    @cache  # one glyph render per different character
    def drawn(ch: str) -> bool:
        mask = font.getmask(ch)
        return ch.isspace() or (mask.size, bytes(mask)) != box

    kept = []
    for ch in text:
        if drawn(ch):
            kept.append(ch)
            continue
        for plain in (SIMILAR.get(ch, ""), unicodedata.normalize("NFKD", ch)[0]):
            if plain and plain != ch and drawn(plain):
                kept.append(plain)
                break
    line = " ".join("".join(kept).split())
    return re.sub(r"\s+([,.!?])", r"\1", line).replace(",.", ".")


def _wrap(draw: ImageDraw.ImageDraw, text: str, font, width: int) -> list[str]:
    """Breaks text into lines that fit `width`, at spaces. A word longer than a line is split."""
    lines: list[str] = []
    for word in text.split():
        if lines and draw.textlength(f"{lines[-1]} {word}", font=font) <= width:
            lines[-1] = f"{lines[-1]} {word}"
            continue
        lines.append("")
        for ch in word:
            if lines[-1] and draw.textlength(lines[-1] + ch, font=font) > width:
                lines.append("")
            lines[-1] += ch
    return lines


def _rows(draw: ImageDraw.ImageDraw, card: Card, size: int) -> list[tuple]:
    """Each line to draw, with its font and how far down the next one goes, at text `size`.

    A row with no words is the space under the title or between two image lines.
    """
    room = WIDTH - 2 * MARGIN
    title = _font(TITLE_FONT, TITLE_SIZE, TITLE_WEIGHT)
    text = _font(TEXT_FONT, size, TEXT_WEIGHT)
    rows = [
        (line, title, TITLE_SIZE + LINE_GAP)
        for line in _wrap(draw, _drawable(card.title, title), title, room)
    ]
    rows.append(("", text, size))
    for paragraph in card.image_lines:
        rows += [
            (line, text, size + LINE_GAP)
            for line in _wrap(draw, _drawable(paragraph, text), text, room)
        ]
        rows.append(("", text, LINE_GAP))
    return rows


def _height(rows: list[tuple]) -> int:
    return sum(step for _, _, step in rows)


def render(card: Card) -> bytes:
    """The card as a PNG: its title and its image lines only (WRAP-032)."""
    colors = _colors()
    image = Image.new("RGB", (WIDTH, HEIGHT), colors["bg"])
    draw = ImageDraw.Draw(image)

    # Top bar: the K mark on the left, the brand on the right, like the main screen header.
    mark = Image.open(K_MARK).convert("RGBA")
    mark = mark.resize((mark.width * K_MARK_HEIGHT // mark.height, K_MARK_HEIGHT))
    image.paste(mark, (MARGIN, MARGIN), mark)
    brand = _font(TITLE_FONT, BRAND_SIZE, TITLE_WEIGHT)
    draw.text(
        (WIDTH - MARGIN, MARGIN + K_MARK_HEIGHT // 2),
        BRAND,
        font=brand,
        fill=colors["text"],
        anchor="rm",
    )

    # The title and lines, from the upper third down, moved up or made smaller to fit.
    size = TEXT_SIZE
    rows = _rows(draw, card, size)
    while _height(rows) > BOTTOM - TOP and size > TEXT_MIN_SIZE:
        size -= TEXT_STEP
        rows = _rows(draw, card, size)
    y = max(TOP, min(HEIGHT // 3, BOTTOM - _height(rows)))
    for line, font, step in rows:
        if line:
            draw.text((MARGIN, y), line, font=font, fill=colors["text"])
        y += step

    # Footer in the accent color.
    draw.text(
        (MARGIN, HEIGHT - MARGIN),
        FOOTER,
        font=brand,
        fill=colors["accent"],
        anchor="ls",
    )
    out = io.BytesIO()
    image.save(out, format="PNG")
    return out.getvalue()
