-- Booth, BoothVisit, HiddenItem (05-data-model.md section 2, explore.booths).
-- Timestamps are UTC ISO 8601 text (DATA-004).

-- GAME-041, GAME-110: an admin enters the booth list before the event. Names ignore case, so
-- "Example Booth A" and "example booth a" can't both exist. Not a game number: 80 characters
-- fits any booth name. question_set (GAME-046) comes with explore.booth-answers.
CREATE TABLE booth (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL UNIQUE COLLATE NOCASE CHECK (length(trim(name)) BETWEEN 1 AND 80),
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
) STRICT;

-- GAME-041: an usher scans the player's My Code at the booth. The GAME-041 points are given
-- when this row is saved, in the same transaction.
CREATE TABLE booth_visit (
    id INTEGER PRIMARY KEY,
    player_id INTEGER NOT NULL REFERENCES player (id),
    booth_id INTEGER NOT NULL REFERENCES booth (id),
    recorded_by INTEGER NOT NULL REFERENCES staff_account (id),
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    UNIQUE (player_id, booth_id)  -- DATA-024: once per booth, even when two ushers scan at once
) STRICT;

-- GAME-043: numbered items hidden around the conference. SAFE-010: there is no location
-- field, ever. Where an item is hidden lives only with the real event data (OPS-040).
CREATE TABLE hidden_item (
    id INTEGER PRIMARY KEY,
    item_number INTEGER NOT NULL UNIQUE CHECK (item_number > 0),  -- DATA-025
    -- Empty until a player turns the item in (explore.items). All three are set together.
    claimed_by INTEGER REFERENCES player (id),
    claimed_at TEXT,
    recorded_by INTEGER REFERENCES staff_account (id),
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    CHECK ((claimed_by IS NULL) = (claimed_at IS NULL)),
    CHECK ((claimed_by IS NULL) = (recorded_by IS NULL))
) STRICT;

-- DATA-025: once claimed, an item never changes, so it is claimed once in total (GAME-043).
CREATE TRIGGER hidden_item_claimed_once
BEFORE UPDATE ON hidden_item
WHEN OLD.claimed_by IS NOT NULL
BEGIN
    SELECT RAISE(ABORT, 'hidden item already claimed');
END;
