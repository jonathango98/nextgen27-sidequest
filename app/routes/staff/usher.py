"""Usher tools: find a player by name or by scanning My Code (GAME-112, GAME-113, DEC-065), and
record a booth visit (GAME-041), a blind box handed over (GAME-073), or a turned-in hidden item
(GAME-043) by scanning My Code.
GET /usher/players, POST /usher/scan, POST /usher/booth, POST /usher/box-claim, and
POST /usher/hidden-item only (API-001).
"""

import sqlite3
import time
from typing import Annotated

from fastapi import APIRouter, Depends, Request

from app.auth import csrf
from app.auth.staff import CurrentStaff, require_role
from app.db import get_db
from app.forms import read_form
from app.rendering import templates
from app.services import blind_boxes, booths, players
from app.services.game_state import GAME_NOT_ON_MESSAGES, GameNotOn

# GAME-046: each answer comes back as answer_<question id>.
ANSWER_FIELD = "answer_"
# These pages show player names, so a shared phone's browser must not keep a copy.
NO_STORE = {"Cache-Control": "no-store"}

router = APIRouter()


def current_time() -> float:
    return time.time()


Usher = Annotated[CurrentStaff, Depends(require_role("usher"))]
Db = Annotated[sqlite3.Connection, Depends(get_db)]
Form = Annotated[dict[str, str], Depends(read_form)]
Now = Annotated[float, Depends(current_time)]


@router.get("/usher/players")
def find_player(
    request: Request, staff: Usher, conn: Db, q: str = "", player: str = ""
):
    query = players.clean_query(q)
    context = {"q": query, "query_max": players.QUERY_MAX_CHARS}
    status_code = 200
    if player:
        context["picked"] = players.find(conn, player)
        if context["picked"] is None:
            status_code = 404
            context |= {"error_code": "NOT_FOUND", "message": "We couldn't find that."}
    elif query:
        context["results"], context["more"] = players.search(conn, query)
    return templates.TemplateResponse(
        request,
        "staff/players.html",
        context,
        status_code=status_code,
        headers=NO_STORE,
    )


@router.post("/usher/scan", dependencies=[Depends(csrf.require_csrf)])
def scan_player(request: Request, staff: Usher, conn: Db, form: Form, now: Now):
    # API-002: only the fragment, swapped in under the camera.
    try:
        picked = players.from_scan(
            conn, form.get("payload", ""), now, request.app.state.config["qr"]
        )
    except players.ScanRefused as refused:
        return templates.TemplateResponse(
            request,
            "partials/error.html",
            {"error_code": refused.code, "message": refused.message},
            status_code=refused.status,
            headers=NO_STORE,
        )
    return templates.TemplateResponse(
        request,
        "staff/partials/player_card.html",
        {"picked": picked},
        headers=NO_STORE,
    )


def _refused(request: Request, status: int, code: str, message: str):
    return templates.TemplateResponse(
        request,
        "partials/error.html",
        {"error_code": code, "message": message},
        status_code=status,
        headers=NO_STORE,
    )


@router.post("/usher/booth", dependencies=[Depends(csrf.require_csrf)])
def booth_visit(request: Request, staff: Usher, conn: Db, form: Form, now: Now):
    # GAME-041: one visit per booth, saved with its points. API-002: only the fragment.
    # GAME-046: at a booth with questions, the scan shows the answer form, and its Save comes
    # back here with a ticket in place of the scan.
    booth = form.get("booth", "")
    config = request.app.state.config
    try:
        if not (booth.isascii() and booth.isdecimal()):
            raise booths.BoothRefused(*booths.BOOTH_NOT_FOUND)
        booth_id = int(booth)
        if "ticket" in form:
            public_id = booths.read_ticket(form["ticket"], booth_id, now)
            answers = {
                key.removeprefix(ANSWER_FIELD): value
                for key, value in form.items()
                if key.startswith(ANSWER_FIELD)
            }
        else:
            # ARCH-026: the server checks the code, never trusting the phone that scanned it.
            public_id = players.public_id_from_scan(
                form.get("payload", ""), now, config["qr"]
            )
            picked = booths.find_booth(conn, booth_id)
            questions = booths.questions_for(picked, config) if picked else []
            if questions:
                return _answer_form(request, conn, form, booth_id, public_id, now)
            answers = None
        visit = booths.record_visit(
            conn,
            booth_id=booth_id,
            public_id=public_id,
            staff_id=staff.id,
            config=config,
            answers=answers,
        )
    except (players.ScanRefused, booths.BoothRefused) as refused:
        return _refused(request, refused.status, refused.code, refused.message)
    except GameNotOn as paused:
        # GAME-102, API-020: booth scans wait until the game is on.
        code = paused.error_code
        return _refused(request, 423, code, GAME_NOT_ON_MESSAGES[code])
    # SAFE-028, GAME-046: the saved message never repeats the answers.
    return templates.TemplateResponse(
        request,
        "staff/partials/booth_visit.html",
        {"visit": visit, "picked": players.find(conn, public_id)},
        headers=NO_STORE,
    )


