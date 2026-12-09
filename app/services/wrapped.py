"""Wrapped: the admin's unlock switch (WRAP-002) and the cards players swipe through (WRAP-010).

Wrapped reads data the game already has and saves nothing new about players (WRAP-001). The
switch is `game_state.wrapped_unlocked` (05 section 2). There is no lock-again: 06 lists only
POST /admin/wrapped/unlock.
"""

import sqlite3
from dataclasses import dataclass

from app.services import (
    audit,
    blind_boxes,
    booths,
    checkins,
    journal,
    leaderboards,
    points,
)

# ARCH-050: the audit action for the unlock.
AUDIT_ACTION = "wrapped_unlock"

# WRAP-014: the point ledger reasons behind each play style. Manual admin awards, revocations,
# and undos are in none of them, and neither are joining points, which everyone gets. Reason
# codes are the `points` keys in game-config.yaml. The photobooth pays as `photobooth` once
# its piece is built (GAME-042).
PLAY_STYLES = {
    "connector": (
        "The Connector",
        "Most of your points came from meeting people.",
        ("connect_other_church", "connect_new_church_bonus", "connect_same_church"),
    ),
    "explorer": (
        "The Explorer",
        "Most of your points came from exploring the conference.",
        (booths.VISIT_REASON, booths.ITEM_REASON, "photobooth"),
    ),
    "journalist": (
        "The Journalist",
        "Most of your points came from sessions and your journal.",
        (checkins.REASON, journal.REASON),
    ),
}


@dataclass(frozen=True)
class Card:
    title: str
    lines: tuple[str, ...] = ()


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


@dataclass(frozen=True)
class Numbers:
    """The player's own numbers and the event totals behind cards 2, 4, 5, and 6.

    Only counts, plus the first friend's first name, which the icebreaker already showed this
    player (GAME-017). Never anyone's words, answers, or full name (WRAP-013, SAFE-006).
    """

    people_met: int
    people_churches: int
    first_friend: str | None
    takeaways: int
    takeaway_sessions: int
    play_style: str | None  # a key of PLAY_STYLES, or None before any play points
    boxes_earned: int
    cross_church_connections: int
    churches: int
    players: int
    church: str
    church_average: int | None
    church_played: int | None  # None when wrapped.church_recap is off (WRAP-030)
    church_met: int | None


def _people(conn: sqlite3.Connection, player_id: int) -> tuple[int, int, str | None]:
    # WRAP-011, GAME-013: each pair once, whoever scanned. The friends' churches, own one included.
    rows = conn.execute(
        "SELECT p.first_name, p.church_id FROM connection c"
        " JOIN player p ON p.id = CASE WHEN c.player_low_id = :me"
        "   THEN c.player_high_id ELSE c.player_low_id END"
        " WHERE :me IN (c.player_low_id, c.player_high_id) ORDER BY c.id",
        {"me": player_id},
    ).fetchall()
    first = rows[0]["first_name"] if rows else None
    return len(rows), len({r["church_id"] for r in rows}), first


def _journal(conn: sqlite3.Connection, player_id: int) -> tuple[int, int]:
    # WRAP-013: counts only. The text column is never read here. DEC-072: every note counts.
    row = conn.execute(
        "SELECT count(*) AS n, count(DISTINCT session_id) AS s FROM takeaway"
        " WHERE player_id = ?",
        (player_id,),
    ).fetchone()
    return row["n"], row["s"]


def play_style(
    conn: sqlite3.Connection, player_id: int, tie_order: list[str]
) -> str | None:
    """WRAP-014, WRAP-017: the category most of the player's points came from.

    A tie goes to the first in `wrapped.play_style_tie_order`. None before any play points.
    """
    totals = dict(
        conn.execute(
            "SELECT reason_code, sum(amount) FROM point_ledger WHERE player_id = ?"
            " GROUP BY reason_code",
            (player_id,),
        ).fetchall()
    )
    by_style = {
        key: sum(totals.get(r, 0) for r in PLAY_STYLES[key][2]) for key in tie_order
    }
    best = max(by_style.values(), default=0)
    if best <= 0:
        return None
    return next(key for key in tie_order if by_style[key] == best)


def _church_recap(conn: sqlite3.Connection, church_id: int) -> tuple[int, int]:
    """WRAP-030: how many from this church played, and how many other churches they met.

    Played means points beyond joining, the same active players as church score (GAME-089).
    """
    played = conn.execute(
        "SELECT count(*) FROM player p WHERE p.church_id = ? AND EXISTS ("
        " SELECT 1 FROM point_ledger l WHERE l.player_id = p.id AND l.reason_code <> ?"
        " GROUP BY l.player_id HAVING sum(l.amount) > 0)",
        (church_id, points.JOIN_REASON),
    ).fetchone()[0]
    met = conn.execute(
        "SELECT count(DISTINCT CASE WHEN a.church_id = :c THEN b.church_id ELSE a.church_id END)"
        " FROM connection c"
        " JOIN player a ON a.id = c.player_low_id JOIN player b ON b.id = c.player_high_id"
        " WHERE :c IN (a.church_id, b.church_id) AND a.church_id <> b.church_id",
        {"c": church_id},
    ).fetchone()[0]
    return played, met


