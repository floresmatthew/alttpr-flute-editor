# ALttP Flute Tune Editor and Library: Specification

Version 1.0 · 2026-12-15 · Owner: Lumaga

A browser tool for writing custom tunes for the flute sound effect in *The Legend of Zelda: A Link to the Past*, plus a community library where signed-in users share, moderate and rate tunes.

| Part | Where | Status |
|---|---|---|
| Editor and library | `server/` (Flask, Postgres, Docker) on AWS Elastic Beanstalk | Live |

---

## 1. Scope

### In scope
- Composing a tune on a staff that fits the flute sound slot: 45 bytes, or 21 to keep the reverb.
- Copying the tune as hex or as a share link, and loading a tune from hex.
- Patching the user's own ROM in the browser.
- Discord sign-in, submissions, moderation, 1–5 star ratings, role management.

### Out of scope (for now)
- The longer flute tune that plays when the flute is activated (SFX1 `$17` plus `$18`, two voices).
- Composing SFX2 `$3E` separately. It is always built from the tune as a reverb (§2.5); turning it off for more room is enhancement E1, §10.
- Rearranging the sound-effect block to free more space (planned: enhancement E2, §10).
- Distributing BPS patch files. (IPS patches of library tunes are generated in the browser; see the editor page.)
- Storing or transmitting ROM data of any kind.

---

## 2. The sound data

### 2.1 Location (US ROM, no copier header)

| Item | SNES address | File offset |
|---|---|---|
| SFX2 pointer table entry `$13` | `$1A8BF4` | `0xD0BF4`, holds `A0 23` |
| Flute sound (SFX2 `$13`) | `$1A9750` | `0xD1750`–`0xD1764` (21 bytes), or up to `0xD177C` (45 bytes) for a tune without reverb |
| Reverb (SFX2 `$3E`), built from the tune (§2.5) | `$1A9765` | `0xD1765`–`0xD177C` (24 bytes) |
| SFX2 pointer table entry `$3E` | `$1A8C4A` | `0xD0C4A`, holds `B5 23` (ARAM `$23B5`, confirmed in a US ROM) |
| SFX2 accompaniment entry for `$13` | `$1A8C60` | `0xD0C60`, holds `3E` (reverb on) or `00` (off) |
| Next sound (SFX2 `$12`) | `$1A977D` | `0xD177D`, never written |

A ROM with a 512-byte copier header adds `0x200` to every file offset.

### 2.2 Byte format

| Byte | Meaning |
|---|---|
| `E0 0D` | Header: instrument `$0D` (flute). Always the first two bytes. |
| `01`–`7F` | Length in ticks. Applies to the following notes until the next length. |
| `00`–`7F` straight after a length | Volume. `00` is silent, a rest. |
| `80`–`C7` | Note. Plays at the current length and volume. |
| `00` | End of sound when read where a length or note could be. Anywhere else it must be a volume. |

**Reading rule:** a byte below `80` is a length, and if the next byte is also below `80` (including `00`), that byte is a volume.

**Pitch:** `$AB` = D5 (confirmed by ear). A note's byte is its MIDI number plus `0x61`. The engine reads `$80` (G1) to `$C7` (F#7) as notes, but the editor and the server support only `$91` (C3) to `$C0` (B6), the range of the staff.

**Original tune:** `E0 0D 08 46 AB B0 B2 B7 B2 60 B4 08 3C AB B0 B2 B7 B2 60 B4 00`

**Original reverb:** `E0 0D 04 00 A8 08 28 AB B0 B2 B7 B2 60 B4 08 1E AB B0 B2 B7 B2 60 B4 00`

### 2.3 Encoding rules (editor output)

| Change from the previous note | Bytes written |
|---|---|
| None | 1 (`NN`) |
| Length only | 2 (`LL NN`) |
| Volume (length repeated) | 3 (`LL VV NN`) |
| First note | 3 (`LL VV NN`) |

The budget is 45 bytes. The header (2) and end byte (1) leave 42 bytes for notes. A tune of 21 bytes or fewer keeps the reverb.

### 2.4 Validation (server, `services/tune.py`)

