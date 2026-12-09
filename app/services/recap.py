"""The conference recap on the main screen (WRAP-020, WRAP-021, WRAP-022, UI-044).

Totals only. Nothing here reads or returns a player's name, so no page can show one (WRAP-022).
"""

import sqlite3
from dataclasses import dataclass

from app.services import churches

# GAME-019: the icebreaker category whose answers are verses (WRAP-012).
VERSE = "verse"


@dataclass(frozen=True)
class Recap:
    connections: int
    church_pairs: int  # WRAP-021
    takeaways_shared: int  # approved shared notes only (SAFE-018)
    top_verse: str | None  # WRAP-012: None until someone collects a verse


def top_verse(conn: sqlite3.Connection, typed_by: int | None = None) -> str | None:
    """The verse answer collected most, a tie going to the one collected first (WRAP-012).

    Answers are saved only in the exact "Book chapter:verse" form, so equal text is the same verse.
    With `typed_by`, only that player's own answers count, as Wrapped card 3 needs (SAFE-006).
    """
    mine = " AND a.typed_by_player_id = :me" if typed_by is not None else ""
    row = conn.execute(
        "SELECT a.answer_text FROM icebreaker_answer AS a"
        " JOIN connection AS c ON c.id = a.connection_id"
        f" WHERE c.question_category = :verse{mine}"
        " GROUP BY a.answer_text"
        " ORDER BY count(*) DESC, min(a.created_at), min(a.id) LIMIT 1",
        {"verse": VERSE, "me": typed_by},
    ).fetchone()
    return row["answer_text"] if row else None


def church_pairs(conn: sqlite3.Connection) -> int:
    """Different church pairs with at least one connection between them (WRAP-021).

    A-B and B-A are one pair, and two people from the same church make no pair.
    """
    return conn.execute(
        "SELECT count(*) FROM (SELECT DISTINCT"
        " min(lo.church_id, hi.church_id), max(lo.church_id, hi.church_id)"
        " FROM connection AS c"
        " JOIN player AS lo ON lo.id = c.player_low_id"
        " JOIN player AS hi ON hi.id = c.player_high_id"
        " WHERE lo.church_id <> hi.church_id)"
    ).fetchone()[0]


def totals(conn: sqlite3.Connection) -> Recap:
    """WRAP-020: total connections, churches connected, takeaways shared, most collected verse."""
    connections = conn.execute("SELECT count(*) FROM connection").fetchone()[0]
    # SAFE-018: a note counts only once an admin approved it, so a rejected one never adds up.
    shared = conn.execute(
        "SELECT count(*) FROM takeaway"
        " WHERE visibility <> 'private' AND review_status = 'approved'"
    ).fetchone()[0]
    return Recap(connections, church_pairs(conn), shared, top_verse(conn))


# ENG-113, AI-047: fake players with verse answers, so a PR preview's recap has a top verse.
# They have no PIN (nobody can log in as them) and earn no points, so no board shows them.
PREVIEW_PLAYERS = (
    ("Recap 1", churches.EXAMPLE_CHURCHES[0]),
    ("Recap 2", churches.EXAMPLE_CHURCHES[1]),
    ("Recap 3", churches.EXAMPLE_CHURCHES[2]),
)
# (player, player, the verse each typed for the other). "John 3:16" comes up most.
PREVIEW_VERSES = (
    (0, 1, "John 3:16", "John 3:16"),
    (0, 2, "John 3:16", "Psalms 23:1"),
)


def seed_preview(conn: sqlite3.Connection) -> int:
    """Adds the fake recap players and their verse connections once. Returns connections added."""
    ids = []
    for last_name, church in PREVIEW_PLAYERS:
        public_id = f"preview-{last_name.lower().replace(' ', '-')}"
        conn.execute(
            "INSERT OR IGNORE INTO player"
            " (public_id, first_name, last_name, church_id, is_under_18, pin_hash)"
            " SELECT ?, 'Test', ?, id, 0, 'not-a-real-hash' FROM church WHERE name = ?",
            (public_id, last_name, church),
        )
        row = conn.execute(
            "SELECT id FROM player WHERE public_id = ?", (public_id,)
        ).fetchone()
        if row is None:
            return 0  # the example churches are missing
        ids.append(row["id"])
    added = 0
    for a, b, a_typed, b_typed in PREVIEW_VERSES:
        low, high = sorted((ids[a], ids[b]))
        if conn.execute(
            "SELECT 1 FROM connection WHERE player_low_id = ? AND player_high_id = ?",
            (low, high),
        ).fetchone():
            continue
        connection_id = conn.execute(
            "INSERT INTO connection"
            " (player_low_id, player_high_id, scanner_id, question_category, is_same_church)"
            " VALUES (?, ?, ?, ?, 0)",
            (low, high, ids[a], VERSE),
        ).lastrowid
        # GAME-015: each person types the other person's answer.
        for typed_by, about, text in (
            (ids[a], ids[b], a_typed),
            (ids[b], ids[a], b_typed),
        ):
            conn.execute(
                "INSERT INTO icebreaker_answer"
                " (connection_id, about_player_id, typed_by_player_id, answer_text)"
                " VALUES (?, ?, ?, ?)",
                (connection_id, about, typed_by, text),
            )
        added += 1
    return added
