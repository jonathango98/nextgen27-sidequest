"""What an admin sees and fixes about a player (GAME-110, SAFE-004, SAFE-023, DATA-012).

Every fix writes an audit row with IDs only (ARCH-050, ARCH-051).
"""

import sqlite3
from dataclasses import dataclass

from app.auth import pin as pins
from app.auth import signup
from app.auth.login import unlock_after
from app.services import audit, players, points

NOT_FOUND = (404, "NOT_FOUND", "We couldn't find that player. Please search again.")
BAD_CHURCH = (400, "BAD_INPUT", "Please pick a church from the list.")
NAME_TAKEN = (400, "BAD_INPUT", "A player with this name is already at that church.")

# SAFE-004: admins see the full last name. The under-18 answer and the PIN hash are never read.
_SELECT = (
    "SELECT p.id, p.public_id, p.first_name, p.last_name, p.church_id, c.name AS church"
    " FROM player p JOIN church c ON c.id = p.church_id"
)


class PlayerFixError(Exception):
    def __init__(self, status: int, code: str, message: str):
        super().__init__(code)
        self.status = status
        self.code = code
        self.message = message


@dataclass(frozen=True)
class PlayerForAdmin:
    id: int
    public_id: str
    first_name: str
    last_name: str
    church_id: int
    church: str
    score: int = 0
    is_locked: bool = False


def _from_row(row: sqlite3.Row, **extra) -> PlayerForAdmin:
    return PlayerForAdmin(**dict(row), **extra)


def search(conn: sqlite3.Connection, query: str) -> tuple[list[PlayerForAdmin], bool]:
    rows, more = players.matching(conn, query, _SELECT)
    return [_from_row(row) for row in rows], more


def find(conn: sqlite3.Connection, public_id: str, auth: dict) -> PlayerForAdmin | None:
    row = conn.execute(f"{_SELECT} WHERE p.public_id = ?", (public_id,)).fetchone()
    if row is None:
        return None
    # SAFE-022: the same wait the login uses, so the page never says locked after it has ended.
    locked = conn.execute(
        "SELECT locked_at > strftime('%Y-%m-%dT%H:%M:%SZ', 'now', ?) FROM player WHERE id = ?",
        (unlock_after(auth), row["id"]),
    ).fetchone()[0]
    return _from_row(row, score=points.score(conn, row["id"]), is_locked=bool(locked))


def _audit(conn: sqlite3.Connection, admin_id: int, action: str, player_id: int):
    audit.record(
        conn,
        actor_type="admin",
        actor_id=admin_id,
        action=action,
        target_type="player",
        target_id=player_id,
    )


def reset_pin(
    conn: sqlite3.Connection,
    public_id: str,
    form: dict[str, str],
    auth: dict,
    admin_id: int,
) -> None:
    """SAFE-023, SAFE-044: after the badge check, the player types a new PIN twice on the admin's
    phone. It unlocks the account and starts the tries again from 0. The PIN is never stored or
    logged, only its hash (SAFE-021)."""
    try:
        pin = signup.check_pin(form, auth["pin_digits"])
    except signup.SignupError as error:
        raise PlayerFixError(error.status, error.code, error.message) from None
    pin_hash = pins.hash_pin(pin)  # slow, so before the write lock
    conn.execute("BEGIN IMMEDIATE")
    try:
        row = conn.execute(
            "UPDATE player SET pin_hash = ?, failed_pin_attempts = 0, locked_at = NULL"
            " WHERE public_id = ? RETURNING id",
            (pin_hash, public_id),
        ).fetchone()
        if row is None:
            raise PlayerFixError(*NOT_FOUND)
        _audit(conn, admin_id, "pin_reset", row["id"])
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    conn.execute("COMMIT")


def change_church(
    conn: sqlite3.Connection, public_id: str, church: str, admin_id: int
) -> bool:
    """DATA-012: an admin fixes a player's church. Returns whether anything changed.

    Points, connections, and new church bonuses already earned stay as they are.
    """
    if not (church.isascii() and church.isdigit()):
        raise PlayerFixError(*BAD_CHURCH)
    conn.execute("BEGIN IMMEDIATE")
    try:
        row = conn.execute(
            "SELECT id, church_id FROM player WHERE public_id = ?", (public_id,)
        ).fetchone()
        if row is None:
            raise PlayerFixError(*NOT_FOUND)
        # Only a church in the sign-up list, like at sign-up (GAME-110).
        if not conn.execute(
            "SELECT 1 FROM church WHERE id = ? AND is_hidden = 0", (int(church),)
        ).fetchone():
            raise PlayerFixError(*BAD_CHURCH)
        if row["church_id"] == int(church):
            conn.execute("ROLLBACK")
            return False
        try:
            conn.execute(
                "UPDATE player SET church_id = ? WHERE id = ?", (int(church), row["id"])
            )
        except sqlite3.IntegrityError:
            # DATA-016: one full name per church, enforced by the database.
            raise PlayerFixError(*NAME_TAKEN) from None
        _audit(conn, admin_id, "church_fix", row["id"])
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    conn.execute("COMMIT")
    return True