A submitted tune is valid only if all of these hold:
- It is 6 to 45 bytes long.
- It starts with `E0 0D` and ends with `00`, and any other `00` is a volume straight after a length.
- The first note has both a length and a volume before it.
- Every length or volume byte is followed by a note in `80`–`C7`.
- Every pitch is in `91`–`C0` (C3 to B6), the staff's range.
- It has at least one note.
- It contains no other command bytes (for example `F1`, `F9`, `FF`).

Accepted input forms are `E0 0D ...`, `e00d...` and `0xE0,0x0D,...`. Hex is stored normalized as uppercase pairs separated by single spaces.

### 2.5 Reverb (SFX2 `$3E`)

The flute's accompaniment byte (`0xD0C60`, `3E`) makes the game play SFX2 `$3E` on a second channel at the same time as the tune. `$3E` is the tune again, softer and 4 ticks late, which gives the flute its reverb. The editor never composes it: it is always built from the tune.

- **Delay:** insert `04 00 A8` after the header: a 4-tick note at volume 0.
- **Volumes:** every volume byte becomes `max(v − 30, ceil(v / 2))`. 70 → 40 and 60 → 30 (as in the original), 100 → 70, 40 → 20, 1 → 1, 0 → 0.
- **Everything else** is copied unchanged.
- **Size:** always the tune's size plus 3, so a tune of at most 21 bytes gives a reverb of at most 24 (`0xD1765`–`0xD177C`). `0xD177D` starts the next sound.
- **Longer tunes (22–45 bytes):** the tune runs on into `$3E`'s space, so there is no reverb. Record and IPS patches write `00` at `0xD0C60`, and the game plays only the tune. A short tune writes its reverb and sets `0xD0C60` back to `3E`.
- **Editor display:** a "No reverb" tag, with a tooltip, shows next to the note count and the byte readout while a tune is 22–45 bytes.
- **Built in one place:** `reverb()` and `rom_writes()` in `services/tune.py`. Record gets the writes from `/api/rom-patch`; IPS files are built from the same list. The editor does not display it; the docs page explains it. A test checks that the original tune gives the original reverb exactly.
- **Playback:** the editor and library play the tune only, without the reverb (for now).

---

## 3. Editor (front end)

### 3.1 Composing
- **Staff:** a treble staff that grows with the tune.
  - **Mouse:** click empty staff to add a note at that pitch, and drag a note up or down to change its pitch.
  - **Touch:**
    - **Sideways swipe:** scrolls the staff.
    - **Tap:** selects a note, or adds one on empty staff.
    - **Vertical drag:** changes pitch, but only on a note that is already selected.
- **Selected-note controls:** flat and sharp (±1 semitone), octave down and up, Delete, Length input, Volume input.
- **Length buttons:** note values with icons: 32nd (4), 16th (8), 8th (16), quarter (32), half (64), whole (127), plus a Dotted switch (×1.5; off for whole). 8 ticks = a 16th, from the original tune (five 16ths and a dotted half in 17/16). A readout names the current length, and lengths that are not a plain, dotted or double-dotted value show as tied values (40 = quarter + 16th). `noteValue()` in `core.js` does the naming.
- **Staff symbols:** each note and rest is drawn by its value: open heads for half and whole, no stem on a whole, flags for 8th and shorter, dots for dotted values; rests from whole (hangs from the fourth line) to 32nd. A tied length is drawn as the longest value that fits.
- **Playback speed (admins only):** a Speed link by the transport opens a slider, 4–24 ms per tick (default 8.5), kept in that browser's local storage.
- **Volume buttons:**
  - **Values:** Rest (volume 0), 40, 70, 100. Volume 1 is just quiet, not a rest.
  - **Range:** 0–127 (`$7F`); 70 (`$46`) is the original's main volume.
  - **Rest cost:** selecting Rest shows its cost: about 6 bytes in mid-tune, 3 for the rest and 3 to return to normal volume.
- **Keyboard:**
  - **Left and right:** select the previous or next note.
  - **Up and down:** move the selected note a semitone, or an octave with Shift.
  - **Delete:** removes the selected note.
  - **Enter:** plays the selected note.
  - **Space:** plays the whole tune.
- **Playback:** Play and pause use a synthesized tone at 8.5 ms per tick, measured against the game by ear. Note lengths are correct relative to each other.

