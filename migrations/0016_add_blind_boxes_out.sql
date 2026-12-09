-- GameState.blind_boxes_out (05-data-model.md section 2, blind-box.close-redemption).

-- GAME-076, DEC-078: the server never counts stock. An admin presses Blind boxes ran out when
-- the booth is empty, and Back in stock undoes it. While it is 1, claims are refused (DATA-029).
-- redemption_closed_at (GAME-078) is already on this table, from migration 0003.
ALTER TABLE game_state ADD COLUMN blind_boxes_out INTEGER NOT NULL DEFAULT 0
    CHECK (blind_boxes_out IN (0, 1));
