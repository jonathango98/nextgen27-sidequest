"""Usher and admin consoles (ARCH-035, GAME-112), the admin's game switch (GAME-101, GAME-110),
and the admin's main screen panel (ARCH-037, UI-044).
GET /usher, GET /admin, POST /admin/game-state, POST /admin/screen-off-view, POST /admin/blind-box/out,
POST /admin/redemption/close, and POST /admin/wrapped/unlock only (API-001). The usher console has the
scanner and the booth picker, where the usher picks a booth (GAME-041) or blind box claims at the
game booth (GAME-073), and hidden item turn-ins (GAME-043). The other tools come with their own pieces.
"""

import sqlite3
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from fastapi.responses import RedirectResponse, Response

from app.auth import csrf
from app.auth.screen_key import screen_link
from app.auth.staff import CurrentStaff, require_role
from app.db import get_db
from app.forms import read_form
from app.rendering import templates
from app.services import (
    audit,
    blind_boxes,
    booths,
    connections,
    game_state,
    journal,
    main_screen,
    sessions,
    wrapped,
)

PANEL = "staff/partials/game_state.html"
SCREEN_PANEL = "staff/partials/main_screen.html"
BOX_PANEL = "staff/partials/blind_boxes.html"
WRAPPED_PANEL = "staff/partials/wrapped.html"
BAD_OUT = "Please pick Blind boxes ran out or Back in stock."
BAD_STATE = "Please pick Start, Pause, or Off."
BAD_OFF_VIEW = "Please pick Message or Recap."
# UI-060: how many rows each dashboard list shows on a laptop. Not game numbers, like the log's page size.
DASH_LOG_ROWS = 8
DASH_NOTES = 3
DASH_BUSY = 5
# The picker's value for blind box claims at the game booth (GAME-073). Booth ids are numbers.
BOX_CLAIMS = "box"

router = APIRouter()
Usher = Annotated[CurrentStaff, Depends(require_role("usher"))]
Admin = Annotated[CurrentStaff, Depends(require_role("admin"))]
Db = Annotated[sqlite3.Connection, Depends(get_db)]
Form = Annotated[dict[str, str], Depends(read_form)]


def _clock(created_at: str, timezone: str) -> str:
    local = sessions.to_local(created_at, timezone)  # GAME-105: venue time
    return f"{local:%a} {local.hour % 12 or 12}:{local:%M %p}"


def _dashboard(conn: sqlite3.Connection, timezone: str) -> dict:
    """UI-060: what the laptop dashboard adds under the game panel. On phones it stays in hidden markup."""
    entries, _ = audit.recent(conn)
    return {
        # ARCH-050: the newest log entries, with names looked up like the Log page.
        "recent": [
            (e, _clock(e.created_at, timezone)) for e in entries[:DASH_LOG_ROWS]
        ],
        # SAFE-007: the oldest waiting notes first, so nothing waits forever.
        "oldest_waiting": journal.review_queue(conn, "pending")[:DASH_NOTES],
        # ARCH-062, OPS-006: a big count over few minutes is worth a look in person.
        "busy": connections.most_connected(conn)[:DASH_BUSY],
    }


def _console(
    request: Request,
    staff: CurrentStaff,
    page: str,
    conn: sqlite3.Connection | None = None,
    error: str | None = None,
    panel: str = PANEL,
    extra: dict | None = None,
) -> Response:
    token = csrf.token_for(request)
    context = {
        "csrf_token": token,
        "staff": staff,
        "page": page,
        # ARCH-025: the scanner only accepts codes that start with this version.
        "qr_format": request.app.state.config["qr"]["format_version"],
    }
    if conn is not None:
        context["state"] = game_state.current_state(conn)
        # ARCH-037: admins only. The usher console never gets the main screen link.
        context["screen_link"] = screen_link(request)
        context["off_view"] = main_screen.off_view(conn)
        # SAFE-007: the Review tile shows how many shared notes are waiting.
        context["waiting"] = journal.review_counts(conn)["pending"]
        # GAME-076, GAME-078: the blind box switches, never a stock count (GAME-077).
        status = blind_boxes.redemption(conn)
        context["redemption"] = status
        context["wrapped_unlocked"] = wrapped.is_unlocked(conn)  # WRAP-002
        if status.closed:
            timezone = request.app.state.config["game"]["timezone"]
            local = sessions.to_local(status.closed_at, timezone)  # GAME-105
            context["closed_when"] = (
                f"{local:%a %b} {local.day}, {local.hour % 12 or 12}:{local:%M %p}"
            )
        if page == "admin" and not request.headers.get("HX-Request"):
            context |= _dashboard(conn, request.app.state.config["game"]["timezone"])
    if extra:
        context |= extra
    if error:
        context |= {"error_code": "BAD_INPUT", "message": error}
    # API-002: HTMX gets only the panel it posted from, a normal browser gets the whole console.
    name = panel if request.headers.get("HX-Request") else "staff/console.html"
    # UI-060: the dashboard shows waiting notes and names, so Back after Log out must not show a copy.
    response = templates.TemplateResponse(
        request,
        name,
        context,
        status_code=400 if error else 200,
        headers={"Cache-Control": "no-store"},
    )
    csrf.set_token(response, token)
    return response


