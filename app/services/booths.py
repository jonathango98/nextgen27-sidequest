"""Booths and hidden item numbers that admins enter before the event (GAME-110), and booth
visits an usher records by scanning My Code, worth points once per booth (GAME-041, DATA-024).

Hidden items: an usher records a turned-in item number for the first player only (GAME-043).
SAFE-010: only item numbers are saved, never where an item is hidden.
"""

import sqlite3
from dataclasses import dataclass

from app.services import audit, points
from app.services.game_state import require_game_on

# Not game numbers: the same limit as the check in migration 0014, and the biggest item number
# the form takes, so a typo like 70000 is caught.
NAME_MAX_CHARS = 80
ITEM_NUMBER_MAX = 9999

# GAME-041: the ledger reason and source for a booth visit, so DATA-027 pays each visit once.
VISIT_REASON = "booth_visit"

# API-005: the status, code, and message for each refusal, from 06 section 3.
EMPTY_NAME = (400, "BAD_INPUT", "Please type the booth's name.")
LONG_NAME = (400, "BAD_INPUT", f"Booth names can be up to {NAME_MAX_CHARS} characters.")
BOOTH_NOT_FOUND = (
    404,
    "NOT_FOUND",
    "We couldn't find that booth. Please reload the page.",
)
BAD_NUMBER = (400, "BAD_INPUT", f"Type a whole number from 1 to {ITEM_NUMBER_MAX}.")
ITEM_NOT_FOUND = (
    404,
    "NOT_FOUND",
    "We couldn't find that item. Please reload the page.",
)
PLAYER_NOT_FOUND = (404, "NOT_FOUND", "We couldn't find that.")
ALREADY_VISITED = (409, "ALREADY_DONE", "Already visited this booth. No extra points.")
ITEM_CLAIMED = (409, "ITEM_CLAIMED", "This item was already turned in.")

# GAME-043: the ledger reason and source for a turned-in item, so DATA-027 pays each item once.
ITEM_REASON = "hidden_item"


class BoothRefused(Exception):
    def __init__(self, status: int, code: str, message: str):
        super().__init__(code)
        self.status = status
        self.code = code
        self.message = message


@dataclass(frozen=True)
class Booth:
    id: int
    name: str


@dataclass(frozen=True)
class HiddenItem:
    id: int
    item_number: int
    is_claimed: bool


@dataclass(frozen=True)
class Visit:
    booth_name: str
    earned: int


@dataclass(frozen=True)
class ItemClaim:
    item_number: int
    earned: int


def _write(conn: sqlite3.Connection, change):
    # ARCH-013: IMMEDIATE takes the write lock first, so two admins or ushers queue.
    conn.execute("BEGIN IMMEDIATE")
    try:
        result = change()
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    conn.execute("COMMIT")
    return result


def _audit(conn, admin_id: int, action: str, target_type: str, target_id: int):
    # ARCH-050: every admin change writes an audit row, with IDs only (ARCH-051).
    audit.record(
        conn,
        actor_type="admin",
        actor_id=admin_id,
        action=action,
        target_type=target_type,
        target_id=target_id,
    )


# Booths


def list_booths(conn: sqlite3.Connection) -> list[Booth]:
    rows = conn.execute("SELECT id, name FROM booth ORDER BY name COLLATE NOCASE")
    return [Booth(r["id"], r["name"]) for r in rows]


def find_booth(conn: sqlite3.Connection, booth_id: int) -> Booth | None:
    row = conn.execute(
        "SELECT id, name FROM booth WHERE id = ?", (booth_id,)
    ).fetchone()
    return None if row is None else Booth(row["id"], row["name"])


def _clean_name(name: str) -> str:
    name = " ".join(name.split())
    if not name:
        raise BoothRefused(*EMPTY_NAME)
    if len(name) > NAME_MAX_CHARS:
        raise BoothRefused(*LONG_NAME)
    return name


def _refuse_same_name(conn, name: str, booth_id: int | None) -> None:
    row = conn.execute(
        "SELECT id, name FROM booth WHERE name = ? COLLATE NOCASE", (name,)
    ).fetchone()
    if row is not None and row["id"] != booth_id:
        raise BoothRefused(400, "BAD_INPUT", f'"{row["name"]}" is already in the list.')


