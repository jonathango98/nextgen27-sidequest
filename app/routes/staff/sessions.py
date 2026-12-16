"""Admin sessions page: add, edit, check-in, the hall check-in link, and End session (DATA-014,
GAME-021, GAME-024, GAME-026, GAME-027, GAME-028, GAME-110). GET and POST /admin/sessions, and
POST /admin/sessions/{public_id}/end, /open-checkin, /close-checkin, and /hall-link only
(API-001).
"""

import sqlite3
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from fastapi.responses import RedirectResponse, Response

from app.auth import csrf, hall_link
from app.auth.staff import CurrentStaff, require_role
from app.db import get_db
from app.forms import read_form
from app.rendering import templates
from app.services import game_state, qr, sessions

NOT_FOUND = "We couldn't find that session. Please reload the page."
# GAME-026: what End session did, in plain words.
ENDED_RESUMED = "{title} has ended. The game is on again, and takeaways are open."
ENDED = "{title} has ended. Takeaways are open."
ENDED_OFF = "{title} has ended. Takeaways are open. The game is still off."
ALREADY_ENDED = "{title} had already ended. Nothing changed."
# GAME-021, GAME-024, GAME-027: what an Open or Close check-in press did.
CHECKIN_NOTICES = {
    sessions.OPENED: "Check-in for {title} is open.",
    sessions.ALREADY_OPEN: "Check-in for {title} was already open. Nothing changed.",
    sessions.OPENS_ON_ITS_OWN: (
        "{title} has a start time, so check-in opens on its own. Nothing changed."
    ),
    sessions.CANT_REOPEN: "Check-in for {title} has closed and can't open again.",
    sessions.CLOSED_NOW: "Check-in for {title} is closed.",
    sessions.ALREADY_CLOSED: "Check-in for {title} was already closed. Nothing changed.",
    # GAME-028, DEC-088: what making the hall check-in link did.
    sessions.LINK_MADE: "The hall check-in link for {title} is ready.",
    sessions.LINK_CHANGED: (
        "{title} has a new check-in close time. The old hall link no longer works."
    ),
    sessions.LINK_SAME: (
        "The hall check-in link for {title} already closes then. Nothing changed."
    ),
    sessions.CANT_LINK: "Check-in for {title} has closed, so it has no hall link.",
}

router = APIRouter()
Admin = Annotated[CurrentStaff, Depends(require_role("admin"))]
Db = Annotated[sqlite3.Connection, Depends(get_db)]
Form = Annotated[dict[str, str], Depends(read_form)]


def _time_label(utc: str, timezone: str) -> str:
    local = sessions.to_local(utc, timezone)
    return f"{local.hour % 12 or 12}:{local:%M} {local:%p}"


def _start_label(starts_at: str, timezone: str) -> str:
    local = sessions.to_local(starts_at, timezone)
    return f"{local:%a %b} {local.day}, {_time_label(starts_at, timezone)}"


def _row(session: sessions.Session, timezone: str, now: str, netloc: str) -> dict:
    row = {
        "session": session,
        "start_label": None,
        "start_value": "",
        "checkin": sessions.checkin_status(session, now),
        "opens_label": None,
        "closes_label": None,
        "closes_value": "",
        "hall_link": None,
        "no_key": False,
    }
    if session.checkin_closes_at:
        # GAME-028: the close time the admin typed, and the link that counts down to it.
        row["closes_label"] = _start_label(session.checkin_closes_at, timezone)
        row["closes_value"] = sessions.to_local(
            session.checkin_closes_at, timezone
        ).strftime(sessions.LOCAL_INPUT_FORMAT)
        try:
            row["hall_link"] = hall_link.link(netloc, session)
        except qr.SigningKeyMissing:
            row["no_key"] = True
    if session.starts_at:
        row["start_label"] = _start_label(session.starts_at, timezone)
        row["opens_label"] = _time_label(sessions.checkin_opens_at(session), timezone)
        row["start_value"] = sessions.to_local(session.starts_at, timezone).strftime(
            sessions.LOCAL_INPUT_FORMAT
        )
    return row


def _page(
    request: Request,
    conn: sqlite3.Connection,
    *,
    status_code: int = 200,
    error_code: str | None = None,
    message: str | None = None,
    notice: str | None = None,
    form: dict[str, str] | None = None,
) -> Response:
    timezone = request.app.state.config["game"]["timezone"]
    token = csrf.token_for(request)
    now = sessions.now_utc()
    context = {
        "csrf_token": token,
        "state": game_state.current_state(conn),
        "rows": [
            _row(s, timezone, now, request.url.netloc) for s in sessions.list_all(conn)
        ],
        "title_max": sessions.TITLE_MAX_CHARS,
        "auto_pause": request.app.state.config["game"]["auto_pause_schedule"],
        "notice": notice,
        # Typed values come back after a refused form, so the admin doesn't type them again.
        "form": form or {},
    }
    if error_code:
        context |= {"error_code": error_code, "message": message}
    response = templates.TemplateResponse(
        request, "staff/sessions.html", context, status_code=status_code
    )
    csrf.set_token(response, token)
    return response


