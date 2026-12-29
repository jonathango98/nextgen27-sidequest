# 08 Side Quest Wrapped

- Status: Active (each rule has its own status)
- Owner: Jonathan (@jonathango98)
- Version: 1.2.0
- Last updated: 2026-12-28

> Protected file. Changes go in a PR that Jonathan approves (ENG-080).

Wrapped is a personal recap of the weekend, like a year-end music recap: short cards you swipe through. It unlocks on Sunday right after results. It only reads data the game already has. It collects nothing new.

## 1. Basics

- **WRAP-001** [LOCKED] Wrapped reads existing data only. It adds no new questions, no new fields, and no tracking.
- **WRAP-002** [LOCKED] An admin unlocks Wrapped on Sunday right after the results. Before that, `/wrapped` shows "Your Wrapped unlocks on Sunday." Config: `wrapped.unlock`.
- **WRAP-003** [LOCKED] No email is collected, so the recap lives in the browser the person played on. A player can also log in on another phone with their PIN (ARCH-032). "Save as image" is the backup.
- **WRAP-004** [LOCKED] Wrapped stays open until the data retention date, 365 days after the event (SAFE-014).
- **WRAP-005** [PROPOSED] Effort: about 1 to 2 weeks for one developer. It fits the January build. Playtest 2 ends with a test recap.

## 2. Personal recap cards

`##` means the player's own number.

| Card | Title | Content | Rules |
|---|---|---|---|
| 1 | NextGen 2027 Wrapped | "Hi, [first name]. Here's how your weekend at NextGen went." | |
| 2 | People you met | `##` people from `##` churches, plus your first friend | WRAP-011 |
| 3 | Your collection | `##` favorite verses and `##` favorite foods collected from people you met, plus your top verse | WRAP-012 |
| 4 | Your journal | `##` takeaways from `##` sessions | WRAP-013 |
| 5 | Your play style | The Connector, The Explorer, or The Journalist, plus `##` blind boxes earned | WRAP-014, WRAP-015 |
| 6 | Together we made | `##` connections across `##` churches among `##` players, plus your church's average points, and `##` from your church played and met `##` other churches | WRAP-016, WRAP-030 |

- **WRAP-010** [LOCKED] Six cards, in the order above. The designer sets the final look.
- **WRAP-011** [LOCKED] Card 2 has no regions number. Regions were dropped, so no region data is needed (DATA-010, DEC-048).
- **WRAP-012** [PROPOSED] Card 3 counts the verse and food answers the player typed for the people they met (GAME-015: each person types the other's answer). Verses are picked with book, chapter, and verse pickers, so matching is exact. "Your top verse" is the verse that came up most; a tie goes to the one collected first (DEC-042). Card 3 uses only the player's own pairs (SAFE-006).
- **WRAP-013** [LOCKED] Card 4 shows counts only. It never quotes a takeaway, private or shared (DEC-053).
- **WRAP-014** [PROPOSED] Play style is the category where most of the player's points came from: Connect is The Connector, Explore is The Explorer, Sessions (check-ins and takeaways) is The Journalist. Manual admin awards do not count toward play style. If two categories tie, WRAP-017 sets the order.
- **WRAP-015** [PROPOSED] "`##` blind boxes earned" is blind boxes earned from score (GAME-070), not blind boxes claimed.
- **WRAP-016** [PROPOSED] Card 6 counts: total connections between different churches, the number of churches with at least one player, and the number of players. "Your church's average points" uses the church score (GAME-081), so it follows GAME-089 (shrunk average over active players, DEC-044, DEC-053).
- **WRAP-017** [PROPOSED] A play style tie is broken in a fixed order: The Connector, then The Explorer, then The Journalist (DEC-048). Config: `wrapped.play_style_tie_order`.

## 3. Rules for every card

- **WRAP-031** [LOCKED] Positive only. No low rankings, no "you wrote the fewest takeaways". Spiritual activity is never ranked or compared.
- **WRAP-032** [LOCKED] The "Save as image" file shows the player's own first name, their own numbers, and the card 6 totals, including their church's name and counts, since those name no person (DEC-053). It never shows other people's names. So the first friend's name (card 2) and the top verse text are left out of the image.
- **WRAP-033** [PROPOSED] The server makes the image with Pillow, a new dependency (ARCH-004, DEC-048). The PR that adds it pins the version and says why (AI-021). The image still follows WRAP-032.
- **WRAP-034** [PROPOSED] The first time a phone opens the unlocked Wrapped, it shows "Wrapping things up for you", lines that change, and a bar that fills. The cards are asked for after a random wait, so 300 phones don't ask in the same second (ARCH-070). Then the player taps "Open your Wrapped". After that the phone goes straight to the cards. A failed try is repeated by itself. Without JavaScript, a link opens the cards. Config: `wrapped.loading_min_seconds`, `wrapped.loading_max_seconds` (DEC-091).

## 4. Other recaps

- **WRAP-020** [LOCKED] A conference recap on the main screen on Sunday, before prizes: total connections, churches connected, takeaways shared, and the most collected verse.
- **WRAP-021** [PROPOSED] "Churches connected" means the number of different church pairs with at least one connection between them. Example: if Example Church A has met B and C, and B has met C, that is 3 pairs.
- **WRAP-022** [LOCKED] The conference recap shows totals only. No individual names.
- **WRAP-030** [PROPOSED] Church recap for everyone in the church: card 6 adds how many players from the player's church played and how many other churches they connected with. Every player sees it for their own church. Counts only, no names, no new login (DEC-048). Config: `wrapped.church_recap`.
