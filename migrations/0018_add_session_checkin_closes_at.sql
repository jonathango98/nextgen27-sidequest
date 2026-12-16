-- Session.checkin_closes_at (05-data-model.md section 2, checkin.hall).

-- GAME-024, GAME-028, DEC-070, DEC-088: the time check-in closes, typed by an admin when making
-- the session's hall check-in link, saved in UTC (DATA-004). Null until a link is made. Once set,
-- check-in closes then instead of at the start time, and the hall page counts down to it.
ALTER TABLE session ADD COLUMN checkin_closes_at TEXT;
