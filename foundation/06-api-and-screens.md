# 06 Routes and Screens

- Status: PROPOSED (developers confirm at kickoff)
- Owner: Jonathan (@jonathango98)
- Version: 1.18.0
- Last updated: 2026-12-28

> Protected file. Changes go in a PR that Jonathan approves (ENG-080).

This file lists every route, how HTMX is used, the error codes, and every screen. Paths are PROPOSED.

- **API-001** [LOCKED] A route that is not in this file needs an approved issue first. Agents stop and ask before adding one (AI-050).

## 1. HTMX conventions

- **API-002** [PROPOSED] A normal browser request gets a full page. A request with the `HX-Request` header gets only the fragment (partial) it needs.
- **API-003** [PROPOSED] Partials live in `app/templates/<role>/partials/`. Shared partials, such as the paused banner and error messages, live in `app/templates/partials/`.
- **API-004** [LOCKED] Every POST from a browser carries a CSRF token (ARCH-038). With HTMX, the token is sent in a request header set once on the page. The photobooth routes are called only by the photobooth's server and use its key instead (ARCH-039, DEC-079).
- **API-005** [PROPOSED] Errors return the right HTTP status and a small HTML error partial with a friendly message. The error code (section 3) is included in the partial as a data attribute so tests can check it.
- **API-006** [PROPOSED] By default, HTMX does not swap in responses with 4xx or 5xx status codes. Configure HTMX so error partials are shown. Check the docs for the HTMX version you install, because this setting has changed between versions.
- **API-007** [PROPOSED] Pages work without JavaScript where possible (plain forms that submit and reload). The scanner is the main exception.

## 2. Routes

### Player

| Method | Path | What it does | Rules |
|---|---|---|---|
| GET | `/join` | Sign-up form | SAFE-002 |
| POST | `/join` | Create the player, log them in, give join points | GAME-040, GAME-044 |
| GET | `/login` | Login form: full name, church, PIN | ARCH-032 |
| POST | `/login` | Check the PIN, count wrong tries, lock after 5 | SAFE-022 |
| POST | `/logout` | End the session, player or staff | ARCH-034, DEC-063 |
| GET | `/` | Home: score, blind box progress, quests, game state | GAME-070 |
| GET | `/code` | My Code page | GAME-001 |
| GET | `/code/qr` | Partial: the current QR, refreshed by polling | ARCH-074 |
| GET | `/code/incoming` | Partial: tells the scanned player's phone that a connection started | API-032 |
| GET | `/scan` | Scanner page | ARCH-025 |
| POST | `/scan` | Submit a scanned payload (My Code or session check-in) | GAME-014, GAME-020 |
| GET | `/connections/{id}` | Icebreaker question for this pair | GAME-017 |
| POST | `/connections/{id}/answer` | Save an icebreaker answer | GAME-015 |
| GET | `/bible/verse?book=&chapter=&verse=` | Partial: the picked verse's words in the ASV, shown above "Their answer". Empty when there are none. Refused while paused | GAME-019, GAME-102, DEC-083 |
| GET | `/quests` | Quest list with progress | |
| GET | `/journal` | My takeaways | |
| GET | `/journal/new` | Takeaway form for an ended session | GAME-036 |
| POST | `/journal` | Submit a takeaway | GAME-030, GAME-033 |
| POST | `/journal/{id}/visibility` | Change who can read your own takeaway. Refused while paused or off | GAME-031, DEC-076 |
| GET | `/summary` | Shared takeaways grouped by session (signed-in only) | SAFE-017 |
| GET | `/box` | Open Box: blind boxes earned, claimed, claimable, how to claim | GAME-073 |
| GET | `/wrapped` | Wrapped cards (after unlock). The first time on a phone, the loading screen, which then asks for the cards here. `?open=1` skips it | WRAP-002, WRAP-034 |
| GET | `/wrapped/card/{n}.png` | Save one of your own Wrapped cards as a picture (after unlock) | WRAP-032, WRAP-033 |

### Usher

