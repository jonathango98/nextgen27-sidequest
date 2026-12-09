"""Admin player page: find a player, reset a locked PIN, fix their church.

GET /admin/players, POST /admin/players/{id}/reset-pin and /admin/players/{id}/church only
(API-001). GAME-110, SAFE-004, SAFE-023, SAFE-044, DATA-012, ARCH-050.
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
from app.services import admin_players, players
from app.services.admin_players import PlayerFixError

PAGE = "/admin/players"
DONE = {"pin": "New PIN saved.", "church": "Church changed."}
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
            context |= {
                "churches": signup.churches(conn),
                "pin_digits": auth["pin_digits"],
            }
    elif query:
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
