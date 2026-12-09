"""Blind box math, worked out from score every time (GAME-070, GAME-071, GAME-074, DATA-031),
the claim an usher saves when they hand over a box (GAME-073, DATA-026, DATA-029), and the
admin's Close redemption and Blind boxes ran out buttons (GAME-076, GAME-078, DEC-078).

Earned boxes are never stored. Every number comes from the `blind_box` section of
game-config.yaml (AI-013, ENG-031), passed in as `cfg`. Stock is never counted (GAME-076).
"""

import sqlite3
from dataclasses import dataclass

from app.services import audit, churches, players, points
from app.services.game_state import GameNotOn, current_state

# ENG-113: a fake adult a PR preview adds, past the first box milestone, so testers see a
# Ready box on Open Box and a part-full bar on Home (AI-047). The other preview players
# stay below the first milestone.
PREVIEW_PLAYER = ("Test", "Player 7")
PREVIEW_REASON = "preview_box_example"


def earned(score: int, cfg: dict) -> int:
    """Blind boxes earned from score: one per milestone, capped at the max (GAME-070, GAME-071).

    A score below 0 after an admin revocation earns none.
    """
    boxes = max(score, 0) // cfg["milestone_points"]
    return min(boxes, cfg["max_per_player"])


def claimable(earned_boxes: int, claimed_boxes: int) -> int:
    """Blind boxes the player can claim now, never below 0 (GAME-074)."""
    return max(earned_boxes - claimed_boxes, 0)


def claimed_count(conn: sqlite3.Connection, public_id: str) -> int:
    """Blind boxes already handed to this player at the game booth (GAME-073)."""
    return conn.execute(
        "SELECT count(*) FROM box_claim c JOIN player p ON p.id = c.player_id"
        " WHERE p.public_id = ?",
        (public_id,),
    ).fetchone()[0]


# API-005: the status, code, and message for each refused claim, from 06 section 3.
NOTHING_TO_CLAIM = (409, "NOTHING_TO_CLAIM", "Keep playing to unlock your next box.")
PLAYER_NOT_FOUND = (404, "NOT_FOUND", "We couldn't find that.")
JUST_CLAIMED = (409, "ALREADY_DONE", "That box was just handed over. Scan again.")
# GAME-078, API-020: after Close redemption the off-game exception ends, so claims get GAME_OFF.
CLOSED = (423, "GAME_OFF", "Blind box collecting has closed.")
OUT_OF_STOCK = (409, "OUT_OF_STOCK", "All the blind boxes are gone.")  # GAME-076


class ClaimRefused(Exception):
    def __init__(self, status: int, code: str, message: str):
        super().__init__(code)
        self.status = status
        self.code = code
        self.message = message


@dataclass(frozen=True)
class Claim:
    number: int  # this player's 1st, 2nd, or 3rd box
    ready: (
        int  # boxes this player can still claim after this one (GAME-074), never stock
    )


@dataclass(frozen=True)
class Redemption:
    """The admin's two blind box switches (GAME-076, GAME-078). Never a stock count (GAME-077)."""

    closed_at: str | None  # UTC, set once when an admin closes redemption on Sunday
    out: bool  # an admin marked the blind boxes ran out

    @property
    def closed(self) -> bool:
        return self.closed_at is not None


def redemption(conn: sqlite3.Connection) -> Redemption:
    # ARCH-042: read on every call, never cached, so a press applies to the next request.
    row = conn.execute(
        "SELECT redemption_closed_at, blind_boxes_out FROM game_state WHERE id = 1"
    ).fetchone()
    return Redemption(
        closed_at=row["redemption_closed_at"], out=bool(row["blind_boxes_out"])
    )


def _check_open(conn: sqlite3.Connection) -> None:
    # GAME-075: the booth closes during sessions, so a pause refuses claims. While the game
    # is off on Sunday, claims stay open until redemption closes (GAME-078, API-020).
    if current_state(conn) == "paused":
        raise GameNotOn("PAUSED")
    status = redemption(conn)
    # GAME-078: once closed it stays closed for the event, even if the game is started again,
    # because unclaimed boxes are lost when redemption closes.
    if status.closed:
        raise ClaimRefused(*CLOSED)
    if status.out:
        raise ClaimRefused(*OUT_OF_STOCK)  # DATA-029, GAME-076


def _admin_write(
    conn: sqlite3.Connection, admin_id: int, action: str, sql: str, params
):
    # ARCH-050: the switch and its audit row save together, or neither does (ARCH-040).
    audit.record(
        conn,
        actor_type="admin",
        actor_id=admin_id,
        action=action,
        target_type="game_state",
        target_id=1,
    )
    conn.execute(sql, params)


def close_redemption(conn: sqlite3.Connection, admin_id: int) -> bool:
    """An admin closes blind box collecting when the Sunday service starts (GAME-078, GAME-110).

    One-way: there is no reopen, so unclaimed boxes are lost. Returns whether it changed.
    """
    conn.execute("BEGIN IMMEDIATE")
    try:
        if redemption(conn).closed:
            conn.execute("ROLLBACK")
            return False
        _admin_write(
            conn,
            admin_id,
            "redemption_close",
            "UPDATE game_state SET redemption_closed_at = strftime('%Y-%m-%dT%H:%M:%SZ', 'now'),"
            " updated_by = ?, updated_at = strftime('%Y-%m-%dT%H:%M:%SZ', 'now') WHERE id = 1",
            (admin_id,),
        )
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    conn.execute("COMMIT")
    return True


