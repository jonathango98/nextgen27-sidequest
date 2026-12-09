"""The one points service: every point award goes through award() (ARCH-040, AI-041).

The server is the only authority for points (GAME-002, AI-040). Callers pass the amount
they read from game-config.yaml (AI-013). This service never trusts a number from the phone.
"""

import sqlite3

from app.services import audit
from app.services.game_state import current_state, require_game_on

# GAME-040: the reason on join awards. Leaderboards read it to tell active players (GAME-089).
JOIN_REASON = "join"


class AlreadyAwarded(Exception):
    """This record already paid this player (DATA-027). Routes map it to their own 409 code."""


def _save_award(conn, player_id, reason_code, amount, source_type, source_id) -> int:
    try:
        ledger_id = conn.execute(
            "INSERT INTO point_ledger"
            " (player_id, amount, reason_code, source_type, source_id)"
            " VALUES (?, ?, ?, ?, ?)",
            (player_id, amount, reason_code, source_type, source_id),
        ).lastrowid
    except sqlite3.IntegrityError as error:
        # DATA-027: the unique index is the duplicate check, so a race can't slip past it.
        if str(error).startswith("UNIQUE constraint failed: point_ledger."):
            raise AlreadyAwarded from error
        raise
    audit.record(
        conn,
        actor_type="system",
        actor_id=None,
        action="points_award",
        target_type="point_ledger",
        target_id=ledger_id,
    )
    return ledger_id


def _award(conn, player_id, reason_code, amount, source_type, source_id) -> int:
    # ARCH-041, ARCH-042: read the state inside the transaction that saves the award.
    require_game_on(conn)
    return _save_award(conn, player_id, reason_code, amount, source_type, source_id)


def _in_transaction(conn, write):
    # Inside the caller's transaction, join it. Otherwise open and commit our own.
    if conn.in_transaction:
        return write()
    # ARCH-013: IMMEDIATE takes the write lock first, so two awards queue instead of racing.
    conn.execute("BEGIN IMMEDIATE")
    try:
        result = write()
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    conn.execute("COMMIT")
    return result


def award(
    conn: sqlite3.Connection,
    *,
    player_id: int,
    reason_code: str,
    amount: int,
    source_type: str,
    source_id: int,
) -> int:
    """Give a system award once and return the ledger row id (ARCH-040).

    Checks the game state, then duplicates, then writes the ledger row and its audit row,
    all in one transaction. Raises GameNotOn (423) or AlreadyAwarded, and then saves nothing.
    Inside the caller's transaction it joins it, so a quest saves its record and its points
    together. Otherwise it opens and commits its own.
    """
    if amount <= 0:
        raise ValueError("System awards are positive (GAME-004)")
    return _in_transaction(
        conn,
        lambda: _award(conn, player_id, reason_code, amount, source_type, source_id),
    )


def award_join(
    conn: sqlite3.Connection, *, player_id: int, amount: int, while_paused: bool
) -> int | None:
    """Give a player their join points once (GAME-040) and return the ledger row id.

    The only earning allowed while paused (GAME-044, GAME-102, API-020), so its reason and
    source are fixed here and no other quest can use it to get around a pause. If
    join.points_while_paused is turned off, it pays nothing during a pause and returns None,
    because sign-up stays open (GAME-102). Raises GameNotOn while the game is off (GAME-108).
    """
    if amount <= 0:
        raise ValueError("System awards are positive (GAME-004)")

    def write():
        state = current_state(conn)
        if state == "paused" and not while_paused:
            return None
        if state != "paused":
            require_game_on(conn)
        return _save_award(conn, player_id, JOIN_REASON, amount, "player", player_id)

    return _in_transaction(conn, write)


class ManualRefused(ValueError):
    """An admin's manual change was refused. Routes show the message with BAD_INPUT."""

    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


# Not a game number: the longest reason an admin can write (GAME-111).
NOTE_MAX_CHARS = 200