def add_booth(conn: sqlite3.Connection, name: str, admin_id: int) -> int:
    """An admin adds a booth (GAME-041, GAME-110), with an audit row (ARCH-050)."""
    name = _clean_name(name)

    def change():
        _refuse_same_name(conn, name, None)
        booth_id = conn.execute(
            "INSERT INTO booth (name) VALUES (?)", (name,)
        ).lastrowid
        _audit(conn, admin_id, "booth_add", "booth", booth_id)
        return booth_id

    return _write(conn, change)


def rename_booth(
    conn: sqlite3.Connection, booth_id: int, name: str, admin_id: int
) -> bool:
    """Fix a booth's name. Returns whether anything changed.

    The booth keeps its id, so its visits and their points stay the same. Booths are never
    deleted, because visits point to them.
    """
    name = _clean_name(name)

    def change():
        booth = find_booth(conn, booth_id)
        if booth is None:
            raise BoothRefused(*BOOTH_NOT_FOUND)
        if booth.name == name:
            return False
        _refuse_same_name(conn, name, booth_id)
        conn.execute("UPDATE booth SET name = ? WHERE id = ?", (name, booth_id))
        _audit(conn, admin_id, "booth_rename", "booth", booth_id)
        return True

    return _write(conn, change)


# Hidden item numbers (SAFE-010: numbers only, never locations)


def list_items(conn: sqlite3.Connection) -> list[HiddenItem]:
    rows = conn.execute(
        "SELECT id, item_number, claimed_by IS NOT NULL AS is_claimed"
        " FROM hidden_item ORDER BY item_number"
    )
    return [HiddenItem(r["id"], r["item_number"], bool(r["is_claimed"])) for r in rows]


def parse_item_number(text: str) -> int:
    text = text.strip()
    # isdecimal, not int(): int() also takes "+7", " 7_0", and other digits like "٧".
    if not (text.isascii() and text.isdecimal()):
        raise BoothRefused(*BAD_NUMBER)
    number = int(text)
    if not 1 <= number <= ITEM_NUMBER_MAX:
        raise BoothRefused(*BAD_NUMBER)
    return number


def add_item(conn: sqlite3.Connection, text: str, admin_id: int) -> int:
    """An admin adds a hidden item number (GAME-110, DATA-025), with an audit row (ARCH-050)."""
    number = parse_item_number(text)

    def change():
        if conn.execute(
            "SELECT 1 FROM hidden_item WHERE item_number = ?", (number,)
        ).fetchone():
            raise BoothRefused(
                400, "BAD_INPUT", f"Item {number} is already in the list."
            )
        item_id = conn.execute(
            "INSERT INTO hidden_item (item_number) VALUES (?)", (number,)
        ).lastrowid
        _audit(conn, admin_id, "hidden_item_add", "hidden_item", item_id)
        return item_id

    return _write(conn, change)


def remove_item(conn: sqlite3.Connection, item_id: int, admin_id: int) -> int:
    """Remove a number typed by mistake. Returns its number. A turned-in item stays (GAME-043)."""

    def change():
        row = conn.execute(
            "SELECT item_number, claimed_by FROM hidden_item WHERE id = ?", (item_id,)
        ).fetchone()
        if row is None:
            raise BoothRefused(*ITEM_NOT_FOUND)
        if row["claimed_by"] is not None:
            raise BoothRefused(
                409,
                "ITEM_CLAIMED",
                f"Item {row['item_number']} was already turned in, so it stays in the list.",
            )
        conn.execute("DELETE FROM hidden_item WHERE id = ?", (item_id,))
        _audit(conn, admin_id, "hidden_item_remove", "hidden_item", item_id)
        return row["item_number"]

    return _write(conn, change)


# Booth visits


def _insert_visit(conn, player_id: int, booth_id: int, staff_id: int) -> int:
    try:
        return conn.execute(
            "INSERT INTO booth_visit (player_id, booth_id, recorded_by) VALUES (?, ?, ?)",
            (player_id, booth_id, staff_id),
        ).lastrowid
    except sqlite3.IntegrityError as error:
        # DATA-024: the unique pair is the once-per-booth check, so a race can't slip past it.
        if str(error).startswith("UNIQUE constraint failed: booth_visit."):
            raise BoothRefused(*ALREADY_VISITED) from error
        raise