### 3.2 Byte bar
- **Readout:** "N of 45 bytes used", the bytes still free (or how far over), and the hex cells colored by role (header/end, length, volume, pitch).
- **Actions:** Record, Copy link and IPS patch sit with the play controls; the hex box has Load, Copy, Clear and Reset (puts back the original flute tune).
- **Mobile (≤ 700 px):** the bar collapses to one row with a "Bytes and patch" toggle. When open it scrolls on its own, up to 55% of the screen height.

### 3.3 Share links
- **Format:** `<page>?t=<hex without spaces>`, for example `?t=E00D0846ABB2B700`.
- **Loading:** a valid link loads the tune on page open. An invalid link, one with no notes, or junk in it falls back to the original tune with a message.
- **Over budget:** Copy link refuses a tune over 45 bytes.
- **Length:** links carry up to 45 bytes (90 hex digits).

### 3.4 Patch ROM
The file never leaves the browser.
1. The user picks a `.sfc`, `.smc`, `.rom` or `.bin` file.
2. **Size:** the size must be a multiple of 1 KB, optionally plus 512 bytes. Unheadered size 1–16 MB.
3. **Header:** a size ending in 512 bytes is treated as a copier header and adds `0x200` to every offset.
4. **Pointer checks:** `0xD0BF4` must be `A0 23`, `0xD0C4A` must be `B5 23`, and `0xD0C60` must be `3E` or `00` (all plus header), otherwise nothing is patched. The checks and the writes come from the server (`/api/rom-patch`, `ROM_CHECKS` and `rom_writes()` in `services/tune.py`); the ROM itself never leaves the browser.
5. **Write:** the tune's bytes are written at `0xD1750` (plus header). A tune of up to 21 bytes also gets its reverb at `0xD1765` and `3E` at `0xD0C60`. A longer tune gets `00` at `0xD0C60`.
6. **Checksum:** recalculated at `$FFDC`, but only when the ROM is a power-of-two size and the old checksum was valid.
7. **Download:** the result downloads as `<original name>-flute.<ext>`, and the original file is untouched.

### 3.5 Documentation page
`hex-format.html` covers the byte format, byte costs, a worked example, the pitch table, ROM locations, and what is confirmed or untested.

---

## 4. Library (server)

### 4.1 Access rules

| Action | Signed out | Signed in |
|---|:-:|:-:|
| Use the editor, copy, share, patch ROM | ✓ | ✓ |
| Browse, load and copy approved tunes | ✓ | ✓ |
| Submit, rate, delete own tunes | | `member` |
| Approve, reject, delete any tune | | `moderator` |
| Grant and revoke roles | | `admin` |

The editor never requires a server. If the API is unreachable, the library card says so and the editor keeps working.

### 4.2 Identity
- **Login:** Discord OAuth2, authorization code flow, scope `identify`.
- **Stored:** the Discord user ID, the display name (`global_name`, falling back to the username) and the username. Both are refreshed at every login.
- **Profile pages:** `/user/<username>` lists that person's approved tunes. The username is Discord's (lowercase, unique). If someone else signs in with a username already on file, the older account loses it. Someone who has not signed in since usernames were stored has no page yet, and their name in the library is not a link.
- **Not stored:** avatars or Discord tokens.

### 4.3 Roles and permissions

| Permission | member | moderator | admin |
|---|:-:|:-:|:-:|
| `track.submit` | ✓ | ✓ | ✓ |
| `track.rate` | ✓ | ✓ | ✓ |
| `track.delete_own` | ✓ | ✓ | ✓ |
| `track.review` | | ✓ | ✓ |
| `track.delete_any` | | ✓ | ✓ |
| `user.manage_roles` | | | ✓ |

- **First sign-in:** a new account gets `member`.
- **Bootstrap admin:** the account matching `BOOTSTRAP_ADMIN_DISCORD_ID` gets `admin` at sign-in.
- **Banning:** revoking `member`. A returning user is never re-granted it.
- **Self-protection:** an admin cannot revoke their own `admin` role.
- **Audit:** every grant and revoke writes a `role_audit` row with the actor and an optional reason.
- **Checks:** the code checks permission names, never role names.

