"""Booths and hidden item numbers that admins enter before the event (GAME-110), and booth
visits an usher records by scanning My Code, worth points once per booth (GAME-041, DATA-024).

Hidden items: an usher records a turned-in item number for the first player only (GAME-043).
SAFE-010: only item numbers are saved, never where an item is hidden.

Booth questions: a booth can use a question set from booth_questions in game-config.yaml. The
usher picks one answer per question, and the visit, its points, and the answers save together
(GAME-046, DEC-082). SAFE-045: answers come only from each question's fixed list.
"""

import hmac
import re
import sqlite3
from dataclasses import dataclass

from app.auth import session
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
    question_set: str | None = None  # GAME-046: a key in booth_questions, or None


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
    rows = conn.execute(
        "SELECT id, name, question_set FROM booth ORDER BY name COLLATE NOCASE"
    )
    return [Booth(r["id"], r["name"], r["question_set"]) for r in rows]


def find_booth(conn: sqlite3.Connection, booth_id: int) -> Booth | None:
    row = conn.execute(
        "SELECT id, name, question_set FROM booth WHERE id = ?", (booth_id,)
    ).fetchone()
    return None if row is None else Booth(row["id"], row["name"], row["question_set"])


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
    answers: dict[str, str] | None = None,
) -> Visit:
    """Save that this player visited this booth, and give their points (GAME-041).

    At a booth with a question set, `answers` maps each question id to an answer from that
    question's list, and the visit, points, and answers save together (GAME-046, DEC-082).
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
        questions = questions_for(booth, config)
        # GAME-046: every question needs an answer from its list, or nothing saves.
        chosen = _checked_answers(questions, answers or {})
        visit_id = _insert_visit(conn, player["id"], booth.id, staff_id)
        for question_id, answer in chosen.items():
            conn.execute(
                "INSERT INTO booth_answer (booth_visit_id, question_id, answer, updated_by)"
                " VALUES (?, ?, ?, ?)",
                (visit_id, question_id, answer, staff_id),
            )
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


# Booth questions (GAME-046, DEC-082, SAFE-045)

# ENG-047, SAFE-045: an obviously fake set for tests and PR previews only. Real sets go in
# game-config.yaml after Jonathan checks them, and this one never reaches production.
EXAMPLE_SET = "example_set"
EXAMPLE_QUESTION_SETS = {
    EXAMPLE_SET: [
        {
            "id": "example_q1",
            "question": "Example question 1",
            "answers": ["Example answer A", "Example answer B", "Example answer C"],
        },
        {
            "id": "example_q2",
            "question": "Example question 2",
            "answers": ["Example answer A", "Example answer B"],
        },
    ]
}

# Not a game number: how long the answer form stays good after a scan. My Code changes every
# rotation_seconds, which is too short to pick answers, so the scan hands the form a signed
# ticket instead (ARCH-026). Long enough for a slow phone, short enough to go stale.
TICKET_SECONDS = 600
_TICKET_PURPOSE = "booth_answers"
SET_KEY = re.compile(r"^[a-z0-9_]{1,64}$")

MISSING_ANSWER = (400, "BAD_INPUT", "Pick an answer for every question.")
BAD_TICKET = (410, "CODE_EXPIRED", "That took too long. Scan their code again.")
UNKNOWN_SET = (400, "BAD_INPUT", "Please pick a question set from the list.")
SET_LOCKED = (
    409,
    "ALREADY_DONE",
    "This booth already has visits, so its questions can't change.",
)
ANSWER_NOT_FOUND = (
    404,
    "NOT_FOUND",
    "We couldn't find that answer. Please reload the page.",
)


class QuestionSetError(ValueError):
    pass


@dataclass(frozen=True)
class Question:
    id: str
    question: str
    answers: tuple[str, ...]


@dataclass(frozen=True)
class BoothAnswer:
    id: int
    booth_name: str
    question_id: str
    question: str  # the question text, or its id if the set has since left the config
    answer: str
    choices: tuple[str, ...]  # that question's list, for the admin fix


def check_question_sets(sets: object) -> None:
    """Refuse a booth_questions block with the wrong shape at startup (GAME-046, SAFE-045)."""
    if not isinstance(sets, dict):
        raise QuestionSetError(
            "booth_questions must be a map of set keys to question lists"
        )
    for key, questions in sets.items():
        if not isinstance(key, str) or not SET_KEY.match(key):
            raise QuestionSetError(
                f"Set key {key!r} must be lowercase letters, digits, or _"
            )
        if not isinstance(questions, list) or not questions:
            raise QuestionSetError(f"Set {key} needs at least one question")
        ids = set()
        for q in questions:
            qid = q.get("id") if isinstance(q, dict) else None
            if not isinstance(qid, str) or not SET_KEY.match(qid) or qid in ids:
                raise QuestionSetError(f"Set {key} needs a unique id on every question")
            ids.add(qid)
            if not isinstance(q.get("question"), str) or not q["question"].strip():
                raise QuestionSetError(f"Question {qid} in {key} needs its text")
            answers = q.get("answers")
            # SAFE-045: a fixed list, never free text.
            if (
                not isinstance(answers, list)
                or len(answers) < 2
                or len(set(answers)) != len(answers)
                or not all(isinstance(a, str) and a.strip() for a in answers)
            ):
                raise QuestionSetError(
                    f"Question {qid} in {key} needs a list of at least 2 different answers"
                )


def question_sets(config: dict) -> dict:
    return config.get("booth_questions") or {}


def use_example_sets(config: dict) -> None:
    """On a PR preview with no real sets, offer the fake one so it can be tested (ENG-113)."""
    if not question_sets(config):
        config["booth_questions"] = EXAMPLE_QUESTION_SETS


def questions_in(config: dict, key: str | None) -> list[Question]:
    return [
        Question(q["id"], q["question"], tuple(q["answers"]))
        for q in question_sets(config).get(key or "", [])
    ]


def questions_for(booth: Booth, config: dict) -> list[Question]:
    return questions_in(config, booth.question_set)


def _checked_answers(
    questions: list[Question], answers: dict[str, str]
) -> dict[str, str]:
    chosen = {}
    for q in questions:
        answer = answers.get(q.id, "")
        # SAFE-045, GAME-046: the server accepts only an answer from that question's list.
        if answer not in q.answers:
            raise BoothRefused(*MISSING_ANSWER)
        chosen[q.id] = answer
    return chosen


def booths_with_visits(conn: sqlite3.Connection) -> set[int]:
    return {
        r["booth_id"] for r in conn.execute("SELECT DISTINCT booth_id FROM booth_visit")
    }


def set_question_set(
    conn: sqlite3.Connection, booth_id: int, key: str, admin_id: int, config: dict
) -> bool:
    """An admin picks a booth's question set, or none (GAME-046, GAME-110). Audited (ARCH-050).

    Locked once the booth has visits: saved answers keep only their question id, so a new
    set would leave them without their question. Returns whether anything changed.
    """
    key = key.strip() or None
    if key is not None and key not in question_sets(config):
        raise BoothRefused(*UNKNOWN_SET)

    def change():
        booth = find_booth(conn, booth_id)
        if booth is None:
            raise BoothRefused(*BOOTH_NOT_FOUND)
        if booth.question_set == key:
            return False
        if booth_id in booths_with_visits(conn):
            raise BoothRefused(*SET_LOCKED)
        conn.execute("UPDATE booth SET question_set = ? WHERE id = ?", (key, booth_id))
        _audit(conn, admin_id, "booth_question_set", "booth", booth_id)
        return True

    return _write(conn, change)


def make_ticket(booth_id: int, public_id: str, now: float) -> str:
    """A signed note that this player was scanned at this booth (ARCH-026)."""
    body = f"{booth_id}.{public_id}.{int(now)}"
    return f"{body}.{session.sign(_TICKET_PURPOSE, body)}"


def read_ticket(ticket: str, booth_id: int, now: float) -> str:
    """The public id the ticket was made for, if it is genuine, for this booth, and fresh."""
    parts = ticket.split(".")
    if len(parts) != 4 or not parts[2].isdecimal():
        raise BoothRefused(*BAD_TICKET)
    body = ".".join(parts[:3])
    if not hmac.compare_digest(parts[3], session.sign(_TICKET_PURPOSE, body)):
        raise BoothRefused(*BAD_TICKET)
    if parts[0] != str(booth_id) or not 0 <= now - int(parts[2]) <= TICKET_SECONDS:
        raise BoothRefused(*BAD_TICKET)
    return parts[1]


def check_visit(conn: sqlite3.Connection, *, booth_id: int, public_id: str) -> Booth:
    """Before showing the answer form, refuse what Save would refuse. Saves nothing."""
    require_game_on(conn)
    booth = find_booth(conn, booth_id)
    if booth is None:
        raise BoothRefused(*BOOTH_NOT_FOUND)
    player = conn.execute(
        "SELECT id FROM player WHERE public_id = ?", (public_id,)
    ).fetchone()
    if player is None:
        raise BoothRefused(*PLAYER_NOT_FOUND)
    if conn.execute(
        "SELECT 1 FROM booth_visit WHERE player_id = ? AND booth_id = ?",
        (player["id"], booth_id),
    ).fetchone():
        raise BoothRefused(*ALREADY_VISITED)  # DATA-024
    return booth


def player_answers(
    conn: sqlite3.Connection, public_id: str, config: dict
) -> list[BoothAnswer]:
    """This player's booth answers, for their own Quests page and for admins (GAME-046)."""
    rows = conn.execute(
        "SELECT a.id, a.question_id, a.answer, b.name AS booth_name, b.question_set"
        " FROM booth_answer a"
        " JOIN booth_visit v ON v.id = a.booth_visit_id"
        " JOIN booth b ON b.id = v.booth_id"
        " JOIN player p ON p.id = v.player_id"
        " WHERE p.public_id = ? ORDER BY b.name COLLATE NOCASE, a.id",
        (public_id,),
    )
    found = []
    for r in rows:
        by_id = {q.id: q for q in questions_in(config, r["question_set"])}
        q = by_id.get(r["question_id"])
        found.append(
            BoothAnswer(
                id=r["id"],
                booth_name=r["booth_name"],
                question_id=r["question_id"],
                question=q.question if q else r["question_id"],
                answer=r["answer"],
                choices=q.answers if q else (),
            )
        )
    return found


def fix_answer(
    conn: sqlite3.Connection,
    *,
    public_id: str,
    answer_id: int,
    answer: str,
    admin_id: int,
    config: dict,
) -> bool:
    """An admin fixes a wrong booth answer, from that question's list (GAME-046, ARCH-050).

    Returns whether anything changed. Ushers can't do this: they can't change an answer
    after Save (GAME-112).
    """

    def change():
        current = next(
            (a for a in player_answers(conn, public_id, config) if a.id == answer_id),
            None,
        )
        if current is None:
            raise BoothRefused(*ANSWER_NOT_FOUND)
        if answer not in current.choices:
            raise BoothRefused(*MISSING_ANSWER)  # SAFE-045: only from the list
        if answer == current.answer:
            return False
        conn.execute(
            "UPDATE booth_answer SET answer = ?, updated_by = ?,"
            " updated_at = strftime('%Y-%m-%dT%H:%M:%SZ', 'now') WHERE id = ?",
            (answer, admin_id, answer_id),
        )
        _audit(conn, admin_id, "booth_answer_fix", "booth_answer", answer_id)
        return True

    return _write(conn, change)