| Method | Path | What it does | Rules |
|---|---|---|---|
| GET | `/staff/login` | Staff login form: username, password. For ushers and admins | ARCH-036, DEC-063 |
| POST | `/staff/login` | Check the password and start a staff session. Ushers land on `/usher`, admins on `/admin` | ARCH-035, ARCH-036, DEC-063 |
| GET | `/usher` | Usher console | |
| POST | `/usher/booth` | Scan My Code for a booth visit, with one answer per question if the booth has a question set | GAME-041, GAME-046 |
| POST | `/usher/photobooth` | Record a photobooth visit for a player found by name, when their phone is dead. The kiosk scans everyone else | GAME-042, GAME-113, DEC-079 |
| POST | `/usher/hidden-item` | Record an item number and scan My Code | GAME-043 |
| POST | `/usher/box-claim` | Scan My Code and record a blind box handed over | GAME-073 |
| GET | `/usher/players` | Look up a player by name (dead phone) | GAME-113 |
| POST | `/usher/scan` | Scan My Code to see which player it is. Saves nothing | GAME-112, DEC-065 |

### Admin

| Method | Path | What it does | Rules |
|---|---|---|---|
| GET | `/admin` | Admin console: game state, alerts | |
| POST | `/admin/game-state` | Set on, paused, or off | GAME-100, GAME-101 |
| POST | `/admin/sessions/{id}/end` | End a session: resume, open takeaways, close check-in if still open | GAME-026 |
| POST | `/admin/sessions/{id}/open-checkin` | Open check-in by hand for a session with no start time | GAME-027 |
| POST | `/admin/sessions/{id}/close-checkin` | Close check-in early | GAME-024 |
| POST | `/admin/sessions/{id}/hall-link` | Make the hall check-in link with the time check-in closes, or change that time. A new time cuts off the old link | GAME-028, DEC-070, DEC-088 |
| GET | `/admin/review` | Review queue for shared takeaways, one status at a time (waiting, approved, rejected, hidden) | SAFE-007, SAFE-029 |
| POST | `/admin/review/{id}` | Approve, reject, or hide. Approve also undoes a reject or a hide | SAFE-040, SAFE-041, DEC-076 |
| GET | `/admin/players` | Find players, see scores | |
| POST | `/admin/players/{id}/award` | Manual award with a reason | GAME-111 |
| POST | `/admin/players/{id}/revoke` | Manual revocation with a reason | GAME-111, GAME-114 |
| POST | `/admin/players/{id}/undo` | Undo one points entry of this player, reason optional | DEC-085, GAME-111, GAME-114 |
| POST | `/admin/players/{id}/reset-pin` | Unlock and reset a PIN | SAFE-023 |
| POST | `/admin/players/{id}/church` | Fix a player's church | DATA-012 |
| POST | `/admin/players/{id}/booth-answers` | Fix a booth answer, from that question's list | GAME-046, ARCH-050 |
| GET, POST | `/admin/churches` | Manage the church list | SAFE-002 |
| GET, POST | `/admin/booths` | Manage booths, and pick each booth's question set | GAME-041, GAME-046 |
| GET, POST | `/admin/hidden-items` | Manage item numbers (no locations) | SAFE-010 |
| GET, POST | `/admin/sessions` | Manage sessions (titles, start times, check-in minutes, no rooms) | DATA-014, GAME-021, GAME-107 |
| GET, POST | `/admin/staff` | Manage usher and admin accounts | ARCH-036 |
| GET | `/admin/activity` | Unusual activity view | ARCH-062 |
| GET | `/admin/audit` | Audit log | ARCH-050 |
| POST | `/admin/redemption/close` | Close blind box redemption on Sunday when the service starts | GAME-078, GAME-110 |
| POST | `/admin/blind-box/out` | Mark blind boxes ran out, or back in stock | GAME-076, GAME-110 |
| POST | `/admin/wrapped/unlock` | Unlock Wrapped | WRAP-002 |
| POST | `/admin/screen-off-view` | Choose what the main screen shows while the game is off: the offline message or the recap | UI-044 |

### Main screen

| Method | Path | What it does | Rules |
|---|---|---|---|
| GET | `/screen?k=<key>` | Main screen: rotates between the views below while the game is on or paused, and shows the off view while it is off. Every main screen page needs the key | UI-040, ARCH-037, API-031 |
| GET | `/screen/players` | Partial: player leaderboard | GAME-086 |
| GET | `/screen/churches` | Partial: church leaderboard | GAME-081 |
| GET | `/screen/photobooth` | Partial: the photobooth app's slideshow, with admin-approved photos only. Says coming soon while `SQ_PHOTOBOOTH_SLIDESHOW_URL` is not set | SAFE-038, DEC-079 |
| GET | `/screen/takeaways` | Partial: takeaway wall, one approved shared takeaway picked at random | SAFE-018 |
| GET | `/screen/checkin/{session_id}?t=<token>` | Rotating session check-in QR and countdown for the hall screen. Opens only from the link an admin makes for that session (`POST /admin/sessions/{id}/hall-link`), not with the main screen key. A wrong or missing token gets 404. HTMX asks the same path again for each new code | GAME-020, GAME-028, DEC-070, DEC-088 |
| GET | `/screen/recap` | Conference recap on Sunday | WRAP-020 |