def _clean_note(note: str) -> str:
    note = note.strip()
    if len(note) > NOTE_MAX_CHARS:
        raise ManualRefused(f"Keep the reason to {NOTE_MAX_CHARS} characters or fewer.")
    return note


def _save_manual(
    conn, player_id, amount, reason_code, note, admin_id, undoes=None
) -> int:
    # Read the score inside the write lock, so two revokes can't both pass the check.
    have = score(conn, player_id)
    if have + amount < 0:
        raise ManualRefused(f"They only have {have} points.")
    ledger_id = conn.execute(
        "INSERT INTO point_ledger"
        " (player_id, amount, reason_code, source_type, source_id, note, created_by)"
        " VALUES (?, ?, ?, ?, ?, ?, ?)",
        (
            player_id,
            amount,
            reason_code,
            "point_ledger" if undoes else None,
            undoes,
            note,
            admin_id,
        ),
    ).lastrowid
    audit.record(
        conn,
        actor_type="admin",
        actor_id=admin_id,
        action=reason_code,
        target_type="point_ledger",
        target_id=ledger_id,
        reason=note,
    )
    return ledger_id


def manual(
    conn: sqlite3.Connection, *, player_id: int, amount: int, note: str, admin_id: int
) -> int:
    """An admin awards (amount > 0) or revokes (amount < 0) points by hand (GAME-111).

    Needs a written reason, saved on the ledger row and its audit row (ARCH-050). Works in
    every game state (GAME-103). A revoke never takes the score below 0 (GAME-114).
    """
    if amount == 0:
        raise ValueError("A manual change is never zero (GAME-004)")
    note = _clean_note(note)
    if not note:
        raise ManualRefused("Please write a reason.")
    reason_code = "manual_award" if amount > 0 else "manual_revoke"
    return _in_transaction(
        conn,
        lambda: _save_manual(conn, player_id, amount, reason_code, note, admin_id),
    )


def undo(
    conn: sqlite3.Connection,
    *,
    player_id: int,
    ledger_id: int,
    note: str,
    admin_id: int,
) -> int:
    """An admin undoes one points entry of this player (DEC-085).

    Adds the opposite row and never deletes one (DATA-030), so each entry is undone once.
    The reason is optional: left blank, it says which entry was undone (GAME-111).
    Works in every game state (GAME-103) and never takes the score below 0 (GAME-114).
    """
    note = _clean_note(note) or f"Undo of entry {ledger_id}"

    def write():
        row = conn.execute(
            "SELECT amount FROM point_ledger WHERE id = ? AND player_id = ?",
            (ledger_id, player_id),
        ).fetchone()
        if row is None:
            raise ManualRefused("We couldn't find that entry.")
        if conn.execute(
            "SELECT 1 FROM point_ledger WHERE source_type = 'point_ledger' AND source_id = ?",
            (ledger_id,),
        ).fetchone():
            raise ManualRefused("That entry was already undone.")
        return _save_manual(
            conn, player_id, -row["amount"], "manual_undo", note, admin_id, ledger_id
        )

    return _in_transaction(conn, write)


def award_counts(conn: sqlite3.Connection, public_id: str) -> dict[str, int]:
    """How many awards this player has had, per reason, for quest progress. Read only.

    Admin revocations (negative amounts, GAME-004) are not counted as quests done.
    """
    rows = conn.execute(
        "SELECT l.reason_code, count(*) AS n FROM point_ledger l"
        " JOIN player p ON p.id = l.player_id"
        " WHERE p.public_id = ? AND l.amount > 0 GROUP BY l.reason_code",
        (public_id,),
    ).fetchall()
    return {row["reason_code"]: row["n"] for row in rows}


def score(conn: sqlite3.Connection, player_id: int) -> int:
    # DATA-030: the score is the sum of the ledger, never a stored number that could drift.
    return conn.execute(
        "SELECT coalesce(sum(amount), 0) FROM point_ledger WHERE player_id = ?",
        (player_id,),
    ).fetchone()[0]
