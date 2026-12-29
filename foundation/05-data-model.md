# 05 Data Model

- Status: PROPOSED (developers confirm at kickoff; constraints marked LOCKED are required whatever the final schema looks like)
- Owner: Jonathan (@jonathango98)
- Version: 1.13.0
- Last updated: 2026-12-28

> Protected file. Changes go in a PR that Jonathan approves (ENG-080).

This file lists the tables, their fields, and the database constraints that enforce game rules. The database is SQLite (ARCH-001). Table and field names are PROPOSED. Any schema change needs an issue and safety review when it touches player data (SAFE-016). Stop and ask before changing the schema (AI-050).

## 1. Rules for the whole schema

- **DATA-001** [LOCKED] Rules that can be enforced by the database are enforced by the database (unique constraints, foreign keys, checks), not only by code. If two phones send the same scan at the same moment, the database refuses the second one.
- **DATA-002** [LOCKED] No table has a column for email or phone number (SAFE-003).
- **DATA-003** [PROPOSED] Every table has an integer primary key `id` for internal use. Anything shown in a QR code or URL uses a separate random `public_id` (ARCH-020).
- **DATA-004** [LOCKED] All timestamps are stored in UTC (ARCH-015).
- **DATA-005** [LOCKED] Foreign keys are switched on in SQLite for every connection.

## 2. Entities

### Church

| Field | Type | Notes |
|---|---|---|
| `id` | integer | Primary key |
| `name` | text | Unique. Loaded by an admin before the event (SAFE-002) |
| `region` | text, nullable | Unused. Regions were dropped (DATA-010) |
| `is_hidden` | boolean | An admin hid it from the sign-up list (GAME-110). Nothing is deleted: its players keep their church, points, and login |

### Player

| Field | Type | Notes |
|---|---|---|
| `id` | integer | Primary key |
| `public_id` | text | Unique, random (ARCH-020) |
| `first_name` | text | Shown to other players |
| `last_name` | text | Admins and ushers only. Leaderboards show the last initial (SAFE-004, GAME-088) |
| `church_id` | integer | Foreign key to Church |
| `is_under_18` | boolean | Admins only (SAFE-020) |
| `pin_hash` | text | Slow hash only (SAFE-021, ARCH-030) |
| `failed_pin_attempts` | integer | Reset to 0 after a correct PIN |
| `locked_at` | timestamp, nullable | Set after 5 wrong tries (SAFE-022) |
| `created_at` | timestamp | Sign-up time |

- **DATA-011** [LOCKED] Player has no other personal fields. Adding one needs a Foundation Change Request (SAFE-002).
- **DATA-012** [PROPOSED] Players cannot change their own church after sign-up. Only an admin can fix a wrong church, and that writes an audit row.
- **DATA-016** [LOCKED] Player: `UNIQUE (church_id, first_name COLLATE NOCASE, last_name COLLATE NOCASE)`. Names have spaces trimmed from both ends before saving. One full name per church (ARCH-033, DEC-033).

### StaffAccount (ushers and admins)

| Field | Type | Notes |
|---|---|---|
| `id` | integer | Primary key |
| `username` | text | Unique. Not a real name in seed data |
| `password_hash` | text | Slow hash (ARCH-036) |
| `role` | text | `usher` or `admin` |
| `is_active` | boolean | Admins switch accounts off after the event |

### GameState

| Field | Type | Notes |
|---|---|---|
| `id` | integer | Always 1. Exactly one row |
| `state` | text | `on`, `paused`, or `off` (GAME-100) |
| `wrapped_unlocked` | boolean | WRAP-002 |
| `redemption_closed_at` | timestamp, nullable | Set when an admin closes blind box redemption on Sunday (GAME-078) |
| `blind_boxes_out` | boolean, default false | True while an admin has marked the blind boxes ran out (GAME-076) |
| `screen_off_view` | text | `offline` or `recap`: what the main screen shows while the game is off (UI-044). Starts as `offline` |
| `updated_at`, `updated_by` | timestamp, staff ID | Every change is also audited |

- **DATA-013** [LOCKED] GameState has exactly one row. A check constraint keeps `state` to the three allowed values.

### Session (a talk or workshop in the program)

