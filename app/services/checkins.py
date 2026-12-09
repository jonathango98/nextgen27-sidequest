"""Session check-in: a player scans the hall screen's rotating code (GAME-020).

Each player checks in once per session (GAME-023, DATA-022). The first players to check in earn
the most (GAME-022), in the order the server saves them, not the order phones scanned (GAME-025).
The server checks the code and every rule before it saves anything (ARCH-026).
"""

import sqlite3
from dataclasses import dataclass
from datetime import UTC, datetime

from app.services import points, qr, sessions
from app.services.game_state import require_game_on
from app.services.players import NOT_FOUND, ScanRefused, public_id_from_scan

# GAME-022: the ledger reason (05 section 2), and the source, so DATA-027 pays once per session.
REASON = "checkin"

# API-005: the refusals this adds to the ones in players (06 section 3).
ALREADY_CHECKED_IN = (409, "ALREADY_DONE", "You already checked in to this session.")
# GAME-021, GAME-024, GAME-027: before check-in opens or after it closes.
# Not in 06 yet: proposed to Jonathan on PR #113 (item 4, AI-050). Change here if he picks another.
CHECKIN_CLOSED = (409, "CHECKIN_CLOSED", "Check-in for this session isn't open.")


@dataclass(frozen=True)
class CheckIn:
    session_title: str
    scan_order: int
    earned: int


def tier_points(scan_order: int, checkin_cfg: dict) -> int:
    """GAME-022: scans 1 to tier_size get the first value, and so on. The last value applies to
    every scan after the table runs out. Both numbers come from game-config.yaml (AI-013)."""
    tiers = checkin_cfg["tier_points"]
    tier = (scan_order - 1) // checkin_cfg["tier_size"]
    return tiers[min(tier, len(tiers) - 1)]


def _utc_text(now: float) -> str:
    return datetime.fromtimestamp(now, UTC).strftime(sessions.UTC_FORMAT)


def check_in(
    conn: sqlite3.Connection,
    *,
    player_public_id: str,
    payload: str,
    now: float,
    config: dict,
) -> CheckIn:
    """Save this player's check-in to the session whose hall code they scanned, with its points.

    Raises ScanRefused, or GameNotOn while paused or off (GAME-102, GAME-108), and then saves
    nothing.
    """
    # ARCH-025, ARCH-022, ARCH-026: a session code, checked by the server. A photo of an old
    # code is refused here with CODE_EXPIRED (GAME-020).
    session_public_id = public_id_from_scan(
        payload.strip(), now, config["qr"], kind=qr.SESSION_KIND
    )

    # ARCH-013: IMMEDIATE takes the write lock first, so check-ins queue one at a time. That
    # makes the save order the scan order, even for two phones in the same second (GAME-025).
    conn.execute("BEGIN IMMEDIATE")
    try:
        # ARCH-042: read the state inside the transaction that saves the check-in.
        require_game_on(conn)
        session = sessions.find(conn, session_public_id)
        if session is None:
            raise ScanRefused(*NOT_FOUND)
        if sessions.checkin_status(session, _utc_text(now)) != sessions.OPEN:
            raise ScanRefused(*CHECKIN_CLOSED)
        player = conn.execute(
            "SELECT id FROM player WHERE public_id = ?", (player_public_id,)
        ).fetchone()
        if player is None:
            raise ScanRefused(*NOT_FOUND)
        if conn.execute(
            "SELECT 1 FROM check_in WHERE player_id = ? AND session_id = ?",
            (player["id"], session.id),
        ).fetchone():
            raise ScanRefused(*ALREADY_CHECKED_IN)  # GAME-023
        scan_order = conn.execute(
            "SELECT coalesce(max(scan_order), 0) + 1 FROM check_in WHERE session_id = ?",
            (session.id,),
        ).fetchone()[0]
        # DATA-022: both uniques back up the checks above.
        conn.execute(
            "INSERT INTO check_in (player_id, session_id, scan_order) VALUES (?, ?, ?)",
            (player["id"], session.id, scan_order),
        )
        amount = tier_points(scan_order, config["checkin"])
        # AI-041: the one points service, in this transaction, so the check-in and points save
        # together.
        points.award(
            conn,
            player_id=player["id"],
            reason_code=REASON,
            amount=amount,
            source_type="session",
            source_id=session.id,
        )
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    conn.execute("COMMIT")
    return CheckIn(session.title, scan_order, amount)
