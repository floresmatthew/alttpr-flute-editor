# Test plan: weathervane tune

Branch `activation-song`. Covers the weathervane tune (the flute activation song) and the changes that came with it. Tick each box as it passes. Write down anything odd, even if it isn't a failure.

The automated suite (114 tests: 82 server, 32 browser) already covers the rules. This plan is for what it can't cover: real data, the real game, real phones, and how things feel to use.

## 0. Setup

- **Local dev server:** in `server/`, run `python tools/dev_server.py --port 9000 --fresh`, then open `http://127.0.0.1:9000/dev`. Sign in as **alice**, **bob** or **admin** (Ada). Use two browsers, or one normal and one private window, to be two people at once.
- **ROMs:** an unheadered US ROM, a headered copy (512 extra bytes), a randomizer ROM, and a file that isn't A Link to the Past.
- **Emulator:** one that can load a save near Kakariko before the weathervane has been used.
- **Database:** a restored copy of the production database on a local Postgres (section 1). Never test against production.

## 1. Database migration (highest risk: do this first)

Production has never run a migration. On its first start, the app records the database as the baseline, then upgrades it to `0002`.

- [ ] Take a fresh backup of production. Restore it to a local Postgres 16.
- [ ] Before starting the app, note: the number of tracks, users and ratings, and a few tunes' hex, titles and average ratings.
- [ ] Start the branch against the copy. It starts with no errors in the log.
- [ ] `SELECT version_num FROM alembic_version` gives `0002`.
- [ ] The counts and the noted tunes are unchanged. Every existing track has `kind = 'travel'` and no `travel_id`.
- [ ] The unique rule on `hex` is gone (`\d tracks` shows `ix_tracks_hex`, but not unique).
- [ ] Restart the app: it starts cleanly and does not migrate again.
- [ ] Start two app processes at once against a second fresh copy: both come up (the advisory lock keeps them in turn).
- [ ] The library, home page, review page and profile pages all show the existing tunes, with their ratings.
- [ ] **Rollback rehearsal:** restoring the backup into a clean database and starting `main` works. That's the way back if the deploy goes wrong. Downgrading the migration is not, once duplicate hex exists.

## 2. In the game (the part tests can't check)

Patch with the editor, then play it in the emulator.

