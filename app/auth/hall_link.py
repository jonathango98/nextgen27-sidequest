"""The hall check-in page's secret link (GAME-028, DEC-070, DEC-088, ARCH-023, ARCH-037).

An admin makes the link for one session and types the time check-in closes. The link carries a
token, ?t=, worked out from the session's public ID and that close time with a key derived from
SQ_QR_SIGNING_KEY. Nothing is stored and there is no second secret. A new close time, or a new
signing key, makes a new token, so the old link stops working. A wrong or missing token gets the
same 404 as a page that does not exist, like the main screen key. The main screen key does not
open it.
"""

import hashlib
import hmac
from urllib.parse import quote

from fastapi import HTTPException

from app.services import qr
from app.services.sessions import Session

PARAM = "t"
PURPOSE = "hall-checkin-link"
# 128 bits, as hex. Long enough that guessing is hopeless, short enough to copy.
TOKEN_HEX_CHARS = 32


def token(session: Session) -> str | None:
    """The token for this session's current close time. None until an admin made the link."""
    if session.checkin_closes_at is None:
        return None
    message = f"{session.public_id}|{session.checkin_closes_at}".encode()
    mac = hmac.new(qr.derived_key(PURPOSE), message, hashlib.sha256)
    return mac.hexdigest()[:TOKEN_HEX_CHARS]


def require_token(session: Session | None, given: str) -> Session:
    """The session, or a 404 for no session, no link yet, a wrong token, or no signing key."""
    try:
        expected = token(session) if session is not None else None
    except qr.SigningKeyMissing:
        expected = None
    # compare_digest takes the same time whatever the guess, so timing gives nothing away.
    if expected is None or not hmac.compare_digest(given.encode(), expected.encode()):
        raise HTTPException(status_code=404)
    return session


def path(session: Session) -> str | None:
    """The hall page path with its token, or None until a link is made."""
    t = token(session)
    if t is None:
        return None
    return f"/screen/checkin/{quote(session.public_id, safe='')}?{PARAM}={t}"


def link(netloc: str, session: Session) -> str | None:
    """The full link shown to admins. ARCH-010: always HTTPS, since Railway ends HTTPS at its edge."""
    p = path(session)
    return None if p is None else f"https://{netloc}{p}"
