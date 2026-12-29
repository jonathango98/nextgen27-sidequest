# Changelog

Every change to this repo, newest first. Every PR adds one entry at the top, whether a human or an AI agent made it (ENG-100 to ENG-104, AI-070).

This file records what changed in the repo. It is not a runtime log, so SAFE-030 does not forbid it. Never put secrets, real attendee data, or hidden item locations here.

Entry format:

```markdown
## YYYY-MM-DD · <branch> · <Model name> / @<github-handle>

- What: one or two lines on what changed.
- Why: the issue or reason.
- Rule IDs: the rules this implements or touches.
- Status: Started, In progress, or Done (matches the README Project status).
- PR: #N, or "draft" until the PR exists.
```

Humans working without an AI agent sign as `Human / @<github-handle>`.

---

## 2026-12-28 · feat/wrapped-loading · Claude Opus 5.6 / @jonathango98

- What: Builds `wrapped.loading` (WRAP-034). The first time a phone opens the unlocked Wrapped, GET `/wrapped` sends a light page: "Wrapping things up for you", a bouncing gift, lines that change, and a bar that fills over a random wait from `wrapped.loading_min_seconds` to `wrapped.loading_max_seconds`. Then HTMX asks `/wrapped` again and gets only the cards (new partial `wrapped_deck.html`), and "Open your Wrapped" shows them. A failed try repeats after `qr.poll_retry_seconds` (DEC-031). A cookie that says only "opened" sends that phone straight to the cards next time. `?open=1` is the link without JavaScript (API-007). With Reduce Motion nothing moves and the bar is hidden (UI-055). The load test waits like the page does. Protected: WRAP-034 in 08 (1.2.0), the route row in 06 (1.18.0), DEC-091 in 13 (1.49.0), two numbers in `game-config.yaml` (1.14.0), the piece in `feature-tree.yaml` (2.8.0). Measured on the PR 124 preview, 300 phones at the same instant: the cards took p95 2.7 to 3.0 s without the screen and 0.3 to 0.4 s with it. The light page itself still took p95 2.2 to 2.4 s. If everyone also saves a picture the moment the cards arrive, pictures take p95 4 to 8 s, down from 10 to 12 s.
- Why: Jonathan asked for a loading screen that spreads out the Wrapped rush and feels like a present, like a birthday page he made.
- Rule IDs: WRAP-034, WRAP-002, WRAP-001, UI-055, UI-057, API-002, API-007, DEC-031, DEC-091, ARCH-070, AI-013, AI-042, AI-044, ENG-087
- Status: Done
- PR: #124

## 2026-12-28 · chore/load-test-game-day · Claude Opus 5.6 / @jonathango98

- What: The load test now acts out a whole game day (ARCH-072): the join rush, My Code polling, scans, icebreakers, every player page, hall check-in, a paused session, takeaways, and everyone opening Wrapped at once, while ushers, admins, and screens work. Each group passes or fails on its own. `--scale` changes the number of players. New `load_test` numbers in `game-config.yaml` (1.13.0), ARCH-072 in 04 (1.13.0), DEC-089 in 13 (1.47.0), and the piece's text in `feature-tree.yaml` (2.7.1). Adds `zxing-cpp` 3.2.3, dev only, to read the QR pictures. Result for 300 players on the PR 123 preview: 0 of 95,625 requests failed and p95 was 340 ms, but Wrapped (p95 9.9 s) and Home at the pause (p95 2.4 s) were over the 500 ms target. That was before the speed changes below.
- What (speed): Each request now uses one database connection, login checks included, and one idle connection stays open so SQLite keeps its `-wal` file. New index on the point ledger (migration 0019, DATA-034 in 05, 1.13.0). Players are ranked once per ledger change instead of once per viewer (GAME-085); only places are kept, checked against the newest ledger row on every request. Wrapped pictures are saved without extra compression, with the same pixels, and its church numbers are added up in SQL. An admin's view of a player's history reads the ledger once. DEC-090 in 13 (1.48.0). Final run, same 300 players: 0 of 96,243 requests failed, p95 340 to 267 ms overall and 314 to 219 ms while playing. Wrapped, everyone at once: p95 9.9 to 4.9 s, still over the target. Home at the pause: p95 1.6 s, still over, not comparable with the first run because phones now connect first.
- Why: Jonathan asked to simulate the event to stress test the app, then to optimize what it found. The old test skipped the My Code incoming poll, the busiest request.
- Rule IDs: ARCH-070, ARCH-071, ARCH-072, ARCH-074, AI-013, AI-021, AI-042, AI-043, DATA-030, DATA-034, GAME-085, GAME-089, WRAP-033, DEC-085, DEC-089, DEC-090, ENG-087, SAFE-030
- Status: In progress
- PR: #123

## 2026-12-09 · feat/admin-desktop · Claude Opus 5.5 / @jonathango98

- What: Builds `admin.desktop` (UI-060, DEC-087). On admin pages, `plain.html` adds a left menu (`staff/partials/admin_nav.html`, `hidden` by default) and `admin-desktop.css`, loaded only for a logged-in admin on an `/admin` page with `media="(min-width: ui.admin_desktop_min_px)"`, so phones, player pages, error pages, and the usher console are unchanged (UI-002, UI-004). `require_role()` stores the staff member on `request.state` for this. On a full GET `/admin`, the console adds the newest log entries (ARCH-050), the oldest waiting notes with the count (SAFE-007), and the most connections (ARCH-062) from existing services; HTMX swaps still return only their panel. At laptop width the tiles hide, the game panel runs across the top, and the blind box switches sit in the right column. Sessions, Staff, Churches, and Booths become aligned table rows (CSS subgrid on the existing cards), the Log one row per entry, Review a card grid, and Players keeps the search list beside the picked player (template change: results also render when a player is picked, links keep `q`). The Log and Activity pages now pass a CSRF token so the menu's Log out works. New tokens in `tokens.css`. Protected: the piece in `feature-tree.yaml`, UI-060 in 07 (1.12.0), DEC-086 in 13 (1.44.0), `ui.admin_desktop_min_px` in `game-config.yaml` (1.12.0). Preview seed: `dashboard_preview.seed_preview` runs last at preview start, once, and only with the preview PIN set (ENG-113, AI-047). It adds Test Player 8 to 11, a connection burst (6 in a few minutes) and a slow spread, more waiting notes than the dashboard lists, and real admin actions through the services (manual award and revoke with reasons, approve, reject, pause then start only if the game is on, and hide then show Example Church C), so every part of the dashboard and the Log has something to check. It also adds one of each status an admin page can show, each checked on its own so an existing preview gets them on its next start: a hidden note, a locked Test Player 11 (lock time 30 days ahead so it outlasts the auto-unlock; Test Player 1 stays unlocked), a switched-off `test-usher-off` with a random password, a hidden Example Church D with no players, Example Session 3 with check-in opened by hand and Example Session 4 starting in 60 days, and item 1 turned in by Test Player 9. Tests: 10 route tests and 4 browser tests, full suite passed in Chromium and WebKit. An Opus review found no safety bugs; its fixes are in: no-store on the console (waiting notes and names), a skip link and one nav landmark for the menu, and the phone search list kept hidden once a player is picked (`.stack` beat the `hidden` attribute). Checked at 360, 1023, 1024, and 1440px with no console errors or sideways scroll.
- Why: Jonathan asked for a clearer desktop admin with more information, like a dashboard, and approved the mock.
- Rule IDs: UI-060, UI-002, UI-003, UI-004, GAME-110, SAFE-007, ARCH-050, ARCH-062, ARCH-038, DEC-087, AI-013, AI-042, AI-044, ENG-080, ENG-087, ENG-101, ENG-108
- Status: Done
- PR: #115

## 2026-12-16 · feat/checkin-hall-page · Claude Opus 5.5 / @marcjason2012

- What: Builds part B of `checkin.hall`, so `checkin.hall` and the Session check-in feature are done. Migration `0018_add_session_checkin_closes_at.sql` adds `session.checkin_closes_at`. New route `POST /admin/sessions/{id}/hall-link` (admin only, CSRF): on Sessions, Make hall link takes the time check-in closes in venue time, checks it is later than now, later than check-in opens, and no later than the start time, saves it and writes a `checkin_hall_link` audit row in one transaction. Once set, check-in closes at that time instead of the start time (GAME-024), and making the link never opens check-in (GAME-021, GAME-027). A new close time makes a new link and the old one stops working. The same time again, or a session whose check-in has closed, changes nothing. The card shows the link, opening in a new tab with no referrer, like the main screen link. `GET /screen/checkin/{id}?t=<token>` is the hall page in the main screen look: the session's rotating SQ1 check-in code on a white square and a big Pear countdown to the close time (GAME-020, GAME-028). The server sends the seconds left with each code and a small script counts them down, so the hall laptop's clock doesn't matter. The page asks for itself again through the same path when the code changes, or right at the close time, and shows Check-in opens soon, Check-in is closed, or no code while the game is paused or off (DEC-068). Unlike the main screen's views it never fades in, so each new code can be scanned at once. The token is an HMAC of the session's public ID and close time with a key derived from `SQ_QR_SIGNING_KEY` (new `qr.derived_key`, ARCH-023), checked in constant time. A wrong or missing token, or the main screen key, gets 404 (ARCH-037). `CHECKIN_CLOSED` from part A is now in `06`. Foundation (needs Jonathan's code owner review, ENG-080): DEC-088 records his answers, DATA-014 now counts down to the close time, `05` adds the column, `06` adds the route, the `?t=` token, and the error, and GAME-024 says the start time closes check-in until a link is made. DEC-087 is left for #115, which also used DEC-086. Preview seed: N/A, the hand test adds Example Session 1 as the try-it says. Tests: 23 service, 12 token, and 35 route tests, and 2 browser tests at 360px and 1920x1080 in Chromium and WebKit, no console errors.
- Why: Jonathan answered the proposal on #113 on 2026-12-16 by direct message: go with the recommendations (1a 2a 3a, and the route, column, and `CHECKIN_CLOSED` error). Late: the piece was due 2026-12-11 (PRD-054), waiting on those answers.
- Rule IDs: GAME-020, GAME-021, GAME-024, GAME-027, GAME-028, GAME-102, GAME-107, DATA-014, DEC-068, DEC-070, DEC-088, ARCH-023, ARCH-037, ARCH-040, ARCH-050, API-001, API-002, AI-042, AI-044, AI-050, ENG-108
- Status: Done
- PR: #122

## 2026-12-13 · feat/wrapped-save-image · Claude Opus 5.5 / @OwenTjandra

- What: Built `wrapped.save-image`. Adds Pillow 13.0.0, pinned in `pyproject.toml` and both requirements files, because WRAP-033 and DEC-048 say the server makes the Save as image file with Pillow (AI-021). Each Wrapped `Card` gets `image_lines`, the only words its picture gets besides the title: the player's own first name, own numbers, and the card 6 totals with their church's name (WRAP-032, DEC-053). Card 2's picture leaves out the first friend's name, and card 3's keeps the counts and leaves out the top verse. New `app/services/wrapped_image.py` draws a 1080x1920 PNG from only a card's title and image lines, in the main screen colors read from tokens.css (UI-001), with the same Outfit and Inter font files the pages use and the white K mark. It never reads the database. Sign-up takes any name, but the font files have Latin letters only, so a letter the font lacks becomes its plain letter (Nguyễn to Nguyen) and an emoji or Chinese character is left out, never a missing letter box. Text that doesn't fit, like a 120-letter church name twice on card 6, moves up and then shrinks to stay clear of the footer, and a word longer than a line is split. New route `GET /wrapped/card/{n}.png`, approved by Jonathan on #119 and added to `06-api-and-screens.md` with DEC-086 (API-001): a logged-in player downloads card 1 to 6 after the unlock, as an attachment with `Cache-Control: no-store`. Locked or any other card is 404. Every card has a Save as image button. Checked at 360px in Chromium and WebKit: both downloads arrive as 1080x1920 PNGs, tapping Save doesn't swipe the deck, and a swipe that starts on the button still moves the deck (the link is not draggable, or a mouse drag would drag the link instead).
- Why: Picked through `/pick-task`. Due 2027-01-15 (PRD-054). The last Wrapped piece. Needs Jonathan's code owner review for the 06 and 13 changes.
- Rule IDs: WRAP-032, WRAP-033, DEC-048, DEC-053, DEC-086, API-001, UI-001, AI-021, AI-042, AI-044, ENG-045
- Status: Done
- PR: #118

## 2026-12-09 · feat/wrapped-collection · Claude Opus 5.5 / @marcjason2012

- What: Built `wrapped.collection`. `wrapped.collection()` counts the `verse` and `food` icebreaker answers the player typed for their own connections, and finds their top verse with `recap.top_verse(typed_by=...)`: the one that came up most, a tie going to the one collected first (WRAP-012, GAME-015, SAFE-006). Food text is never read. Card 3 shows the counts, the top verse, and its words in italics from the same ASV text as the icebreaker, or a friendly line when empty (WRAP-031). PR previews add Test Player 8, who logs in with the preview PIN and has three verse answers ("John 3:16" twice) and one food answer already typed, with no points beyond joining, so card 3 can be checked without waiting for the random verse question (ENG-113, AI-047). Also fixed: opening a tall Wrapped card by its address hid its title under the sticky top bar. Checked at 360px in Chromium and WebKit with Esther 8:9, the longest verse.
- Why: Picked by @marcjason2012. Due 2027-01-15 (PRD-054). Fills the last empty Wrapped card.
- Rule IDs: WRAP-012, WRAP-031, WRAP-032, GAME-015, SAFE-006, ENG-113, AI-013, AI-042, AI-044, AI-047
- Status: Done
- PR: #121

## 2026-12-09 · feat/wrapped-stat-cards · Claude Opus 5.5 / @marcjason2012

- What: Built `wrapped.stat-cards`. `wrapped.numbers()` reads, without saving anything (WRAP-001): people met, their churches, and the first friend's first name (WRAP-011, GAME-013), takeaway and session counts without ever reading the text (WRAP-013, DEC-072), play style from the ledger reasons behind Connect, Explore, and Sessions, skipping joining and manual admin entries, with ties in `wrapped.play_style_tie_order` (WRAP-014, WRAP-017), blind boxes earned from score (WRAP-015, GAME-070), and event totals that name nobody (WRAP-016). With `wrapped.church_recap` on, card 6 adds the church's average from the new `leaderboards.church_average()`, the same shrunk average as the main screen, left out while the church has no active players (GAME-081, GAME-082, GAME-089), and how many active players from the church played and how many other churches they met (WRAP-030). Cards 2, 4, 5, and 6 show these. A zero gets a friendly line instead (WRAP-031). Fixed a `wrapped.cards` bug: opening `/wrapped#card-4` in Safari scrolled the deck to that card and the slide moved it again, so another card showed. The deck is now `overflow: clip` and the script resets any sideways scroll. Checked at 360px in Chromium and WebKit.
- Why: Picked through `/pick-task`. Due 2027-01-15 (PRD-054). Agreed with @marcjason2012 where the foundation is silent: joining points are not a play style, a player with no play points sees "Your play style is still taking shape." in place of a style, and "played" means active players, as in church score. The friendly zero lines are new copy for Jonathan or the designer to change if they want.
- Rule IDs: WRAP-001, WRAP-010, WRAP-011, WRAP-013, WRAP-014, WRAP-015, WRAP-016, WRAP-017, WRAP-030, WRAP-031, GAME-013, GAME-070, GAME-081, GAME-082, GAME-089, SAFE-006, AI-013, AI-042, AI-044
- Status: Done
- PR: #120

## 2026-12-09 · feat/wrapped-cards · Claude Opus 5.5 / @marcjason2012

- What: Built `wrapped.cards`. `wrapped.unlock()` sets `game_state.wrapped_unlocked` and writes a `wrapped_unlock` audit row together under the write lock, once, with no lock-again (WRAP-002, GAME-110, ARCH-013, ARCH-050). `POST /admin/wrapped/unlock` (06) is admin only with CSRF, from a new Wrapped panel on the admin console that asks first, and works without JavaScript (API-007). `GET /wrapped` sends only the "Your Wrapped unlocks on Sunday." note while locked, so a typed card address shows nothing more, and works whatever the game state once unlocked (GAME-108). Unlocked, it shows the six cards of 08 in order (WRAP-010): a Pear Welcome card with the player's own first name only (WRAP-032), then cards 2 to 6 with their titles only, to be filled by `wrapped.stat-cards` and `wrapped.collection`. `wrapped.js` turns them into a deck: swipe, Back and Next, or the arrow keys, with each card at `#card-N` so a reload keeps it. Cards slide with `--motion-enter`, and change at once with Reduce Motion on (UI-055). Without JavaScript they stack down the page. Wrapped is on `plain.html`, so the page slide does not apply (UI-059). No new tables or preview data: the column was already there, and Wrapped starts locked for try-it step 1. Checked at 360px in Chromium and WebKit, with Reduce Motion on and off.
- Why: Picked through `/pick-task`. Due 2027-01-15 (PRD-054). Unlocks `wrapped.stat-cards`, `wrapped.collection`, and `wrapped.save-image`. Home has no Wrapped button, because UI-036 lists every Home item and a new one needs a foundation change, so players open Wrapped at /wrapped for now.
- Rule IDs: WRAP-001, WRAP-002, WRAP-010, WRAP-031, WRAP-032, UI-055, UI-059, GAME-108, GAME-110, ARCH-013, ARCH-042, ARCH-050, API-007, AI-042, AI-044
- Status: Done
- PR: #116