### Photobooth (server to server)

| Method | Path | What it does | Rules |
|---|---|---|---|
| POST | `/api/photobooth/start` | The photobooth's server sends the My Code the kiosk scanned before the first shot. Answers with a signed ticket, or why the player can't earn | GAME-042, ARCH-039, DEC-079 |
| POST | `/api/photobooth/finish` | The photobooth's server sends the ticket after the shot is saved. Awards the points once per ticket | GAME-042, DATA-028, ARCH-039 |

- **API-008** [PROPOSED] The photobooth routes answer in JSON, not HTML: `{"ok": true, ...}`, or `{"ok": false, "code": "<error code>"}` with the HTTP status from section 3. They never return a name, church, or under-18 answer (SAFE-038, DEC-079).
- **API-009** [PROPOSED] The photobooth contract (DEC-079). `start` takes `{"code": "<scanned SQ1 payload>"}` and answers `{"ok": true, "ticket": "<opaque>", "expires_in": <seconds>}`, or an error with `NOT_A_CODE`, `CODE_EXPIRED`, `LIMIT_REACHED`, `PAUSED`, `GAME_OFF`, or `RATE_LIMITED`. `finish` takes `{"ticket": "<opaque>", "booth_session_id": "<photobooth session id>"}` and answers `{"ok": true}`. The same ticket sent twice pays once and still answers `ok` (DATA-028). The ticket expires after `photobooth.ticket_minutes`.

The photobooth side is built in the photobooth app's own repos, not here. Side Quest's pieces (`photobooth.points`, `photobooth.screen`) count on it to:

- switch the link on per photobooth event, off by default, with that event's Side Quest address and key, which never reach the kiosk page or any response
- add a kiosk step before the first shot that scans My Code, with a Skip (no points) button, and calls `start` through the photobooth's server
- call `finish` from the photobooth's server after the photos are saved, retry while the ticket is good, and never block a photo because of Side Quest
- keep only the opaque ticket, and never log the code, the ticket, or the key
- give each photo an approved-for-big-screen flag that admins set on the photobooth's admin page, and list only approved photos in that event's slideshow (SAFE-038)
- let only the Side Quest domains show the slideshow page inside their own page, and keep every other photobooth page from being shown that way

### System

| Method | Path | What it does | Rules |
|---|---|---|---|
| GET | `/health` | Health check: 200 with plain text `ok`. No database check, and no version or environment details | ARCH-010, DEC-029 |

## 3. Error codes

| HTTP status | Error code | When | Example message |
|---|---|---|---|
| 400 | `BAD_INPUT` | A form field is missing or wrong | "Please select your church." |
| 400 | `NOT_A_CODE` | The scanned payload is not `SQ1` | "This isn't a Side Quest code." |
| 400 | `TOO_SHORT` | A takeaway has fewer than 15 words | "Add 3 more words to save this." |
| 303 | `LOGIN_REQUIRED` | Not logged in | No message. A page load is redirected to `/login`, and an HTMX request gets 204 with `HX-Redirect: /login` (DEC-061) |
| 403 | `WRONG_ROLE` | Logged in, but not allowed | "This page is for game staff." |
| 403 | `PIN_LOCKED` | Too many wrong PINs | "This account is locked. Please find an admin at the game booth." |
| 404 | `NOT_FOUND` | No such record | "We couldn't find that." |
| 409 | `ALREADY_CONNECTED` | The pair already exists | "You two are already connected!" |
| 409 | `ALREADY_DONE` | Once-only quest already done | "You already checked in to this session." |
| 409 | `CHECKIN_CLOSED` | A session code scanned before check-in opens or after it closes. An old photo of the code still gets `CODE_EXPIRED` | "Check-in for this session isn't open." |
| 409 | `OUT_OF_STOCK` | An admin marked the blind boxes ran out | "All the blind boxes are gone." |
| 409 | `ITEM_CLAIMED` | Hidden item already claimed | "This item was already turned in." |
| 409 | `LIMIT_REACHED` | A daily or total cap is reached | "That's all the photobooth points for today." |
| 409 | `NAME_TAKEN` | Sign-up with a full name already used in that church | "Someone from your church already joined with this name. Please find an usher at the game booth." |
| 409 | `NOTHING_TO_CLAIM` | No claimable blind boxes | "Keep playing to unlock your next box." |
| 410 | `CODE_EXPIRED` | The rotating code is too old | "That code expired. Ask them to show it again." |
| 423 | `PAUSED` | The game is paused | "The game is paused during the session." |
| 423 | `GAME_OFF` | The game is off | "The game is closed right now." |
| 429 | `RATE_LIMITED` | Too many tries from one place | "Too many tries. Wait a minute and try again." |