def set_out(conn: sqlite3.Connection, out: bool, admin_id: int) -> bool:
    """An admin presses Blind boxes ran out, or Back in stock (GAME-076, GAME-110, DEC-078).

    Returns whether it changed. Pressing the state it is already in writes nothing.
    """
    conn.execute("BEGIN IMMEDIATE")
    try:
        if redemption(conn).out == out:
            conn.execute("ROLLBACK")
            return False
        _admin_write(
            conn,
            admin_id,
            "blind_boxes_out" if out else "blind_boxes_back",
            "UPDATE game_state SET blind_boxes_out = ?, updated_by = ?,"
            " updated_at = strftime('%Y-%m-%dT%H:%M:%SZ', 'now') WHERE id = 1",
            (int(out), admin_id),
        )
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    conn.execute("COMMIT")
    return True


def claim_box(
    conn: sqlite3.Connection,
    *,
    public_id: str,
    staff_id: int,
    staff_role: str,
    cfg: dict,
) -> Claim:
    """Save that an usher handed this player their next blind box (GAME-073).

    Refuses when the player has no box ready (DATA-029, GAME-074) and while paused
    (GAME-075). Raises ClaimRefused or GameNotOn, and then saves nothing.
    """
    # ARCH-013: IMMEDIATE takes the write lock first, so two ushers queue and the second one
    # counts the first one's claim.
    conn.execute("BEGIN IMMEDIATE")
    try:
        _check_open(conn)
        player = conn.execute(
            "SELECT id FROM player WHERE public_id = ?", (public_id,)
        ).fetchone()
        if player is None:
            raise ClaimRefused(*PLAYER_NOT_FOUND)
        # DATA-029: at most the boxes earned, which earned() already caps at max_per_player.
        earned_boxes = earned(points.score(conn, player["id"]), cfg)
        claimed = claimed_count(conn, public_id)
        if claimable(earned_boxes, claimed) == 0:
            raise ClaimRefused(*NOTHING_TO_CLAIM)
        number = claimed + 1
        try:
            claim_id = conn.execute(
                "INSERT INTO box_claim (player_id, claim_number, recorded_by)"
                " VALUES (?, ?, ?)",
                (player["id"], number, staff_id),
            ).lastrowid
        except sqlite3.IntegrityError as error:
            # DATA-026: the unique pair is the last guard against a double claim.
            if str(error).startswith("UNIQUE constraint failed: box_claim."):
                raise ClaimRefused(*JUST_CLAIMED) from error
            raise
        # ARCH-050: who handed over which box, with IDs only (ARCH-051).
        audit.record(
            conn,
            actor_type=staff_role,
            actor_id=staff_id,
            action="box_claim",
            target_type="box_claim",
            target_id=claim_id,
        )
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    conn.execute("COMMIT")
    return Claim(number=number, ready=claimable(earned_boxes, number))


@dataclass(frozen=True)
class Progress:
    """Where a player stands on the way to the next blind box (GAME-070, UI-051)."""

    points: int  # points since the last milestone
    milestone: int  # points between two blind boxes
    all_earned: bool  # every box is earned, so there is no next box (GAME-071)

    @property
    def percent(self) -> int:
        """How full the bar is, 0 to 100."""
        if self.all_earned:
            return 100
        return self.points * 100 // self.milestone


def progress(score: int, cfg: dict) -> Progress:
    """Points since the last milestone, for example 120 of 300 (GAME-070)."""
    milestone = cfg["milestone_points"]
    if earned(score, cfg) >= cfg["max_per_player"]:
        return Progress(points=milestone, milestone=milestone, all_earned=True)
    return Progress(
        points=max(score, 0) % milestone, milestone=milestone, all_earned=False
    )


def seed_preview(conn: sqlite3.Connection, config: dict) -> list[str]:
    """Adds PREVIEW_PLAYER with points past the first milestone, once (ENG-113, AI-047).

    The points go through the points service, with audit rows (AI-041). Nothing is given
    while the game is paused or off, and a restart gives nothing twice.
    """
    church_name = churches.EXAMPLE_CHURCHES[1]
    added = players.seed_preview_player(conn, config, PREVIEW_PLAYER, church_name)
    player = conn.execute(
        "SELECT p.id FROM player p JOIN church c ON c.id = p.church_id"
        " WHERE p.first_name = ? AND p.last_name = ? AND c.name = ?",
        (*PREVIEW_PLAYER, church_name),
    ).fetchone()
    if player is None:
        return added  # no preview PIN set, so the player wasn't made
    step = config["blind_box"]["milestone_points"]
    try:
        points.award(
            conn,
            player_id=player["id"],
            reason_code=PREVIEW_REASON,
            amount=step + step // 3,
            source_type="player",
            source_id=player["id"],
        )
    except points.AlreadyAwarded, GameNotOn:
        pass
    return added
