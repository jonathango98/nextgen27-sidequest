-- Booth.question_set and BoothAnswer (05-data-model.md section 2, explore.booth-answers).
-- Timestamps are UTC ISO 8601 text (DATA-004).

-- GAME-046, DEC-082: a key in booth_questions in game-config.yaml, or empty for no questions.
-- The keys live in config (AI-013), so the booths service checks them, not this table.
ALTER TABLE booth ADD COLUMN question_set TEXT
    CHECK (question_set IS NULL OR (length(question_set) BETWEEN 1 AND 64
        AND question_set NOT GLOB '*[^a-z0-9_]*'));

-- GAME-046: one row per question, saved with the visit and its GAME-041 points.
-- SAFE-045: answer is the answer text as it was in that question's fixed list, never free text.
-- updated_by is the usher who recorded it, or the admin who fixed it (ARCH-050).
CREATE TABLE booth_answer (
    id INTEGER PRIMARY KEY,
    booth_visit_id INTEGER NOT NULL REFERENCES booth_visit (id),
    question_id TEXT NOT NULL CHECK (length(question_id) BETWEEN 1 AND 64),
    answer TEXT NOT NULL CHECK (length(trim(answer)) > 0),
    updated_by INTEGER NOT NULL REFERENCES staff_account (id),
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    UNIQUE (booth_visit_id, question_id)  -- DATA-033: one answer per question per visit
) STRICT;