def _answer_form(request, conn, form, booth_id: int, public_id: str, now: float):
    # Refuse now what Save would refuse, so the usher doesn't pick answers for nothing.
    booth = booths.check_visit(conn, booth_id=booth_id, public_id=public_id)
    context = {
        "booth": booth,
        "questions": booths.questions_for(booth, request.app.state.config),
        "ticket": booths.make_ticket(booth_id, public_id, now),
        "picked": players.find(conn, public_id),
        "csrf_token": form.get("csrf_token", ""),
        "answer_field": ANSWER_FIELD,
    }
    return templates.TemplateResponse(
        request, "staff/partials/booth_questions.html", context, headers=NO_STORE
    )


@router.post("/usher/box-claim", dependencies=[Depends(csrf.require_csrf)])
def box_claim(request: Request, staff: Usher, conn: Db, form: Form, now: Now):
    # GAME-073: the usher hands over one sealed blind box per scan. API-002: only the fragment.
    config = request.app.state.config
    try:
        # ARCH-026: the server checks the code, never trusting the phone that scanned it.
        public_id = players.public_id_from_scan(
            form.get("payload", ""), now, config["qr"]
        )
        claim = blind_boxes.claim_box(
            conn,
            public_id=public_id,
            staff_id=staff.id,
            staff_role=staff.role,
            cfg=config["blind_box"],
        )
    except (players.ScanRefused, blind_boxes.ClaimRefused) as refused:
        return _refused(request, refused.status, refused.code, refused.message)
    except GameNotOn as paused:
        # GAME-075, API-020: the booth closes during sessions.
        code = paused.error_code
        return _refused(request, 423, code, GAME_NOT_ON_MESSAGES[code])
    return templates.TemplateResponse(
        request,
        "staff/partials/box_claim.html",
        {"claim": claim, "picked": players.find(conn, public_id)},
        headers=NO_STORE,
    )


@router.post("/usher/hidden-item", dependencies=[Depends(csrf.require_csrf)])
def hidden_item(request: Request, staff: Usher, conn: Db, form: Form, now: Now):
    # GAME-043: the usher types the item number, then scans My Code. The first player to
    # turn in an item gets its points, once in total (DATA-025). API-002: only the fragment.
    config = request.app.state.config
    try:
        # ARCH-026: the server checks the code, never trusting the phone that scanned it.
        public_id = players.public_id_from_scan(
            form.get("payload", ""), now, config["qr"]
        )
        claim = booths.claim_item(
            conn,
            item_text=form.get("item_number", ""),
            public_id=public_id,
            staff_id=staff.id,
            config=config,
        )
    except (players.ScanRefused, booths.BoothRefused) as refused:
        return _refused(request, refused.status, refused.code, refused.message)
    except GameNotOn as paused:
        # GAME-102, API-020: turn-ins wait until the game is on.
        code = paused.error_code
        return _refused(request, 423, code, GAME_NOT_ON_MESSAGES[code])
    return templates.TemplateResponse(
        request,
        "staff/partials/item_claimed.html",
        {
            "claim": claim,
            "picked": players.find(conn, public_id),
            "number_max": booths.ITEM_NUMBER_MAX,
        },
        headers=NO_STORE,
    )