@router.get("/usher")
def usher_console(
    request: Request, staff: Usher, conn: Db, booth: str = "", task: str = ""
):
    # GAME-041: the usher picks their booth once, and it stays in the address, so a reload
    # keeps it. Each scan then records a visit there. GAME-073: "box" is the game booth, where
    # each scan hands over a blind box. No booth: a scan only says who it is.
    # GAME-043: task=item turns scans into hidden item turn-ins, and keeps the booth for later.
    picked = None
    if booth.isascii() and booth.isdecimal():
        picked = booths.find_booth(conn, int(booth))
    extra = {
        "booths": booths.list_booths(conn),
        "booth": picked,
        "box_claims": booth == BOX_CLAIMS,
        "item_mode": task == "item",
        "number_max": booths.ITEM_NUMBER_MAX,
    }
    return _console(request, staff, "usher", extra=extra)


@router.get("/admin")
def admin_console(request: Request, staff: Admin, conn: Db):
    return _console(request, staff, "admin", conn)


@router.post("/admin/game-state", dependencies=[Depends(csrf.require_csrf)])
def set_game_state(request: Request, staff: Admin, conn: Db, form: Form):
    states = request.app.state.config["game"]["states"]
    try:
        game_state.change(conn, form.get("state", ""), staff.id, states)
    except game_state.UnknownState:
        return _console(request, staff, "admin", conn, BAD_STATE)
    if request.headers.get("HX-Request"):
        return _console(request, staff, "admin", conn)
    return RedirectResponse("/admin", status_code=303)


@router.post("/admin/screen-off-view", dependencies=[Depends(csrf.require_csrf)])
def set_screen_off_view(request: Request, staff: Admin, conn: Db, form: Form):
    try:
        main_screen.change_off_view(conn, form.get("view", ""), staff.id)
    except main_screen.UnknownOffView:
        return _console(request, staff, "admin", conn, BAD_OFF_VIEW, SCREEN_PANEL)
    if request.headers.get("HX-Request"):
        return _console(request, staff, "admin", conn, panel=SCREEN_PANEL)
    return RedirectResponse("/admin", status_code=303)


def _box_panel_done(request: Request, staff: CurrentStaff, conn: sqlite3.Connection):
    if request.headers.get("HX-Request"):
        return _console(request, staff, "admin", conn, panel=BOX_PANEL)
    return RedirectResponse("/admin", status_code=303)


@router.post("/admin/blind-box/out", dependencies=[Depends(csrf.require_csrf)])
def set_blind_boxes_out(request: Request, staff: Admin, conn: Db, form: Form):
    # GAME-076, DEC-078: Blind boxes ran out, or Back in stock. Each press is audited.
    out = form.get("out", "")
    if out not in ("1", "0"):
        return _console(request, staff, "admin", conn, BAD_OUT, BOX_PANEL)
    blind_boxes.set_out(conn, out == "1", staff.id)
    return _box_panel_done(request, staff, conn)


@router.post("/admin/redemption/close", dependencies=[Depends(csrf.require_csrf)])
def close_redemption(request: Request, staff: Admin, conn: Db):
    # GAME-078: one-way. The button asks first, because unclaimed boxes are lost.
    blind_boxes.close_redemption(conn, staff.id)
    return _box_panel_done(request, staff, conn)


@router.post("/admin/wrapped/unlock", dependencies=[Depends(csrf.require_csrf)])
def unlock_wrapped(request: Request, staff: Admin, conn: Db):
    # WRAP-002, GAME-110: one-way. The button asks first. Each unlock is audited (ARCH-050).
    wrapped.unlock(conn, staff.id)
    if request.headers.get("HX-Request"):
        return _console(request, staff, "admin", conn, panel=WRAPPED_PANEL)
    return RedirectResponse("/admin", status_code=303)
