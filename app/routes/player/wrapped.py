"""Wrapped (WRAP-002, WRAP-010): the note until an admin unlocks it, then the cards."""

import sqlite3
from typing import Annotated

from fastapi import APIRouter, Depends, Request

from app.auth.current import CurrentPlayer, get_current_player
from app.db import get_db
from app.rendering import templates
from app.services import wrapped as wrapped_service

router = APIRouter()

Player = Annotated[CurrentPlayer, Depends(get_current_player)]
Db = Annotated[sqlite3.Connection, Depends(get_db)]


@router.get("/wrapped")
def wrapped(request: Request, player: Player, conn: Db):
    # WRAP-002: locked, the page gets no cards at all, so a typed card address shows only the note.
    # GAME-108: works whatever the game state, so it opens on Sunday while the game is off.
    cards = ()
    if wrapped_service.is_unlocked(conn):
        # SAFE-004: the player's own first name only (WRAP-032).
        me = conn.execute(
            "SELECT id, first_name FROM player WHERE public_id = ?",
            (player.public_id,),
        ).fetchone()
        # WRAP-010: the player's own numbers and totals that name nobody (WRAP-016).
        numbers = wrapped_service.numbers(conn, me["id"], request.app.state.config)
        cards = wrapped_service.cards(me["first_name"], numbers)
    return templates.TemplateResponse(request, "player/wrapped.html", {"cards": cards})