### 4.4 Tracks
- **Submission:** a submitted track is `pending`. A moderator sets it to `approved` or `rejected`.
- **Duplicates:** hex is unique across all tracks.
- **Per-user limits:** at most 5 pending tracks at once and 20 submissions per day.
- **Titles:** 1–60 characters, with control and format characters stripped and whitespace collapsed.

### 4.5 Ratings
- **Scale:** whole numbers 1–5, one rating per user per track. Rating again replaces the earlier score, and the user can remove a rating.
- **Eligibility:** approved tracks only, never your own, and `track.rate` required.
- **Cached totals:** `rating_sum` and `rating_count` live on the track and are updated in the same transaction, with the track row locked.
- **"Top rated" order:** by `(sum + 3×5) / (count + 5)`, then rating count, then newest.

### 4.6 Data model (Postgres)

| Table | Key columns |
|---|---|
| `users` | `id`, `discord_id` (bigint, unique), `display_name`, `username` (unique, nullable), `created_at`, `last_login_at` |
| `roles` | `id`, `name` (unique), `description` |
| `permissions` | `id`, `name` (unique), `description` |
| `role_permissions` | (`role_id`, `permission_id`) |
| `user_roles` | (`user_id`, `role_id`), `granted_by`, `granted_at` |
| `role_audit` | `id`, `user_id`, `role_id`, `action` (grant/revoke), `actor_id`, `reason`, `created_at` |
| `tracks` | `id`, `user_id`, `title`, `hex` (unique), `byte_len`, `status`, `reviewed_by`, `reviewed_at`, `rating_sum`, `rating_count`, `created_at` |
| `ratings` | (`user_id`, `track_id`), `score` (1–5), `created_at`, `updated_at` |

- **Deletes:** deleting a user deletes their tracks, ratings and roles.
- **Full DDL:** `server/schema.sql`. The app creates the tables and seeds the roles at startup, with an advisory lock so several workers can start at once.

### 4.7 API

Every non-GET request must send `X-Requested-With: fetch`.

| Method | Path | Needs | Notes |
|---|---|---|---|
| GET | `/auth/login` | – | Redirects to Discord |
| GET | `/auth/callback` | – | Verifies state, creates or updates the user |
| POST | `/auth/logout` | – | |
| GET | `/api/me` | – | `user`, `permissions`, `roles` |
| GET | `/api/tracks` | `mine`: signed in; `pending`: `track.review` | `scope`, `sort=new\|top`, `q`, `limit` ≤ 50, `offset` |
| POST | `/api/tracks` | `track.submit` | `{title, hex}` → 201 |
| POST | `/api/tracks/<id>/approve`, `/reject` | `track.review` | |
| DELETE | `/api/tracks/<id>` | `track.delete_any`, or own + `track.delete_own` | |
| PUT | `/api/tracks/<id>/rating` | `track.rate` | `{score: 1–5}` |
| DELETE | `/api/tracks/<id>/rating` | `track.rate` | |
| GET | `/api/users?q=` | `user.manage_roles` | Name or Discord ID |
| POST | `/api/users/<id>/roles` | `user.manage_roles` | `{role, action: grant\|revoke, reason}` |
| GET | `/healthz` | – | Runs `SELECT 1` |

**Track JSON:** `id, title, author, author_id, hex, status, rating (average or null), ratings (count), my_rating, created`.

**Library page:**
- **Views:** All tunes and My tunes (signed in), as tabs.
- **Search and sort:** the list updates shortly after typing stops (300 ms), and at once when Sort changes, without a page reload; the address follows along. There is no Search button. Without JavaScript, Enter in the box sends the form, and a `<noscript>` Search button appears.
- **Clear search:** shown while a search is active.
- **Rows:** the title is a link to the editor, and the author links to their profile page. The date reads "3 days ago", with the date as a tooltip. The actions are IPS patch and Copy link. A "…" menu holds Edit tune (it opens the editor already editing, via `/?t=<hex>&edit=1`) and Delete tune, each shown only to people allowed to use it.
- **Phones:** each tune is a card, with "by Author" right after the title.

**Search:** `q` matches the title or author name, case-insensitive, with `%` and `_` escaped.