| Field | Type | Notes |
|---|---|---|
| `id` | integer | Primary key |
| `public_id` | text | Unique, used in the check-in QR (ARCH-020) |
| `title` | text | Entered by an admin |
| `ended_at` | timestamp, nullable | Set by "End session" (GAME-026). Takeaways open then |
| `checkin_closed_at` | timestamp, nullable | Set when an admin closes check-in or ends the session (GAME-024, GAME-026) |
| `checkin_opened_at` | timestamp, nullable | Set when an admin presses "Open check-in" on a session with no start time (GAME-027) |
| `starts_at` | timestamp, nullable | Entered by an admin. Check-in closes then, unless the hall check-in link set a close time, and the server pauses the game then (GAME-024, GAME-107, DEC-088). Admin only |
| `checkin_open_minutes` | integer, nullable | Entered by an admin with the start time: check-in opens this many minutes before it (GAME-021). Required when `starts_at` is set |
| `checkin_closes_at` | timestamp, nullable | Entered by an admin when making the hall check-in link. Check-in closes then, and the hall screen counts down to it (GAME-024, GAME-028, DEC-088). No later than `starts_at`. Admin only, except the hall countdown (DATA-014) |
| `auto_pause_done_at` | timestamp, nullable | Set when the server handles the start time, whether or not it paused the game, so auto-pause happens once (GAME-107). A start time already past when saved counts as handled. Moving the start time later clears it |

- **DATA-014** [LOCKED] The Session table holds no room names or places (SAFE-037). It holds a title, an optional start time, and how many minutes before the start check-in opens (GAME-021, GAME-107, DEC-051, DEC-057). Start times are seen only by admins, never by players. The one exception: while check-in is open, the hall screen counts down to the close time an admin entered on the hall check-in link (GAME-028, DEC-088, was the start time).

### Connection

| Field | Type | Notes |
|---|---|---|
| `id` | integer | Primary key |
| `player_low_id` | integer | The smaller of the two player IDs |
| `player_high_id` | integer | The larger of the two player IDs |
| `scanner_id` | integer | Who scanned |
| `question_category` | text | Icebreaker question shown to both, as a key from `icebreaker.categories` (GAME-019), for example `verse` |
| `is_same_church` | boolean | Decides 2 or 10 points |
| `created_at` | timestamp | |

### IcebreakerAnswer

| Field | Type | Notes |
|---|---|---|
| `id` | integer | Primary key |
| `connection_id` | integer | Foreign key |
| `about_player_id` | integer | Whose answer this is |
| `typed_by_player_id` | integer | Who typed it: the other person in the pair (GAME-015) |
| `answer_text` | text | Visible to the two people only (SAFE-006). A verse is always saved as full book name, a space, then chapter:verse, for example "John 3:16", so Wrapped can match it exactly (WRAP-012) |
| `created_at` | timestamp | When it was saved. Connection points are given then (GAME-016) |

### ChurchMet (for the new church bonus)

| Field | Type | Notes |
|---|---|---|
| `player_id` | integer | The player who got the bonus |
| `church_id` | integer | The church that was new to them |
| `connection_id` | integer | The connection whose typed answer earned it (GAME-011, GAME-016) |

### CheckIn

| Field | Type | Notes |
|---|---|---|
| `id` | integer | Primary key |
| `player_id`, `session_id` | integer | |
| `scan_order` | integer | 1 for the first saved check-in in that session (GAME-025) |
| `created_at` | timestamp | |

### Takeaway

| Field | Type | Notes |
|---|---|---|
| `id` | integer | Primary key |
| `public_id` | text | Unique, random. Used in the review and visibility URLs (DATA-003, DEC-076) |
| `player_id`, `session_id` | integer | |
| `text` | text | At least 15 words (GAME-030) |
| `visibility` | text | `private`, `shared_named`, or `shared_anonymous` (GAME-031) |
| `review_status` | text | `not_needed` (private), `pending`, `approved`, `rejected`, `hidden`. A shared post is never `not_needed`. A private post is `not_needed`, or keeps `rejected` or `hidden` so it can't be shared again (DEC-076) |
| `reviewed_by`, `reviewed_at` | staff ID, timestamp | Nullable |

### Booth, BoothVisit, BoothAnswer, PhotoboothVisit, HiddenItem

| Table | Key fields | Notes |
|---|---|---|
| Booth | `id`, `name`, `question_set` | Entered by an admin. `question_set` is a key in `booth_questions` in `game-config.yaml`, or empty for no questions (GAME-046) |
| BoothVisit | `player_id`, `booth_id`, `recorded_by`, `created_at` | |
| BoothAnswer | `booth_visit_id`, `question_id`, `answer`, `updated_by`, `updated_at` | One row per question, saved with the visit. `answer` is the answer text as it was in the list. `updated_by` is the usher, or the admin who fixed it (GAME-046) |
| PhotoboothVisit | `player_id`, `event_day`, `recorded_by`, `ticket_id`, `created_at` | `event_day` is the date in the venue timezone (GAME-042). `recorded_by` is the usher, or empty for a kiosk visit. `ticket_id` is set only for a kiosk visit (DEC-079) |
| HiddenItem | `id`, `item_number`, `claimed_by`, `claimed_at`, `recorded_by` | No location field, ever (SAFE-010) |

### BoxClaim

