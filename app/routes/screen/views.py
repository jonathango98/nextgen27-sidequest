"""The main screen (ARCH-037, UI-040, UI-044, API-031, DEC-069).
GET /screen and the view partials in 06-api-and-screens.md only (API-001).

No login: every page needs the screen key (ARCH-037). The players and churches views show the
leaderboards (GAME-086, GAME-081), takeaways one approved shared note (SAFE-018), and the recap
totals with no names (WRAP-020, WRAP-022). Photobooth says coming soon until `photobooth.screen`.
"""

import sqlite3
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from fastapi.responses import Response

from app.auth.screen_key import PARAM, require_screen_key
from app.db import get_db
from app.rendering import templates
from app.services import journal, leaderboards, main_screen, recap

VIEW = "screen/partials/view.html"
# ARCH-037: never send the link, key and all, to another site, and stay out of search results.
HEADERS = {
    "Referrer-Policy": "no-referrer",
    "X-Robots-Tag": "noindex",
    "Cache-Control": "no-store",
}

router = APIRouter()
Key = Annotated[str, Depends(require_screen_key)]
Db = Annotated[sqlite3.Connection, Depends(get_db)]


def _render(
    request: Request, conn: sqlite3.Connection, key: str, view: str, name: str
) -> Response:
    shown = main_screen.showing(conn, view)
    config = request.app.state.config
    cfg = config["main_screen"]
    context = {
        "view": shown,
        # UI-040: while the game is off, keep asking for the first view, so the screen comes back
        # on its own when the game starts again.
        # The recap link is not in the turns, so it goes on to the first view too.
        "next": main_screen.VIEWS[0]
        if shown in main_screen.OFF_VIEWS or view not in main_screen.VIEWS
        else main_screen.next_view(view),
        "key": key,
        "param": PARAM,
        "rotate_seconds": cfg["rotate_seconds"],  # API-031
        "min_text": cfg["min_text_px_1080p"],  # UI-041
        "min_row": cfg["min_row_px_1080p"],  # UI-041
    }
    # GAME-087: only read the boards when they are shown, never while the game is off.
    if shown == "players":
        context["players"] = leaderboards.top_players(conn, config["leaderboard"])
    elif shown == "churches":
        context["churches"] = leaderboards.top_churches(conn, config["leaderboard"])
    elif shown == "takeaways":
        context["takeaway"] = journal.random_approved(conn)  # SAFE-018
    elif shown == "recap":
        context["recap"] = recap.totals(conn)  # WRAP-020
    return templates.TemplateResponse(request, name, context, headers=HEADERS)


@router.get("/screen")
def screen(request: Request, key: Key, conn: Db):
    return _render(request, conn, key, main_screen.VIEWS[0], "screen/screen.html")


def _view_route(view: str):
    def view_partial(request: Request, key: Key, conn: Db):
        return _render(request, conn, key, view, VIEW)

    return view_partial


for _view in main_screen.VIEWS:
    router.add_api_route(f"/screen/{_view}", _view_route(_view), methods=["GET"])


@router.get(f"/screen/{main_screen.RECAP}")
def recap_screen(request: Request, key: Key, conn: Db):
    """WRAP-020: the recap link from 06, so the AV team can check it before Sunday.

    Opened as a link, never by the turns, so it is a whole page. While the game is off it shows
    what an admin picked, like every view (UI-044).
    """
    return _render(request, conn, key, main_screen.RECAP, "screen/screen.html")