@router.get("/admin/sessions")
def list_sessions(request: Request, staff: Admin, conn: Db):
    return _page(request, conn)


@router.post("/admin/sessions", dependencies=[Depends(csrf.require_csrf)])
def save_session(request: Request, staff: Admin, conn: Db, form: Form):
    # One route adds and edits (API-001): an edit form names its session.
    public_id = form.get("session", "")
    try:
        details = sessions.read_details(
            form, request.app.state.config["game"]["timezone"]
        )
        if public_id:
            sessions.edit(conn, public_id, details, staff.id)
        else:
            sessions.add(conn, details, staff.id)
    except sessions.SessionError as error:
        return _page(
            request,
            conn,
            status_code=400,
            error_code="BAD_INPUT",
            message=str(error),
            form=form,
        )
    except sessions.SessionNotFound:
        return _page(
            request, conn, status_code=404, error_code="NOT_FOUND", message=NOT_FOUND
        )
    # Back to the list, so a refresh can't add the session twice.
    return RedirectResponse("/admin/sessions", status_code=303)


@router.post(
    "/admin/sessions/{public_id}/end", dependencies=[Depends(csrf.require_csrf)]
)
def end_session(request: Request, staff: Admin, conn: Db, public_id: str):
    try:
        result = sessions.end(conn, public_id, staff.id)
    except sessions.SessionNotFound:
        return _page(
            request, conn, status_code=404, error_code="NOT_FOUND", message=NOT_FOUND
        )
    if not result.ended:
        notice = ALREADY_ENDED
    elif result.resumed:
        notice = ENDED_RESUMED
    elif game_state.current_state(conn) == "off":
        notice = ENDED_OFF
    else:
        notice = ENDED
    # API-002: the same page either way. HTMX picks out the list with hx-select.
    return _page(request, conn, notice=notice.format(title=result.title))


def _checkin_press(request: Request, conn: sqlite3.Connection, press) -> Response:
    try:
        change = press()
    except sessions.SessionNotFound:
        return _page(
            request, conn, status_code=404, error_code="NOT_FOUND", message=NOT_FOUND
        )
    notice = CHECKIN_NOTICES[change.result].format(title=change.title)
    # API-002: the same page either way. HTMX picks out the list with hx-select.
    return _page(request, conn, notice=notice)


@router.post(
    "/admin/sessions/{public_id}/open-checkin",
    dependencies=[Depends(csrf.require_csrf)],
)
def open_checkin(request: Request, staff: Admin, conn: Db, public_id: str):
    # GAME-027: only for a session with no start time. The service says if nothing changed.
    return _checkin_press(
        request, conn, lambda: sessions.open_checkin(conn, public_id, staff.id)
    )


@router.post(
    "/admin/sessions/{public_id}/close-checkin",
    dependencies=[Depends(csrf.require_csrf)],
)
def close_checkin(request: Request, staff: Admin, conn: Db, public_id: str):
    # GAME-024: early, or before it opens. It stays closed.
    return _checkin_press(
        request, conn, lambda: sessions.close_checkin(conn, public_id, staff.id)
    )


@router.post(
    "/admin/sessions/{public_id}/hall-link",
    dependencies=[Depends(csrf.require_csrf)],
)
def make_hall_link(
    request: Request, staff: Admin, conn: Db, form: Form, public_id: str
):
    # GAME-028, DEC-070, DEC-088: save the close time the hall page counts down to. Making the
    # link never opens check-in. The service checks the time against the session's times.
    timezone = request.app.state.config["game"]["timezone"]
    try:
        closes_at = sessions.read_close_time(form, timezone)
        change = sessions.make_hall_link(conn, public_id, closes_at, staff.id)
    except sessions.SessionError as error:
        return _page(
            request,
            conn,
            status_code=400,
            error_code="BAD_INPUT",
            message=str(error),
            form=form | {"hall_session": public_id},
        )
    except sessions.SessionNotFound:
        return _page(
            request, conn, status_code=404, error_code="NOT_FOUND", message=NOT_FOUND
        )
    notice = CHECKIN_NOTICES[change.result].format(title=change.title)
    # API-002: the same page either way. HTMX picks out the list with hx-select.
    return _page(request, conn, notice=notice)