| Field | Type | Notes |
|---|---|---|
| `id` | integer | Primary key |
| `player_id` | integer | |
| `claim_number` | integer | 1, 2, or 3 for that player |
| `recorded_by` | staff ID | The usher who handed over the blind box |
| `created_at` | timestamp | |

### PointLedger

| Field | Type | Notes |
|---|---|---|
| `id` | integer | Primary key |
| `player_id` | integer | |
| `amount` | integer | Positive for awards, negative for admin revocations |
| `reason_code` | text | For example `connect_other_church`, `checkin`, `manual_award`, `manual_revoke`, `manual_undo` |
| `source_type`, `source_id` | text, integer | The record that earned it, for example `connection`, 42. An undo points to the entry it undoes, `point_ledger` (DEC-085) |
| `note` | text, nullable | Required for manual awards and revocations (GAME-111) |
| `created_by` | staff ID, nullable | Null when the system awarded it |
| `created_at` | timestamp | |

### AuditLog

| Field | Type | Notes |
|---|---|---|
| `id` | integer | Primary key |
| `actor_type`, `actor_id` | text, integer | `system`, `player`, `usher`, `admin`, `screen` |
| `action` | text | For example `pause`, `review_approve`, `pin_reset` |
| `target_type`, `target_id` | text, integer | |
| `reason` | text, nullable | |
| `created_at` | timestamp | |

- **DATA-015** [LOCKED] AuditLog rows are never updated or deleted by the app, only by the retention cleanup (SAFE-014).

## 3. Constraints that enforce game rules

| Rule | Constraint | Enforces |
|---|---|---|
| **DATA-020** [LOCKED] | Connection: `UNIQUE (player_low_id, player_high_id)` and `CHECK (player_low_id < player_high_id)` | Each pair once, no self-connection (GAME-013, GAME-014) |
| **DATA-021** [LOCKED] | ChurchMet: `UNIQUE (player_id, church_id)` | New church bonus once per church per player (GAME-011) |
| **DATA-022** [LOCKED] | CheckIn: `UNIQUE (player_id, session_id)` and `UNIQUE (session_id, scan_order)` | Once per session, and a clean scan order (GAME-023, GAME-025) |
| **DATA-023** [REMOVED] | Was: Takeaway: `UNIQUE (player_id, session_id)` | A player can write many takeaways per session now. Points stay once per session through DATA-027 (GAME-030, DEC-072) |
| **DATA-024** [LOCKED] | BoothVisit: `UNIQUE (player_id, booth_id)` | Once per booth (GAME-041) |
| **DATA-025** [LOCKED] | HiddenItem: `UNIQUE (item_number)`, and `claimed_by` can be set only once | Each item claimed once in total (GAME-043) |
| **DATA-026** [LOCKED] | BoxClaim: `UNIQUE (player_id, claim_number)` | No double claims (GAME-074) |
| **DATA-027** [LOCKED] | PointLedger: `UNIQUE (player_id, reason_code, source_type, source_id)` for system awards | The same record never pays twice |
| **DATA-033** [PROPOSED] | BoothAnswer: `UNIQUE (booth_visit_id, question_id)` | One answer per question per visit (GAME-046) |
| **DATA-032** [PROPOSED] | IcebreakerAnswer: `UNIQUE (connection_id, typed_by_player_id)` | One answer per person per connection, so points pay once (GAME-015, GAME-016, DEC-053) |

Rules that a unique constraint cannot express are checked by the points service inside the same transaction (ARCH-040):

- **DATA-028** [LOCKED] Photobooth cap: count that player's PhotoboothVisit rows for that `event_day` before inserting (GAME-042). `ticket_id` is unique when set, so one kiosk ticket pays once (DEC-079).
- **DATA-029** [LOCKED] Blind box cap: `claim_number` must be at most `blind_box.max_per_player` and at most the blind boxes earned. Stock is not counted. A claim is refused while `game_state.blind_boxes_out` is true (GAME-071, GAME-074, GAME-076, DEC-078).

## 4. Score

- **DATA-030** [LOCKED] A player's score is the sum of `amount` in PointLedger for that player. Nothing else stores the score as a separate number that could drift. A cached total is allowed only if it is updated in the same transaction as the ledger row.
- **DATA-034** [PROPOSED] PointLedger has an index on `(player_id, amount)`, so reading a score never reads the whole table. The score is read on every signed-in request (DATA-030, ARCH-070, DEC-090).
- **DATA-031** [LOCKED] Blind boxes earned is computed from score (GAME-070). It is not stored.

## 5. Open items

- **DATA-010** [PROPOSED] Region data is not collected. Wrapped has no regions number (WRAP-011), so the church list needs no region column. The `region` column stays, unused. Removing it needs its own migration PR (DEC-048).
- **DATA-040** [PROPOSED] Migrations are numbered plain SQL files, run in order by a small runner in the app. No migration library (ENG-050, DEC-027).
