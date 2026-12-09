"""Wrapped: the admin's unlock switch (WRAP-002) and the cards players swipe through (WRAP-010).

Wrapped reads data the game already has and saves nothing new about players (WRAP-001). The
switch is `game_state.wrapped_unlocked` (05 section 2). There is no lock-again: 06 lists only
POST /admin/wrapped/unlock.
"""

import sqlite3
from dataclasses import dataclass

from app.services import audit

# ARCH-050: the audit action for the unlock.
AUDIT_ACTION = "wrapped_unlock"


@dataclass(frozen=True)
class Card:
    """One Wrapped card.

    `lines` show on the player's own screen. `image_lines` are the only words the saved picture
    gets besides the title (WRAP-032, wrapped_image.py): the player's own first name, their own
    numbers, and the card 6 church totals. Never another person's name (like the first friend on
    card 2) or the top verse text (card 3). Those go in `lines` only.
    """

    title: str
    lines: tuple[str, ...] = ()
    image_lines: tuple[str, ...] = ()


def is_unlocked(conn: sqlite3.Connection) -> bool:
    # ARCH-042: read on every request, never cached, so the unlock applies to the next page load.
    row = conn.execute(
        "SELECT wrapped_unlocked FROM game_state WHERE id = 1"
    ).fetchone()
    return bool(row["wrapped_unlocked"])


def unlock(conn: sqlite3.Connection, admin_id: int) -> bool:
    """An admin unlocks Wrapped on Sunday right after results (WRAP-002, GAME-110).

    One-way. Returns whether it changed. Pressing it again saves nothing.
    """
    # ARCH-013: IMMEDIATE takes the write lock first, so two admins pressing at once queue.
    conn.execute("BEGIN IMMEDIATE")
    try:
        if is_unlocked(conn):
            conn.execute("ROLLBACK")
            return False
        # ARCH-050, ARCH-040: the switch and its audit row save together, or neither does.
        conn.execute(
            "UPDATE game_state SET wrapped_unlocked = 1, updated_by = ?,"
            " updated_at = strftime('%Y-%m-%dT%H:%M:%SZ', 'now') WHERE id = 1",
            (admin_id,),
        )
        audit.record(
            conn,
            actor_type="admin",
            actor_id=admin_id,
            action=AUDIT_ACTION,
            target_type="game_state",
            target_id=1,
        )
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    conn.execute("COMMIT")
    return True


def cards(first_name: str) -> tuple[Card, ...]:
    """WRAP-010: six cards, in the order of 08 section 2.

    Card 1 greets the player by their own first name only (WRAP-032). Cards 2 to 6 show their
    titles for now. Their numbers come with `wrapped.stat-cards` (2, 4, 5, 6) and
    `wrapped.collection` (3). Every card stays positive (WRAP-031).
    """
    welcome = (f"Hi, {first_name}.", "Here's how your weekend at NextGen went.")
    return (
        # WRAP-032: the player's own first name may go in the picture.
        Card("NextGen 2027 Wrapped", welcome, welcome),
        Card("People you met"),  # WRAP-011
        Card("Your collection"),  # WRAP-012
        Card("Your journal"),  # WRAP-013
        Card("Your play style"),  # WRAP-014, WRAP-015
        Card("Together we made"),  # WRAP-016, WRAP-030
    )
