"""The hall check-in page (GAME-020, GAME-028, DEC-070, DEC-088).
GET /screen/checkin/{session_id} only (API-001).

No login: the page opens only from the link an admin made for this session, with its token
(ARCH-037, app/auth/hall_link.py). The main screen key does not open it. While check-in is open
and the game is on, it shows the session's check-in code, which changes every
qr.rotation_seconds so a photo of it soon stops working (GAME-020), and a big countdown to the
close time the admin typed (GAME-028). Otherwise it shows no code: scans would be refused then
(GAME-021, GAME-024, GAME-102, GAME-108), as My Code shows none while paused (DEC-068).

The page asks for itself again when the code changes, through the same address, so it needs no
other route. HTMX sends HX-Request, and gets only the part that changes (API-002).
"""

import math
import sqlite3
import time
from datetime import UTC, datetime
from typing import Annotated

import segno
from fastapi import APIRouter, Depends, Request
from markupsafe import Markup

from app.auth import hall_link
from app.db import get_db
from app.rendering import templates
from app.routes.screen.views import HEADERS
from app.services import qr, sessions
from app.services.game_state import current_state

PAGE = "screen/checkin.html"
PARTIAL = "screen/partials/checkin.html"
# The QR standard's minimum quiet zone, in modules. Not a game number.
QUIET_ZONE = 4

router = APIRouter()


def current_time() -> float:
    return time.time()


Db = Annotated[sqlite3.Connection, Depends(get_db)]
Now = Annotated[float, Depends(current_time)]


def _timestamp(utc: str) -> float:
    return datetime.strptime(utc, sessions.UTC_FORMAT).replace(tzinfo=UTC).timestamp()


def countdown_label(seconds: int) -> str:
    """12:05 under an hour, 1:02:05 from an hour. The page's script counts down the same way."""
    hours, rest = divmod(max(seconds, 0), 3600)
    minutes, secs = divmod(rest, 60)
    return f"{hours}:{minutes:02}:{secs:02}" if hours else f"{minutes}:{secs:02}"


def _qr_svg(payload: str) -> Markup:
    # segno builds the SVG from our own payload only, so it is safe to insert as is.
    svg = segno.make(payload).svg_inline(
        border=QUIET_ZONE, omitsize=True, title="Check-in code"
    )
    return Markup(svg)


def _view(status: str, state: str) -> str:
    if status == sessions.CLOSED:
        return "closed"
    if status != sessions.OPEN:
        return "soon"  # DEC-088: making the link never opens check-in
    return "open" if state == "on" else state  # "paused" or "off"


@router.get("/screen/checkin/{public_id}")
def hall_checkin(request: Request, conn: Db, now: Now, public_id: str):
    session = hall_link.require_token(
        sessions.find(conn, public_id), request.query_params.get(hall_link.PARAM, "")
    )
    cfg = request.app.state.config["qr"]
    screen_cfg = request.app.state.config["main_screen"]
    utc_now = datetime.fromtimestamp(now, UTC).strftime(sessions.UTC_FORMAT)
    view = _view(sessions.checkin_status(session, utc_now), current_state(conn))
    # Ask again at least once a code, so a pause, an opening, or a close shows up soon.
    refresh = cfg["rotation_seconds"]
    context = {
        "view": view,
        "title": session.title,
        "self_url": hall_link.path(session),
        "retry_seconds": cfg["poll_retry_seconds"],  # DEC-031
        "min_text": screen_cfg["min_text_px_1080p"],  # UI-041
        "min_row": screen_cfg["min_row_px_1080p"],  # UI-041
    }
    if view == "open":
        # GAME-028: whole seconds to the close time, worked out by the server, so the hall
        # laptop's clock doesn't matter. The page's script only counts them down.
        left = max(math.ceil(_timestamp(session.checkin_closes_at) - now), 0)
        context |= {
            "qr_svg": _qr_svg(qr.payload(qr.SESSION_KIND, session.public_id, now, cfg)),
            "seconds_left": left,
            "countdown": countdown_label(left),
        }
        # GAME-020: a new code as soon as this one changes, or the closed note right at the close.
        refresh = min(qr.seconds_left(now, cfg), left)
    elif view == "soon":
        opens = sessions.checkin_opens_at(session)
        if opens is not None:
            refresh = min(refresh, math.ceil(_timestamp(opens) - now))
    context["refresh_seconds"] = max(refresh, 1)
    name = PARTIAL if request.headers.get("HX-Request") else PAGE
    return templates.TemplateResponse(request, name, context, headers=HEADERS)