### 4.8 Security
- **Session cookie:** HttpOnly, SameSite=Lax, Secure, 14 days.
- **OAuth:** a random state value, compared in constant time.
- **CSRF:** the required `X-Requested-With` header.
- **Content Security Policy:** `script-src 'self'` and `frame-ancestors 'none'`, plus `X-Frame-Options: DENY` and `nosniff`.
- **Caching:** API and auth responses are sent with `Cache-Control: no-store`.
- **Request size:** request bodies are capped at 16 KB.
- **Rendering:** all user text is rendered with `textContent`.
- **Secrets:** stored only in environment properties, never in the image or repository.

---

## 5. Deployment (AWS)

```
Browser ──HTTPS──▶ CloudFront ──HTTP:80──▶ Elastic Beanstalk (Docker, t4g.micro, arm64)
                                              │ nginx → container :8000 (gunicorn, 2 workers)
                                              ▼
                                         RDS Postgres (db.t4g.micro)
Image: built locally (linux/arm64) ──push──▶ ECR ◀──pull── Beanstalk
```

- **CloudFront:**
  - **Origin:** HTTP only.
  - **Cache policy:** CachingDisabled.
  - **Origin request policy:** AllViewerExceptHostHeader.
  - **Methods:** all HTTP methods allowed.
- **Beanstalk:** a single instance, with managed platform updates weekly (minor and patch).
- **Deploy file:** `deploy/Dockerrun.aws.json`. Use a versioned image tag for every release.
- **Lock-down:** the server only accepts traffic from CloudFront's origin-facing prefix list, and the database only from the Beanstalk security group.
- **Environment:** `SECRET_KEY`, `DATABASE_URL`, `DISCORD_CLIENT_ID`, `DISCORD_CLIENT_SECRET`, `DISCORD_REDIRECT_URI`, `BOOTSTRAP_ADMIN_DISCORD_ID`, `COOKIE_SECURE`.
- **Estimated cost:** about $24/month on-demand in us-east-1 (RDS about $14 with storage, EC2 about $6.80 with disk, IPv4 $3.65, CloudFront within the free tier).
- **Domain (planned):** a subdomain such as `flute.lumaga.dev`.
- **Step-by-step guide:** "Deploy the flute library on AWS" (Claude Docs).

---

## 6. Repository layout

```
alttpr-flute-editor/
├── README.md, docs/SPEC.md
└── server/
    ├── app.py, schema.sql, requirements.txt
    ├── web/        UI layer: routes, forms, API, templates/
    ├── services/   business layer: auth, tracks, ratings, users, roles, tune.py
    ├── data/       data layer: models.py, db.py, repositories.py
    ├── static/     site.css, editor.css, editor.js, core.js, editor-page.js, site.js, theme.js
    ├── Dockerfile, .dockerignore, .env.example, README.md
    ├── deploy/Dockerrun.aws.json, deploy/deploy.ps1
    ├── tools/      dev_server.py (local only, never deployed)
    └── tests/      test_app.py, test_layers.py, test_browser.py
```

Each layer calls only the one below it: `web` never touches `data`. `tests/test_layers.py` enforces this.

---

## 7. Testing

| Check | Result |
|---|---|
| `pytest` (66 server tests) on SQLite | Pass |
| Browser tests (`test_browser.py`, 10 tests in Edge through Playwright: editor, No reverb tag, Record short/long/headered/refused, editing, Edit as admin) | Pass |
| Browser end-to-end on Postgres, Discord mocked (sign-in, submit, approve, rate, ban, Patch ROM, share links, docs links, mobile) | Pass |
| Container contents and start command, run as non-root against a fresh Postgres | Pass |
| Patch ROM on a real randomizer ROM | Pass (tested by the owner) |
| `docker build`, arm64 build | Not yet run |
| Real Discord OAuth, AWS deployment | Not yet run |

---

## 8. Known limits
- **Tick length:** 8.5 ms per tick was matched to the game by ear, not measured from the engine's timer.
- **ROM coverage:** only the US ROM layout is supported and checked.
- **Schema changes:** the app creates missing tables but does not migrate existing ones. The one change so far, widening the `tracks_byte_len` check from 21 to 45, is done by hand in `init_schema` (Postgres only). The next one should bring in a migration tool, for example Alembic.
- **Rejected tunes:** a rejected tune's hex stays reserved, so it cannot be resubmitted.

