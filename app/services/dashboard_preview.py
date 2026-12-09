"""Fake example data for the admin dashboard on a PR preview (ENG-113, AI-047, UI-060).

The other preview seeds leave the dashboard thin. This adds more waiting notes than the dashboard
lists, connections spread over time with one fast burst to spot (ARCH-062), and admin actions of
each kind in the log. Admin actions go through the real services, so each log row is real (ARCH-050).
It runs once: a restart adds nothing twice. Previews only, fake names only.
"""

import secrets
import sqlite3
from datetime import UTC, datetime, timedelta

from app.services import (
    booths,
    churches,
    connections,
    game_state,
    journal,
    players,
    points,
    sessions,
    staff,
)
from app.services.game_state import GameNotOn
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
OFF_USHER = "test-usher-off"
HIDDEN_CHURCH = "Example Church D"
# (title, days until it starts): None means no start time, with check-in opened by hand.
SESSIONS = (("Example Session 3", None), ("Example Session 4", 60))
# What an admin might type: check-in minutes have no default, each session gets its own (DEC-057).
EXAMPLE_CHECKIN_MINUTES = 30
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
    """Adds the dashboard examples and one of each status, after the other preview seeds.

    Returns what it added. Each part checks for itself, so a preview that already had the
    examples still gets the statuses on its next start.
    """
    admin = conn.execute(
        "SELECT id FROM staff_account WHERE role = 'admin' ORDER BY id LIMIT 1"
    ).fetchone()
    session = conn.execute(
        "SELECT id FROM session WHERE title = ?", (PREVIEW_ENDED_SESSION,)
    ).fetchone()
    if admin is None or session is None:
        return []
    done = conn.execute(
        "SELECT 1 FROM point_ledger WHERE reason_code = 'manual_award' AND note = ?",
        (AWARD_NOTE,),
    ).fetchone()
    added = [] if done else _examples(conn, config, admin, session)
    if _player(conn, "Player 8") is None:
        return added  # no preview PIN set, so there is nobody to act on
    return added + _statuses(conn, config, admin["id"])


def _examples(conn, config, admin, session) -> list[str]:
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


def _statuses(conn: sqlite3.Connection, config: dict, admin_id: int) -> list[str]:
    """One of each status an admin page can show, so every chip and tab has something (UI-060)."""
    added = []
    # Review's Hidden tab (SAFE-041): hide an approved example note.
    if not conn.execute(
        "SELECT 1 FROM takeaway WHERE review_status = 'hidden'"
    ).fetchone():
        note = conn.execute(
            "SELECT public_id FROM takeaway WHERE review_status = 'approved' ORDER BY id LIMIT 1"
        ).fetchone()
        if note:
            journal.review(
                conn,
                admin_id=admin_id,
                takeaway_public_id=note["public_id"],
                outcome="hide",
            )
            added.append("hidden note")

    # Players' Locked chip (SAFE-022), on Test Player 11 so Test Player 1 can still log in.
    # shortcut: a lock time 30 days ahead keeps the chip past the auto-unlock wait; a real lock
    # starts now. Reset PIN clears it, as for a real lock.
    locked = conn.execute(
        "UPDATE player SET failed_pin_attempts = ?, locked_at ="
        " strftime('%Y-%m-%dT%H:%M:%SZ', 'now', '+30 days')"
        " WHERE first_name = 'Test' AND last_name = 'Player 11' AND locked_at IS NULL",
        (config["auth"]["pin_max_attempts"],),
    ).rowcount
    if locked:
        added.append("locked player")

    # Staff's Off chip (ARCH-036): an usher account switched off. Nobody knows its password.
    if not conn.execute(
        "SELECT 1 FROM staff_account WHERE username = ?", (OFF_USHER,)
    ).fetchone():
        account = staff.add_account(
            conn, OFF_USHER, secrets.token_urlsafe(), "usher", admin_id
        )
        staff.set_active(conn, account, False, admin_id)
        added.append(OFF_USHER)

    # Churches' Hidden chip (SAFE-002): a church nobody joined, hidden from sign-up.
    if not conn.execute(
        "SELECT 1 FROM church WHERE name = ?", (HIDDEN_CHURCH,)
    ).fetchone():
        church = churches.add_church(conn, HIDDEN_CHURCH, admin_id)
        churches.set_hidden(conn, church, True, admin_id)
        added.append(HIDDEN_CHURCH)

    # Sessions: check-in opened by hand (GAME-027), and a start time far ahead, so check-in shows
    # when it opens on its own (GAME-021) and auto-pause never fires during a preview's life.
    for title, starts_in in SESSIONS:
        if conn.execute("SELECT 1 FROM session WHERE title = ?", (title,)).fetchone():
            continue
        starts_at = None
        if starts_in is not None:
            start = datetime.now(UTC) + timedelta(days=starts_in)
            starts_at = start.strftime(sessions.UTC_FORMAT)
        minutes = EXAMPLE_CHECKIN_MINUTES if starts_at else None
        sessions.add(conn, sessions.Details(title, starts_at, minutes), admin_id)
        if starts_at is None:
            public_id = conn.execute(
                "SELECT public_id FROM session WHERE title = ?", (title,)
            ).fetchone()["public_id"]
            sessions.open_checkin(conn, public_id, admin_id)
        added.append(title)

    # Hidden items' Turned in chip (GAME-043): Test Player 9 turns in the first example item.
    if not conn.execute(
        "SELECT 1 FROM hidden_item WHERE claimed_by IS NOT NULL"
    ).fetchone():
        item = conn.execute(
            "SELECT item_number FROM hidden_item ORDER BY item_number LIMIT 1"
        ).fetchone()
        player = conn.execute(
            "SELECT public_id FROM player WHERE first_name = 'Test' AND last_name = 'Player 9'"
        ).fetchone()
        if item and player:
            try:
                booths.claim_item(
                    conn,
                    item_text=str(item["item_number"]),
                    public_id=player["public_id"],
                    staff_id=admin_id,
                    config=config,
                )
                added.append("turned-in item")
            except GameNotOn:
                pass  # the game is paused or off: nothing can be turned in
    return added
