"""Admin player page: find a player, reset a locked PIN, fix their church, change points.

GET /admin/players, POST /admin/players/{id}/reset-pin, /church, /award, /revoke, /undo and
/booth-answers only (API-001). GAME-110, GAME-111, SAFE-004, SAFE-023, SAFE-044, DATA-012,
ARCH-050, DEC-085, GAME-046.
"""

import sqlite3
from typing import Annotated
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, Request
from fastapi.responses import RedirectResponse, Response

from app.auth import csrf, signup
from app.auth.staff import CurrentStaff, require_role
from app.db import get_db
from app.forms import read_form
from app.rendering import templates
from app.routes.staff.audit import _when
from app.services import admin_players, booths, players, points
from app.services.admin_players import PlayerFixError

PAGE = "/admin/players"
DONE = {
    "pin": "New PIN saved.",
    "church": "Church changed.",
    "award": "Points added.",
    "revoke": "Points removed.",
    "undo": "Entry undone.",
    "answer": "Booth answer changed.",
}
# These pages show full names, so a shared phone's browser must not keep a copy.
NO_STORE = {"Cache-Control": "no-store"}

router = APIRouter()
Admin = Annotated[CurrentStaff, Depends(require_role("admin"))]
Db = Annotated[sqlite3.Connection, Depends(get_db)]
Form = Annotated[dict[str, str], Depends(read_form)]


def _page(
    request: Request,
    conn: sqlite3.Connection,
    *,
    q: str = "",
    player: str = "",
    notice: str | None = None,
    error: PlayerFixError | None = None,
) -> Response:
    auth = request.app.state.config["auth"]
    token = csrf.token_for(request)
    query = players.clean_query(q)
    context = {
        "csrf_token": token,
        "q": query,
        "query_max": players.QUERY_MAX_CHARS,
        "notice": notice,
    }
    if player:
        context["picked"] = admin_players.find(conn, player, auth)
        if context["picked"] is None:
            error = PlayerFixError(*admin_players.NOT_FOUND)
        else:
            timezone = request.app.state.config["game"]["timezone"]
            context |= {
                "churches": signup.churches(conn),
                "pin_digits": auth["pin_digits"],
                "amount_digits": admin_players.AMOUNT_MAX_DIGITS,
                "note_max": points.NOTE_MAX_CHARS,
                "history": [
                    (entry, _when(entry.created_at, timezone))
                    for entry in admin_players.history(conn, context["picked"].id)
                ],
                # GAME-046: admins see booth answers and can fix a wrong one.
                "booth_answers": booths.player_answers(
                    conn, player, request.app.state.config
                ),
            }
    # UI-060: on a laptop the search list stays beside the picked player.
    if query and not error:
        context["results"], context["more"] = admin_players.search(conn, query)
    if error:
        context |= {"error_code": error.code, "message": error.message}
    response = templates.TemplateResponse(
        request,
        "staff/admin_players.html",
        context,
        status_code=error.status if error else 200,
        headers=NO_STORE,
    )
    csrf.set_token(response, token)
    return response


def _done(public_id: str, what: str) -> RedirectResponse:
    # Back to the player, so a refresh can't send the form twice.
    return RedirectResponse(
        f"{PAGE}?{urlencode({'player': public_id, 'done': what})}", status_code=303
    )


@router.get(PAGE)
def find_player(
    request: Request,
    staff: Admin,
    conn: Db,
    q: str = "",
    player: str = "",
    done: str = "",
):
    return _page(request, conn, q=q, player=player, notice=DONE.get(done))


@router.post(
    f"{PAGE}/{{public_id}}/reset-pin", dependencies=[Depends(csrf.require_csrf)]
)
def reset_pin(request: Request, staff: Admin, conn: Db, form: Form, public_id: str):
    auth = request.app.state.config["auth"]
    try:
        admin_players.reset_pin(conn, public_id, form, auth, staff.id)
    except PlayerFixError as error:
        return _page(request, conn, player=public_id, error=error)
    return _done(public_id, "pin")


@router.post(f"{PAGE}/{{public_id}}/church", dependencies=[Depends(csrf.require_csrf)])
def change_church(request: Request, staff: Admin, conn: Db, form: Form, public_id: str):
    try:
        admin_players.change_church(
            conn, public_id, form.get("church_id", ""), staff.id
        )
    except PlayerFixError as error:
        return _page(request, conn, player=public_id, error=error)
    return _done(public_id, "church")


@router.post(f"{PAGE}/{{public_id}}/award", dependencies=[Depends(csrf.require_csrf)])
def award_points(request: Request, staff: Admin, conn: Db, form: Form, public_id: str):
    return _change_points(request, conn, form, public_id, 1, staff.id)


@router.post(f"{PAGE}/{{public_id}}/revoke", dependencies=[Depends(csrf.require_csrf)])
def revoke_points(request: Request, staff: Admin, conn: Db, form: Form, public_id: str):
    return _change_points(request, conn, form, public_id, -1, staff.id)


def _change_points(request, conn, form, public_id, sign, admin_id) -> Response:
    try:
        admin_players.change_points(conn, public_id, form, sign, admin_id)
    except PlayerFixError as error:
        return _page(request, conn, player=public_id, error=error)
    return _done(public_id, "award" if sign > 0 else "revoke")


@router.post(f"{PAGE}/{{public_id}}/undo", dependencies=[Depends(csrf.require_csrf)])
def undo_entry(request: Request, staff: Admin, conn: Db, form: Form, public_id: str):
    try:
        admin_players.undo_entry(conn, public_id, form, staff.id)
    except PlayerFixError as error:
        return _page(request, conn, player=public_id, error=error)
    return _done(public_id, "undo")


@router.post(
    f"{PAGE}/{{public_id}}/booth-answers", dependencies=[Depends(csrf.require_csrf)]
)
def fix_booth_answer(
    request: Request, staff: Admin, conn: Db, form: Form, public_id: str
):
    # GAME-046, ARCH-050: an admin fixes a wrong answer, only from that question's list.
    answer_id = form.get("answer_id", "")
    try:
        if not (answer_id.isascii() and answer_id.isdecimal()):
            raise booths.BoothRefused(*booths.ANSWER_NOT_FOUND)
        booths.fix_answer(
            conn,
            public_id=public_id,
            answer_id=int(answer_id),
            answer=form.get("answer", ""),
            admin_id=staff.id,
            config=request.app.state.config,
        )
    except booths.BoothRefused as refused:
        error = PlayerFixError(refused.status, refused.code, refused.message)
        return _page(request, conn, player=public_id, error=error)
    return _done(public_id, "answer")