def record_visit(
    conn: sqlite3.Connection,
    *,
    booth_id: int,
    public_id: str,
    staff_id: int,
    config: dict,
) -> Visit:
    """Save that this player visited this booth, and give their points (GAME-041).

    Raises BoothRefused, or GameNotOn while paused or off (GAME-102, GAME-108), and then
    saves nothing.
    """

    def change():
        # ARCH-042: read the state inside the transaction that saves the visit.
        require_game_on(conn)
        booth = find_booth(conn, booth_id)
        if booth is None:
            raise BoothRefused(*BOOTH_NOT_FOUND)
        player = conn.execute(
            "SELECT id FROM player WHERE public_id = ?", (public_id,)
        ).fetchone()
        if player is None:
            raise BoothRefused(*PLAYER_NOT_FOUND)
        visit_id = _insert_visit(conn, player["id"], booth.id, staff_id)
        amount = config["points"]["booth_visit"]  # AI-013
        # AI-041: the one points service, in this transaction, so the visit and points save together.
        points.award(
            conn,
            player_id=player["id"],
            reason_code=VISIT_REASON,
            amount=amount,
            source_type="booth_visit",
            source_id=visit_id,
        )
        return Visit(booth.name, amount)

    return _write(conn, change)


# Hidden item turn-ins (GAME-043, DATA-025)


def claim_item(
    conn: sqlite3.Connection,
    *,
    item_text: str,
    public_id: str,
    staff_id: int,
    config: dict,
) -> ItemClaim:
    """Save that this player turned in this item, and give their points (GAME-043).

    Only the first player to turn in an item number gets it, once in total (DATA-025).
    Raises BoothRefused, or GameNotOn while paused or off (GAME-102), and then saves nothing.
    """
    number = parse_item_number(item_text)

    def change():
        # ARCH-042: read the state inside the transaction that saves the claim.
        require_game_on(conn)
        item = conn.execute(
            "SELECT id, claimed_by FROM hidden_item WHERE item_number = ?", (number,)
        ).fetchone()
        if item is None:
            raise BoothRefused(
                404, "NOT_FOUND", f"Item {number} isn't in the list. Check the number."
            )
        if item["claimed_by"] is not None:
            # GAME-043 E9: a second item with the same number means a printing mistake.
            raise BoothRefused(*ITEM_CLAIMED)
        player = conn.execute(
            "SELECT id FROM player WHERE public_id = ?", (public_id,)
        ).fetchone()
        if player is None:
            raise BoothRefused(*PLAYER_NOT_FOUND)
        # DATA-025: only an unclaimed item changes. The write lock and the trigger in
        # migration 0014 mean two ushers can't both claim it.
        claimed = conn.execute(
            "UPDATE hidden_item SET claimed_by = ?, recorded_by = ?,"
            " claimed_at = strftime('%Y-%m-%dT%H:%M:%SZ', 'now')"
            " WHERE id = ? AND claimed_by IS NULL",
            (player["id"], staff_id, item["id"]),
        ).rowcount
        if claimed != 1:
            raise BoothRefused(*ITEM_CLAIMED)
        amount = config["points"]["hidden_item"]  # AI-013
        # AI-041: the one points service, in this transaction, so the claim and points save together.
        points.award(
            conn,
            player_id=player["id"],
            reason_code=ITEM_REASON,
            amount=amount,
            source_type="hidden_item",
            source_id=item["id"],
        )
        return ItemClaim(number, amount)

    return _write(conn, change)


# ENG-113, AI-047: fake item numbers for PR previews, so the try_it steps work. SAFE-010: numbers
# only. The real list is typed in by an admin on game day and never lives in the repo.
PREVIEW_ITEM_NUMBERS = (1, 2, 3)


def seed_preview(conn: sqlite3.Connection) -> list[int]:
    """A PR preview starts with no hidden items. Adds the fake numbers that are missing, once."""
    added = []
    for number in PREVIEW_ITEM_NUMBERS:
        if conn.execute(
            "SELECT 1 FROM hidden_item WHERE item_number = ?", (number,)
        ).fetchone():
            continue
        conn.execute("INSERT INTO hidden_item (item_number) VALUES (?)", (number,))
        added.append(number)
    return added
