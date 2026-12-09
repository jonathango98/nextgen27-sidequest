"""Scanner page (ARCH-025, UI-037), saving a scan (GAME-014) or a session check-in (GAME-020),
and the icebreaker (GAME-017),
where each player saves the answer they typed for the other (GAME-015, GAME-016),
with the words of a picked verse (DEC-083)."""

import sqlite3
import time
from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response

from app.auth import csrf
from app.auth.current import CurrentPlayer, LoginRequired, get_current_player
from app.db import get_db
from app.forms import read_form
from app.rendering import templates
from app.services import bible, checkins, connections, players, qr
from app.services.game_state import GAME_NOT_ON_MESSAGES, GameNotOn, current_state

router = APIRouter()


def current_time() -> float:
    return time.time()


Player = Annotated[CurrentPlayer, Depends(get_current_player)]
Db = Annotated[sqlite3.Connection, Depends(get_db)]
Form = Annotated[dict[str, str], Depends(read_form)]
Now = Annotated[float, Depends(current_time)]


def player_id(conn: sqlite3.Connection, player: CurrentPlayer) -> int:
    row = conn.execute(
        "SELECT id FROM player WHERE public_id = ?", (player.public_id,)
    ).fetchone()
    if row is None:
        raise LoginRequired
    return row["id"]


@router.get("/scan")
def scanner(request: Request, player: Player):
    token = csrf.token_for(request)
    # ARCH-025: the page only accepts codes that start with this version.
    qr_format = request.app.state.config["qr"]["format_version"]
    response = templates.TemplateResponse(
        request, "player/scan.html", {"qr_format": qr_format, "csrf_token": token}
    )
    csrf.set_token(response, token)
    return response


@router.post("/scan", dependencies=[Depends(csrf.require_csrf)])
def scan_submit(request: Request, player: Player, conn: Db, form: Form, now: Now):
    # API-002: only the result fragment, swapped in under the camera.
    config = request.app.state.config
    payload = form.get("payload", "")
    # GAME-020: a session code from the hall screen is a check-in. Anything else is My Code.
    if players.scan_kind(payload.strip(), config["qr"]) == qr.SESSION_KIND:
        return _check_in(request, player, conn, payload, now)
    try:
        met = connections.scan(
            conn,
            scanner_public_id=player.public_id,
            payload=form.get("payload", ""),
            now=now,
            config=request.app.state.config,
        )
    except connections.ScanRefused as refused:
        return templates.TemplateResponse(
            request,
            "partials/error.html",
            {"error_code": refused.code, "message": refused.message},
            status_code=refused.status,
        )
    # GAME-017: straight to the icebreaker, which shows the friend's name, church, and question.
    return Response(status_code=204, headers={"HX-Redirect": f"/connections/{met.id}"})


def _check_in(request: Request, player: CurrentPlayer, conn, payload: str, now: float):
    # GAME-022, GAME-023, GAME-025: saved with its tier points, once per session. GameNotOn goes
    # to the app's 423 handler, like every other earning action (API-020).
    try:
        result = checkins.check_in(
            conn,
            player_public_id=player.public_id,
            payload=payload,
            now=now,
            config=request.app.state.config,
        )
    except players.ScanRefused as refused:
        return templates.TemplateResponse(
            request,
            "partials/error.html",
            {"error_code": refused.code, "message": refused.message},
            status_code=refused.status,
        )
    return templates.TemplateResponse(
        request, "player/partials/checked_in.html", {"checkin": result}
    )


@router.get("/connections/{connection_id}")
def icebreaker(request: Request, player: Player, conn: Db, connection_id: int):
    me = player_id(conn, player)
    met = connections.for_player(conn, connection_id, me)
    token = csrf.token_for(request)
    # SAFE-006: someone outside the pair gets the same 404 as a missing id.
    context = {
        "connection": met,
        "csrf_token": token,
        "max_chars": connections.ANSWER_MAX_CHARS,
        "bible": bible,
    }
    if met is None:
        context |= {"error_code": "NOT_FOUND", "message": "We couldn't find that."}
    else:
        context["save_points"] = connections.save_points(
            conn, met.id, me, request.app.state.config["points"]
        )
    response = templates.TemplateResponse(
        request, "player/icebreaker.html", context, status_code=200 if met else 404
    )
    csrf.set_token(response, token)
    return response


@router.get("/bible/verse")
def verse_text(
    request: Request,
    player: Player,
    conn: Db,
    book: str = "",
    chapter: str = "",
    verse: str = "",
):
    # GAME-102, DEC-068: the icebreaker waits while paused, so this part of it does too.
    if current_state(conn) == "paused":
        raise GameNotOn("PAUSED")
    # DEC-083, API-002: only the fragment shown above "Their answer", empty when there are no words.
    return templates.TemplateResponse(
        request,
        "player/partials/verse_text.html",
        {"text": bible.asv_text(book, chapter, verse)},
    )


@router.post(
    "/connections/{connection_id}/answer", dependencies=[Depends(csrf.require_csrf)]
)
def save_answer(
    request: Request, player: Player, conn: Db, form: Form, connection_id: int
):
    me = player_id(conn, player)
    text = form.get("answer", "")
    if (
        "book" in form
    ):  # WRAP-012: the verse pickers send three fields, saved as one answer
        text = f"{form['book']} {form.get('chapter', '')}:{form.get('verse', '')}"
    context = {
        "csrf_token": form.get("csrf_token", ""),
        "max_chars": connections.ANSWER_MAX_CHARS,
        "answer": text,
        "bible": bible,
    }
    status = 200
    try:
        context["earned"] = connections.save_answer(
            conn,
            connection_id=connection_id,
            player_id=me,
            text=text,
            config=request.app.state.config,
        )
    except connections.AnswerRefused as refused:
        status = refused.status
        context |= {"error_code": refused.code, "message": refused.message}
    except GameNotOn as paused:
        # API-020: the form stays, with the paused or off message above it.
        status = 423
        context |= {
            "error_code": paused.error_code,
            "message": GAME_NOT_ON_MESSAGES[paused.error_code],
        }
    context["connection"] = connections.for_player(conn, connection_id, me)
    context["save_points"] = connections.save_points(
        conn, connection_id, me, request.app.state.config["points"]
    )
    # API-002: HTMX swaps only the answer card. Without JavaScript, the whole page (API-007).
    name = (
        "player/partials/icebreaker_answer.html"
        if request.headers.get("HX-Request")
        else "player/icebreaker.html"
    )
    return templates.TemplateResponse(request, name, context, status_code=status)
