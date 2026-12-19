# TESTING.md - manual test plan

This file is the **manual** checklist: the things that need a real browser, a real Telegram account or a real
process on a real machine. Everything that can be checked by a program lives in the automated suite instead -
see [`tests/README.md`](tests/README.md) (`pip install -r requirements-dev.txt && python -m pytest`).

Automated and manual coverage overlap on purpose in sections B and C (the HTTP cases below are all asserted by
`tests/api/`), so you can skip them after a normal change and keep them as a smoke test against a deployed instance.

**Not covered by anything automated, so do these by hand after a relevant change:**
the real Telegram login (code / 2FA), a live archiver actually seeing a deletion, section D (the browser UI),
and the Windows toggle scripts.

---

## A. Prerequisites

1. Postgres running, control schema migrated (archive databases are created per account later, by the app itself):
   ```bash
   alembic -c alembic_control.ini upgrade head
   ```
2. `.env` has `CONTROL_DATABASE_URL`, `FERNET_KEY`, `JWT_SECRET` (and, for the first-account flow, `TELEVAULT_BOOTSTRAP_ADMIN_TOKEN`).
   There are no `TG_*`, `DATABASE_URL`, `DB_PATH`, `SESSION_NAME` or `OWNER_USER_ID` settings any more - remove them if they're still in your `.env` from an earlier version.
3. Start the API: `uvicorn api.server:app --host 127.0.0.1 --port 8000`
4. Create the first (admin) account in the web UI by registering with the bootstrap token as the invite code -
   or from a shell: `python scripts/manage_admin.py create --username youruser`.
   Then follow Settings -> Telegram setup (credentials, login code, "Create archive database").
   Manual alternative for the archive: create a database yourself, migrate it with
   `alembic -x url=postgresql+psycopg://USER:PASS@HOST:5432/DBNAME upgrade head`, then
   `python scripts/manage_admin.py set-archive --username youruser --db-name DBNAME`.

---

## B. `scripts/manage_admin.py`

Subcommands: `create`, `create-invite`, `set-archive`, `delete-admin` (there is no `promote`: the database allows exactly one admin).
Argument and confirmation behaviour is unit-tested; the interactive prompts are not.

| Test | Command | Expected outcome |
|---|---|---|
| Create | `create --username alice` | Prompts for password (hidden input) twice; on match, creates the admin, prints `Created admin user 'alice' (id=N).` Confirm in DB: `is_admin=true`, `archive_db_ref`/`telegram_*` columns still NULL. |
| Second admin | `create --username bob` | Refused: an admin already exists. Nothing written. |
| Duplicate username | `create --username alice` again | Clean error before any prompt, exit code 1, nothing written. |
| Invite | `create-invite --created-by alice --expires-hours 48` | Prints a single-use token once. Registering with it works; reusing it gives the generic "invalid, expired, or already used" error. |
| Set archive | `set-archive --username alice --db-name alice_db` | Shows the target account and a reminder that this doesn't create/migrate the database; `y` sets `archive_db_ref='alice_db'`. |
| Set archive overwrite | `set-archive --username alice --db-name other_db` | Explicitly warns `This OVERWRITES the existing value` before asking to confirm. |
| Delete admin | `delete-admin --username alice` | Irreversible; you must retype the username. Removes the account, its archive database and its Telegram credentials. |
| Cancel | Any of the above, answer anything but `y` | `Cancelled. Nothing was written.` - confirm no DB row actually changed. |

---

## C. HTTP API (curl)

### C1. Registration

Needs an invite: create one in the web UI (admin -> Invites), with `scripts/manage_admin.py create-invite`, or use
`TELEVAULT_BOOTSTRAP_ADMIN_TOKEN` on a fresh instance with no admin.

