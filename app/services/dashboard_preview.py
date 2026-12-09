"""Fake example data for the admin dashboard on a PR preview (ENG-113, AI-047, UI-060).

The other preview seeds leave the dashboard thin. This adds more waiting notes than the dashboard
lists, connections spread over time with one fast burst to spot (ARCH-062), and admin actions of
each kind in the log. Admin actions go through the real services, so each log row is real (ARCH-050).
It runs once: a restart adds nothing twice. Previews only, fake names only.
"""

import sqlite3

from app.services import churches, connections, game_state, journal, players, points
from app.services.sessions import PREVIEW_ENDED_SESSION

EXTRA_PLAYERS = (
    (("Test", "Player 8"), churches.EXAMPLE_CHURCHES[2]),
    (("Test", "Player 9"), churches.EXAMPLE_CHURCHES[1]),
    (("Test", "Player 10"), churches.EXAMPLE_CHURCHES[2]),
    (("Test", "Player 11"), churches.EXAMPLE_CHURCHES[0]),
)
# Shared notes waiting for review. The first is approved and the last rejected below, so the
# log shows both and more notes still wait than the dashboard lists (SAFE-007).
NOTES = (
    (
        "Player 8",
        "Example takeaway: I want to stop waiting until I feel ready and just start serving.",
    ),
    (
        "Player 9",
        "Example takeaway: small groups reminded me I am not the only one who struggles.",
    ),
    (
        "Player 10",
        "Example takeaway: asking my youth group to pray together every week, not only at camp.",
    ),
    ("Player 11", "Example takeaway: this is an off-topic test note."),
)
AWARD_NOTE = "Example: helped carry booth tables"
REVOKE_NOTE = "Example: double scan at a booth"
# Test Player 8 meets many people in a few minutes, Test Player 9 a few over hours (ARCH-062).
BURST = (
    "Player 8",
    ("Player 1", "Player 2", "Player 3", "Player 4", "Player 5", "Player 6"),
    1,
)
SPREAD = ("Player 9", ("Player 1", "Player 3", "Player 10"), 75)


def _player(conn: sqlite3.Connection, last: str) -> int | None:
    row = conn.execute(
        "SELECT id FROM player WHERE first_name = 'Test' AND last_name = ?", (last,)
    ).fetchone()
    return row["id"] if row else None


def _connect_over_time(conn: sqlite3.Connection, plan: tuple) -> None:
    scanner, others, minutes_apart = plan
    scanner_id = _player(conn, scanner)
    for step, other in enumerate(others):
        other_id = _player(conn, other)
        if scanner_id is None or other_id is None:
            continue
        try:
            row_id = connections._save(conn, scanner_id, other_id, "food")
        except connections.ScanRefused:
            continue  # already met
        minutes_ago = (len(others) - step) * minutes_apart
        conn.execute(
            "UPDATE connection SET created_at ="
            " strftime('%Y-%m-%dT%H:%M:%SZ', 'now', ?) WHERE id = ?",
            (f"-{minutes_ago} minutes", row_id),
        )


def seed_preview(conn: sqlite3.Connection, config: dict) -> list[str]:
    """Adds the dashboard examples once, after the other preview seeds. Returns what it added."""
    admin = conn.execute(
        "SELECT id FROM staff_account WHERE role = 'admin' ORDER BY id LIMIT 1"
    ).fetchone()
    session = conn.execute(
        "SELECT id FROM session WHERE title = ?", (PREVIEW_ENDED_SESSION,)
    ).fetchone()
    done = conn.execute(
        "SELECT 1 FROM point_ledger WHERE reason_code = 'manual_award' AND note = ?",
        (AWARD_NOTE,),
    ).fetchone()
    if admin is None or session is None or done:
        return []
    added = []
    for name, church in EXTRA_PLAYERS:
        added += players.seed_preview_player(conn, config, name, church)
    if _player(conn, "Player 8") is None:
        return added  # no preview PIN set, so there is nobody to act on

    _connect_over_time(conn, BURST)
    _connect_over_time(conn, SPREAD)

    waiting = []
    for last, text in NOTES:
        player_id = _player(conn, last)
        if (
            player_id is None
            or conn.execute(
                "SELECT 1 FROM takeaway WHERE player_id = ? AND session_id = ?",
                (player_id, session["id"]),
            ).fetchone()
        ):
            continue
        conn.execute(
            "INSERT INTO takeaway (player_id, session_id, text, visibility, review_status)"
            " VALUES (?, ?, ?, 'shared_named', 'pending')",
            (player_id, session["id"], text),
        )
        waiting.append(
            conn.execute(
                "SELECT public_id FROM takeaway WHERE player_id = ? AND session_id = ?",
                (player_id, session["id"]),
            ).fetchone()["public_id"]
        )
    if waiting:
        journal.review(
            conn, admin_id=admin["id"], takeaway_public_id=waiting[0], outcome="approve"
        )
        journal.review(
            conn, admin_id=admin["id"], takeaway_public_id=waiting[-1], outcome="reject"
        )

    points.manual(
        conn,
        player_id=_player(conn, "Player 9"),
        amount=5,
        note=AWARD_NOTE,
        admin_id=admin["id"],
    )
    points.manual(
        conn,
        player_id=_player(conn, "Player 8"),
        amount=-1,
        note=REVOKE_NOTE,
        admin_id=admin["id"],
    )

    # Pause and start again, only if the game is on, so a preview left off stays off.
    if game_state.current_state(conn) == "on":
        states = config["game"]["states"]
        game_state.change(conn, "paused", admin["id"], states)
        game_state.change(conn, "on", admin["id"], states)

    church_c = conn.execute(
        "SELECT id FROM church WHERE name = ?", (churches.EXAMPLE_CHURCHES[2],)
    ).fetchone()
    if church_c:
        churches.set_hidden(conn, church_c["id"], True, admin["id"])
        churches.set_hidden(conn, church_c["id"], False, admin["id"])
    return added + ["dashboard examples"]