## 2026-12-09 · feat/recap-screen · Claude Opus 5.5 / @OwenTjandra

- What: Builds `recap.screen`, the last recap piece. The main screen's takeaways view shows one approved shared takeaway at random, with first name and church, or "Anonymous" with neither sent to the page (SAFE-018, SAFE-009), through a new `journal.random_approved()` on the same query rules as the Summary page. A long takeaway stops with an ellipsis so it fits 1080p (UI-041). New `app/services/recap.py` returns totals only, no player fields (WRAP-022): connections, different church pairs with a connection (WRAP-021), approved shared takeaways (a rejected or pending one never counts), and the most collected verse answer, a tie going to the one collected first (WRAP-012). `top_verse()` takes an optional player, so Wrapped card 3 (#116) can reuse it. While the game is off with Recap picked, the main screen shows the totals (UI-044), and `GET /screen/recap` from 06 shows them too, behind the same key (ARCH-037), so the AV team can check before Sunday. No schema change. Preview seed: 3 fake players with no PIN and no points, and 2 verse connections, so a preview recap has a top verse (ENG-113). Checked at 1080p and 360px in Chromium and WebKit, with screenshots. Removes the recap Planned row (ENG-108).
- Why: Picked through `/pick-task`. Due 2027-01-15 (PRD-054). Finishes the recap feature.
- Rule IDs: WRAP-020, WRAP-021, WRAP-022, WRAP-012, SAFE-018, SAFE-009, SAFE-004, DEC-008, DEC-069, UI-040, UI-041, UI-044, ARCH-037, ENG-108, ENG-113, AI-042, AI-044
- Status: Done
- PR: #117

## 2026-12-09 · feat/explore-booth-answers · Claude Opus 5.5 / @OwenTjandra

- What: Builds `explore.booth-answers`, the last Explore piece. Migration 0017 adds `booth.question_set` and `booth_answer` with `UNIQUE (booth_visit_id, question_id)` (DATA-033). Question sets come from `booth_questions` in the config, checked for shape at startup (fixed lists of at least 2 answers, unique ids, SAFE-045). The config stays empty for Jonathan's real sets (DEC-082): tests and PR previews use a fake `example_set` from the code, so no protected file changes. `/admin/booths` gets a question set picker per booth, audited, locked once the booth has visits so saved answers keep their questions. At a booth with a set, `POST /usher/booth` answers a scan with one required dropdown per question after checking the code, game state, and repeat visit, and Save comes back to the same route with a signed 10-minute ticket in place of the scan (My Code changes every 30 seconds, ARCH-026). Save records the visit, its points, and every answer in one transaction, accepting only answers from each list (GAME-046). Save looks off until every answer is picked, with CSS only. The saved message doesn't repeat the answers (03 who-sees-what). Quests shows the player's own answers, and `POST /admin/players/{id}/booth-answers` lets an admin fix one from its list with an audit row (ARCH-050). `booth_answer` joins the retention cleanup. The browser test server loads the fake set like a preview, and the #109 booths browser test now matches the Save button exactly. Removes the Explore Planned row (ENG-108). Preview seed: N/A, the fake set loads on previews and the hand test picks it. Checked at 360px in Chromium and WebKit.
- Why: Picked through `/pick-task`. Due 2026-12-18 (PRD-054). Finishes the Explore feature.
- Rule IDs: GAME-046, GAME-041, GAME-110, GAME-112, SAFE-045, SAFE-014, DATA-033, ARCH-026, ARCH-050, DEC-082, AI-013, AI-042, AI-044, ENG-108, ENG-113
- Status: Done
- PR: #114

## 2026-12-09 · feat/checkin-hall · Claude Opus 5.5 / @marcjason2012

- What: Building `checkin.hall`. Done so far (part A): `checkins.check_in()` checks the scanned hall code (kind `S`, ARCH-020 to ARCH-022), that the game is on (GAME-102) and check-in is open by `checkin_status()` (GAME-021, GAME-027), then saves the check-in with the next scan order under the write lock, so save order is scan order (GAME-025, DATA-022), and pays the tier from `checkin.tier_size` and `checkin.tier_points` through the one points service (GAME-022, AI-013, AI-041). A second scan gets 409 `ALREADY_DONE` (GAME-023), and an old photo of the code gets 410 `CODE_EXPIRED` (GAME-020). `POST /scan` sends session codes to check-in and My Code scans to connections as before. Players see a green Checked in message with their points, and Quests counts their check-ins. Scanning while check-in is not open is refused with 409 `CHECKIN_CLOSED`, which is not in `06` yet and is proposed to Jonathan on #113. Still to come (part B, after Jonathan answers the proposal on #113): the hall link route, the `checkin_closes_at` column, and the hall page. Checked at 360px in Chromium and WebKit.
- Why: Picked through `/pick-task`. Due 2026-12-11 (PRD-054). Needs Jonathan first for part B: the route that makes the link is not yet in `06-api-and-screens.md`, and the close time needs a new session column (DEC-070, GAME-024, AI-050).
- Rule IDs: GAME-020, GAME-021, GAME-022, GAME-023, GAME-024, GAME-025, GAME-027, GAME-028, GAME-102, DATA-022, DEC-070, ARCH-020, ARCH-022, ARCH-026, AI-013, AI-041, AI-042, AI-044, ENG-101
- Status: In progress
- PR: #113

## 2026-12-09 · feat/blind-box-close-redemption · Claude Opus 5.5 / @OwenTjandra

- What: Builds `blind-box.close-redemption`, the last Blind boxes piece. Migration 0016 adds `game_state.blind_boxes_out` (`redemption_closed_at` was already there from 0003). New admin panel under the game switch, with Blind boxes ran out / Back in stock (`POST /admin/blind-box/out`) and Close redemption (`POST /admin/redemption/close`), both admin only (GAME-110), each press with an audit row and HTMX swapping only the panel (DEC-078). Ran out asks first. Close asks first and is one-way: there is no reopen, so unclaimed boxes are lost (GAME-078). `claim_box()` now refuses after Close with 423 `GAME_OFF` "Blind box collecting has closed." even if the game is started again, and while ran out with 409 `OUT_OF_STOCK` (DATA-029, GAME-076, API-020). Claims while off keep working until Close, and points stay refused while off (GAME-108). While ran out or closed, Claim box shows the reason with no tiles or count, and Home's Claim box button says why and its progress bar hides (GAME-076, GAME-077). Updates `test_game_108_off_asks_to_confirm_but_pause_does_not` to count only the game switch's forms, since the new panel has its own confirms. Removes the Blind boxes Planned row (ENG-108). Preview seed: N/A, the hand test uses the buttons. Checked at 360px in Chromium and WebKit.
- Why: Picked through `/pick-task`. Due 2026-12-18 (PRD-054). Finishes the Blind boxes feature.
- Rule IDs: GAME-076, GAME-077, GAME-078, GAME-108, GAME-110, API-020, DATA-029, DEC-078, ARCH-050, API-007, AI-013, AI-042, AI-044, ENG-108
- Status: Done
- PR: #112

## 2026-12-09 · feat/explore-items · Claude Opus 5.5 / @marcjason2012