- **API-020** [LOCKED] While the game is paused, every earning action returns HTTP 423 with `PAUSED` (ARCH-041, GAME-102). While it is off, the same actions return 423 with `GAME_OFF` (GAME-108). Two exceptions: join points at sign-up while paused (GAME-044), and blind box claims inside the redemption window while off (GAME-078). 423 is used only for `PAUSED` and `GAME_OFF`.
- **API-021** [PROPOSED] The other codes in the table above. A PIN lockout uses 403 `PIN_LOCKED`, not 423, so 423 always means "the game is not on".

## 4. Live updates

- **API-030** [PROPOSED] The My Code page polls `/code/qr` so the code changes on time, and polls `/code/incoming` so the scanned player sees the icebreaker without doing anything. Config: `qr.poll_retry_seconds`, `qr.incoming_poll_seconds` (ARCH-074).
- **API-031** [PROPOSED] The main screen moves to its next view every 15 seconds and loads that view fresh, so its numbers are never more than one turn old (DEC-069, was a 30 second refresh in DEC-041). Config: `main_screen.rotate_seconds`.
- **API-032** [PROPOSED] When player A scans player B, B's phone learns about it the next time `/code/incoming` is polled, then shows the same icebreaker question.

## 5. Screen inventory

| Screen | Role | Route | Notes | Rules |
|---|---|---|---|---|
| Join | Player | `/join` | First name, last name, church list, "Are you 18 or older?" question, PIN | SAFE-002 |
| PIN set | Player | `/join` (last step) | Enter PIN twice | SAFE-021 |
| Log in | Player | `/login` | Full name, church, PIN | ARCH-032 |
| Home | Player | `/` | Score, blind box progress bar, quick links | GAME-070 |
| My Code | Player | `/code` | Rotating QR, big and bright | GAME-001 |
| Scanner | Player | `/scan` | Camera view, clear result | ARCH-025 |
| Icebreaker | Player | `/connections/{id}` | Same question on both phones | GAME-017 |
| Quests | Player | `/quests` | What earns points and what is done, plus the player's own booth answers | GAME-046 |
| Journal | Player | `/journal`, `/journal/new` | Visibility choice and the note about anonymous posts | GAME-031, SAFE-009, UI-031 |
| Summary page | Player | `/summary` | Shared takeaways by session | SAFE-017 |
| Open Box | Player | `/box` | Earned, claimed, claimable, "Go to the game booth when it's open" | GAME-073 |
| Paused state | Player | Banner on every page. Every page except Home shows a short paused screen instead, and `/code/qr` returns 423 `PAUSED`, so an open My Code page hides its code (GAME-102) | Friendly, short, no shaming | UI-033, DEC-068 |
| Wrapped cards | Player | `/wrapped` | Six swipeable cards, Save as image | WRAP-010 |
| Staff log in | Usher, admin | `/staff/login` | Username, password | ARCH-036, DEC-063 |
| Usher console | Usher | `/usher` | Big buttons for each scan type | GAME-112 |
| Admin console | Admin | `/admin` | Game state switch first, then queues | GAME-110 |
| Main screen: leaderboards | Screen | `/screen/players`, `/screen/churches` | Readable from the back of the room | UI-041 |
| Main screen: takeaway wall | Screen | `/screen/takeaways` | One approved shared post at a time | SAFE-018 |
| Main screen: photobooth | Screen | `/screen/photobooth` | The photobooth's slideshow, admin-approved photos only. Coming soon until its link is set | SAFE-038, DEC-079 |
| Main screen: check-in QR | Screen | `/screen/checkin/{id}` | Opened from the link an admin makes, with a countdown to the close time the admin entered | GAME-020, GAME-028, DEC-070 |
| Main screen: off | Screen | `/screen` | "Side Quest is offline", or the recap, as an admin chooses | UI-044 |
| Main screen: conference recap | Screen | `/screen/recap` | Sunday before prizes | WRAP-020 |
