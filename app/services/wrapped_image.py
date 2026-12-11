"""Wrapped "Save as image": one card as a PNG, made on the server with Pillow (WRAP-033, DEC-048).

The picture is drawn only from what it is handed: a card's title and its image lines. It never
reads the database, so it cannot pick up anyone else's name or answers (WRAP-032). What goes in
the image lines is decided in `app/services/wrapped.py`.

The look follows the main screen (07 section 2): the screen colors from tokens.css, Outfit
titles, Inter text, and the white K mark. The fonts are the same files the pages use.
"""

import io
import re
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


def _wrap(draw: ImageDraw.ImageDraw, text: str, font, width: int) -> list[str]:
    """Breaks text into lines that fit `width`, at spaces. A word too long for a line stays whole."""
    lines: list[str] = []
    for word in text.split():
        if lines and draw.textlength(f"{lines[-1]} {word}", font=font) <= width:
            lines[-1] = f"{lines[-1]} {word}"
        else:
            lines.append(word)
    return lines


def render(card: Card) -> bytes:
    """The card as a PNG: its title and its image lines only (WRAP-032)."""
    colors = _colors()
    image = Image.new("RGB", (WIDTH, HEIGHT), colors["bg"])
    draw = ImageDraw.Draw(image)
    room = WIDTH - 2 * MARGIN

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

    # The title and lines, stacked from the upper third down.
    title = _font(TITLE_FONT, TITLE_SIZE, TITLE_WEIGHT)
    text = _font(TEXT_FONT, TEXT_SIZE, TEXT_WEIGHT)
    y = HEIGHT // 3
    for line in _wrap(draw, card.title, title, room):
        draw.text((MARGIN, y), line, font=title, fill=colors["text"])
        y += TITLE_SIZE + LINE_GAP
    y += TEXT_SIZE
    for paragraph in card.image_lines:
        for line in _wrap(draw, paragraph, text, room):
            draw.text((MARGIN, y), line, font=text, fill=colors["text"])
            y += TEXT_SIZE + LINE_GAP
        y += LINE_GAP

    # Footer in the accent color.
    draw.text(
        (MARGIN, HEIGHT - MARGIN),
        FOOTER,
        font=brand,
        fill=colors["accent"],
        anchor="ls",
    )
    out = io.BytesIO()
    image.save(out, format="PNG", optimize=True)
    return out.getvalue()