| Test | Expected outcome |
|---|---|
| `POST /auth/register` with valid invite+username+password | **201**. Body is `{"access_token": "...", "token_type": "bearer"}` - **no `refresh_token` field**. Response has a `Set-Cookie: televault_refresh=...` header with `HttpOnly`, `Path=/api/auth`, `SameSite=Strict`. |
| Same invite token again | **400** `"That invite token is invalid, expired, or already used."` |
| Nonexistent invite token | **400**, same message (invites don't leak whether they ever existed). |
| Username already taken | **409** `"That username is already taken."` |

### C2. Login

| Test | Expected outcome |
|---|---|
| Correct username/password | **200**, same body/cookie shape as register. |
| Wrong password | **401** `"Incorrect username or password."` |
| Nonexistent username | **401**, **identical message** to wrong-password (confirms no username enumeration). |
| Locked account (`UPDATE users SET is_locked=true`) | **403** `"This account is locked. Contact an administrator."` |
| 5 wrong passwords against **one** account, then a 6th attempt (even with the correct password) | **429** `"Too many failed login attempts for this account."` |
| **Regression test - this is the one that matters:** while account A is throttled, log into a **different, real** account B from the same IP | **200** - B is completely unaffected. If B also gets blocked, the per-account throttle has regressed back to per-IP. |
| 5 failed logins against **usernames that don't exist**, then a 6th nonexistent-username attempt, same IP | **429** `"...from this address."` A real account logging in from that same IP right after should still succeed - this bucket is separate from C2's per-account one. |

### C3. Refresh (use `curl -c/-b cookiejar.txt`, no request body needed)

| Test | Expected outcome |
|---|---|
| Valid cookie | **200**, new `access_token`, `Set-Cookie` rotates to a **different** token value. |
| No cookie sent | **401** `"No refresh session found. Please log in again."` |
| Present an **already-rotated** (stale) cookie | **401** `"...already used. All sessions...have been logged out as a precaution..."` - then confirm a sibling session for the same account (if one existed) is **also** now dead. |
| Present a cookie from a session that was **explicitly logged out** | **401** `"You have been logged out. Please log in again."` - the plain message, NOT the "precaution" one - and confirm a **different, still-active** session for the same account is **unaffected**. |
| Present a cookie belonging to a now-locked account | **403** `"This account is locked..."`, and all of that account's other sessions are revoked too. |

### C4. Logout

| Test | Expected outcome |
|---|---|
| Valid cookie | **200** `{"logged_out": true}`, `Set-Cookie` clears it (`Max-Age=0`). |
| No cookie / garbage cookie | Still **200** `{"logged_out": true}` (no-op, not an error). |

### C5. `GET /auth/me`

| Test | Expected outcome |
|---|---|
| Valid access token | **200** with `id`, `username`, `is_admin`, `created_at`, `last_login_at`. Confirm `password_hash` and `telegram_*` columns are **absent**. |
| No/garbage token | **401**. |

### C6. Archive access (`get_archive_connection`)

| Test | Expected outcome |
|---|---|
| Account with `archive_db_ref` set to a real, migrated database | `GET /api/chats` / `/messages` / `/deleted` / `/stats` → **200**. |
| Account with `archive_db_ref = NULL` | Same endpoints → **409** `"Your archive database hasn't been created yet..."` (reason `archive_unattached`) - **not** 403. The message must not mention linking Telegram (that is a separate step). |
| `archive_db_ref` pointing at a database that doesn't actually exist | **503** `"...currently unavailable..."` |

### C6b. Chat view backend (`/api/chats/{id}/window`, `DELETE /api/chats/{id}`)

Needs a Bearer token of an account with an archive that holds a chat. Use `/docs` (Swagger) if curl is awkward.

| Test | Expected outcome |
|---|---|
| `GET /api/chats/<id>/window?limit=5` | **200**, the 5 newest messages **oldest first**, `has_older: true`, `has_newer: false`, each row has `edit_count`. |
| Take the first row's `id`, call again with `before=<that id>` | The 5 messages just before it, no overlap, no gap. Repeat until `has_older` is `false`. |
| `...window?around=<id of any message>&limit=7` | That message in the middle, `anchor_id` = its id. |
| `...window?around_date=2025-06-01` (a day inside your history) | Window around the first message on or after that day. |
| `...window?around=1&before=2` | **422**, reason `too_many_anchors`. `limit=0` or `limit=500` → **422**. |
| `...window?media=photo&media=video` (a chat that has some) | **200**, only messages whose file is a photo or a video, oldest first; `media=photo&kind=deleted` gives only deleted photos. `media=gif` or six `media` values → **422**. |
| Window with a message id that belongs to ANOTHER chat | **404** `message_not_found`. |
| `DELETE /api/chats/<id>` on a chat you can spare, archiver running | **200** with counts; the chat is gone from `/api/chats`, `/api/chats/options` and the Stats table. Messages from it no longer appear in the feed. |
| Same chat, then someone writes to you again (or send yourself a message in that chat) | The chat reappears with only the new message. |
| `DELETE` on a chat that is on "Chats not archived" | **200**, `block_rule_kept: true`; the Settings list still shows it. |
| Same, with `?also_unblock=true` | **200**, `block_rule_kept: false`; the chat is gone from the Settings list too. `?also_unblock=maybe` → **422**. |
| `DELETE` while a backfill is running | **409** `backfill_running`, nothing deleted. |
| `DELETE` on an id that does not exist | **404** `chat_not_found`. |

### C6c. Chat view follow-ups (toggle, own messages, light theme)

Needs the web UI, an archive that holds a chat, and a real archiver for the owner row.

| Test | Expected outcome |
|---|---|
| Open a chat, click "Block this chat", confirm; then open Settings (without reloading the page) | The header shows "Not archived" and the button now reads "Archive this chat again" (enabled). Settings -> Chats not archived already lists the chat. |
| Click "Archive this chat again", confirm | The badge disappears, the button reads "Block this chat" again, and Settings no longer lists the chat - no reload needed. |
| Unblock the chat in Settings, then go back to the chat | The header has no "Not archived" badge. |
| `GET /api/archive/owner` on a freshly migrated archive before the archiver has run | `{"owner_id": null}`. All bubbles on the left. |
| Run `python scripts/migrate_archives.py`, start the archiver, reload the chat | `owner_id` is your Telegram user id; your messages are on the right, blue-grey, labelled "You"; others stay on the left with their names. **Real Telegram only.** |
| In Saved Messages | Every bubble is on the right. |
| A message of yours that was deleted afterwards | On the right, with the red (seal) tint, not the blue-grey one. |
| An archive that was NOT migrated | The chat view works; everything on the left; no error. |
| Switch to the light theme | Noticeably dimmer than before: grey-lavender page, soft borders, all text readable, deleted (red) and edited (indigo) still unmistakable. Judge on your own monitor. |

### C6d. Live refresh, show-in-context, theme icons, phone (2026-11-06)

| Test | Expected outcome |
|---|---|
| Open a chat; with the archiver running let a new message arrive in that chat (no click, no reload) | Within ~10 s the chat list preview and count change and the message appears at the bottom. If you were reading higher up, nothing jumps. |
| Delete a recent message in Telegram while that chat is open | Within ~10 s that bubble turns red (deleted). |
| Open Stats, wait a minute, check the server log or network tab | No requests to `/api/chats` while another tab is open. |
| In a chat press "Edited", click "Show in context" on a message, press "Edited" again, click "Show in context" on the SAME message | It jumps there every time. |
| Start the archiver on one device, watch another device | Its button changes within about 5 s without a reload (phone: after unlocking). |
| Login, Register, Telegram setup, Terms, Privacy and a wrong address (404) | The theme button shows the sun/moon icon (not a text symbol) and switches with the theme. |
| iPhone: open Backfill | The page does not scroll sideways; the history table scrolls inside its own box. |
| Edited messages in a group chat | No coloured bar on the left; the "Edited N times" chip is there. |
| Windows: run `scripts\toggle_archiver.bat`, enter your account id | It starts (or stops) the archiver instead of failing with "empty string". **Windows only; I could not run it.** |

### C6e. Polish before 3.1.0 (2026-11-07)

| Test | Expected outcome |
|---|---|
| Click anywhere on the calendar button in a chat header | The date picker opens. Pick a day: the chat jumps there. Open it again and pick the SAME day: it jumps again. |
| Open a chat from a search hit / "Show in context" | The whole row of that message glows, pulses slowly about three times and fades within ~6 s. With the system "reduce motion" setting on: a steady glow, no blinking. Looks right in light and dark themes. |
| Start the archiver | The button's icon changes from the closed box with an x to the open box (green). Stop it: back again. |
| Look at the bottom of the rail, expanded and collapsed | Archiver, then theme + language, then Log out last on its own row (with its words when expanded on a desktop screen). On a phone the controls stay one icon row. |
| Open Stats and Settings and leave them open | They update by themselves (the Settings status strip about every 30 s, Stats about every minute) without flicker; switch to another tab and no requests are sent for them. |
| Open Settings on a wide screen | A status strip (badge, checks in a row, Refresh) above three groups of tiles: Telegram, What is archived, Storage & cleanup. There is no Health tab in the rail. |
| Click a tile (e.g. Files) on a wide screen | A pop-up opens over a dimmed page with the section's title and an x; Escape, the x, or a click on the dimmed area closes it; the browser Back button closes it too and stays on Settings. |
| Click "Delete all stored data", then its button | The confirmation dialog sits on top of the pop-up; Escape closes only the dialog, the pop-up stays. |
| Do the same on a phone (< 640 px) | Tiles stack in one column; a section opens as a full page with a back arrow (no x); the back arrow and the phone's Back gesture return to the tiles. |
| Settings -> Auto-read (first time) | A red-bordered warning, the description, the "I understand" tick; the chat list is greyed out with "Tick the box above..."; Save is disabled. No private chat or bot appears in the list. |
| Tick "I understand", tick two chats, then untick one and tick it again | The list unlocks; Save becomes live after the first tick; after the untick/re-tick it is live only if the set really differs from the saved one (nothing saved yet: with no chats ticked it is off). |
| Type part of a chat name in the search box, then clear it | Rows narrow and come back; chats ticked but hidden by the search stay ticked (the counter keeps counting them). |
| Save, then reopen the pop-up | "You accepted these terms on <date, time>" replaces the tick; the saved chats are ticked; the tile reads "N chats"; Cancel closes without saving; unticking everything and saving turns it off ("Off") and keeps the date line. |
| With the archiver running and one chosen channel: post or wait for a message in it | Within about 5 s (first message) the chat shows as read in the Telegram app on another device; a second message within 45 s is acknowledged after the gap, not at once; a message that mentions you keeps its mention badge. (Needs a real Telegram account: not covered by the automated tests.) |
| Choose a channel that already has unread messages, Save, wait 2-3 minutes without anyone posting | The channel becomes read on its own (the archiver log shows `Auto-read sweep: 1 chosen chat(s) have unread messages` and then `Auto-read: chat ... marked as read up to message ...`). |
| Before running `scripts/migrate_archives.py`, open Auto-read | The pop-up says the archive needs updating; nothing is acted on. |
| Open Admin on a screen wider than ~1000 px | Users on the left and Invites on the right, side by side; narrower than that they stack. |
| Open the Guide tab (book icon after Settings), in English and Ukrainian, on a desktop and a phone | 8 contents buttons jump to their sections; every step is numbered; steps with a "where" line show it in red; no broken-image icon anywhere (a missing screenshot is simply absent; with only `web/img/guide/en/` filled, the Ukrainian page shows the English pictures); switching language redraws the page. |
| In the Guide tab as the ADMIN account | A 9th section "For the admin: users and invites" and its contents button appear; logged in as a normal user they do not. Clicking a picture opens it larger; Esc, the x and a click outside close it and the focus returns to the picture. The round arrow bottom-right appears after scrolling past the contents row, stays clear of the section's right border, and scrolls back to the top. |
| Log in as the ADMIN and open the Admin tab (desktop and phone, English and Ukrainian) | Wide screen: Users and Invites stacked on the left (4 per page, a pager when there are more), Storage on the right, no gap between Users and Invites; a phone shows one stack (users, invites, storage). Storage shows "TeleVault's share" (files + databases), then "Whole disk" with the note, then: a Server disk bar with used/total/free, then every account biggest first with a files bar ("Files 11 GB of 10 GB (110%)"), the archive database size or "No archive", a Locked pill where it applies. 80% and up reads "Near the limit", 100% and up "Over the limit" (disk: "Disk almost full"). Refresh re-reads the numbers; after downloading a file, Refresh shows it. A normal user has no Admin tab, and `GET /api/admin/storage` with their token answers 403. |
| Admin -> Storage -> "Change limit" on an account, enter 25, Save (then "Change limit" again and "Use default") | The row shows "Custom limit" and the new limit ("Files X of 26.8 GB"); the account's own Settings -> Files bar shows the same limit after a reload; "Use default" removes the badge. The archiver of that account enforces it after its next Start. Before running `alembic -c alembic_control.ini upgrade head` the save says the database needs updating. Set `STORAGE_BUDGET_GB=5` in `.env`, restart the API: "TeleVault's share" now reads "... of the 5.4 GB budget". |
| Type in any search box (chat panel, in-chat search, Backfill / Auto-read / Blocklist / ignore-rule pickers, admin users and invites) | A small **x** appears at the right end only while the field has text; pressing it empties the field, re-runs the filter and keeps the focus there. No second browser-made x. |
| Delete a message and edit another in Telegram while TeleVault is open in a browser tab, wait up to a minute | A number on the bell, `(N)` in the tab title and a scarlet dot on the tab's icon (gone after "Mark all read"); the bell lists "A message was deleted in <chat>" and "A message was edited in <chat>" with the time and no message words; clicking a note opens that chat at that message and marks it read; "Mark all read" empties the list. Stop the archiver: a banner with Start / Hide. End the session from Telegram: a banner that opens Settings. A phone shows the list as a sheet under the top bar. |
| Finish a backfill; fill an account to 90 % of its limit, then to 100 % (lower the limit in Admin -> Storage to test fast) | A note "Backfill finished: N messages saved" (opens the Backfill tab; a run that only skipped messages says 0); then "Your storage is almost full", then "Your storage is full"; each opens Settings -> Files. As the admin, a second account at 90 % / 100 % gives "<name>'s storage is almost full / full" opening Admin (up to 5 minutes late: the numbers are cached). |
| As the admin, let another account type a wrong password until it is blocked | A note "<name> was temporarily blocked from logging in (N blocked attempts)" opening Admin; the same account blocked again an hour later is a new note. An ordinary account never gets the admin notes. |
| Open a chat with a message that was edited once, then one edited on a later day, then one never edited | The edited ones show the time of the LAST edit (the time alone if it is the same day as sending, otherwise date and time) with a dotted underline; hovering shows "Original message: ... / Last edited: ...". The untouched one shows its sending time and no hover. |
| Unlink the account from another device (Telegram -> Devices) and watch TeleVault | The status strip and the Telegram tile keep saying linked until you press Start; the strip's note and the Telegram setup page explain why. After Start, "Telegram session ended" with the link-again button appears. |
| Open a wrong address (404) | The folder is upright (taller than wide), not squashed, in both themes. |

### C7. Per-account workers - `telethon.py`/`backfill.py`

| Test | Expected outcome |
|---|---|
| Fresh account, Telegram not linked: `POST /api/telethon/start`, `POST /api/backfill/start` | **409** reason `telegram_not_linked` (not 403, and nothing is spawned). |
| Telegram linked, no archive yet | **409** reason `archive_unattached`. |
| `GET /api/telethon/status`, `/api/backfill/status` for any logged-in account | **200**, and each account sees only its **own** state (start an archiver for account A; account B still reports `running: false`). |
| Fully set up account: `POST /api/telethon/start` | **200** `{"started": true}`; a worker runs as `main.py --user-id <id>` - the Telegram session is **not** on its command line (check `ps`). Heartbeat appears in `data/users/<id>/`. |
| Same account: start again / start a backfill while the archiver runs | **409** `already_running` / `archiver_connected`. |
| Account A's archiver running, account B starts theirs | **Both** run - one account's worker never blocks another's. |
| Saved Telegram session revoked (Telegram -> Devices) then start | Worker exits within seconds with a clear log line; status never becomes `running`. A backfill in the same situation leaves a `backfill_runs` row with status `error`. |
| Admin deletes or unlinks account B while only account A's archiver runs | Allowed - only the **target's** own processes block it. |
| Wrong `FERNET_KEY` / unknown id: `python main.py --user-id N` | One-line error (`Could not decrypt...` / `No account with id=N.`), exit code 1, no traceback. |

---

## D. Browser

| Test | Expected outcome |
|---|---|
| Visit `/login.html` logged out | Form shows immediately, no redirect. |
| Submit correct credentials | Redirects to `/index.html`; Chats view loads (empty is fine with no archived messages); logout button and archiver status visible. |
| Visit `/login.html` or `/register.html` **while already logged in** | Immediately redirects to `/index.html` - the form should never flash. |
| Visit `/index.html` fresh, no prior session (incognito) | Brief loading state, then redirect to `/login.html` - the app shell itself should never flash visible first. |
| DevTools → Application → Cookies | `televault_refresh` shows `HttpOnly` ✓, `Path=/api/auth`, `SameSite=Strict`. Typing `document.cookie` in the console must **not** show it. |
| Click "Log out" | Redirects to `/login.html`; pressing Back afterward bounces straight back to `/login.html` (doesn't show stale app content). |
| Register with an invite token | Auto-redirects to `/index.html` on success (no separate login step needed). |
| Hard-reload (`Ctrl+Shift+R`) with the OS or saved theme set to dark, then to light | The theme icon matches the theme immediately (moon in dark, sun in light) - before any click. |
| Open Settings (the status strip at the top) on an account with nothing set up | A red **No** badge in front of "Telegram session found" (and of the database row, if that check fails); rows that pass carry a green **✓**. Switch the language to Ukrainian: the badges read **Ні** / the ✓ is announced as **Так**. |
| Telegram linked, no archive database yet: click the archiver button, then open Backfill and start one | Both alerts say "Your archive database hasn't been created yet." with a **Create archive database** link to the setup page (Ukrainian: "Базу даних вашого архіву ще не створено." / "Створити базу даних архіву"). Chats/Messages/Deleted/Stats/Health show the same text with the same link. Nothing mentions linking Telegram. |
| Setup page with Telegram linked and the archive created | The green "all set" banner has a gap below it, the same size as the gap between the two cards under it. |
| Setup page, link step | The filled **Link with a QR code** button comes first, then an "or" line, then the phone-number form with a plain (not filled) **Send code** button. A failed attempt shows its error at the top of the step. |
| Look at the archiver button in the nav, running vs stopped, in both themes | Running: a filled **green** dot. Stopped: a **hollow grey ring**. They are easy to tell apart at a glance in light and dark. |
| With the archiver running, send yourself a message from another device, then switch from Chats to another tab and back (repeat for Stats, Health) | The new message / updated counts appear **without** a page reload and without a "Loading..." flash. With a chat open at its newest end, the new message is appended and an expanded edit history stays open. Not covered by automated tests (no browser in the test setup). |
| Register with a username like `a b`, browser language and app language both Ukrainian | The whole rejection message is Ukrainian, including the 3-32 characters hint. |
| Settings -> Telegram setup, "Link with a QR code" | A QR picture appears and changes about every 30 s. In Telegram on your phone: Settings -> Devices -> Link Desktop Device, scan it. Within a couple of seconds the card shows "linked" (or asks for your two-step password first). Back cancels. Not covered by automated tests: the real scan. |
| Telegram linked: click "Relink a different account" | Opens the **QR** step (not the API id/hash form), with a note that the old Telegram session is not ended, and a **Cancel - keep the current link** button. Cancel returns to "Linked" and nothing changes (the archiver keeps working). "Use different credentials" opens the form with a warning that saving signs the account out; Cancel is there too. |
| Telegram linked: "Unlink Telegram" | The confirm text says TeleVault also ends its own session in Telegram. After confirming, the entry for TeleVault is gone from Telegram's Settings -> Devices. With the server offline from Telegram (or the network cut), unlinking still works and a note says to remove the entry in Telegram yourself. **Real Telegram only - not covered by automated tests.** |
| Settings -> **Chats not archived**: tick several chats (private ones included), then **Do not archive** | "N selected" follows the ticks and the button is disabled with none; after pressing, "N chats blocked." shows, the chats move from the picker into the list below with their names and dates, and the selection is empty. The search box filters the picker; its **x** empties it. If one request fails (e.g. the limit), the chats before it are blocked and the rest stay ticked with the error shown. The picker and the empty-state text update. "Archive again" puts it back in the picker. Switch the language to Ukrainian: every string in the card changes without reloading the list. With no archive database yet, the card shows the "hasn't been created yet" text with a link to the setup page. |
| With the archiver running, block a chat, then send a message **and edit it** from another device in that chat; send one in a different chat too | The blocked chat's message and edit never appear in the chat view's Messages/Deleted lists or Stats (no restart needed); the other chat's message does. Messages archived **before** the block are still there. Delete one of those old messages in the blocked chat: it is still flagged as deleted (deletions are intentionally not filtered). **Real Telegram only.** |
| Unblock that chat and send another message | It is archived again; what was sent while it was blocked stays absent. **Real Telegram only.** |
| Block a small group, then upgrade it to a supergroup in Telegram, and write in it | The new supergroup stays blocked and the list shows the chat once, not twice. **Real Telegram only.** |
| Start a backfill (all chats) with one chat blocked; then one for that chat alone (`--chat`) | The blocked chat is skipped with a log line "on your ingest blocklist" in both cases and nothing of it is stored; the first run's summary line says how many chats were skipped. **Real Telegram only.** |
| Link a NEW Telegram account (QR or code), create the archive, and open Settings -> **Chats not archived** BEFORE pressing Start | The picker already lists the account's chats and channels (not only archived ones); blocking one works and the chat then shows in the list. After Start, no message from that chat is stored. |
| Same account, with a huge chat list (thousands of chats) | Linking still finishes within a few seconds; if the list took longer than 15 s the picker stays empty until the archiver has run for a minute (the log says so). |
| With the control database created but NOT migrated (skip `alembic ... upgrade head`), try to sign in | A message that the database has not been set up (HTTP 503), not "Internal Server Error"; the terminal says which command to run. |
| Settings -> **Ignore rules**: type `ОГОЛОШЕНА ПОВІТРЯНА ТРИВОГА`, leave "All chats", "Add rule". Then add `відбій` with "Only these chats": the chat list searches as you type and the button stays disabled until a chat is ticked | Both rules are listed with where they apply and the date; the form is empty again; adding the first phrase again in another case (`Оголошена повітряна тривога`) answers "already a rule with this text" and keeps what you typed. "Remove" drops a rule. Switch to Ukrainian: every string changes, the list stays. Checked in Chromium against a mocked API only. |
| With the archiver running and the all-chats rule above, send yourself (Saved Messages) `🚨 тест: оголошена повітряна тривога`, then `привіт`; then edit `привіт` to contain the phrase; then send a photo whose **caption** contains the phrase | Only `привіт` (its original text) and the photo with its caption are archived: the matching message never appears, the edit is not recorded, the caption is not matched. No restart is needed. Messages archived before the rule existed are untouched. **Real Telegram only.** |
| With a rule limited to one chat: send the phrase in that chat and in another | Archived only in the other chat. **Real Telegram only.** |
| Start a backfill of a chat whose history contains the phrase | Those messages are not stored; the rest are. Nothing in the log names the phrase or the text. **Real Telegram only.** |
| Limit a rule to a small group, upgrade the group to a supergroup in Telegram, and send the phrase in it | Still ignored, and the rule lists the chat once. **Real Telegram only.** |
| Settings -> Ignore rules: hover the small **?** ("How rules affect edits"); then Tab to it; then tap it on a phone | The explanation appears on hover, on keyboard focus and on tap; Escape or a click elsewhere closes it (Escape also while the pointer is still on it); it follows the app language. Checked in Chromium against a mocked API only. |
| After migrating and **restarting the archiver**, open a chat in which you have unread messages in Telegram (let it receive a couple first) | A full-width **Unread messages** bar sits before the first message you have not read and did not write yourself; chats you have fully read show none. **Real Telegram only.** |
| Read that chat on your phone, then wait about 10 s with the chat open in the web UI | The bar moves down or disappears without the messages being redrawn. **Real Telegram only.** |
| With the archiver running for a while, look at the Telegram app on your phone: a chat you have **not** opened | It still shows its unread badge. TeleVault never marks anything as read - this is the most important check. **Real Telegram only.** |
| After migrating, open the chat list while some chats have unread messages in Telegram | Those chats show a small number badge next to the preview, the same as the unread bar's count; read-everything chats show none. It can be lower than Telegram's own number (ignored or pre-archive messages are not counted). **Real Telegram only.** |
| Read such a chat on your phone, then wait about 10 s with the chat list open | Its badge drops or disappears without reloading. **Real Telegram only.** |
| A chat with more than 999 unread messages | Shows `999+`. **Real Telegram only** (the cap itself is covered by a test). |
| A chat whose only unread message was deleted by the sender before you saw it | The bar sits above that message and the row shows a badge. Press **Dismiss** on the bar: both disappear at once, and stay gone after a reload. In the Telegram app nothing changed (still no read receipt for the sender). **Real Telegram only** for the deleted-message case itself. |
| After Dismiss, have that person send a new message | The bar comes back above the new message only. **Real Telegram only.** |
| Migrate, restart the archiver, open a private chat where the other person has read your last messages | Your messages up to the last one they read show two ticks, newer ones one tick. Compare with the Telegram app. **Real Telegram only.** |
| Keep that chat open and have the other person read a new message of yours | The ticks turn to two within about 10 s, without the chat jumping. **Real Telegram only.** |
| Open a group chat, and your own Saved Messages | No check marks at all. **Real Telegram only** (the group rule itself is covered by tests). |
| A private chat with someone who has turned off read receipts (if you know one) | One tick on your messages, whatever they read. Not verified; Telegram decides what it reports. **Real Telegram only.** |
| Settings -> Chats not archived, with several chats blocked | Only **Show all blocked chats (N)** is visible; it lists the chats on click (**Hide blocked chats** closes them). Blocking or unblocking shows "Chat blocked." / "Chat is archived again." and keeps the list as it was; a reload starts collapsed again. Checked in Chromium against a mocked API only (15 checks). |
| Settings -> **Automatic cleanup**: type `6`, press **Preview**, then **Turn on** and confirm. Then change the months and see the result disappear. **Turn off** | The preview says how many messages would be deleted (nothing is deleted by it); **Turn on** asks for confirmation and the card then says it is on; changing the months or the tick drops the preview and the button; **Turn off** says it is off again. Checked in Chromium against a mocked API only. |
| With the cleanup on and the archiver running, wait a minute (use a small month value on a test archive that has older messages) | The messages older than the cutoff disappear from the chat view; chats stay; the card shows "Last run ... messages deleted: N". **Needs a real archive and a running archiver; delete-only-what-you-expect: use a copy.** |
| Make the previewed number small, then let many more messages age past the cutoff (or save, then move the policy to 1 month while the confirmation is still unspent) | The run is blocked: nothing is deleted and the card shows the "Stopped ... save again" warning until you save again. **Real archive only.** |
| Settings -> Ignore rules, with a few rules saved | Only **Show all rules (N)** is visible; it lists the rules on click (**Hide rules** closes them). Adding or removing a rule shows "Rule added." / "Rule removed." and keeps the list as it was; typing in the phrase field clears that line. A reload starts collapsed again. Checked in Chromium against a mocked API only. |
| Play a voice note in a chat on your phone | The bar does not move (a played voice note is not a reading position). **Real Telegram only.** |
| Read a blocked chat on your phone | Its read position is not stored (blocked chats are not tracked). **Real Telegram only.** |
| Switch the chat view to Edited / Deleted, or search inside the chat | No bar in the narrowed list; it returns with the full list. |
| On an archive created before this release, before running `python scripts/migrate_archives.py` | The archiver keeps archiving everything and logs one warning about the missing table; Settings -> Chats not archived says the archive needs updating. After the migration the card works without restarting anything. |
| On that old archive: `python scripts/migrate_archives.py --dry-run`, then without `--dry-run`, then `--dry-run` again | First run lists it as `OUTDATED` and changes nothing; second prints `migrated`; third shows `ok`. No password or URL appears anywhere. Reload Settings: the card works, no restart needed. |
| On an archive created before this release: `python scripts/secure_archives.py --dry-run`, then without `--dry-run`, then again | `SHARED` for it first (nothing changed), then `secured`, then `ok ... has its own login`. No password appears in any output. Afterwards restart the archiver: it keeps archiving; chats, messages and the blocklist card still load. |
| In `psql` as the server login: `\du televault_archive_*` and `SELECT datname, datacl FROM pg_database;` | One role per archive, none with Superuser / Create DB / Create role; the archive databases' ACL lists only their own role (no `=c/...` PUBLIC entry), and the control database has none either. |
| Create a new account's archive in the web UI, then delete that account (admin panel) | The archive works right after creation; after deletion both the database and its role are gone from `\l` / `\du`. |
| Settings -> **Telegram devices** with the archiver and backfill stopped: "Show my devices" | The list matches Telegram's own Settings -> Devices (name, app, system, place, IP, dates). TeleVault's own entry has a badge and no button. Opening the Settings tab alone sends no request. **Real Telegram only.** |
| Same card: "End session" on another device, then "End all other devices" | Each asks for confirmation; afterwards those devices are signed out in Telegram (check on the phone) and the list refreshes. If TeleVault's own session is younger than about a day, Telegram refuses and the card says so (this rule comes from Telegram's documentation; confirm it on your account). **Real Telegram only.** |
| Same card with the archiver running | A clear "stop the archiver (and any backfill) first" message; nothing connects to Telegram. |
| Settings -> Telegram setup, request a login code for your own number | The code step explains where Telegram put it (typically: a message in the chat named "Telegram" inside an app you are logged in to, not an SMS), in the app language. The server log has a matching `delivery=` line. |
| Settings -> Telegram setup, enter api_id + api_hash and submit | Moves on to the phone-number step. A wrong pair is only reported at the next step (send code), not here. |
| Register with a username like `a b` or `ab`, or a 129-character password | The browser refuses the field before sending; if the request does go out, a generic "values are not valid" message appears (never a bare "Something went wrong"). |
| Register with mismatched password/confirm fields | Inline "Passwords don't match" - no request sent. |
| Main page, desktop: look at the left rail | Wordmark + collapse button at the top, then Chats, Stats, Health, Backfill, Settings (+ Admin for the admin), each with an icon and a label. At the bottom: the archiver button, then log out, theme and language as icon buttons. Nothing wraps onto two lines. |
| Click the collapse button (top right of the rail) | The rail shrinks to icons (~64px), "TV" replaces the wordmark, the tabs stay clickable and show their name on hover. Click again: back to full width. Reload the page: it keeps the last state. |
| Collapsed rail, hover the archiver button | A tooltip like "Archiver running · Stop"; the status dot sits on the icon's corner (filled green = running, hollow ring = stopped), and the icon is a box with a plus (running) or an x (stopped). |
| Language button: click it | The app switches EN <-> UK at once (tabs, tooltips, the collapse button's tooltip); the button shows the current code; hover says which language comes next. Pages that still have a language drop-down (login, register, setup) are unchanged. |
| Click the theme button (rail, bottom row) | The icon is a sun while the light theme is on and a moon while the dark theme is on; clicking flips both the theme and the icon. Reload: the right icon is there at once (no flash of the other one). Login/register pages still show the ☀/☾ glyph. |
| Tab through the rail with the keyboard, collapsed and expanded | Focus is clearly visible on every button; Enter/Space activates it. With a screen reader the collapsed buttons are announced by name ("Stats", "Log out"), not as "button". **Not covered by automated tests; I checked names programmatically only.** |
| Chats tab: click a chat in the panel | The conversation opens on its newest message (scrolled to the bottom), the address bar shows `#/chats/<id>`, the row is marked. Scroll up: older messages are added above without the view jumping; at the very start nothing more is requested. Reload the page: the same chat opens again. |
| Open a chat that has a deleted message and an edited one (archiver running, delete one message and edit another from another device) | Deleted: seal-tinted bubble with "Deleted <time>"; edited: patina edge with "Edited N times". Click the edited chip: versions, newest on top, original at the bottom with its date; click again: closes. Click the deleted chip: the deletion note (and "unknown" actor outside channels/Saved Messages). **Real Telegram only.** |
| Messages tab of the panel, type a word from a message, click a result | The chat opens at that message and the message is outlined for a moment; "Latest messages" appears and brings you back to the end. The address bar shows ids only, never the word. Same for the Deleted tab. |
| Edit the address bar to `#/chats/<id>/m/999999999` and to a chat id you do not have | A message ("That message isn't in this chat." / "That chat isn't in your archive.") with a "Back to chats" link; no error page. |
| Open a chat, click **Block this chat**, read the text, cancel; click again and confirm | Cancel sends nothing. Confirm: a "Not archived" badge appears, the button is disabled; Settings → Chats not archived lists the chat. |
| Open a blocked chat, click **Delete stored data** | The dialog says it is permanent, shows an unticked "Also stop blocking this chat" box. Confirm without ticking: the chat leaves the panel, the result dialog says the block rule was kept, Settings still lists it. Repeat with the box ticked on another chat: the rule is gone. On an unblocked chat the box is not shown. During a running backfill: "backfill running" message, nothing deleted. |
| Open a chat, press **Edited**, then **Deleted**, then **All** | The list shrinks to the matching messages (a line says what is shown, with "Show all messages"), scrolling up still works inside it, All brings the whole conversation back at the newest message. Deleted/edited chips and history still open in the narrowed list. |
| In a chat open **File type**, tick **Photos** and **Videos** (quickly, one after the other) | One short pause, then only messages with a photo or a video remain (also the ones whose file was not saved - they read "waiting to be saved" or similar); the button shows a badge with 2; the line above the list says "Showing only messages with a file of type: Photos, Videos." Press **Deleted** as well: the line gets a second sentence and only deleted photos/videos remain. Escape, a click elsewhere or Tab out of the menu closes it; **Show all messages** unticks everything. |
| In a chat type a word in **Search in this chat**; click **Show in context** on a hit | After a short pause only messages containing it remain, the word highlighted; the address bar never contains it. "Show in context" opens the chat around that message with the narrowing cleared and the box empty. Try a word with `%` or `_`: it matches literally. |
| Pick a date in the date field (a day in the middle of a long chat, then a day after the last message, then before the first) | The conversation centres on the first message of that day (or the last/first message of the chat) and outlines it; the address changes to `#/chats/<id>/m/<id>`, and Back goes to the page before the chat, not to the previous jump. A message sent late in the evening belongs to the day you SEE (your time zone), not to UTC. With **Deleted** pressed, the jump lands on the next deleted message. |
| Drag the panel's right edge, reload, press the keyboard arrows on it, double-click it | Width follows the pointer between 240 and 560 px, is the same after a reload, changes by 16 px per arrow press, and double-click returns to 320 px. Not covered by automated tests with a real finger on a touch screen. |
| Make the window 700-1000 px wide | The panel hides when a chat is open; the panel button in the chat header opens it over a dimmed conversation; Escape, a click on the dimmed area or choosing a chat closes it. With no chat open the panel is just shown. |
| Switch the language while a chat is open | Panel labels, chips ("Змінено 2 рази" - correct Ukrainian plural for 1, 2, 5, 21 edits), day headings and the header counts change at once; the scroll position stays. |
| Make the window narrow (< 640 px) or use a phone | Two-row top bar: brand + username + four control buttons on top, all tabs as icons below; no horizontal scroll; no collapse button. |
| Look at the theme button | Still the sun/moon glyph, same behaviour as before. |
| Open two tabs, log in on one, then load `/index.html` in the other | Second tab silently refreshes using the shared cookie and loads normally - expected, not a bug (access token is per-tab in memory; the cookie is shared). |