def numbers(conn: sqlite3.Connection, player_id: int, config: dict) -> Numbers:
    """Everything cards 2, 4, 5, and 6 show for this player. Read only (WRAP-001)."""
    me = conn.execute(
        "SELECT p.church_id, c.name FROM player p JOIN church c ON c.id = p.church_id"
        " WHERE p.id = ?",
        (player_id,),
    ).fetchone()
    met, met_churches, first_friend = _people(conn, player_id)
    takeaways, sessions = _journal(conn, player_id)
    score = conn.execute(
        "SELECT coalesce(sum(amount), 0) FROM point_ledger WHERE player_id = ?",
        (player_id,),
    ).fetchone()[0]
    # WRAP-016: totals that name nobody.
    totals = conn.execute(
        "SELECT (SELECT count(*) FROM connection WHERE is_same_church = 0) AS cross_church,"
        " (SELECT count(DISTINCT church_id) FROM player) AS churches,"
        " (SELECT count(*) FROM player) AS players"
    ).fetchone()
    recap = config["wrapped"]["church_recap"]
    played, church_met = _church_recap(conn, me["church_id"]) if recap else (None, None)
    return Numbers(
        people_met=met,
        people_churches=met_churches,
        first_friend=first_friend,
        takeaways=takeaways,
        takeaway_sessions=sessions,
        play_style=play_style(
            conn, player_id, config["wrapped"]["play_style_tie_order"]
        ),
        # WRAP-015, GAME-070: earned from score, not claimed.
        boxes_earned=blind_boxes.earned(score, config["blind_box"]),
        cross_church_connections=totals["cross_church"],
        churches=totals["churches"],
        players=totals["players"],
        church=me["name"],
        church_average=(
            leaderboards.church_average(conn, config["leaderboard"], me["church_id"])
            if recap
            else None
        ),
        church_played=played,
        church_met=church_met,
    )


def _count(n: int, one: str, many: str) -> str:
    return f"{n} {one if n == 1 else many}"


def _people_lines(n: Numbers) -> tuple[str, ...]:
    if not n.people_met:
        return ("Your first new friend is still out there.",)
    people = _count(n.people_met, "person", "people")
    churches = _count(n.people_churches, "church", "churches")
    return (
        f"You met {people} from {churches}.",
        f"{n.first_friend} was your first new friend.",
    )


def _journal_lines(n: Numbers) -> tuple[str, ...]:
    # WRAP-013: counts only, never a word of any takeaway.
    if not n.takeaways:
        return ("Your journal is ready for the next time you write.",)
    takeaways = _count(n.takeaways, "takeaway", "takeaways")
    sessions = _count(n.takeaway_sessions, "session", "sessions")
    return (f"You wrote {takeaways} for {sessions}.",)


def _style_lines(n: Numbers) -> tuple[str, ...]:
    if n.play_style is None:
        lines = ("Your play style is still taking shape.",)
    else:
        name, why, _ = PLAY_STYLES[n.play_style]
        lines = (f"You're {name}.", why)
    # WRAP-031: positive only, so no "0 blind boxes".
    if n.boxes_earned:
        lines += (f"You earned {_count(n.boxes_earned, 'blind box', 'blind boxes')}.",)
    return lines


def _together_lines(n: Numbers) -> tuple[str, ...]:
    connections = _count(n.cross_church_connections, "connection", "connections")
    churches = _count(n.churches, "church", "churches")
    players = _count(n.players, "player", "players")
    # WRAP-031: no zero. Before any cross-church connection, only who took part.
    if n.cross_church_connections:
        lines = (f"{connections} across {churches}, among {players}.",)
    else:
        lines = (f"{churches} and {players} took part.",)
    if n.church_average is not None:
        lines += (
            f"{n.church}'s average: {_count(n.church_average, 'point', 'points')}.",
        )
    if n.church_played:
        met = (
            f" and met {_count(n.church_met, 'other church', 'other churches')}"
            if n.church_met
            else ""
        )
        lines += (f"{n.church_played} from {n.church} played{met}.",)
    return lines


def cards(first_name: str, n: Numbers) -> tuple[Card, ...]:
    """WRAP-010: six cards, in the order of 08 section 2.

    Card 1 greets the player by their own first name only (WRAP-032). Card 3's numbers come
    with `wrapped.collection`. Every card stays positive (WRAP-031): a zero gets a friendly line.
    """
    return (
        Card(
            "NextGen 2027 Wrapped",
            (f"Hi, {first_name}.", "Here's how your weekend at NextGen went."),
        ),
        Card("People you met", _people_lines(n)),  # WRAP-011
        Card("Your collection"),  # WRAP-012
        Card("Your journal", _journal_lines(n)),  # WRAP-013
        Card("Your play style", _style_lines(n)),  # WRAP-014, WRAP-015
        Card("Together we made", _together_lines(n)),  # WRAP-016, WRAP-030
    )