---

## 9. Possible next steps
1. **Randomizer integration:** add a flute tune option to a randomizer branch, passed as the share-link hex string.
2. **The long flute track:** find the longer tune that plays when you activate the flute, and let the editor compose it. E2 in §10 lists the likely entries, SFX1 `$17` and `$18`, which still need confirming.

---

## 10. Enhancements under consideration

### Background: how the sound effects are stored

Everything below depends on these facts from the US disassembly (`sound.asm`, `spc.asm`).

- **One upload:** all sound effects are one block, uploaded at boot into the sound chip's memory (ARAM). The block is `$1090` bytes, from ROM `$1A8B70`–`$1A9BFF` (file `0xD0B70`–`0xD1BFF`), and lands at ARAM `$17C0`–`$284F`.
- **Pointers:** the pointer tables hold ARAM addresses, not ROM addresses. The flute's `$23A0` is an ARAM address.
- **Accompaniment table:** when a sound effect starts, the engine looks up its accompaniment byte. Zero plays nothing extra, and anything else starts that second sound effect on another channel at the same time. SFX2 `$13` (the flute) has `$3E`.
- **Free sound memory beside the block:** ARAM `$179E`–`$17BF` (`0x22` bytes, between the engine and the block) and `$2850`–`$287F` (`0x30` bytes, before the fairy theme at `$2880`).
- **Other gaps in sound memory:** `$3C70`–`$3CFF`, `$3DAE`–`$3DFF` and `$3EE1`–`$3FFF`. These are not next to the block.
- **Unused entries:** the disassembly labels 18 entries in the block as unused, `0x190` (400) bytes in total. None is referenced by the pointer tables it lists.

### E1. Longer tunes (done, 2026-12-18)

Tunes can use SFX2 `$3E`'s 24 bytes, for 45 in all. The length decides the layout, with no setting: up to 21 bytes keeps the reverb, and longer tunes give it up (§2.5). Checked against the US disassembly: `SFX2_Accomp` entry `$13` at `$1A8C60` is the only reference to `$3E`, and `HandleValidSFX2` in `spc.asm` stops at a `00` accompaniment byte, so nothing else plays.

**Open questions**
- **Randomizer:** the randomizer's base patch has not been checked for changes to this block or to `0xD0C60`.
- **Emulator test:** play a 45-byte tune with the flute, then play other sounds to confirm nothing else breaks.

### E2. Repack the sound-effect block (long term)

Rebuild the block so the two flute jingles get far more room. The targets are about `$60` bytes for the quick jingle (SFX2 `$13`, today `$15`, or `$2D` with E1) and about `$180` for the long jingle (today about `$100`).

**Approach**
1. Rebuild the block from its parts with the unused entries dropped. That gives up to `0x190` bytes if all of them really are unused.
2. Use the `0x30`-byte ARAM gap after the block by raising the transfer size from `$1090` to as much as `$10C0`.
3. Rewrite every pointer table (SFX1, SFX2, SFX3) with the new ARAM addresses.
4. Give the freed bytes to the flute sounds. The two targets need about `$B3` extra bytes in total, which is within the roughly `0x1C0` available on paper.

**Delivery:** this is a build-time ROM patch (an asar patch or a script), not something the browser editor does. It most likely belongs in a randomizer branch, with the editor then reading the new budgets.

**Open questions**
- **Free-space figures:** two free chunks of about `$40` and `$D0` in bank `$1A` were suggested, but they do not match the disassembly. The disassembly shows the `0x22` and `0x30` ARAM gaps beside the block and the `0x190` bytes of unused entries.
- **Which bytes are truly unused:** "unused" comes from the disassembly. The randomizer and its other patches may use some of these entries or this bank.
- **Sound memory limits:** confirm that nothing else (the echo buffer, songs uploaded later, the credits data at `$2900`) is placed over the block's new range.
- **Long-jingle layout:** decide how its bytes are split between its two voices (SFX1 `$17` and `$18`), and whether the flute kid's tune (SFX1 `$0B` and `$0C`) can share them.
