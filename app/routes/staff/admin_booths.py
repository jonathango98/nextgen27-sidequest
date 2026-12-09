"""Admin booth list and hidden item numbers, entered before the event (GAME-110, GAME-041).

GET and POST /admin/booths and /admin/hidden-items only (API-001). ARCH-050 audit rows come
from the booths service. SAFE-010: the item page takes numbers only, never where an item is.
"""

import sqlite3
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from fastapi.responses import RedirectResponse, Response

from app.auth import csrf
from app.auth.staff import CurrentStaff, require_role
from app.db import get_db
from app.forms import read_form
from app.rendering import templates
from app.services import booths

REMOVED = "Item {number} is out of the list."

router = APIRouter()
Admin = Annotated[CurrentStaff, Depends(require_role("admin"))]
Db = Annotated[sqlite3.Connection, Depends(get_db)]
Form = Annotated[dict[str, str], Depends(read_form)]


def _page(
    request: Request,
    name: str,
    context: dict,
    *,
    refused: booths.BoothRefused | None = None,
    notice: str | None = None,
    form: dict[str, str] | None = None,
) -> Response:
    token = csrf.token_for(request)
    context |= {
        "csrf_token": token,
        "notice": notice,
        # Typed values come back after a refused form, so the admin doesn't type them again.
        "form": form or {},
    }
    if refused:
        context |= {"error_code": refused.code, "message": refused.message}
    response = templates.TemplateResponse(
        request, name, context, status_code=refused.status if refused else 200
    )
    csrf.set_token(response, token)
    return response


def _id(text: str, not_found: tuple[int, str, str]) -> int:
    if not text.isascii() or not text.isdecimal():
        raise booths.BoothRefused(*not_found)
    return int(text)


# Booths


def _booths_page(request: Request, conn: sqlite3.Connection, **kwargs) -> Response:
    config = request.app.state.config
    context = {
        "booths": booths.list_booths(conn),
        "name_max": booths.NAME_MAX_CHARS,
        # GAME-046: the sets an admin can pick, and the booths whose set is locked by visits.
        "question_sets": {
            key: len(questions)
            for key, questions in booths.question_sets(config).items()
        },
        "locked": booths.booths_with_visits(conn),
    }
    return _page(request, "staff/admin_booths.html", context, **kwargs)


@router.get("/admin/booths")
def list_booths(request: Request, staff: Admin, conn: Db):
    return _booths_page(request, conn)


@router.post("/admin/booths", dependencies=[Depends(csrf.require_csrf)])
def change_booth(request: Request, staff: Admin, conn: Db, form: Form):
    # One route adds, renames, and picks a question set (API-001). A rename form names its booth.
    booth = form.get("booth", "")
    name = form.get("name", "")
    try:
        if form.get("action") == "questions":
            booths.set_question_set(
                conn,
                _id(booth, booths.BOOTH_NOT_FOUND),
                form.get("question_set", ""),
                staff.id,
                request.app.state.config,
            )
        elif booth:
            booths.rename_booth(
                conn, _id(booth, booths.BOOTH_NOT_FOUND), name, staff.id
            )
        else:
            booths.add_booth(conn, name, staff.id)
    except booths.BoothRefused as refused:
        return _booths_page(request, conn, refused=refused, form=form)
    # Back to the list, so a refresh can't add the booth twice.
    return RedirectResponse("/admin/booths", status_code=303)


# Hidden item numbers


def _items_page(request: Request, conn: sqlite3.Connection, **kwargs) -> Response:
    context = {"items": booths.list_items(conn), "number_max": booths.ITEM_NUMBER_MAX}
    return _page(request, "staff/admin_hidden_items.html", context, **kwargs)


@router.get("/admin/hidden-items")
def list_items(request: Request, staff: Admin, conn: Db):
    return _items_page(request, conn)


@router.post("/admin/hidden-items", dependencies=[Depends(csrf.require_csrf)])
def change_item(request: Request, staff: Admin, conn: Db, form: Form):
    # One route adds and removes (API-001).
    try:
        if form.get("action") == "remove":
            item = _id(form.get("item", ""), booths.ITEM_NOT_FOUND)
            number = booths.remove_item(conn, item, staff.id)
        else:
            booths.add_item(conn, form.get("number", ""), staff.id)
            return RedirectResponse("/admin/hidden-items", status_code=303)
    except booths.BoothRefused as refused:
        return _items_page(request, conn, refused=refused, form=form)
    # API-002: the same page either way. HTMX picks out the list with hx-select.
    return _items_page(request, conn, notice=REMOVED.format(number=number))
