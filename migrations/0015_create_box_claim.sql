-- BoxClaim (05-data-model.md section 2, blind-box.handout).
-- Timestamps are UTC ISO 8601 text (DATA-004).

-- GAME-073: saved when an usher hands a player a sealed blind box at the game booth.
-- GAME-076, GAME-077: the server never counts stock, so nothing here is a "boxes left" number.
-- DATA-029: claim_number is capped by blind_box.max_per_player and the boxes earned. Both come
-- from game-config.yaml (AI-013), so the booth service checks them, not this table.
CREATE TABLE box_claim (
    id INTEGER PRIMARY KEY,
    player_id INTEGER NOT NULL REFERENCES player (id),
    claim_number INTEGER NOT NULL CHECK (claim_number >= 1),
    recorded_by INTEGER NOT NULL REFERENCES staff_account (id),
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    UNIQUE (player_id, claim_number)  -- DATA-026: no double claims, even when two ushers scan at once
) STRICT;
