-- DATA-034, ARCH-070: a player's score is read on every request. With amount in the index, SQLite
-- adds up that player's own entries without reading the whole table.
CREATE INDEX point_ledger_player ON point_ledger (player_id, amount);
