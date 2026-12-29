"""Wrapped (WRAP-002, WRAP-010): the note until an admin unlocks it, then the cards.

Each card can be saved as a picture (WRAP-033, DEC-086).
"""

import sqlite3
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response

from app.auth.current import CurrentPlayer, get_current_player
from app.db import get_db
from app.rendering import templates
from app.services import wrapped as wrapped_service
from app.services import wrapped_image

router = APIRouter()

Player = Annotated[CurrentPlayer, Depends(get_current_player)]
Db = Annotated[sqlite3.Connection, Depends(get_db)]


def _my_cards(
    request: Request,
    player: CurrentPlayer,
    conn: sqlite3.Connection,
    church: bool = True,
):
    """The player's own six cards, or () while Wrapped is locked (WRAP-002)."""
    if not wrapped_service.is_unlocked(conn):
        return ()
    # SAFE-004: the player's own first name only (WRAP-032).
    me = conn.execute(
        "SELECT id, first_name FROM player WHERE public_id = ?",
        (player.public_id,),
    ).fetchone()
    # WRAP-010: the player's own numbers and totals that name nobody (WRAP-016).
    numbers = wrapped_service.numbers(
        conn, me["id"], request.app.state.config, church=church
    )
    return wrapped_service.cards(me["first_name"], numbers)


@router.get("/wrapped")
def wrapped(request: Request, player: Player, conn: Db):
    # WRAP-002: locked, the page gets no cards at all, so a typed card address shows only the note.
    # GAME-108: works whatever the game state, so it opens on Sunday while the game is off.
    cards = _my_cards(request, player, conn)
    return templates.TemplateResponse(request, "player/wrapped.html", {"cards": cards})


@router.get("/wrapped/card/{n:int}.png")
def card_image(n: int, request: Request, player: Player, conn: Db):
    """WRAP-033, DEC-086: one of the player's own cards as a PNG to save.

    Locked, or a card that isn't 1 to 6, is NOT_FOUND, the same as the page showing no card.
    """
    cards = _my_cards(request, player, conn, church=n == 6)  # only card 6 shows it
    if not 1 <= n <= len(cards):
        raise HTTPException(404)
    return Response(
        wrapped_image.render(cards[n - 1]),  # WRAP-032: title and image lines only
        media_type="image/png",
        headers={
            "Content-Disposition": f'attachment; filename="side-quest-wrapped-{n}.png"',
            # The picture has the player's own numbers, so no shared cache keeps it.
            "Cache-Control": "no-store",
        },
    )