- [ ] **Travel tune only:** Patch a new travel tune with no weathervane tune. The flute plays the new tune; at the weathervane the game's own song and echo play, and the bird is released.
- [ ] **Both:** Patch a travel tune and a weathervane tune. At the weathervane the new song plays with its echo (the echo is quieter and a little behind). The bird is released. Afterwards the flute plays the travel tune and flying works.
- [ ] **Game's own song as the weathervane tune:** sounds exactly like the unpatched game.
- [ ] **Short travel tune (21 bytes or less):** the reverb plays. **Long one (22–45 bytes):** no reverb, and no stray sound.
- [ ] **A 64-byte weathervane tune:** plays to the end, with no garbage afterwards.
- [ ] **First note at 119 ticks:** plays and echoes correctly (the editor refuses 120).
- [ ] **Length:** a weathervane tune much shorter than 11.5 s, and one much longer. Note what the game does in each case: does the bird wait, or get cut off? Does Link stand there? Does anything break? The ⓘ text says a longer tune "may not line up with what happens in the game"; check that this is true and no worse. Do the same for a travel tune much longer than 2.3 s (warp timing, any overlap).
- [ ] **Rests and quiet notes** in the weathervane tune: the echo keeps rests silent.
- [ ] **Headered ROM:** Patch works and gives the same result.
- [ ] **Randomizer ROM:** Patch works, both tunes play.
- [ ] **Wrong ROM:** Patch refuses and says why. Nothing is downloaded.
- [ ] **IPS matches Patch:** for a library set with both parts, apply its IPS (Save IPS) to a clean ROM. It's byte-for-byte the same as a Patch of the same tunes. The file is named `…-with-weathervane.ips`.
- [ ] The ROM file never leaves the browser (the browser's network tab shows only `/api/rom-patch`, no upload).

## 3. Composing in the editor

On a desktop and on a phone (a real one if possible).

- [ ] **Tabs:** "Travel tune" and "Weathervane tune (optional)". Switching changes the staff, note controls, hex box, byte count, Clear and Reset. Each tab keeps its own notes.
- [ ] **ⓘ buttons:** tap or click opens the tip and doesn't switch tabs. Another tap, Esc, or a click elsewhere closes it. It works on a phone. Each tip gives the game's length (2.3 s and 11.5 s).
- [ ] **Length by the controls:** reads "about X s (the game's: 2.3 s)" on the travel tab and "… 11.5 s" on the weathervane tab.
- [ ] **Insert travel tune:** shows only on the weathervane tab, and the staff doesn't move when you switch tabs. On an empty staff it copies the travel tune; with a note selected it inserts after it; with nothing selected it adds at the end.
- [ ] **Too long:** the byte count above the staff turns red with "· N over". Submit greys out but keeps its label. The tab status shows no error and no red.
- [ ] **First note over 119 ticks** (weathervane tab only): its length is red, with "First note: at most 119 ticks" above the staff. Selecting it explains the echo. The travel tab never shows this.
- [ ] **Clear** asks to clear the named part. **Reset** puts back the game's own tune for the part shown.
- [ ] **Hex box:** Load, Copy and Reset work on the part shown. Bad hex gives a clear message.
- [ ] **Link:** the copied link has `?t=…&a=…`. Opening it in a fresh window loads both parts. A link with only `?t=` (including links made before this branch) loads with no weathervane tune.
- [ ] **Play:** plays the part shown, with no echo or reverb added. Pause and resume work. The word under the icon switches between Play and Pause.
- [ ] **Header:** always one line and the same height, for a new tune, a library tune, a pending one and while editing. On a phone too, with a long title. The tabs and staff never jump while you type notes.
- [ ] **Title:** "Untitled tune ✎" can be clicked and typed in. It's plain text for a submitted tune. The title you typed comes back after looking at a library tune and returning to your own.
- [ ] Dark mode: everything above is readable.

## 4. Submitting and who owns what

Each person's tunes are their own. The library checks for duplicates against **approved** tunes only, so a pending tune never blocks anyone.

| # | Steps | Expected |
|---|---|---|
| 4.1 | Alice submits a travel tune only; admin approves it. Bob submits the **same** travel tune **with** a weathervane tune. | Bob's is allowed: a set of his own. The review card warns that the same travel tune is approved. |
| 4.2 | The reverse: Bob's pair is approved first, then Alice submits the same travel tune alone. | Alice's is allowed (Bob's has a song, so it is not the same). |
| 4.3 | After 4.1, the moderator approves only Bob's travel part. | Blocked: alone it would be a copy of Alice's. Approving both together works. |
| 4.4 | Someone submits the exact same travel tune alone as an approved one without a song. | Blocked at submit, with a message naming the original. |
| 4.5 | Someone submits the exact same pair as an approved set. | Blocked at submit. |
| 4.6 | A different travel tune with the same weathervane tune as an approved one. | Allowed, with a warning on the card. |
| 4.7 | Alice and Bob both submit the same new pair; both are pending. Approve Alice's. | Bob's card now shows a block, and his can't be approved. |
| 4.8 | Alice opens her own approved travel tune (no song), writes a weathervane tune, and submits. | The button says "Submit weathervane tune", with the title fixed to hers. The song joins her tune. |
| 4.9 | The same as 4.8, but her travel tune is still pending. | Same: it joins her pending tune. |
| 4.10 | Bob opens Alice's approved travel tune, writes a weathervane tune, and submits. | The button says "Submit both". Bob gets his own new set, with his title; Alice's tune is untouched. |
| 4.11 | Alice tries to add a second weathervane tune to a tune that already has one. | Not offered. The only way is Edit. |
| 4.12 | Limits: 5 pending at once, 20 a day. A pair counts as one. | The 6th pending submission (or 21st that day) is refused with a clear message. |

- [ ] 4.1 · [ ] 4.2 · [ ] 4.3 · [ ] 4.4 · [ ] 4.5 · [ ] 4.6 · [ ] 4.7 · [ ] 4.8 · [ ] 4.9 · [ ] 4.10 · [ ] 4.11 · [ ] 4.12
- [ ] Signed out: Submit is greyed, with the sign-in line. A banned or limited account: "cannot submit".

## 5. Review (as admin)

- [ ] Each card is a checklist with a line per part: play, kind, bytes, author, status, warnings and blocks.
- [ ] Approve both. Approve the travel tune only (the song stays pending). Then approve the song later.
- [ ] A song can't be approved before its travel tune; the card explains why.
- [ ] Rejecting a travel tune also rejects its waiting song.
- [ ] Warnings (yellow) and blocks (red) read clearly and name the other tune.
- [ ] The pending count in the header goes down as cards are handled.

## 6. Editing

- [ ] **Author edits notes and title** of a pending tune: Save is greyed until something changes, and the header stays one line.
- [ ] **Author edits an approved tune:** it goes back to review, and moves up under Newest once it's re-approved.
- [ ] **Author adds a weathervane tune** to their own tune while editing it.
- [ ] **Emptying the weathervane tune while editing:** Save is greyed, and the message says to delete it from the library instead.
- [ ] **Admin edits someone else's tune:** the button says "Edit as admin", and the header shows "editing" and "by X".
- [ ] **Another member** sees no Edit on Alice's tune.
- [ ] **Library "…" → Edit tune** opens the editor already editing. Reloading doesn't start editing again.
- [ ] **Cancel** puts both parts and the title back.
- [ ] **A rejected tune, edited,** goes back to review.

## 7. Library and ratings

- [ ] Each row shows the title, the travel tune and the weathervane tune ("None" if there isn't one), each with its own play button and stars.
- [ ] Rating one part doesn't change the other. In the editor, each tab shows its part's stars, and rating there works.
- [ ] **Newest** is the most recently approved first. "Added" shows the approval date, and so does New tunes on the home page.
- [ ] **Top rated / Most rated** use the travel tune's rating.
- [ ] **Search** by title and by author.
- [ ] **My tunes** and `/user/<name>` show the right sets.
- [ ] **"…" menu:** Edit tune, Delete weathervane tune and Delete tune show only to the right people. On the **last row** the menu is not cut off.
- [ ] **Delete weathervane tune** leaves the travel tune. **Delete tune** removes both, and their ratings.
- [ ] **Phone:** rows become cards, nothing hangs off the side, and the buttons sit on one line.

## 8. Everything else (regression)

- [ ] Discord sign-in and sign-out. Roles page, ban and unban.
- [ ] About, Help (byte format), Release notes and Roadmap read correctly: "weathervane tune" everywhere, and no "activation song" left on any page.
- [ ] The home page sidebar ("+ weathervane" marker; play buttons).
- [ ] No errors in the browser console on any page.

## 9. Deploy

- [ ] Back up production right before deploying.
- [ ] Deploy (`.\deploy\deploy.ps1`). Watch the log for the migration to `0002`.
- [ ] Smoke test on the live site: library loads, a tune plays, Patch works on a ROM, one submission and one approval with a test account (then delete them).
- [ ] Keep the backup until the release has run cleanly for a few days.
