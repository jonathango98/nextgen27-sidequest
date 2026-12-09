"""Home page: score and blind box progress (GAME-070, UI-036)."""

import sqlite3
from typing import Annotated

from fastapi import APIRouter, Depends, Request

from app.auth import csrf
from app.auth.current import CurrentPlayer, get_current_player
from app.db import get_db
from app.rendering import templates
from app.services import blind_boxes, leaderboards

router = APIRouter()

Player = Annotated[CurrentPlayer, Depends(get_current_player)]
Db = Annotated[sqlite3.Connection, Depends(get_db)]


def own_details(conn: sqlite3.Connection, public_id: str) -> sqlite3.Row | None:
    # UI-036, DEC-062: "Hi, <first name>", and their church in the settings menu, so they can
    # check an admin's church fix (DATA-012). Their own details, shown only to them (SAFE-004).
    return conn.execute(
        "SELECT p.first_name, c.name AS church FROM player p"
        " JOIN church c ON c.id = p.church_id WHERE p.public_id = ?",
        (public_id,),
    ).fetchone()


@router.get("/")
def home(request: Request, player: Player, conn: Db):
    # ARCH-038: the log out form needs a CSRF token.
    token = csrf.token_for(request)
    cfg = request.app.state.config
    me = own_details(conn, player.public_id)
    context = {
        "score": player.score,
        "first_name": me["first_name"] if me else None,
        "church": me["church"] if me else None,
        # GAME-085, DEC-073: own place or top percent, only if the switch is on.
        "standing": leaderboards.own_standing(
            conn, cfg["leaderboard"], player.public_id
        ),
        "csrf_token": token,
        "journal_points": cfg["points"]["journal_takeaway"],
        # GAME-070, GAME-071: points since the last milestone, worked out from score.
        "box": blind_boxes.progress(player.score, cfg["blind_box"]),
        # GAME-076, GAME-078: the bar hides and Claim box says why, once boxes ran out or closed.
        "redemption": blind_boxes.redemption(conn),
    }
    response = templates.TemplateResponse(request, "player/home.html", context)
    csrf.set_token(response, token)
    return response