- What: Builds `explore.items`. `claim_item()` in the booths service checks the game is on, the item number, and the player, then marks the item claimed only if nobody has (`UPDATE … WHERE claimed_by IS NULL` under the write lock, with the migration 0014 trigger as a second guard, DATA-025), and pays `points.hidden_item` through the one points service in the same transaction (GAME-043, AI-041, AI-013). `POST /usher/hidden-item` (already in 06) checks the scanned code on the server (ARCH-026) and refuses a second turn-in of a number with 409 `ITEM_CLAIMED`, an unknown number with 404, a bad number with 400, and a paused or off game with 423 (GAME-102). The usher console gets a Hidden items button that opens `/usher?task=item` on the existing route: an Item number field above the scanner, and a Back to booth scans button that keeps the picked booth, or Game booth: blind box claims from `blind-box.handout` (#110). After a save the number field clears, so the next item needs its own number. Quests counts the player's turned-in items. No schema change. Preview seed: fake item numbers 1 to 3 if missing, numbers only (ENG-113, SAFE-010). Tests: 18 service test cases, 16 route test cases, a Quests test, and a browser test at 360px in Chromium and WebKit, no console errors. Not in this piece: recording an item for a player with a dead phone (GAME-113), since the route spec says scan My Code. Found while building: the Booths row on Quests still shows "0 done" after booth visits pay points (left from `explore.booths`, not changed here, AI-010).
- Why: Picked through `/pick-task`. Due 2026-12-18 (PRD-054).
- Rule IDs: GAME-043, GAME-102, GAME-112, DATA-025, DATA-027, SAFE-010, SAFE-026, SAFE-028, ARCH-026, AI-013, AI-041, AI-042, AI-044, ENG-108, ENG-113
- Status: Done
- PR: #111

## 2026-12-08 · feat/blind-box-handout · Claude Opus 5.5 / @OwenTjandra

- What: Builds `blind-box.handout`, stacked on `explore.booths` (#109). Migration 0015 adds `box_claim` with `UNIQUE (player_id, claim_number)` (DATA-026) and the usher who handed the box over. New `blind_boxes.claim_box()` takes the write lock, refuses while paused (GAME-075), works out the next claim number, and refuses with 409 `NOTHING_TO_CLAIM` when the player has no box ready, so a player never gets more than they earned or the max (DATA-029, GAME-074). Claims stay open while the game is off (GAME-075, GAME-078); the Close redemption and Blind boxes ran out buttons, with `OUT_OF_STOCK`, come with `blind-box.close-redemption`. Each claim writes an audit row. `claimed_count()` now counts real claims, so Open Box shows Claimed tiles and one fewer ready. The usher console's picker gets Game booth: blind box claims, and each scan posts to `POST /usher/box-claim`, which checks the code on the server (ARCH-026) and shows the box number and how many more that player has ready, never stock (GAME-076, GAME-077). `box_claim` joins the retention cleanup (SAFE-014). Preview seed: N/A, Test Player 7 already starts past the first milestone when the preview PIN is set, and otherwise an admin adds points by hand. Checked at 360px in Chromium and WebKit.
- Why: Picked through `/pick-task`. Due 2026-12-18 (PRD-054). Unlocks `blind-box.close-redemption`.
- Rule IDs: GAME-073, GAME-074, GAME-075, GAME-076, GAME-077, GAME-102, GAME-112, DATA-026, DATA-029, ARCH-026, ARCH-050, SAFE-014, AI-013, AI-042, AI-044, ENG-108
- Status: Done
- PR: #110

## 2026-12-01 · feat/checkin-window · Claude Opus 5.5 / @marcjason2012

- What: Builds `checkin.window`. Check-in status is worked out from stored times on each request, so nothing runs at the moment it changes: a session with a start time is open from `checkin_open_minutes` before `starts_at` until `starts_at`. A session with no start time is open once an admin presses Open check-in (`POST /admin/sessions/{id}/open-checkin`). `POST /admin/sessions/{id}/close-checkin` closes it any time, even before it opens, and asks first. Closed check-in never opens again, so the first-come order stays clean for `checkin.hall` (GAME-025). Presses that change nothing say so and write nothing. Each real press writes a `checkin_open` or `checkin_close` audit row. The Sessions page shows the status on each card, its button on its own row, and a warning when check-in is open but the game is paused or off (OPS-006). Both routes are already in 06. No schema change: the columns came with migration 0007. Preview seed: N/A, previews already have Example Session 2 with no start time, and the hand test adds Example Session 1. Tests: 17 service tests, 14 route tests, and a browser test at 360px in Chromium and WebKit, no console errors.
- Why: Picked through `/pick-task`. Due 2026-12-11 (PRD-054). Unlocks `checkin.hall`. Mismatch for Jonathan: GAME-024 (since DEC-070) says check-in closes at the close time on the hall check-in link, but this piece's tree text and try_it, and the `starts_at` row in `05-data-model.md`, still say it closes at the start time (DEC-057). This PR closes at the start time, as the tree says. `checkin.hall` can add the hall link close time. @marcjason2012 chose this.
- Rule IDs: GAME-021, GAME-024, GAME-025, GAME-026, GAME-027, OPS-006, ARCH-050, API-002, UI-002, AI-042, AI-044, ENG-101, ENG-108, ENG-113
- Status: Done
- PR: #106

## 2026-12-08 · feat/explore-booths · Claude Opus 5.5 / @OwenTjandra

- What: Builds `explore.booths`. Migration 0014 adds `booth` (unique name, ignoring case), `booth_visit` with `UNIQUE (player_id, booth_id)` (DATA-024), and `hidden_item` with a unique positive `item_number` and a trigger so a claimed item never changes (DATA-025). `hidden_item` has no location column (SAFE-010). New `/admin/booths` (add, rename) and `/admin/hidden-items` (add a number, remove an unclaimed one) pages with tiles on the admin console, each change with an audit row (ARCH-050). Booths are never deleted, since visits point to them. The usher console gets a booth picker kept in the address (`/usher?booth=N`). With a booth picked, a scan posts to `POST /usher/booth`, which checks the code on the server (ARCH-026), saves the visit and pays `points.booth_visit` through the one points service in one transaction (GAME-041, AI-041), and refuses a second visit with 409 `ALREADY_DONE` and a paused or off game with 423 (GAME-102). `booth_visit` and `hidden_item` join the retention cleanup, and `booth` is kept (SAFE-014). Claiming hidden items is the `explore.items` piece, and booth questions are `explore.booth-answers`. Preview seed: N/A, the hand test has Test Admin add the booths, and previews already have Test Usher and Test Player 1. Checked at 360px in Chromium and WebKit.
- Why: Picked through `/pick-task`. Due 2026-12-18 (PRD-054). Unlocks `explore.booth-answers` and `explore.items`.
- Rule IDs: GAME-041, GAME-110, GAME-112, GAME-102, DATA-024, DATA-025, SAFE-010, SAFE-014, ARCH-026, ARCH-050, AI-013, AI-041, AI-042, AI-044, ENG-108
- Status: Done
- PR: #109

## 2026-12-08 · feat/admin-award-revoke · Claude Opus 5.5 / @jonathango98

- What: Builds `admin.award-revoke`. On the admin player page, Add points and Remove points take a whole number (up to 6 digits, no game cap, Jonathan 1a) and a reason of up to 200 characters (Jonathan 2a). Both go through the one points service: a `manual_award` or `manual_revoke` ledger row with the note and the admin's ID, plus an audit row with the reason. Both work while paused or off. A revoke that would take the score below 0 is refused, checked inside the write lock so two admins can't race past it. New History list on the same page shows every points entry, newest first, with venue time. Undo on one entry adds the opposite `manual_undo` row pointing to it, never deletes one, and each entry is undone once. Its reason is optional and is saved as "Undo of entry N" when left blank (DEC-085). No schema change. Protected (needs Jonathan's approval, ENG-080, ENG-087): `foundation/02-game-rules.md` 1.11.0 (GAME-110, GAME-111), `05-data-model.md` 1.11.1, `06-api-and-screens.md` 1.15.0 (new `/undo` route), `13-decisions.md` 1.43.0 (DEC-085), `feature-tree.yaml` 2.6.0 (undo added to the piece). Preview seed: N/A, previews already have Test Admin and Test Player 1. Checked at 360px in Chromium and WebKit.
- Why: Picked through `/pick-task`. Due 2026-12-11 (PRD-054). Undo added at Jonathan's request.
- Rule IDs: GAME-103, GAME-110, GAME-111, GAME-114, ARCH-081, ARCH-050, ARCH-038, DATA-030, DEC-085, AI-013, AI-042, AI-044, ENG-108
- Status: Done
- PR: #108

## 2026-12-07 · feat/admin-players · Claude Opus 5.5 / @jonathango98

- What: Builds `admin.players`. New `/admin/players` page (Players tile on the admin console): an admin searches by name, live with HTMX, and sees full last name, church, score, and a Locked tag, never the under-18 answer or PIN hash. Reset PIN: after the badge check, the player types a new PIN twice on the admin's phone, which unlocks the account and starts the tries from 0 (DEC-084). Change church: only a church in the sign-up list, and a name already at that church is refused by the DATA-016 index. Both write audit rows with IDs only (`pin_reset`, `church_fix`). The Home settings menu now shows the player's own first name and church, so a church fix can be checked on their phone. Also fixes SAFE-022: a locked account now unlocks itself after `auth.auto_unlock_minutes`, which the code never did before. `foundation/03-safety-privacy.md` 1.7.0 rewords SAFE-044 and `foundation/13-decisions.md` 1.42.0 logs DEC-084 (protected, needs Jonathan's approval, ENG-080, ENG-087). Preview seed: N/A, previews already have Test Admin, Test Usher, Test Player 1, and Example Churches A to C. Checked at 360px in Chromium and WebKit.
- Why: Next ready piece, due 2026-12-11. Unlocks `admin.award-revoke`.
- Rule IDs: GAME-110, SAFE-004, SAFE-021, SAFE-022, SAFE-023, SAFE-028, SAFE-044, DEC-004, DEC-084, ARCH-050, DATA-012, DATA-016, UI-036.
- Status: Done
- PR: #107

## 2026-11-21 · feat/admin-setup · Claude Opus 5.5 / @OwenTjandra

- What: Builds `admin.setup`. New `/admin/staff` page: an admin adds an usher or admin account with a password, and switches an account off or back on. A switched-off account is logged out on its next page and can't log in. An admin can't switch off their own account. New `/admin/churches` page: an admin adds a church, fixes its name (look-alike names refused, the id stays so players and points stay), or hides it from the sign-up list. Migration 0013 adds `church.is_hidden`. Sign-up leaves hidden churches out and refuses them on the server. The log in list keeps a hidden church that has players, so they can still log in. Both pages have a tile on the admin console, are admin only, and write an audit row with IDs only for every change. No screen accounts: the main screen uses a link key (ARCH-037). Passwords only need to be non-empty, since no rule sets a minimum. `foundation/05-data-model.md` 1.11.0 lists the new field (protected, needs Jonathan's approval, ENG-080, ENG-087). Preview seed: N/A, previews already have Test Admin, Test Usher, and Example Churches A to C, so the hand test uses Example Church D. Checked at 360px in Chromium and WebKit.
- Why: Picked through `/pick-task`. Due 2026-12-11 (PRD-054).
- Rule IDs: ARCH-035, ARCH-036, ARCH-037, ARCH-050, ARCH-051, GAME-018, GAME-110, SAFE-002, OPS-042, DATA-003, API-001, API-002, API-007, AI-013, AI-042, AI-044, ENG-080, ENG-087, ENG-101, ENG-108
- Status: Done
- PR: #104

## 2026-11-25 · feat/admin-audit-view · Claude Opus 5.5 / @jonathango98

- What: Builds `admin.audit-view`. A Log tile on the admin console opens `GET /admin/audit`: the audit log, newest first, 100 rows a page with an Older link, each row showing the action, its target, who did it, when in venue time (with seconds), and the reason. Only IDs are stored (ARCH-051), so names are looked up when the page loads: staff by username and role, players by first name, last initial, and church. A full last name never shows. A points row shows the player who got the points, not the ledger row number (@jonathango98 asked, 1b). Its Activity tab, `GET /admin/activity`, lists the 20 players with the most connections, with the minutes from their first to their latest, fastest first on a tie. There is no threshold: an admin looks for a big count over few minutes and checks in person (OPS-006). Agreed with @jonathango98 before building: both routes in this piece (1a), rank with no config threshold (2a), names like the usher view (3a), and a fifth console tile (4b). PR previews add 4 fake connections among Test Players 3 to 6, with no points, so the Activity tab has rows. Test Players 1 and 2 stay unconnected for other pieces' hand tests (ENG-113, AI-047). Tests: 15 route tests, 2 more back link cases, and a browser test at 360px in Chromium and WebKit, no console errors.
- Why: Picked through `/pick-task`. Due 2026-12-11. Admins need to see who did what, and spot fake connections before prizes are given (GAME-090).
- Rule IDs: ARCH-050, ARCH-051, ARCH-062, GAME-105, GAME-112, OPS-006, SAFE-004, UI-008, AI-042, AI-044, AI-047, ENG-101, ENG-108, ENG-113
- Status: Done
- PR: #105

## 2026-11-21 · docs/restore-security · Claude Opus 5.5 / @jonathango98

- What: Safer restore steps in `docs/backups.md`. Every restore changes `SQ_SESSION_KEY` in the same Deploy, so logins from before it stop working. The check command now names production's service (`nextgen27-sidequest`, not `web`) and reads the database path from `SQ_DB_PATH`.
- Why: Jonathan asked for one PR with the restore security fixes.
- Rule IDs: ARCH-034, ARCH-053, AI-043
- Status: Done
- PR: #103

## 2026-11-21 · fix/login-loop · Claude Opus 5.5 / @jonathango98

- What: Stop the redirect loop between Home, Log in, and Join when a phone's login cookie is for an account that is no longer in the database. `/join` and `/login` now skip to Home only when the account exists, the same check Home makes, through a new `is_logged_in()`.
- Why: Jonathan was locked out of staging by the loop. The same would happen on production after a restore or the retention cleanup.
- Rule IDs: ARCH-034, DEC-061, AI-042, AI-043, AI-044
- Status: Done
- PR: #102

## 2026-11-20 · feat/connections-verse-picker · Claude Opus 5.5 / @jonathango98

- What: Favorite verse pickers (`connections.verse-picker`). On the verse icebreaker, players choose book, chapter, and verse from three lists instead of typing, and the answer saves as "John 3:16". `verse-picker.js` narrows the chapter and verse lists to the chosen book, and the server refuses any verse that doesn't exist. Verse counts are in NIV numbering in `app/services/bible_verses.json`: the public-domain KJV counts with 3 John at 15 verses, as on BibleGateway's NIV, and "Song of Songs" as the NIV book name. Tests that type a free answer now leave out the verse question, so they no longer depend on the random pick. The icebreaker now matches the Kairos design board: "With <first name> · <church>", a lowercase question title, a lock icon on "Just you two", and a "Their answer" form at the bottom of the screen with Book on top, Chapter and Verse side by side, and Save showing a points pill for what saving pays now. On 2026-11-21: the picked verse's words show live above "Their answer" in italics, in the ASV (1901, public domain, bundled in `app/services/bible_asv.json`), through `GET /bible/verse` (DEC-083, protected docs 06 and 13). The page scrolls as they load, so the pickers stay where they were. A chapter or verse thousands of digits long is now refused instead of breaking the server's number parsing.
- Why: Verse answers have to match exactly so Wrapped can find each player's top verse. Jonathan asked for the icebreaker to match the design board, and to show the words of the picked verse.
- Rule IDs: WRAP-012, GAME-019, GAME-010, GAME-011, GAME-012, GAME-102, DEC-083, API-002, UI-058, AI-040, AI-042, AI-044, ENG-087, ENG-101, ENG-108
- Status: Done
- PR: #101

## 2026-11-19 · feat/page-transitions · Claude Opus 5.5 / @jonathango98

- What: Smooth page changes on player pages (`look.motion`). The top and bottom bars stay still, the old page fades on tap with a Pear loading line if the next page is slow, and the new page's blocks and list rows slide in one by one by direction while the Pear pill slides to the new tab. Built with CSS cross-page View Transitions and a small inline script in `player/base.html`, so staff pages, Wrapped, error pages, and the main screen don't move. Conservative prefetch fetches a page only once a finger is on its link. Added UI-059 and the motion tokens to `07-design-system.md`, DEC-081 to `13-decisions.md`, and the `look.motion` piece to `feature-tree.yaml`.
- Why: Tab changes looked choppy. Jonathan picked the Soft slide style from a phone mockup.
- Rule IDs: UI-059, UI-055, UI-004, UI-043, DEC-081, ENG-109, AI-044
- Status: Done
- PR: #98

## 2026-11-19 · docs/booth-answers · Claude Opus 5.5 / @jonathango98

- What: plans booth questions. An usher picks each answer from a list when recording a booth visit (like a personality type), points and answers save together, the player sees their own on Quests, and an admin can fix one. Adds piece `explore.booth-answers` after `explore.booths`, an empty `booth_questions` setting, and the rules, data, and routes it needs. No app code.
- Why: some booths run an activity and need a result per player (DEC-082).
- Rule IDs: GAME-046, SAFE-045, DATA-033, GAME-041, GAME-110, GAME-112, DEC-082, ENG-087.
- Status: Done (plan only. The piece is Waiting on `explore.booths`).
- PR: #100

## 2026-11-19 · fix/visible-screen-height · Claude Opus 5.5 / @jonathango98

- What: Player pages are now as tall as the visible screen (`100dvh`), not the screen with the browser bars hidden (`100vh`, kept as a fallback for old browsers). A test checks the page height rule.
- Why: On an iPhone with Safari's address bar showing, My Code had a white gap under the QR card and the Scan button sat behind the bottom bar. Home's buttons had the same problem. Desktop test browsers have no hiding address bar, so #94's 360 by 640 test could not catch it.
- Rule IDs: UI-002, UI-003, UI-036, UI-037, AI-044
- Status: Done
- PR: #99

## 2026-11-19 · feat/staff-console-layout · Claude Opus 5.5 / @jonathango98

- What: The admin console is a game panel colored by state (Pear on, gray paused, black off) with Start, Pause, and Off as one segmented row, then four tiles: Review with the waiting count, Sessions, Usher, and Main screen. Main screen opens as a `:target` sheet, so it needs no route or JavaScript, and its buttons swap only the sheet's inside so it stays open. The login card, console links, and Log out move to a gear menu in the staff top bar (name, Usher view or Admin view, Log out). Sessions, Review, and Find player get a back link in the top bar instead of a button at the bottom. Sessions: Add opens in place, an ended session gets an Ended chip and no End button, only the first open session's End button is black, and End and Edit sit side by side. Review: counts sit over the names in one row of four tabs, Approve and Reject side by side, and only the safety note stays at the top. Find player: the search button sits beside the name, results are a list, and the found player is a Pear card. New tokens in `tokens.css` for the paused panel, scrim, tile height, and state text. Find player has no CSRF token, so it shows only the back link, no menu.
- Why: Jonathan found the staff pages long and hard to scan. Matches the "Staff redesign" boards on the design canvas, which he approved.
- Rule IDs: GAME-026, GAME-101, GAME-108, GAME-110, GAME-112, SAFE-007, ARCH-037, DEC-063, UI-001, UI-008, UI-035, UI-036, API-007, AI-044
- Status: Done
- PR: #96

## 2026-11-20 · docs/close-pr-69-status · Claude Opus 5.5 / @jonathango98

- What: Moved "Test staff accounts on PR previews" out of In progress in the README, and added what it does to the Behind the scenes row in Working. No code changes.
- Why: PR #69 merged on 2026-11-02, but its row was never moved, so the status page still showed it as in progress.
- Rule IDs: ENG-100, ENG-102, AI-070
- Status: Done
- PR: #97

## 2026-11-19 · fix/home-code-fit-screen · Claude Opus 5.5 / @jonathango98

- What: Every button on Home and My Code fits on a 360 by 640 screen without scrolling, and the top bar is `position: sticky` on every page. On short screens the Home score is capped at `13dvh` and the QR panel at `36dvh`. Home's standing pill moves beside "points", the Write and Read tiles match the other buttons' height, a few gaps shrink, and the brightness tip is one line ("Turn brightness up so it scans fast."). New browser tests check both pages at 360 by 640 and that the top bar stays put on Quests.
- Why: Jonathan wants players to see every button at a glance. My Code was 753px tall and Home 687px on short screens.
- Rule IDs: UI-001, UI-002, UI-003, UI-030, UI-036, UI-037, GAME-085, AI-044
- Status: Done
- PR: #94

## 2026-11-19 · feat/icebreaker-opens-both-phones · Claude Opus 5.5 / @jonathango98

- What: After a scan, both phones go straight to the icebreaker. `POST /scan` answers with `HX-Redirect` to `/connections/{id}` (the scan result card is gone), and `/code/incoming` sends the scanned phone to the first new scan's icebreaker instead of showing a note to tap. If several people scan someone before the next check, only the first opens. The `connections.meet` try_it wording in `foundation/feature-tree.yaml` follows (2.4.1, needs Jonathan's approval).
- Why: Jonathan wants both people on the same question without a tap (GAME-017, API-030).
- Rule IDs: GAME-017, API-030, API-032, UI-034, ARCH-074, ENG-080, ENG-087
- Status: Done
- PR: #93

## 2026-11-04 · feat/connections-answers · Claude Opus 5.5 / @OwenTjandra

- What: Builds `connections.answers`. Migration 0009 adds `icebreaker_answer` (one answer per person per connection, never about yourself, 1 to 200 characters). `POST /connections/{id}/answer` saves the answer the player typed for the other person and pays their points through the points service in the same transaction: `connect_same_church`, or `connect_other_church` plus `connect_new_church_bonus` the first time they meet someone from that church (saved in `church_met`). The icebreaker page shows the form, then the saved answer. Refused outside the pair (404), twice (409 `ALREADY_DONE`), blank or too long (400), and while paused or off (423). The retention cleanup deletes answers too. PR previews also seed Test Player 3 at Example Church A.
- Why: Picked by Owen from the feature tree after `connections.meet` (#70). Due 2026-12-04 and unlocks 3 pieces.
- Rule IDs: GAME-010, GAME-011, GAME-012, GAME-015, GAME-016, GAME-018, GAME-102, GAME-108, SAFE-005, SAFE-006, SAFE-014, DATA-021, DATA-027, DATA-032, API-002, API-005, API-007, API-020, AI-013, AI-041, AI-044, ENG-113, ENG-108
- Status: Done
- PR: #79

## 2026-11-12 · feat/kairos-look · Claude Opus 5.5 / @jonathango98

- What: Builds `look.kairos`. Every screen (player, staff, main screen) switches from the Mix look to the Kairos look from the Nextgen 2027 brand kit: white, black and Pear (#C1CC52), flat, a black top bar with the K mark, self-hosted Outfit 1.100 and Inter 4.001 (Latin, trimmed weights, SIL OFL, 58 KB), one halftone texture (42 KB), pill buttons, and lowercase page titles with a period. While the game is paused, every player page turns grayscale (UI-033). The K mark on black is the browser tab and home screen icon. `tokens.css`, `player.css` and `screen.css` rewritten; templates change only the top bar, decoration, and h1 text. DEC-080 replaces the Mix look (DEC-035, DEC-036 grain), rewrites UI-004, UI-006, UI-008, UI-009, ARCH-073, removes UI-007 (church colors), and adds UI-058 (title casing). Old-look tests replaced with Kairos ones.
- Why: Jonathan chose the Kairos design page on the design canvas over Mix, with brand fonts and brand files in the repo.
- Rule IDs: DEC-080, UI-001, UI-004, UI-033, UI-006, UI-007, UI-008, UI-009, UI-035, UI-041, UI-042, UI-058, ARCH-073, ENG-087, AI-021, AI-042, AI-044
- Status: Done
- PR: #91

## 2026-11-07 · feat/home-pages · Claude Opus 5.5 / @marcjason2012

- What: Builds `home.pages`. A new `app/services/blind_boxes.py` works out boxes earned, the bar's points since the last milestone, and boxes ready to claim from score every time, with every number from `game-config.yaml`. Home's Next box bar shows real progress and says All boxes earned once the player has the max. Open Box says how many boxes are ready, marks each box Ready, Claimed, or its points, and says to go to the game booth when it's open. Opening it saves nothing. Quests counts join and journal awards from the ledger, and quests whose pieces don't pay yet stay at 0. Boxes claimed is always 0 until `blind-box.handout` adds the BoxClaim table (DATA-026), and the Blind boxes ran out switch (GAME-076) is left to `blind-box.close-redemption`. PR previews add Test Player 7 past the first milestone so testers see a Ready box. The claim commit also regenerated `docs/feature-tree.md`.
- Why: Ready piece due 2026-12-11 (PRD-054). It unlocks `blind-box.handout` and `wrapped.stat-cards`.
- Rule IDs: GAME-070, GAME-071, GAME-073, GAME-074, GAME-077, DATA-031, UI-036, UI-051, GAME-030, GAME-040, AI-013, ENG-031, ENG-101, ENG-108, ENG-113, AI-042, AI-044, AI-047
- Status: Done
- PR: #90

## 2026-11-04 · feat/game-state-auto-pause · Claude Opus 5.5 / @marcjason2012

- What: Builds `game-state.auto-pause`. A middleware in `app/main.py` runs `sessions.apply_auto_pause()` before every request except `/static/` and `/health` (DEC-029): once a session's start time has passed, it pauses an on game, with a `system` / `auto_pause` audit row, and the same request already sees it (ARCH-042). No timer thread or new library, and no new tick number, so a restart can't skip a start time. Migration 0012 adds `session.auto_pause_done_at`, set once the start time is handled whatever the state was, so it never repeats after a manual resume and never wakes an off game. Agreed with @marcjason2012: a start time already past when saved counts as handled, and moving one later clears it. A failed check is logged and never breaks the page. `game.auto_pause_schedule: false` turns it off. The admin Sessions page says it is only a backup (OPS-001). `foundation/05-data-model.md` 1.9.0 lists the new field (protected, needs Jonathan's approval, ENG-080, ENG-087). `tests/test_db.py`'s takeaway migration test now checks only that 0011 runs first, so later migrations don't break it. Checked at 360px in Chromium and WebKit. Preview seed: N/A, the hand test adds its own session.
- Why: Picked through `/pick-task`. Due 2026-12-04. Last piece of the Game states feature, so its Planned row is removed (ENG-108).
- Rule IDs: GAME-107, DATA-014, OPS-001, ARCH-042, ARCH-050, ARCH-013, ARCH-040, DEC-029, DEC-049, DEC-051, AI-013, AI-021, AI-042, AI-044, ENG-080, ENG-087, ENG-101, ENG-108
- Status: Done
- PR: #88

## 2026-11-05 · docs/drop-open-decisions · Claude Opus 5.5 / @jonathango98

- What: Removes five of the last six OPEN items instead of deciding them (DEC-078): PRD-011 metric targets, PRD-053 and GAME-092 prize budget and list, GAME-068 blind box contents, and GAME-069 blind box count. Each is marked REMOVED. The sixth, SAFE-038, is decided (DEC-079), so the open table in `13-decisions.md` is empty. The server no longer plans to count blind box stock. Instead an admin presses Blind boxes ran out (and Back in stock to undo): Open Box and Home's Claim box then say so and claims are refused with `OUT_OF_STOCK`. GAME-076, GAME-110, DATA-029, a GameState field, a route, the runbook, and the `blind-box.close-redemption` piece, which builds it, say so. The photobooth links to Side Quest (DEC-079). The main screen keeps its photobooth view, which will embed the photobooth app's own slideshow from `SQ_PHOTOBOOTH_SLIDESHOW_URL`, showing only photos an admin approved there (SAFE-038, UI-040). Before the first shot, the kiosk scans My Code. The photobooth's server calls two new routes, `/api/photobooth/start` and `/api/photobooth/finish`, with the `SQ_PHOTOBOOTH_KEY` secret (ARCH-039, API-004, API-008), and the points arrive after the shot, once per ticket (GAME-042, DATA-028, PhotoboothVisit `ticket_id`). The photobooth gets no name or under-18 answer. Ushers record visits only for dead phones. `photobooth.ticket_minutes` joins `game-config.yaml`, the runbook adds approving photos, and the tree gets a new `photobooth` feature, due with `screen`, holding `photobooth.points` and `photobooth.screen`. API-009 writes down the contract and what the photobooth app's own repos build. The feature has `owner: jonathango98`, so only Jonathan builds it: `/pick-task` lists its pieces as RESERVED, and CODEOWNERS gives him its code paths (ENG-114). `blind_box.stock_total` and `prizes.categories` leave `game-config.yaml`. Foundation changes need Jonathan's approval (ENG-080).
- Why: Jonathan's call: none of the five is needed for the app to work. For the photobooth, players get points with no usher at the booth, and the big screen shows the booth's photos, with admin approval as the consent check (SAFE-024).
- Rule IDs: PRD-011, PRD-053, GAME-068, GAME-069, GAME-072, GAME-076, GAME-110, GAME-092, SAFE-038, SAFE-024, SAFE-025, GAME-042, GAME-113, ARCH-039, API-004, API-008, API-009, DATA-028, DATA-029, UI-040, DEC-078, DEC-079, ENG-087, ENG-114, ENG-088, ENG-108
- Status: Done
- PR: #89

## 2026-11-04 · feat/journal-share-review · Claude Opus 5.5 / @jonathango98

- What: Builds `journal.share-review`. Players choose who can read each note (Just me, Shared with my name, Shared anonymously) on the Journal form, with the UI-031 note, and can change it later from each card on their Journal list. Write on Home now opens that list, with Write a takeaway on top, and it stays open while the game is off so players can read their notes (DEC-077, GAME-108). Admins open Review notes from the console: tabs for waiting, approved, rejected, and hidden with counts, the writer's name and church on every note, and Approve, Reject, Hide, or Approve again, each with an audit row. A rejected or hidden note can only go private. The Takeaways page (`/summary`) shows approved shared notes to signed-in players, newest session first. Migration 0011 rebuilds the takeaway table with a random `public_id` and lets a private note keep a reject or hide. PR previews get an ended Example Ended Session and four fake shared notes, two approved and two waiting. Foundation: GAME-031, SAFE-040, SAFE-041, the takeaway table, two routes, a try_it step, UI-036, DEC-076, and DEC-077 (needs Jonathan's approval, ENG-080).
- Why: Next piece in the journal feature, due 2027-01-08 (PRD-054), and the last one, so the Journal row leaves Planned. It unlocks `recap.screen`. Jonathan chose the sharing rules in DEC-076.
- Rule IDs: GAME-031, SAFE-007, SAFE-008, SAFE-009, SAFE-017, SAFE-028, SAFE-029, SAFE-040, SAFE-041, SAFE-042, UI-031, UI-036, UI-038, DATA-003, DEC-076, DEC-077, ENG-108, ENG-113, AI-042, AI-044, AI-047
- Status: Done
- PR: #87

## 2026-11-04 · docs/dec-074-confirmed · Claude Opus 5.5 / @jonathango98

- What: Logs the game director's confirmation of DEC-074 as DEC-075. GAME-085 and `leaderboard.in_app_leaderboard` are now LOCKED. The 10 places and the 50% cutoff stay PROPOSED and are listed for review after Playtest 1. Needs Jonathan's approval (ENG-080).
- Why: DEC-074 was PROPOSED until the game director confirmed it.
- Rule IDs: GAME-085, DEC-074, DEC-075, ENG-087
- Status: Done
- PR: #86

## 2026-11-04 · feat/leaderboards-in-app · Claude Opus 5.5 / @jonathango98

- What: Builds `leaderboards.in-app`, switched on. Home shows a frosted pill under the score with the player's own standing: "You're #N" in the top `in_app_rank_top_n` places (always, even in a small game), else "You're in the top X%" rounded up down to `in_app_percent_cutoff`, else nothing. Same order and tie rule as the main screen. Phones still show no leaderboard and no other player's score. Foundation: two new config keys and `in_app_leaderboard: true`, GAME-085 reworded, SAFE table Score row, feature tree piece text, DEC-073 and DEC-074 (needs Jonathan's approval, ENG-080). Design canvas Home board shows the pill (v99).
- Why: Next ready piece in the feature tree, due 2026-12-18 (PRD-054). Jonathan chose own standing only, nothing for the bottom half, and turned it on for v1 (DEC-074, PROPOSED until the game director confirms).
- Rule IDs: GAME-084, GAME-085, DEC-040, DEC-073, DEC-074, SAFE-016, SAFE-028, UI-036, UI-050, AI-013, AI-042, AI-044
- Status: Done
- PR: #85

## 2026-11-05 · fix/journal-test-session-label · Claude Opus 5.5 / @jonathango98

- What: The Journal form browser test finds the session radio by its value instead of its label, and checks that exactly one session is picked.
- Why: In the full two-browser run, staff tests add "Example Session 1 webkitb" to the shared test database, so the label matched two radios and the WebKit run failed.
- Rule IDs: GAME-036, AI-042
- Status: Done
- PR: #84

## 2026-11-04 · feat/journal-notes · Claude Opus 5.5 / @jonathango98

- What: Builds `journal.notes`. New `takeaway` table (migration 0010) and journal service: a player writes a private note for a session an admin has ended, words are counted on the server, and the first note per session earns `points.journal_takeaway` through the points service. Later notes for the same session save with no points. Notes are refused while paused or off. `/journal/new` offers ended sessions with a live word count, `/journal` lists only your own notes. Retention deletes takeaways. Foundation: DEC-072 allows many takeaways per session, removes DATA-023, and rewords GAME-030 (needs Jonathan's approval, ENG-080). Test fixtures now point back at their own database after app start, which also fixes 3 skeleton tests that failed when run alone.
- Why: Next ready piece in the feature tree, due 2027-01-08 (PRD-054). Jonathan asked for more than one note per session, with points once.
- Rule IDs: GAME-030, GAME-031, GAME-033, GAME-034, GAME-035, GAME-036, DATA-023, DATA-027, DEC-072, SAFE-007, SAFE-014, SAFE-016, AI-041, AI-042, AI-044
- Status: Done
- PR: #83

## 2026-11-04 · feat/feature-tree-no-lines · Claude Opus 5.5 / @jonathango98

- What: The feature tree map on Pages now opens with no piece picked: every piece shows at full strength and no lines are drawn. Picking a piece draws only the lines to what it needs and what it unlocks, as before. Clicking the same piece again, clicking an empty spot on the map, or pressing Esc goes back to the whole tree. Before, the page opened with `points.audit-log` picked and drew every line at once. New test `test_eng_110_map_draws_lines_only_for_the_picked_piece`.
- Why: Jonathan asked for a default view that shows everything without the lines, and a way to deselect a piece back to it.
- Rule IDs: ENG-110, AI-042, AI-044
- Status: Done
- PR: #82

## 2026-11-04 · fix/55-migration-number-reuse · Claude Opus 5.5 / @jonathango98

- What: Fixes issue #55. `migrate()` in `app/db.py` now reads each recorded migration's name as well as its number. Before applying anything, it checks every recorded number against the file with that number, and stops with a `DatabaseError` naming both files when they differ ("Migration 0002 is recorded as 0002_old.sql but the file is 0002_new.sql. Reset this database or fix the numbering."). Before, the runner skipped the new file without a word. No schema change: `schema_migration.name` already existed. Staging and production are unaffected because their recorded names match. New test `test_eng_050_stops_when_a_recorded_number_has_a_different_file` replays the #49 preview: it failed first with `table old already exists`, and passes now. A recorded number with no file at all is still skipped silently, which the issue does not cover.
- Why: Picked through `/pick-task`. Issue #55: a renumbered migration on the #49 preview was skipped, so the app could start with a missing table.
- Rule IDs: DATA-040, ENG-050, AI-042, ENG-101, ENG-108, ENG-109
- Status: Done
- PR: #81

## 2026-11-04 · feat/leaderboards-screen · Claude Opus 5.5 / @jonathango98

- What: Builds `leaderboards.screen`. New `app/services/leaderboards.py` ranks players and churches from the point ledger, storing nothing (DATA-030). Player rows read only first name, last initial, and church (GAME-086, GAME-088, SAFE-004), with under-18 players listed like everyone (SAFE-019). Church score is the shrunk average (sum + k x overall average) / (n + k) over active players, k from config (GAME-081, GAME-089). Agreed with @jonathango98 before building: a player is active when their points from anything but joining add up to more than 0, so a fully revoked award doesn't count; churches rank by the exact score, shown rounded half up, and the tie-break (GAME-084) applies only to exact ties. Ties go to the earlier latest award, then the earlier ledger row. A church needs `church_min_players` active players (GAME-082), and each board shows `main_screen_top_n` rows (GAME-083). Any unknown `church_score_denominator` or `tie_break` value stops the app at start. `/screen/players` and `/screen/churches` show the boards, and the off view still replaces them while the game is off (GAME-087). The boards follow the Mix main screen leaderboard mockups (DEC-035): "Player leaderboard" and "Church leaderboard" in a title column on the left, without the mockups' explainer lines (@jonathango98 asked to drop them), and frosted pill rows on the right with a serif rank, a dot in one of the six bloom colors per church, and the score in gold. Rows are one line each with long church names cut off, so a full board fits a 1080p screen (UI-041). Font sizes are multiples of `min_text_px_1080p`, so none falls below it. Every main screen view also gets the mockups' frame: faint bloom streaks and grain on the dark background, white corner marks, and a white serif brand. `points.JOIN_REASON` names the join reason for both services. PR previews add Test Player 3 to 5 in Example Church A and Test Player 6 in Example Church B, with example points given through `points.award` with audit rows (ENG-113, AI-041, AI-047). Test Player 1 and 2 keep only their join points, so other pieces' hand tests are unchanged. Tests: 20 service tests, 9 route tests, and browser tests at 1920x1080 and 360px in Chromium and WebKit, no console errors. The new 1080p browser test uses Playwright's fake clock to turn the screen, because the 15 second rotation timer sometimes doesn't fire in headless browsers. The existing `test_ui_041_main_screen_at_1080p_is_dark_big_and_takes_turns` still waits on the real timer and can hang in WebKit on `main` too.
- Why: Picked through `/pick-task`. Due 2026-12-18. Unlocks `leaderboards.in-app`.
- Rule IDs: GAME-081, GAME-082, GAME-083, GAME-084, GAME-086, GAME-087, GAME-088, GAME-089, SAFE-004, SAFE-019, DATA-030, UI-041, UI-043, AI-041, AI-042, AI-044, AI-047, ENG-101, ENG-108, ENG-113
- Status: Done
- PR: #80

## 2026-11-03 · feat/checkin-sessions · Claude Opus 5.5 / @marcjason2012

- What: Builds `checkin.sessions`. Migration 0007 adds `session` (title, optional `starts_at`, `checkin_open_minutes` required with a start time, no rooms) and `check_in` with both DATA-022 uniques, which `checkin.window` fills. `app/services/sessions.py` adds and edits sessions and ends one. Start times are typed in `game.timezone` and saved in UTC. End session sets `ended_at`, sets `checkin_closed_at` if empty, and turns a paused game on, with the audit rows, in one transaction. `game_state.change_in_transaction()` lets it reuse the Start button's audited change. Agreed with @marcjason2012 before building: an off game stays off, and a session that already ended changes nothing, so a second press never resumes a re-paused game. New `GET`/`POST /admin/sessions` and `POST /admin/sessions/{public_id}/end` (both in 06), admin only, linked from the admin console. End session asks first and swaps the list with HTMX. Retention deletes `check_in` and keeps `session`. PR previews seed Example Session 2 with no start time (ENG-113). Checked at 360px in Chromium and WebKit.
- Why: Picked through `/pick-task`. Due 2026-12-04. Unlocks `game-state.auto-pause`, `checkin.window`, and `journal.notes`.
- Rule IDs: DATA-014, DATA-022, DATA-003, DATA-004, GAME-021, GAME-024, GAME-026, GAME-036, GAME-105, GAME-110, OPS-002, ARCH-040, ARCH-050, SAFE-014, SAFE-037, API-001, API-007, AI-042, AI-044, ENG-101, ENG-108, ENG-113
- Status: Done
- PR: #76

## 2026-11-01 · feat/connections-meet · Claude Opus 5.5 / @OwenTjandra

- What: Builds `connections.meet`. `POST /scan` checks a scanned My Code on the server (ARCH-026): the payload must be a player code (ARCH-020, else `NOT_A_CODE`), not your own (GAME-014, 400 `BAD_INPUT`, since 06 has no code of its own for it), signed and current (ARCH-022, else 410 `CODE_EXPIRED`), for a real player (404 `NOT_FOUND`), and the game must be on (GAME-102, GAME-108, 423). It then saves the pair low id first with one random question from `icebreaker.categories` and the same church flag, in one `BEGIN IMMEDIATE` write, so two phones scanning each other at once save one row and the other gets 409 `ALREADY_CONNECTED` (GAME-013, GAME-018, GAME-019). No points yet: they come with `connections.answers` (GAME-016). The scanner shows the other player's first name, church, and question (SAFE-004), with Open icebreaker as the one main button (UI-035). `/connections/{id}` shows the pair's question to the two players only, and a 404 to anyone else (SAFE-006). My Code polls `/code/incoming` and shows a note with the same question when someone scans it, without a tap, and never twice (API-030, API-032). Scanned codes are read by `players.public_id_from_scan`, shared with the usher console (#68), so both refuse the same codes the same way. PR previews also get Test Player 2 in Example Church B with the preview PIN, so the hand test has two players from different churches, and no pair is seeded so the first scan is new (ENG-113, AI-047). Foundation, needing Jonathan's approval (ENG-080): `qr.incoming_poll_seconds` (3) in `game-config.yaml` 1.7.0, since ARCH-074 keeps polling intervals in config, and its mention in API-030 (`06-api-and-screens.md` 1.8.1). Tests: 29 service tests, 23 route tests, and browser tests for a scan and the My Code note. Browser check at 360px in Chromium (three fake players on the real app) and WebKit, no console errors.
- Why: Picked by Owen from the feature tree. Due 2026-12-04 and unlocks 4 pieces.
- Rule IDs: GAME-013, GAME-014, GAME-017, GAME-018, GAME-019, GAME-102, GAME-108, ARCH-020, ARCH-022, ARCH-026, ARCH-074, API-005, API-020, API-030, API-032, SAFE-004, SAFE-006, SAFE-043, UI-035, AI-044, AI-047, ENG-113, ENG-080, ENG-087, ENG-101, ENG-108
- Status: Done
- PR: #70

## 2026-11-04 · feat/error-page · Claude Opus 5.5 / @jonathango98

- What: A 404 shows a friendly full page (`app/templates/error.html`) with an icon, "Page not found", "We couldn't find that.", and `data-error-code="NOT_FOUND"`, instead of `{"detail":"Not Found"}`. A server crash shows "Something went wrong" with no details instead of plain text, and the server still logs it. The button goes to Home when the session cookie is valid, or to Log in when not, read from the cookie only, so it works even if the database failed. HTMX requests still get the small error partial. Other HTTP errors keep FastAPI's default. The main screen's wrong key test now checks that a wrong key looks exactly like any unknown page (ARCH-037).
- Why: Jonathan saw the raw JSON on a mistyped staging link.
- Rule IDs: API-005, API-021, ARCH-037, UI-051, UI-003, DEC-061, AI-042, AI-044
- Status: Done
- PR: #78

---

## 2026-11-04 · feat/screen-main · Claude Opus 5.5 / @jonathango98

- What: Builds `screen.main`, changed with Jonathan's answers (DEC-069 to DEC-071). The main screen at `/screen` needs no login: its link carries a secret key from `SQ_SCREEN_KEY`, and a wrong or missing key, or no key set on the server, gets 404 (ARCH-037). Responses send no referrer and ask not to be indexed. While the game is on or paused it takes turns every `main_screen.rotate_seconds` through `/screen/players`, `/screen/churches`, `/screen/takeaways`, and `/screen/photobooth`, each loaded fresh and saying coming soon until `leaderboards.screen`, `recap.screen`, and `screen.photobooth` fill them in. A failed load keeps the last view and asks again at the next turn. While off it shows "Side Quest is offline" or the recap placeholder, picked by an admin on a new Main screen panel on the admin console (`POST /admin/screen-off-view`, audit logged, UI-044), which also shows the full link. Dark screen tokens, text sized from `main_screen.min_text_px_1080p` and scaled to the screen, slow fade in, none with Reduce Motion (UI-041 to UI-043). Migration `0008_add_screen_off_view.sql` (0007 is taken by #76). Foundation: UI-040, GAME-087, SAFE-013, SAFE-018, ARCH-035 (LOCKED) and ARCH-037, API-031, GAME-024, GAME-027, GAME-028 changed; UI-044, OPS-007, SAFE-038 (OPEN) added; `poll_seconds` replaced by `rotate_seconds`; `checkin.hall` and `recap.screen` reworded; new piece `screen.photobooth`, locked by SAFE-038. Screen mode and `POST /admin/screen-mode` are gone.
- Why: Jonathan wants the main screen to run all day with no login, also on the TV outside the hall, so pause no longer hides it. The hall check-in page gets its own admin-made link, so nobody can check in from outside the hall (DEC-070). Photobooth pictures wait on a consent decision (SAFE-024).
- Rule IDs: ARCH-035, ARCH-037, UI-040, UI-041, UI-042, UI-043, UI-044, API-031, ARCH-074, ARCH-050, GAME-087, SAFE-013, SAFE-018, SAFE-038, OPS-007, DEC-069, DEC-070, DEC-071, ENG-087, ENG-108
- Status: Done
- PR: #77

## 2026-10-31 · feat/look-screens · Claude Opus 5.5 / @chrnso

- What: Builds `look.screens`. Home follows the Mix mockup: the big serif score with "points" under it, the Next box bar with its numbers, viewfinder corners, and a frosted settings gear, then in the lower half the black Meet friends button, Write (with its points pill) beside Read, and Claim box. The pill and box size come from `game-config.yaml`, and the box progress is a pretend 0 with no "ready" count until `home.pages`. My Code puts the QR on a white card with a timer bar that drains until the code changes, starts partway when the page opens mid-window, restarts with each new code, and stays still with Reduce Motion on. Its caption says "Show a friend" and keeps the screen brightness tip (07 section 3). The black Scan button has a scan icon. The summary page shows takeaway cards grouped by session, newest first, with first name and church or Anonymous, from an obviously fake placeholder list until `journal.share-review`. The mockup's sample names were full real-looking names, so the placeholders use first names and Example churches (SAFE-004, SAFE-031). The volunteer also asked for the Journal form's look: look only, still switched off until `journal.notes`, with the session name under the title, the takeaway box and share choices on a frosted card, a word count with the minimum from `game-config.yaml`, thin lines between the choices, and the UI-031 note. Switched-off buttons are now frosted with gray text instead of faded black. Fixes a layout bug from #62: the Join Yes and No grid applied to every form section and squeezed the icebreaker form into two columns. It now applies only to a question on a form card. Also at the volunteer's request: the Journal form has a frosted Cancel back to Home (UI-039), the Takeaways page has a Back to home link at the top (UI-030, DEC-062), and Open Box (look only, until `home.pages`) has the title Claim box (DEC-062) over "0 ready", three box tiles with their points from `game-config.yaml` (GAME-070, GAME-071), a How to claim card, and the black My Code button, with no boxes left counter (GAME-077). The journal list (look only, until `journal.notes`): Back to home, the black Write a takeaway button, and the player's notes as takeaway cards by session, newest first, each with who can read it and its review status in words and its points from `game-config.yaml`, from an obviously fake placeholder list (GAME-031, SAFE-007, SAFE-031). Quests (look only, until `home.pages`): seven quests on one frosted card, each with a serif title, a short how, a pretend progress line (0 friends, 0 done, None yet), and its points from `game-config.yaml`, with Join the game as plain Done text (DEC-062). DEC-062 wording: Home's Write and Read say "A journal" and "All journals" and the tile and the box page say Claim box, Scan gets Back to My Code above the title (the off-state button below is gone, so there is one), and the Journal form says Submit with its points pill, with the page title labelling the text box in place of a visible Takeaway label (UI-039, UI-053). Home says "Hi, <first name>" over the score (UI-036, DEC-062), from the logged-in player's own row. The player <head> links (tokens.css, player.css, htmx) now carry a fingerprint of each file (`static_url`), so phones fetch new styles right after a deploy instead of a saved old copy. Rebased on paused mode (#72): Home's tiles and My Code's Scan button switch off under the same rules, in the frosted switched-off style, and only Home shows the score (#61). Viewfinder corners are now a class any top bar can use. The Home and My Code tests that matched exact HTML now check the same rules without it. New tokens not yet in the doc: `--font-size-points-label`, `--score-hero-tracking`, `--font-size-tile`, `--font-size-tile-main`, `--tile-min`, `--tile-main-min`, `--progress-max`, `--color-surface-faint`, `--font-size-caption`, `--qr-timer-height`, `--font-size-takeaway`, `--font-size-form-title`, `--textarea-min`, `--box-tile-min`, `--font-size-box-number`, `--font-size-greeting`, `--font-size-quest-title`, `--quest-row-min`.
- Why: Unlocked by `look.base`, due 2026-11-27, and the volunteer asked for the Home and My Code mockups.
- Rule IDs: ENG-108, ENG-112, UI-036, UI-037, UI-038, DEC-037, GAME-030, GAME-031, UI-031, UI-039, GAME-070, GAME-071, GAME-073, GAME-074, GAME-077, UI-003, UI-009, UI-035, UI-051, UI-055, SAFE-004, SAFE-031, AI-013, ENG-101
- Status: Done
- PR: #64

## 2026-11-02 · feat/paused-screens · Claude Opus 5.5 / @OwenTjandra

- What: Changes GAME-102 with Jonathan's OK (DEC-068): while paused, players see only Home with their score, log in, and sign up. Every other player page shows "Back after the session." with a Home button, Read and Open Box on Home are greyed out with the play buttons, and `/code/qr` returns 423 `PAUSED`, so an open My Code page drops its code at the next refresh. Nothing changes while off, because Sunday blind box claims need My Code (GAME-078). Stacked on #67.
- Why: Owen asked for pause to really stop play, so phones go away during sessions. Every usher scan is already refused while paused, and ushers can still find a player by name (GAME-112).
- Rule IDs: GAME-102, DEC-068, UI-033, API-006, API-020, GAME-078, GAME-108, GAME-112, ENG-087
- Status: Done
- PR: #72

## 2026-11-02 · chore/ready-backups · Claude Opus 5.5 / @jonathango98

- What: Builds `ready.backups`. Railway volume backups run Daily, Weekly, and Monthly on production and Daily on staging. A restore on staging brought back the data from the backup: a player who joined after it was gone, `PRAGMA integrity_check` printed ok with WAL on, and the app was back about 50 s after Deploy. A single backup and a detached volume can both be deleted, which answers the DEC-053 check, but Railway keeps a deleted volume about 48 hours (accepted, DEC-067). New `docs/backups.md` has the steps to check, restore, and delete. The retention cleanup's manual steps now include deleting the old volume a restore leaves detached. ARCH-053 and the runbook link to the doc (protected files, needs Jonathan's approval).
- Why: Picked through `/pick-task`. Due 2027-01-08. The game day checklist needs backups running and a restore tested.
- Rule IDs: ARCH-053, ARCH-052, ARCH-016, SAFE-014, DEC-049, DEC-053, DEC-067, OPS-042, ENG-087, AI-042, ENG-101, ENG-108
- Status: Done
- PR: #75

## 2026-11-02 · chore/ready-load-test · Claude Opus 5.5 / @jonathango98

- What: Builds `ready.load-test`. `python -m scripts.load_test --base-url ...` makes `load_test.signups` fake players join over `load_test.signup_spread_seconds`, then keep My Code open for `load_test.play_minutes`. It prints p50/p95/max and why each request failed, then PASS or FAIL against `load_test.p95_target_ms`. A failed My Code refresh is retried once like the page (DEC-031). It refuses any host not in `LOAD_TEST_ALLOWED_HOSTS`. Scans and main screen polling join the test with their pieces. It also fixes what the test found. My Code: each player refreshes a fixed 0 to `qr.refresh_spread_seconds` after the code changes, from their public ID, instead of every phone in the same second. Their shown code is at most that late and still accepted (ARCH-022). On a PR preview, `/code/qr` p95 went from 1,108 ms to about 220 ms with 300 phones. Sign-up: 1 of 4 preview runs had 20 joins fail with `database is locked` after a 5 to 8 s stall with the CPU idle, so the write lock wait goes from 5 s to 15 s, and a sign-up save slower than 1 s logs its lock wait and write time (timings only, ARCH-051). DEC-066: the load test may run on a PR preview, not only staging, so ARCH-071 says so.
- Why: Picked through `/pick-task`. Due 2027-01-08. The Day 1 stage intro must hold up before Playtest 2.
- Rule IDs: ARCH-070, ARCH-071, ARCH-072, ARCH-074, ARCH-022, GAME-001, API-030, DEC-031, OPS-030, ARCH-013, ARCH-051, DEC-066, AI-013, AI-042, AI-044, ENG-101
- Status: Done
- PR: #73

## 2026-11-02 · feat/ready-rate-limits · Claude Opus 5.5 / @jonathango98

- What: Builds `ready.rate-limits`. `app/auth/rate_limit.py` counts tries per address in memory over the last minute (one replica, ARCH-010), with limits from `auth.login_ip_limit_per_minute` and `auth.signup_ip_limit_per_minute`. Every `POST /login`, every `POST /staff/login` (own counter, same limit), and the final `POST /join` step are counted. Over the limit, the form shows 429 `RATE_LIMITED` before any PIN or password is checked, so the account lockout (SAFE-022) is untouched. The address comes from Railway's `X-Real-IP`: on the PR 71 preview, the last `X-Forwarded-For` entry was a rotating Railway edge node, and Railway replaced faked values of both headers. Checked on the preview: 60 wrong logins then 429, with faked headers on every try. No new dependency.
- Why: Picked through `/pick-task`. Due 2027-01-08. Stops one common PIN being tried against every account.
- Rule IDs: ARCH-031, SAFE-022, AI-042, AI-044, ENG-101, ENG-108
- Status: Done
- PR: #71

## 2026-11-02 · feat/game-state-controls · Claude Opus 5.5 / @OwenTjandra

- What: Builds `game-state.controls`. The admin console has Start, Pause, and Off buttons that post to `POST /admin/game-state` and swap the panel in place with HTMX. Off asks to confirm. `game_state.change` saves the new state and an audit row (`game_on`, `pause`, `game_off`) in one transaction, and pressing the current state writes nothing. Ushers get 403 `WRONG_ROLE`, and an unknown state gets 400 `BAD_INPUT`. Every player page with the bottom bar shows "Game paused" while paused and "The game is closed right now." while off, read fresh on each page. While off, `GET /join` says sign-up is closed instead of showing the form. While the game is not on, Meet friends, Write, and the Scan button are greyed out and the Scan page shows a short note instead of the camera. My Code, Read, and Open Box stay open (GAME-102). While paused, player pages get the gray paused look (`--color-bg-paused`). Three route test fixtures now start the app, so pages can read the game state.
- Why: Picked by Owen with `/pick-task`. Due 2026-12-04 and unlocks 5 pieces, including `screen.main` and `checkin.sessions`.
- Rule IDs: GAME-100, GAME-101, GAME-102, GAME-104, GAME-108, GAME-110, OPS-001, ARCH-035, ARCH-038, ARCH-040, ARCH-042, ARCH-050, API-002, API-003, API-005, UI-033, AI-044, ENG-101, ENG-108
- Status: Done
- PR: #67

## 2026-11-02 · feat/usher-console · Claude Opus 5.5 / @marcjason2012

- What: Builds `usher.console`. `GET /usher/players` lets ushers and admins find a player by first, last, or full name and pick them. `POST /usher/scan` checks a scanned My Code on the server (ARCH-026) and answers with the same player card, or `NOT_A_CODE`, `CODE_EXPIRED`, or `NOT_FOUND`. It saves nothing. The usher console has the scanner, and `scanner.js` sends codes to the server only on a page with a scan form, so the player Scan page is unchanged. Results and the card show first name, last initial, and church only (DEC-065), and the query never reads the under-18 answer or PIN hash. An empty search lists nobody. `app/access_log.py` strips query strings from the server's access log, because the search text is in the URL and logs must never hold a last name. PR previews seed an adult Test Player 1 when `SQ_PREVIEW_PLAYER_PIN` is set (ENG-113). Protected changes: the route in `06-api-and-screens.md` (1.8.0) and DEC-065 in `13-decisions.md` (1.29.0).
- Why: Picked through `/pick-task`. Due 2026-12-04 and unlocks `explore.booths`, `explore.items`, and `blind-box.handout`.
- Rule IDs: GAME-112, ARCH-020, ARCH-022, ARCH-025, ARCH-026, GAME-113, SAFE-004, SAFE-019, SAFE-028, ARCH-035, ARCH-051, API-001, API-004, API-005, API-007, DEC-063, DEC-065, ENG-087, ENG-101, ENG-108, ENG-113, AI-047
- Status: Done
- PR: #68

## 2026-11-01 · chore/preview-staff-seed · Claude Opus 5.5 / @jonathango98

- What: Every PR preview makes a test admin `test-admin-1` and a test usher `test-usher-1` when it starts, so staff pages can be hand-tested without running commands in each preview. Passwords come only from the Railway variables `SQ_PREVIEW_ADMIN_PASSWORD` and `SQ_PREVIEW_USHER_PASSWORD`, never the repo. An unset variable skips that account, and an existing account is never changed. New rule: the PR that makes a piece work also adds fake example data for it to the preview startup (ENG-113 in `16-feature-tree.md` 1.7.0, AI-047 in `10-ai-agent-rules.md` 1.6.0, DEC-064 in `13-decisions.md` 1.28.0, `AGENTS.md` 1.6.0, `CONTRIBUTING.md` 1.6.0, and a PR template checkbox), all needing Jonathan's approval (ENG-080). 7 new tests.
- Why: Jonathan asked so PR #67 and later staff pieces can be hand-tested on their previews (ENG-112).
- Rule IDs: ARCH-017, SAFE-030, SAFE-031, ARCH-035, ARCH-036, ENG-113, AI-047, DEC-064, ENG-087, ENG-101
- Status: In progress
- PR: #69

## 2026-11-01 · feat/staff-login · Claude Opus 5.5 / @OwenTjandra

- What: Builds `staff.login`. `GET` and `POST /staff/login` take a username and password with a CSRF token. An unknown username, a wrong password, and a switched-off account all get the same message after the same hashing work, and the password is never sent back (ARCH-036, ARCH-038). A separate signed cookie, `__Host-sq_staff`, holds the staff id and the time it was issued, signed for a different purpose than the player cookie so neither passes as the other. The server refuses it after `auth.staff_session_hours` (24), not only the browser (DEC-063). `require_role("usher")` and `require_role("admin")` guard every staff page: logged out goes to `/staff/login` (303, or `HX-Redirect`), an usher on an admin page gets 403 `WRONG_ROLE`, admins can open usher pages, and an account switched off after logging in is logged out on its next page (ARCH-035). Plain `/usher` and `/admin` consoles show who is logged in, with Log out; the real tools come with their own pieces. `POST /logout` also clears the staff cookie and sends staff back to `/staff/login`. No lockout after wrong staff passwords yet (DEC-063). Foundation: the two routes and the screen in `06-api-and-screens.md` 1.6.0, DEC-063 in `13-decisions.md` 1.25.0, and `auth.staff_session_hours` in `game-config.yaml` 1.5.0, all needing Jonathan's approval (ENG-080). 29 route tests and a browser test at 360px in Chromium and WebKit.
- Why: Picked by Owen after `staff.accounts`, stacked on it as Jonathan asked. Due 2026-11-20 and unlocks the admin, usher, check-in, and game switch pieces.
- Rule IDs: ARCH-034, ARCH-035, ARCH-036, ARCH-038, API-001, API-002, API-004, API-005, DEC-063, ENG-087, AI-044, ENG-101, ENG-108
- Status: Done
- PR: #58

## 2026-11-01 · feat/points-score · Claude Opus 5.5 / @marcjason2012

- What: Builds `points.score`. Sign-up saves the player and their join points in one transaction, through a new `points.award_join`, the only award allowed while paused. Home now shows the real score from the ledger. Only Home shows the score (DEC-062): the top bar on every other player page shows just Side Quest, linking to Home, and `--font-size-score` is no longer used on player pages. While the game is off, `POST /join` refuses with `GAME_OFF` on the form and saves nothing. If `join.points_while_paused` is turned off, a player who joins during a pause gets no join points, then or later. `create_player` now takes the config, and the PIN is hashed before the write lock.
- Why: Due 2026-11-20. Players couldn't see any points yet, because the score was a placeholder 0.
- Rule IDs: UI-030, DEC-062, GAME-003, GAME-004, DATA-027, DATA-030, GAME-040, GAME-044, GAME-102, GAME-108, API-020, ARCH-013, ARCH-040, ARCH-041, AI-013, AI-041, UI-032, SAFE-016, SAFE-021, ENG-101, ENG-108, ENG-110
- Status: Done
- PR: #61

## 2026-10-31 · chore/look-base-done · Claude Opus 5.5 / @chrnso

- What: Marks `look.base` Working. Moves it out of README In progress and adds it to the Player screens row in Working, in plain words. Regenerates the feature tree map, so `look.screens` unlocks.
- Why: PR #62 merged after Jonathan's approval, but the move to Working was left for after the hand test on a phone, which needed a PR preview (ENG-108, ENG-112).
- Rule IDs: ENG-100, ENG-103, ENG-108, ENG-109, ENG-112
- Status: Done
- PR: #63

## 2026-10-31 · docs/bloom-review-copy · Claude Opus 5.5 / @jonathango98

- What: Foundation catches up with the Mix design review (Design canvas v91). Only Home shows the score. Home gets "Hi, <first name>", "A journal" and "All journals" under Write and Read, and Claim box in place of Redeem box. The Journal form uses "Submit +20" with a Cancel button, and its page title labels the text box. Back links on the journal list, shared takeaways, and Scan. "Please select your church." Protected changes: UI-030, UI-036, new UI-039, UI-053, UI-057 in `07-design-system.md` (1.6.0), the `BAD_INPUT` row in `06-api-and-screens.md` (1.6.1), DEC-062 in `13-decisions.md` (1.26.0). Docs only. The player templates follow in a separate PR.
- Why: Design review comments on the Mix screens, answered by Jonathan.
- Rule IDs: DEC-062, UI-030, UI-036, UI-039, UI-053, UI-057, ENG-087
- Status: Done
- PR: #66

## 2026-10-31 · fix/login-redirect · Claude Opus 5.5 / @jonathango98

- What: Logged-out players who open any player page go straight to `/login` instead of seeing "Please log in first." The `LoginRequired` handler in `app/main.py` sends a 303 to `/login` on a page load, and 204 with `HX-Redirect: /login` on an HTMX request, so the My Code QR refresh moves the whole page instead of loading the login form inside the QR box. After login the player lands on Home. Protected changes: the `LOGIN_REQUIRED` row in `06-api-and-screens.md` (1.6.0) and DEC-061 in `13-decisions.md` (1.25.0). Staff pages follow once staff login (#58) merges.
- Why: The bare error left players with no way forward. Jonathan asked for a direct redirect.
- Rule IDs: DEC-061, API-002, API-005, ARCH-034, ENG-087
- Status: Done
- PR: #65

## 2026-10-31 · feat/staff-accounts · Claude Opus 5.5 / @OwenTjandra

- What: Builds `staff.accounts`. Migration `0006_create_staff_account.sql` (0005 is the point ledger) adds `staff_account` (05-data-model.md StaffAccount): `username` unique ignoring case, `role` only `usher` or `admin` (the screen role is a device mode, ARCH-037), `is_active`, `created_at`. `app/auth/password.py` hashes passwords with `hashlib.scrypt`, n=2**16, r=8, p=1 (64 MB, about 80 ms on a laptop), stronger than the PIN hash because a password has far more values; parameters are saved in the hash so they can change later. `app/services/staff.py` has `create_account`, which never changes an existing account, and `python -m app.services.staff create-admin <username>`, which reads the password only from `SQ_FIRST_ADMIN_PASSWORD` and never prints it or the hash. Running it twice makes one admin. `staff_account` is in retention's `KEEP_TABLES`, since staff are switched off by hand (OPS-042). Not in this PR: a minimum password length (no config value yet, needs Jonathan), foreign keys from `game_state.updated_by` and `point_ledger.created_by` to staff (each needs a table rebuild), and an audit row for the setup command (no staff actor exists before it runs). Rebased on `main` after #56, #59, #60, and #62.
- Why: Picked through `/pick-task`. Due 2026-11-20 and unlocks `staff.login`, which most admin, usher, and check-in pieces wait on.
- Rule IDs: ARCH-030, ARCH-035, ARCH-036, OPS-042, SAFE-030, ENG-101, ENG-108
- Status: Done
- PR: #57

## 2026-10-30 · feat/look-base · Claude Opus 5.5 / @chrnso

- What: Builds `look.base`. `tokens.css` holds the Mix values from `07-design-system.md` section 2, and `test_ui_001_tokens_match_design_doc` keeps the two the same. Every phone page gets the cream background with tilted bloom streaks and a film grain generated in the CSS, drawn by `body` pseudo-elements so it is decoration only and downloads no image file. The top bar shows "Side Quest" and the score in the system serif. The bottom bar is frosted glass with an icon and a label on each tab, at least 60px tall, and only the current tab is black. The main button is black with a gradient, every other button and card is frosted glass, and there is a gold points pill and a box progress bar that always shows its numbers. The QR panel and text fields are solid white, and helper text on the background is black, since muted gray is for white or glass only. Join, Pick a PIN, and Log in follow the Mix mockups: "Side Quest" and viewfinder corners at the top, the fields on a frosted card with the main button below, Yes and No side by side, big spaced PIN digits, centered links under the form, and errors as bold red text on white. Only wrappers and classes changed in those templates, no fields or form behavior. The PIN step has a frosted Back button that shows step 1 again with the name, church, and age answer kept, saves nothing, and never sends the PIN back (UI-032, SAFE-021). The shared login error now also states the lockout rule from `game-config.yaml` ("After 5 wrong tries in a row, an account locks for 60 minutes"), instead of the mockup's "3 tries left", which only a real account could show and so would say who has joined (ARCH-032, SAFE-022). A test-only `/_test/components` page shows every component. New tokens not yet in the doc: `--color-on-primary`, `--gradient-primary`, `--shadow-glass`, `--shadow-primary`, `--bloom-streaks`, `--bloom-overhang`, `--bloom-angle`, `--grain`, `--grain-opacity`, `--font-size-brand`, `--font-size-button`, `--glass-filter`, `--tab-min`, `--button-min`, `--press-scale`, `--progress-height`, `--color-track`, `--radius-field`, `--border-field`, `--radius-message`, `--font-size-pin`, `--pin-spacing`, `--viewfinder-size`, `--viewfinder-line`.
- Why: Ready in the feature tree, due 2026-11-27, and unlocks `look.screens`.
- Rule IDs: UI-001, UI-002, UI-003, UI-004, UI-006, UI-008, UI-009, UI-030, UI-035, UI-051, UI-052, DEC-035, DEC-036, API-001, AI-044, ENG-101
- Status: In progress
- PR: #62

## 2026-10-30 · chore/tree-map-zoom · Claude Opus 5.5 / @jonathango98

- What: The feature tree map page can zoom. Zoom out, zoom in, and Fit buttons sit next to the layout menu, Ctrl or ⌘ + scroll (and trackpad pinch) zooms around the cursor, and two fingers pinch-zoom on a phone. Test `test_eng_110_map_zooms_in_out_and_fits`.
- Why: Jonathan wants to zoom in and out of the tree. It is too wide to see at once.
- Rule IDs: ENG-110, ENG-109, AI-044
- Status: Done
- PR: #60

## 2026-10-30 · docs/feature-tree-slices · Claude Opus 5.5 / @jonathango98

- What: The feature tree is now built from slices (ENG-111): each piece that changes the server also builds the screen that shows it. The 66 pieces nobody had started are merged into 32, so the tree goes from 77 pieces to 43. A new size L (three to four sessions) is the cap (ENG-106). `try_it` is now numbered steps, and a person runs every step on the PR preview, on a real phone for player pages, before the PR leaves draft (ENG-112). AI-034, ENG-020, `AGENTS.md`, `CONTRIBUTING.md`, the PR template, `/pick-task`, `unlocked.py`, and the map all say the same. Working and In progress pieces (`staff.accounts`, `staff.login`) keep their IDs.
- Why: Backend pieces landed with nothing to tap. `game-state.core` works, but nobody can pause the game until the admin buttons exist. Jonathan wants bigger PRs and more hand testing on phones.
- Rule IDs: ENG-105, ENG-106, ENG-110, ENG-111, ENG-112, AI-034, ENG-020, ENG-087, DEC-060, AI-044. Protected files changed, needs Jonathan's approval (ENG-080)
- Status: Done
- PR: #59

---

## 2026-10-29 · feat/points-ledger · Claude Opus 5.5 / @marcjason2012

- What: Builds `points.ledger`. Migration `0005_create_point_ledger.sql` adds `point_ledger` from the PointLedger spec, with a unique index so a system award for the same record pays once (DATA-027), and checks that system awards are positive and name their record (GAME-004). `app/services/points.py` has `award()`, which checks the game state, writes the ledger row and an audit row in one transaction, and joins the caller's transaction when there is one, and `score()`, the ledger sum (DATA-030). The data cleanup now deletes `point_ledger` before `player` (SAFE-014). Amounts come from callers reading `game-config.yaml`. The photobooth per-day limit, join points while paused, manual awards, and showing the real score are left to their own pieces.
- Why: Due 2026-11-20 and unlocks 14 pieces, more than any other ready piece.
- Rule IDs: ARCH-040, ARCH-041, AI-040, AI-041, GAME-002, GAME-003, GAME-004, GAME-005, DATA-027, DATA-030, SAFE-014, AI-050
- Status: Done
- PR: #56

## 2026-10-29 · feat/ready-retention · Claude Opus 5.5 / @OwenTjandra

- What: Builds `ready.retention`. `app/services/retention.py` deletes every row in the player-linked tables (`DELETE_TABLES`: `audit_log`, `church_met`, `connection`, `player`, children first) in one transaction once the keep-until date has passed, and refuses before it. It removes the audit log's delete trigger, deletes, and restores the trigger before COMMIT (DATA-015), then writes one `retention_cleanup` audit row with totals only. Later runs keep earlier `retention_cleanup` rows, which hold no link to a person. Deleted rows can't be recovered: `secure_delete` zeroes them, then `VACUUM` and `wal_checkpoint(TRUNCATE)` clear free pages and the `-wal` file, and a test checks the raw bytes. A missing audit trigger stops with a clear error. `python -m app.services.retention` reports first and deletes only with `--confirm`. It never migrates, and refuses a database whose migrations don't match the code. `--as-of` pretends a later date on a local copy, staging, or a PR preview, and is refused on production. After deleting, it lists the manual steps: Railway backups, server logs, the real data folder, and staff accounts (ARCH-052, ARCH-053, OPS-042). Every table must be listed in `DELETE_TABLES` or `KEEP_TABLES` (`church`, `game_state`, `schema_migration`; `game_state.updated_by` is a staff id, not a player). A test fails when a new table is in neither, when a table linked to players (by foreign key or a player id column) is kept, or when the delete order is wrong. New config value `event.end_date` (PRD-022, DEC-059), with `game-config.yaml` 1.4.0, `01-product.md` 1.2.0, and `13-decisions.md` 1.23.0. The session cookie comment in `app/auth/session.py` no longer calls the retention date OPEN, and a test checks the 400-day cookie outlasts Wrapped.
- Why: Picked through `/pick-task`. Protects players after the event (SAFE-014).
- Rule IDs: SAFE-014, ARCH-034, ARCH-052, ARCH-053, OPS-042, DATA-015, DATA-040, WRAP-004, PRD-022, GAME-105, DEC-059, ENG-087, ENG-101, ENG-108
- Status: Done
- PR: #52

---

## 2026-10-29 · feat/connections-scanner-camera · Claude Opus 5.5 / @marcjason2012

- What: Builds `connections.scanner-camera`. The Scan page opens the back camera and reads QR codes with the browser's own detector, or `barcode-detector` 3.2.2 (ZXing 3.1.3) where there is none, such as iPhone Safari. The library and its `.wasm` are served from our server, pinned by version, with their MIT licenses. An `SQ1` code (prefix from `qr.format_version`) stops the camera and shows "Got it!"; any other code shows "This isn't a Side Quest code."; a blocked or missing camera shows "No camera" with Try again. 12 tests, including ZXing reading a real `SQ1` QR image. Checked on a real iPhone against a local copy over a hotspot. Android Chrome on a real phone and the Railway preview are not checked yet.
- Why: Due 2026-12-04 and unlocks 3 pieces: `connections.scan-save`, `checkin.scan`, and `usher.scan`.
- Rule IDs: ARCH-025, ARCH-004, UI-034, AI-021, AI-044
- Status: Done
- PR: #51

## 2026-10-29 · feat/game-state-core · Claude Opus 5.5 / @marcjason2012

- What: Builds `game-state.core`. Migration `0003_create_game_state.sql` adds the one-row `game_state` table (on, paused, or off). `app/services/game_state.py` reads the state fresh on every call and `require_game_on` refuses earning with 423 `PAUSED` or `GAME_OFF` and the messages from the API table. The row starts as `on`, since the foundation does not say a start state yet: Jonathan to confirm. `updated_by` has no link to staff until `staff.accounts` exists. Closing sign-up while off is left to `game-state.banner`. Tests use a test-only earning route until `points.ledger` adds real ones.
- Why: Due 2026-11-20 and unlocks 6 pieces, including the points ledger.
- Rule IDs: ARCH-041, ARCH-042, GAME-100, GAME-102, GAME-108, API-020, DATA-013, AI-050
- Status: Done
- PR: #49
## 2026-10-29 · test/53-join-tests-both-browsers · Claude Opus 5.5 / @marcjason2012

- What: The join and login browser tests add the browser's name to the fake last name ("Browser Player 1 webkit"), so `pytest tests/player --browser chromium --browser webkit` passes in one command. The logout test from #46 had the same problem and gets the same fix. Only `tests/player/test_join_page.py` and `tests/player/test_logout_button.py` change.
- Why: Issue #53. The test database lasts the whole run, so the second browser signed up the same name and got NAME_TAKEN, which is correct app behavior (DATA-016). The browser check asks for WebKit runs too (AI-044).
- Rule IDs: ENG-109, ENG-047, DATA-016, AI-044
- Status: Done
- PR: #54

## 2026-10-29 · feat/connections-table · Claude Opus 5.5 / @OwenTjandra

- What: Builds `connections.table`. Migration `0004_create_connection_tables.sql` adds `connection` (each pair stored low id first, unique, low < high, scanner is one of the pair, real players only) and `church_met` (unique per player and church, linked to the connection that earned it). `question_category` stays empty until `connections.icebreaker-question` sets it. Numbered 0004 because 0002 is the audit log (#47) and #49 needs 0003 for game state. No app code uses the tables yet; `connections.scan-save` will.
- Why: Picked through `/pick-task`. The scanner and the rest of the connections feature build on it.
- Rule IDs: DATA-020, DATA-021, DATA-001, DATA-003, DATA-004, GAME-011, GAME-013, GAME-014, SAFE-016, ENG-052, ENG-101, ENG-108
- Status: Done
- PR: #50

---

## 2026-10-28 · feat/ready-logout · Claude Opus 5.5 / @jonathango98

- What: `ready.logout`. `POST /logout` clears the signed session cookie on this phone only and goes to Log in. Home has a settings gear in the top bar (`<details>`, opens without JavaScript) with a red Log out form, CSRF token included, that asks "Log out on this phone?" first (HTMX `hx-confirm`, and without JavaScript it logs out straight away). Tests cover the confirm (Cancel stays logged in), the cookie clearing, player pages needing login after, a second phone staying logged in, the CSRF check, and the button at 360px in Chromium and WebKit.
- Why: Game day readiness piece from the feature tree, so a shared or borrowed phone can't keep playing as someone else.
- Rule IDs: ARCH-034, ARCH-038, API-002, API-007, UI-036, DEC-058, ENG-087, ENG-101, ENG-108. Foundation change (UI-036, DEC-058) needs Jonathan's approval
- Status: Done
- PR: #46

---

## 2026-10-28 · feat/points-audit-log · Claude Opus 5.5 / @OwenTjandra

- What: Builds `points.audit-log`. Migration `0002_create_audit_log.sql` adds the `audit_log` table, with checks that allow only known actor types, short action codes, and IDs, plus triggers that refuse any update, delete, or `INSERT OR REPLACE` of a row. `app/services/audit.py` has one `record()` function that writes inside the caller's transaction. The retention cleanup (SAFE-014) deletes by dropping and recreating the delete trigger in one transaction, which a test shows works. Nothing calls `record()` yet. Later pieces such as `points.ledger` and the admin tools will.
- Why: Picked through `/pick-task`. Every point award, admin action, and 49 later pieces depend on it.
- Rule IDs: ARCH-050, ARCH-051, DATA-015, DATA-001, DATA-004, SAFE-014, ENG-052, ENG-101, ENG-108
- Status: Done
- PR: #47

---
## 2026-10-29 · feat/tree-live-status · Claude Opus 5.5 / @jonathango98

- What: The feature tree map on GitHub Pages works out each piece's status live in the browser, from the README and OPEN decisions on `main` and from every open PR's README Project status. A piece named in an open PR, and not Working on `main`, shows In progress with "#N" on its box and a link to the PR in the side panel. It uses 2 GitHub API calls per visit. If GitHub can't be reached, the page keeps the status built in when it was published and says so. The workflow is unchanged, and `docs/feature-tree.md` still reads only the README. Browser tests fake GitHub, so they need no network.
- Why: A claim lives on the PR branch until it merges, so the map showed claimed pieces (`ready.logout` in #46, `points.audit-log` in #47) as Ready and two people could pick the same one.
- Rule IDs: ENG-101, ENG-107, ENG-108, ENG-109, ENG-110, AI-044
- Status: Done
- PR: #48

## 2026-10-28 · docs/checkin-before-session · Claude Opus 5.5 / @jonathango98

- What: Session check-in moves to before the session. It opens on its own a number of minutes before the start time (set by an admin per session) and closes at the start time. Sessions with no start time get an Open check-in button. End session now only resumes the game, opens takeaways, and closes any open check-in. The hall screen shows a countdown to the close. New Session fields `checkin_open_minutes` and `checkin_opened_at`, new route `/admin/sessions/{id}/open-checkin`, new tree piece `checkin.open`, and `checkin.auto_close_minutes` is dropped from config.
- Why: Jonathan wants players to check in when they arrive, rewarding being on time.
- Rule IDs: GAME-021, GAME-024, GAME-026, GAME-027, GAME-028, DATA-014, OPS-002, OPS-006, DEC-057, ENG-087
- Status: Done
- PR: #45

---

## 2026-10-28 · docs/build-timeline · Claude Opus 5.5 / @jonathango98

- What: Every feature has a `due` Friday in `feature-tree.yaml`, with a week-by-week table in `12-team-timeline.md` (new PRD-054), so all features are done by 2027-01-15, about a week before the feature complete gate and Playtest 1. Game day readiness moves to January build. `/pick-task` sorts ready pieces by due date, marks late ones, and no longer asks about Claude Pro vs Max (everyone is on Pro). The feature tree map (docs and the interactive page) is laid out by due week, with a By step toggle and Late tags.
- Why: Jonathan asked for a timeline that finishes before Playtest 1 and a picker that follows it.
- Rule IDs: PRD-054, DEC-056, PRD-052, ENG-070, ENG-072, ENG-105, ENG-087, AI-070
- Status: Done
- PR: #44

## 2026-10-28 · docs/build-timeline · Claude Opus 5.5 / @jonathango98

- What: Started a build timeline: every feature gets a due week so all of them are done by 2027-01-15, before Playtest 1. `/pick-task` will offer the most urgent pieces first and stop asking about Claude Pro vs Max.
- Why: Jonathan asked for a week-by-week plan that finishes early and a picker that follows it.
- Rule IDs: ENG-070, ENG-072, ENG-105, PRD-052, AI-070
- Status: Started
- PR: #44

## 2026-10-27 · docs/readme-working-topics · Claude Opus 5.5 / @jonathango98

- What: The README Working table is grouped by area in plain words (Updated, Pieces, Area, What works today) instead of one row per PR, with one "Behind the scenes" row for dev tools. ENG-108 and `/pick-task` now say Working rows list piece IDs in the Pieces column.
- Why: Leadership reads the Working table to see what the app can do, and per-PR rows were too technical.
- Rule IDs: ENG-100, ENG-103, ENG-108, ENG-087, DEC-055, AI-070
- Status: Done
- PR: #43

## 2026-10-27 · docs/simple-feature-tree · Claude Opus 5.5 / @jonathango98

- What: Every feature tree piece's `what` is rewritten in words a 10-year-old understands, and every piece gets a `try_it` line saying what to test by hand once it's built. `/pick-task`, `docs/feature-tree.md`, and the Pages map show it. A test checks every piece has both.
- Why: Volunteers found the technical `what` lines hard to pick from, and nothing said how to check a piece works.
- Rule IDs: ENG-105, ENG-110, DEC-054, AI-013
- Status: Done
- PR: #42

## 2026-10-27 · chore/pick-task-venv · Claude Opus 5.5 / @jonathango98

- What: `/pick-task` sets up Python first. It reuses `.venv`, or makes one with Python 3.14 and installs `requirements-dev.txt` when packages are missing. It runs `unlocked.py`, ruff, and pytest through `source .venv/bin/activate`.
- Why: `python .claude/skills/pick-task/unlocked.py` failed with `No module named 'yaml'` outside the venv.
- Rule IDs: AI-033, ENG-101
- Status: Done
- PR: #41

---

## 2026-10-27 · chore/pick-task-tree · Claude Opus 5.5 / @jonathango98

- What: `/pick-task` first asks whether the volunteer already knows what they want, with a link to the feature tree map. If yes, `unlocked.py --tree` lists every READY piece, numbered and grouped by feature, and they pick by number or piece ID without the three questions. The normal claim steps still run.
- Why: Volunteers who already know what they want had to answer questions first.
- Rule IDs: ENG-101, ENG-105 to ENG-109, AI-003, AI-072
- Status: Done
- PR: #40

## 2026-10-27 · docs/tree-new-pieces · Claude Opus 5.5 / @jonathango98

- What: Adds three feature tree pieces: `game-state.auto-pause` (session start times, GAME-107), `blind-box.close-redemption` (Sunday claims and the Close redemption button, GAME-078), and `connections.verse-picker` (WRAP-012). Adds `POST /admin/redemption/close` to the route list. Unlocks `blind-box.stock`, since the stock number comes from config (GAME-069).
- Why: DEC-051 to DEC-053 created work that no piece covered, so `/pick-task` could not offer it.
- Rule IDs: ENG-105 to ENG-108, GAME-107, GAME-078, WRAP-012, GAME-069, API-020
- Status: Done
- PR: #39

## 2026-10-26 · docs/resolve-open-decisions · Claude Opus 5.5 / @jonathango98

- What: Records Jonathan's answers to 36 of the 40 OPEN decisions as DEC-040 to DEC-050, in each rule's foundation file and in `game-config.yaml`. Answers on items owned by others are PROPOSED until the owner confirms. Changes two LOCKED rules: leaderboards show a last initial (SAFE-004, SAFE-019, GAME-086) and church score becomes a shrunk average (GAME-081). Adds exceptions for join points while paused and Sunday sticker claims while off. Drops Wrapped regions and removes the `wrapped.regions` piece. DEC-051 adds follow-ups: takeaways only for ended sessions, an admin Close redemption button, and session start times for auto-pause, which changes DATA-014 (LOCKED). The data model saves the icebreaker question as a category key and verses in one standard form. DEC-052 replaces stickers with blind boxes holding a mystery item: same milestones, renamed in rules, config (`blind_box.*`), data model (`BoxClaim`), routes (`/box`), tree pieces (`blind-box.*`), and the Open Box page. What goes inside is a new OPEN item (GAME-068). DEC-053 applies a full foundation audit: connection points on typing, active players in church scores, split rate limits, no code freeze, 60-minute auto-unlock, counts-only Wrapped card 4, and full deletion on the retention date. Still OPEN: PRD-011, PRD-053, GAME-068, GAME-069, GAME-092.
- Why: 20 feature pieces were locked behind undecided rules. Now 1 is.
- Rule IDs: ENG-087, ENG-088, AI-003, SAFE-004, SAFE-016, GAME-081, GAME-089, GAME-016, SAFE-014, DATA-014, GAME-110, GAME-068, GAME-070 to GAME-080, SAFE-022, ARCH-031, PRD-052, ENG-071, WRAP-013, DATA-032
- Status: Done
- PR: #38

## 2026-10-26 · chore/improve-pick-task · Claude Opus 5.5 / @jonathango98

- What: Rewrote the `pick-task` skill around the feature tree. A new helper, `.claude/skills/pick-task/unlocked.py`, lists pieces as ready, in progress, waiting on other pieces, or waiting on a decision. The skill asks for the volunteer's Claude plan and prefers one-session pieces on Pro, shows what each piece unlocks, checks again for a claim right before pushing, fills in the full PR template, labels safety-review pieces, and assigns issues. Removed the out-of-date "no app yet" advice.
- Why: The old skill couldn't see what was half done, offered big features whole, and could let two people claim the same task. Builds on the feature tree from #36.
- Rule IDs: ENG-101, ENG-105 to ENG-109, AI-003, AI-033, AI-043, AI-072
- Status: Done
- PR: #37

## 2026-10-26 · docs/feature-tree · Claude Opus 5.5 / @jonathango98

- What: Added `foundation/feature-tree.yaml`, which splits every Planned feature into 74 pieces of size S (one agent session) or M (about two), each with the pieces it needs first, its area, level, safety review, and rule IDs. 20 pieces stay locked until their OPEN rules are decided. `foundation/16-feature-tree.md` holds the rules (ENG-105 to ENG-109), the Core build backbone, and a features table. ENG-101 now claims one piece at a time. The README Planned table has a Tree column and three new rows: Staff accounts and roles, Mix look on player screens, and Game day readiness. Added a map of the tree: `scripts/feature_tree_map.py` writes `docs/feature-tree.md`, a test fails when it is out of date, and the new `Feature tree map` workflow publishes an interactive version to GitHub Pages on every merge to `main` (DEC-039, approved exception to AI-022).
- Why: Volunteers can't tell which tasks are ready or small enough to start. `/pick-task` will use the tree next to offer only unlocked pieces.
- Rule IDs: ENG-105, ENG-106, ENG-107, ENG-108, ENG-109, ENG-110, ENG-101, ENG-087, ENG-088, AI-003, DEC-038, DEC-039
- Status: Done
- PR: #36

## 2026-10-26 · feat/screen-skeleton · Claude Opus 5.5 / @jonathango98

- What: Every player screen in the `06-api-and-screens.md` screen list is now a plain page: Home, Scan, Icebreaker, Quests, Journal, new takeaway, Summary, Open Box, and Wrapped. The bottom bar is Home, My Code, Quests, and the current tab is marked. Scan opens from My Code and from Meet friends on Home. Players land on Home after joining or logging in. Pages show placeholders, and forms stay switched off until their features are built. No new routes, no final look, no game logic. PR preview environments (named `...-pr-<number>` by Railway) now start with Example Church A, B, and C when the church list is empty. Staging and production never get them.
- Why: Gives the January screen features pages to build on, following the Mix mockups' screens and links. PR previews start with an empty database, so nobody could pick a church and join to test them.
- Rule IDs: ARCH-017, SAFE-031, UI-030, UI-031, UI-035, UI-036, UI-037, UI-038, API-001, API-005, GAME-015, GAME-017, GAME-031, GAME-036, GAME-073, WRAP-002, AI-043, ENG-045
- Status: Done
- PR: #35

## 2026-10-25 · fix/webkit-https-tests · Claude Opus 5.5 / @jonathango98

- What: The browser test server serves HTTPS with a throwaway self-signed certificate, so the Join and Login browser tests pass in WebKit (Safari's engine) as well as Chromium.
- Why: WebKit drops `Secure` cookies on plain `http://`, so the `__Host-` CSRF and session cookies were never stored. The first POST got a 400 and Join stopped at step 1. Real phones use HTTPS, so players were not affected, but Safari was never really tested on these flows.
- Rule IDs: ENG-045, ARCH-038, AI-044, SAFE-030
- Status: Done
- PR: #34

## 2026-10-25 · feat/mix-tokens · Claude Opus 5.5 / @jonathango98

- What: Docs only. Writes the Mix vibe (UI-009) and the screen layouts from the Mix mockups into `07-design-system.md` 1.3.0: Home (UI-036), My Code with a Scan button (UI-037), and the shared takeaways page (UI-038). The scan, icebreaker, then points order is a note only, since GAME-016 is OPEN. Logged as DEC-037 (`13-decisions.md` 1.15.0). The earlier app changes on this branch were taken out. The app's look changes in a later PR.
- Why: Jonathan wants the design decisions written down before the app is restyled.
- Rule IDs: UI-009, UI-036, UI-037, UI-038, GAME-016, DEC-037, ENG-087
- Status: Done
- PR: #32

## 2026-10-25 · docs/ui-008-grain · Claude Opus 5.5 / @jonathango98

- What: UI-008 drops "no images", so the Mix film grain is allowed as a tiny texture generated in the CSS (`07-design-system.md` 1.2.0). Logged as DEC-036 (`13-decisions.md` 1.14.0).
- Why: UI-008 asked for film grain and for no images, which can't both hold. Jonathan kept the grain.
- Rule IDs: UI-008, UI-004, DEC-036, ENG-087
- Status: Done
- PR: #33

## 2026-10-24 · docs/mix-style · Claude Opus 5.5 / @jonathango98

- What: Writes the Mix look into `07-design-system.md` (1.1.0): new color, type, and radius tokens with checked contrast, the look itself (UI-008), frosted cards, a bottom bar of Home, My Code, Quests with Scan moved onto My Code and Home (UI-030), one black main button per screen (UI-035), and one-or-two-word labels (UI-057). Logged as DEC-035 (`13-decisions.md` 1.13.0). Docs only: `tokens.css` and the bottom bar in the app still use the old look.
- Why: Jonathan chose the Mix design for the player app.
- Rule IDs: UI-008, UI-030, UI-033, UI-034, UI-035, UI-057, DEC-035, ENG-087
- Status: Done
- PR: #31

## 2026-10-24 · docs/plan-screen-skeleton · Claude Opus 5.5 / @jonathango98

- What: Adds "Screen skeleton" to Planned in the README Project status: every player screen as a plain page, with all buttons and tabs linked, before each feature fills its screen in.
- Why: Lets the team click through the whole player flow early, and gives each later feature a page to build on.
- Rule IDs: UI-030, ENG-100, AI-070
- Status: Done
- PR: #30

## 2026-10-24 · fix/age-question-18-plus · Claude Opus 5.5 / @jonathango98

- What: The Join page asks "Are you 18 or older?" instead of "Are you under 18?". The form field is now `age_18_plus`, and a "no" is saved as `is_under_18`, so the table and existing players don't change. A form sent with the old `under_18` field is refused rather than guessed. SAFE-002 reworded as DEC-034 (`03-safety-privacy.md` 1.1.0, `06-api-and-screens.md` 1.2.1, `13-decisions.md` 1.12.0).
- Why: "Are you under 18?" was confusing, because a "yes" marks someone as a minor.
- Rule IDs: SAFE-002, SAFE-020, DEC-034, ENG-023, ENG-087, AI-042, AI-044, ENG-101
- Status: Done
- PR: #29

## 2026-10-23 · feat/25-join-login · Claude Opus 5.5 / @jonathango98

- What: Join, PIN set, and log in (replaces #26 and #27). So far: decided ARCH-033 as DEC-033 (one full name per church, 409 `NAME_TAKEN`, DATA-016; `04-architecture.md` 1.6.0, `05-data-model.md` 1.2.0, `06-api-and-screens.md` 1.2.0, `13-decisions.md` 1.11.0, after #23's DEC-031). Added `app/db.py` (foreign keys, WAL, busy timeout) and a migration runner that applies numbered `migrations/*.sql` at app start. `0001` creates the `church` and `player` tables. The app needs `SQ_DB_PATH`, which is set in Railway staging and production with a `/data` volume. Church list loader: `python -m app.services.churches <file.csv | ->` adds churches from a one-column `name` CSV kept outside the repo, refuses near duplicates, and writes nothing on any error. Join and PIN set: `GET`/`POST /join` in two steps (details, then PIN twice), working with or without JavaScript. PINs are hashed with scrypt (`app/auth/pin.py`). A signed `__Host-sq_session` cookie (`SQ_SESSION_KEY`, 400 days) logs the player in, and `get_current_player` now reads it, so `/code` works after joining. Every POST checks a CSRF token. Forms are read with the standard library, with no new dependency. No join points until the points service exists. Log in: `GET`/`POST /login` with full name, church, and PIN. Each try is taken before the PIN is checked, so guesses sent at once can't get past the lockout, which comes after `auth.pin_max_attempts` wrong PINs in a row (403 `PIN_LOCKED`). An unknown name and a wrong PIN get the same message and the same hashing work. Now that players can log in, My Code (#23) works end to end, so its row moves to Working too.
- Why: Next Core build piece. My Code (#23) waits on it. Issue #25.
- Rule IDs: SAFE-002, SAFE-004, SAFE-022, SAFE-023, API-021, SAFE-020, SAFE-021, SAFE-030, ARCH-020, ARCH-030, ARCH-034, ARCH-038, API-002, API-004, API-005, API-007, UI-003, UI-032, AI-041, ARCH-007, DEC-011, ARCH-032, ARCH-033, DATA-002, DATA-003, DATA-004, DATA-005, DATA-011, DATA-016, DATA-040, ENG-050, ARCH-001, ARCH-010, ARCH-013, API-021, DEC-033, ENG-087, ENG-088, ENG-101
- Status: Done
- PR: #28

## 2026-10-23 · feat/my-code · Claude Opus 5.5 / @jonathango98

- What: My Code page (`GET /code`) and its QR partial (`GET /code/qr`). `app/services/qr.py` makes `SQ1` payloads with a 6-digit time-based code from a per-player secret derived from `SQ_QR_SIGNING_KEY`, plus `verify()` for the scanner. The QR replaces itself when the 30 s window ends, and retries a failed refresh after `qr.poll_retry_seconds`. Responses are `no-store`. HTMX 2.0.11 is vendored and set to show 4xx error partials. Adds `segno==1.6.6`. Until Join exists, `get_current_player` always returns 401 `LOGIN_REQUIRED`. Protected changes: `qr.poll_retry_seconds: 3` in `game-config.yaml` (1.1.0) and DEC-031 in `13-decisions.md` (1.10.0, after #24's DEC-032).
- Why: Next Core build piece with no OPEN blockers. The Scanner builds on it.
- Rule IDs: GAME-001, ARCH-004, ARCH-020, ARCH-021, ARCH-022, ARCH-023, ARCH-074, API-002, API-003, API-005, API-006, API-030, UI-002, UI-030, DEC-031, ENG-087, AI-044, ENG-101
- Status: In progress
- PR: #23

## 2026-10-23 · docs/drop-screenshot-and-size-rules · Claude Opus 5.5 / @jonathango98

- What: Removed the PR size target (under 400 changed lines) and the 360px PR screenshot from AI-034 (`AGENTS.md` 1.4.0, `10-ai-agent-rules.md` 1.4.0), ENG-020 (`09-engineering-workflow.md` 1.7.0), `CONTRIBUTING.md` 1.4.0, and the PR template. Logged DEC-032 (`13-decisions.md` 1.9.0). The browser check (AI-044) and fake-data screenshots (SAFE-036) stay.
- Why: Jonathan's call. The browser check already covers 360px layout.
- Rule IDs: AI-034, ENG-020, DEC-032, ENG-085, ENG-087
- Status: Done
- PR: #24

## 2026-10-23 · docs/railway-status · Claude Opus 5.5 / @jonathango98

- What: Moved the Railway setup from In progress to Working. After #21 merged, staging was switched to deploy `main`, and commit `2830f7d` deployed with `/health` returning `ok` over HTTPS.
- Why: #21 merged with its row still under In progress (ENG-103). This PR also checks that PR preview environments work.
- Rule IDs: ENG-102, ENG-103, ARCH-017, DEC-030
- Status: Done
- PR: #22

## 2026-10-23 · chore/railway-config · Claude Opus 5.5 / @jonathango98

- What: Railway setup. Adds `.python-version` (3.14), ARCH-017 in `04-architecture.md`, and DEC-030 in `13-decisions.md`: staging auto-deploys `main`, production is deployed by hand, and each PR gets a preview environment. Service settings (start command, `/health` check, US West, 1 replica) are set in Railway and recorded in DEC-030, because `railway.json` stops working on 2026-12-01. Created the Railway project `nextgen27-sidequest` with `production` and `staging` environments, a `web` service in staging (Python 3.14.9, `pip install -r requirements.txt`, `/health` returns `ok` over HTTPS), and PR environments based on staging (bot PRs off). Staging tracks this branch until it merges, then `main`. Production has no service yet.
- Why: Jonathan wants to check every PR and `main` on Railway before production (ARCH-011).
- Rule IDs: ARCH-010, ARCH-011, ARCH-014, ARCH-017, DEC-028, DEC-029, DEC-030, ENG-087, ENG-101
- Status: In progress
- PR: #21

## 2026-10-23 · feat/app-skeleton · Claude Opus 5.5 / @jonathango98

- What: Claimed the app skeleton, design tokens in `tokens.css`, and the shared player page frame. Part 1 added: `pyproject.toml` with pinned FastAPI, Uvicorn, and PyYAML, pip-tools lock files, `app/config.py` (loads `game-config.yaml` with `safe_load`, checks `config_version`), and `app/main.py` (app factory, `GET /health`, FastAPI's built-in docs routes off). httpx2 is a new dev-only library: FastAPI's test client needs an HTTP client, and Starlette 1.9 deprecates httpx in favor of httpx2. Part 2 added: `tokens.css` with every token from `07` section 2, `player.css`, and `templates/player/base.html` with the score bar and the My Code, Scan, and Quests buttons. `/static` is served by the app. Jinja2 and pytest-playwright are pinned. Browser tests run at the config viewport width in Chromium and WebKit, using a test-only route.
- Why: There is no `app/` folder yet, and every Core build feature needs it. DEC-027 unblocked the stack. DEC-029 approved `/health`.
- Rule IDs: ARCH-001, ARCH-003, ARCH-004, ARCH-008, ARCH-010, ENG-030, ENG-031, ENG-057, API-001, DEC-027, DEC-029, UI-001, UI-002, UI-003, UI-030, UI-054, UI-055, AI-044, ENG-101
- Status: Done
- PR: #18

## 2026-10-23 · docs/health-route · Claude Opus 5.5 / @jonathango98

- What: Adds `GET /health` to `06-api-and-screens.md` in a new System section, and logs the decision in `13-decisions.md`.
- Why: Issue #19, approved by Jonathan. The app skeleton (#18) needs one route to prove the app starts, and Railway can use it as a health check.
- Rule IDs: API-001, ARCH-010, ENG-087, ENG-088
- Status: Done
- PR: #20

## 2026-10-23 · docs/simplify-working-status · Claude Opus 5.5 / @jonathango98

- What: Simplified the README Working table to two columns (What, Done) in plain words, and merged the 11 setup rows into one "Project setup" row. Planned and In progress are unchanged. The details of the merged rows stay in the entries below.
- Why: The Project status is for non-technical stakeholders to see where the project is. Technical readers use this file.
- Rule IDs: ENG-100, ENG-103, AI-070
- Status: Done
- PR: #17

## 2026-10-23 · docs/guardrails-tests-status · Claude Opus 5.5 / @jonathango98

- What: Ticked protection tests 3 and 4 in `15-repo-setup-checklist.md` section 4 and moved Repo guardrails to Working. Tests 1, 2, and 5 need a second account or a workflow, so they moved to issue #15.
- Why: PR #10 merged and the ruleset and secret scanning are live. In progress means an open branch (DEC-022), and #10's branch is gone.
- Rule IDs: ENG-080, ENG-081, ENG-087, ENG-102, ENG-103
- Status: Done
- PR: #16

## 2026-10-23 · docs/railway-hosting · Claude Opus 5.5 / @jonathango98

- What: Recorded Railway in US West as the only host in DEC-028. It replaces the two VMs and Caddy: Railway terminates HTTPS, the app serves its own static files, and SQLite sits on a Railway volume as a single replica. Added ARCH-016 (no production deploys during live game hours). Updated the stack table, diagram, ARCH-073, ENG-055, and the pre-event checklist. Removed the Caddy entries from `.gitignore`. ARCH-053 stays OPEN, now asking for an off-Railway copy.
- Why: Issue #13. Jonathan chose Railway as the only host.
- Rule IDs: ARCH-001, ARCH-002, ARCH-010, ARCH-011, ARCH-014, ARCH-016, ARCH-053, ARCH-073, ENG-055, ENG-087, ENG-088, DEC-028
- Status: Done
- PR: #14

## 2026-10-23 · docs/kickoff-stack-decisions · Claude Opus 5.5 / @jonathango98

- What: Recorded the kickoff stack as PROPOSED in DEC-027: Python 3.14 locked with pip-tools from `pyproject.toml`, PyYAML (`safe_load` only), segno for QR images, `barcode-detector` for the scanner (Safari and Chromium, served from our own server), and numbered plain SQL migrations. Removed those rows from the OPEN table. The Wrapped image stays OPEN (WRAP-033).
- Why: Every Core build feature needs the app skeleton, and the skeleton was blocked on these OPEN items.
- Rule IDs: ARCH-003, ARCH-004, DATA-040, ENG-050, ENG-057, ENG-087, ENG-088, DEC-027
- Status: Done
- PR: #12

## 2026-10-23 · chore/repo-docs-cleanup · Claude Opus 5.5 / @jonathango98

- What: Moved `CONTRIBUTING.md` and `SECURITY.md` into `.github/`, and `CLAUDE.md` into `.claude/` (imports now `@../`), and updated every reference. `AGENTS.md` stays at the root so Codex and other agents still find it. `SECURITY.md` now links to SAFE-030 to SAFE-037 instead of repeating them. Fixed the `AGENTS.md` line that listed `README.md` as protected. Removed the three now-covered CODEOWNERS lines. Ignored `.serena/`. Recorded DEC-026.
- Why: Fewer root files, one copy of each rule, and `AGENTS.md` matching ENG-080 and AI-070.
- Rule IDs: ENG-080, ENG-087, ENG-101, AI-070, SAFE-030 to SAFE-037, DEC-026
- Status: Done
- PR: #11

## 2026-10-23 · docs/status-guardrails-done · Claude Opus 5.5 / @jonathango98

- What: Finished the repo guardrails that PR #8 started. Added `.github/CODEOWNERS` for the protected paths, with a commented safety reviewer placeholder. Jonathan applied checklist steps 2 to 6 (squash-only merges, auto-delete branches, fork PR approval, Dependabot, private vulnerability reporting, labels, and the `main-protection` ruleset with an admin bypass for pull requests only). Marked layers 2 and 3 in `15-repo-setup-checklist.md`. Sorted the Working table newest first, with new Working and In progress rows added at the top.
- Why: Issue #7. PR #8 only dropped the local guard layers, and closed #7 by accident. Without CODEOWNERS and the ruleset, `main` had no review gate.
- Rule IDs: ENG-080, ENG-081, ENG-021, ENG-087, SAFE-016, DEC-024, ENG-100, ENG-102, ENG-103
- Status: In progress (protection tests in `15-repo-setup-checklist.md` section 4 not run yet)
- PR: #10

## 2026-10-23 · chore/pick-task-skill · Claude Opus 5.5 / @jonathango98

- What: Added the `/pick-task` Claude Code skill. It reads the Project status, open branches, PRs, and issues, asks two quick questions, offers 3 unclaimed options in plain words, and calls dibs on the pick. `CONTRIBUTING.md` points to it.
- Why: Volunteers asked for a "give me options" way to find work.
- Rule IDs: ENG-101, ENG-102, ENG-103, AI-003, AI-045, AI-071, AI-072
- Status: Done
- PR: #9

## 2026-10-23 · chore/7-repo-guardrails · Claude Opus 5.5 / @jonathango98

- What: Claimed the repo guardrails task. Dropped the local guard layers (Claude Code deny rules, hook, Codex rules, `foundation-guard` workflow), so protection is agent instructions, CODEOWNERS, and the ruleset on `main` (DEC-024). Cut process rules Jonathan picked in review: area folders, issue before every branch, commit message format, the Foundation Change Request issue (a protected file now changes in a PR he approves), stale approval dismissal, approval issues for new libraries, and the long PR template (DEC-025).
- Why: Issue #7. Volunteers should explore AI coding without fear or paperwork. Review before `main` still catches problems.
- Rule IDs: AI-002, AI-010, AI-011, AI-012, AI-021, AI-031, AI-032, AI-034, AI-051, AI-060, ARCH-002, ARCH-004, ENG-002, ENG-004, ENG-010, ENG-020, ENG-021, ENG-048, ENG-057, ENG-080, ENG-081, ENG-085 to ENG-087, ENG-090, ENG-091, PRD-051, DEC-024, DEC-025
- Status: In progress
- PR: #8

## 2026-10-22 · chore/browser-check-skill · Claude Opus 5.5 / @jonathango98

- What: Added the `browser-check` skill (Playwright for Python, adapted from anthropics/skills webapp-testing). Checks now run before every commit instead of before push, and page changes also get the browser check. Playwright joins the stack as PROPOSED (DEC-023).
- Why: Contributors should have Claude check their changes in a real browser at 360px before committing.
- Rule IDs: AI-033, AI-044, ENG-012, ENG-045, ENG-049, ARCH-002, DEC-023
- Status: Done
- PR: #5

## 2026-10-20 · docs/agent-changelog-status · Claude Opus 5.5 / @jonathango98

- What: Added this change log and a Project status section in `README.md`. Removed `README.md` from the protected paths. Added ENG-100 to ENG-104 and AI-070 to AI-073, recorded DEC-022, and pointed `CONTRIBUTING.md` to the new rules.
- Why: One page should show what works, what is being built, and what is next, so two people don't build the same thing.
- Rule IDs: ENG-080, ENG-100 to ENG-104, AI-012, AI-070 to AI-073, DEC-022
- Status: Done
- PR: #4

## 2026-10-19 · chore/add-task-observer-skill · No AI record / @jonathango98

- What: Added the shared task-observer skill for Claude Code in `.claude/skills/task-observer/`. Backfilled from git history.
- Why: Shared skill for spotting reusable workflows.
- Rule IDs: AI-022
- Status: Done
- PR: #3

## 2026-10-19 · chore/1-add-gitignore · No AI record / @jonathango98

- What: Added `.gitignore` for secrets, databases, Python, Caddy, and editor files. Backfilled from git history.
- Why: Keep forbidden files out of the public repo.
- Rule IDs: ENG-056, ARCH-007, ENG-061
- Status: Done
- PR: #2

## 2026-10-19 · main · No AI record / @jonathango98

- What: Added the Side Quest foundation v1 (`foundation/`, root docs, PR template). Backfilled from git history.
- Why: Repo setup.
- Rule IDs: all foundation rules
- Status: Done
- PR: none (initial commit)
