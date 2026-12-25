# Changelog

All notable changes to TeleVault will be documented here.

Format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).
Versioning follows [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

---

## [Unreleased]

### Fixed - admin Storage card: dead "Remove files" button and a badge that needed a reload (2026-12-25)

- **Symptom** (owner's report): the "Remove files" button showed in Admin -> Storage but a click did nothing, and the "Locked" badge in Storage changed only after a reload, while the Users section was fine. No error anywhere.
- **Real cause** (corrects the first explanation of this entry, which blamed a stale browser cache - the owner ruled that out): the `web/js/views/admin.js` changes of the 2026-12-22 delivery never reached `main`. The new `lib/admin-storage.js` (button, badge) was there, the old `admin.js` had no click handler and no Storage refresh after lock/unlock/delete. `admin.js` is loaded on demand and is not precached, which is why nothing else noticed.
- **Fix**: `views/admin.js` restored (handler for `[data-wipe-files]`, Storage refreshed after the wipe and after lock/unlock/delete). A source-level guard test (`tests/unit/test_web_wiring_guards.py`) now fails if either is dropped again.
- **Kept**: every web file is served with `Cache-Control: no-cache` ("ask first"; an unchanged file costs a tiny 304 answer). Harmless and useful after updates, but it was not the fix.
- **Also**: the Storage card does not offer "Remove files" on an admin account's own row or another admin's (the server always refused those with a 400). Admins can still wipe the files of every non-admin account. `AdminStorageUserOut.is_admin` is new.

### Fixed - closing the server hung for minutes after Web Push (2026-12-25)

- **Symptom**: after "Goodbye." the process stayed alive until killed (5-10 minutes); the log ended with "Push round skipped, control database unavailable".
- **Cause**: the push loop ran each round in the default thread pool, and Python waits for those threads at exit; a round blocked on a closing database kept the process alive.
- **Fix**: `PushLoop` in `api/push_dispatcher.py` runs on its own daemon thread, is told to stop at shutdown (`stop()` returns within 3 s even if a round is stuck) and checks the stop flag between devices. A failing round is logged and never ends the loop.

### Added - pinned chats (2026-12-25)

- **What**: a **Pin to top** button in the chat header. Pinned chats lead the chat list (marked with a small pin, most recently active first among themselves), and **their deletions lead the Deleted list**; Messages and search stay purely by date. At most 10 chats (`utils.validation.MAX_PINNED_CHATS`). The pin is TeleVault's own: Telegram's pins are neither read nor changed.
- **Where it lives**: `chats.pinned_at` in the archive (migration `l9a4d6f2b571`), not in the control database, because the list is paginated in SQL and "pinned first" must be part of the same `ORDER BY`. New route `PUT /api/chats/{chat_id}/pin` (`{"pinned": true|false}`; 404 `chat_not_found`, 409 `archive_outdated`, 409 `too_many_pins`); `ChatOut.pinned`.
- **Needs**: `python scripts/migrate_archives.py` once for existing archives (instant, no restart). Until then nothing shows as pinned, the lists keep their order and the button says the archive needs updating. Service worker cache `v97`.
- **Not verified**: the Lucide path data of the new `pin` icon was typed from memory (the icons file says so); compare with lucide-static before a release.

### Fixed - a reload always landed on the Chats tab (2026-12-25)

- **Cause**: the remembered tab was overwritten by the start-up default ("Chats") BEFORE it was read back, so the restore code always found "chats". The 2026-12-24 change that added the Admin tab to the restore had the same flaw, and its test only looked for the presence of code, so it passed.
- **Fix**: the start-up default no longer stores anything (`showView("chats", { remember: false })`). Checked in a real browser: Settings and Admin both survive a reload; the old code lands on Chats.

### Fixed - the push device address appeared in the server's request log (2026-12-25)

- **Symptom** (owner's report): turning notifications off printed `DELETE /api/push/subscriptions?endpoint=https%3A%2F%2F...` in the console.
- **Why it mattered**: the address identifies the device at its push service. By itself it should not let anyone push to it (I believe the services require the sender to sign with the server's own VAPID key; I have not tested that), but an address does not belong in logs, proxies or browser history.
- **Fix**: the browser now sends it in the body of `POST /api/push/unsubscribe` (the old `DELETE ...?endpoint=` route is gone), and uvicorn's access log no longer prints ANY query string (`GET /api/messages?[hidden]`): searches, timestamps and addresses stay out of the console and of whatever collects it. The path, method and status are kept. Service worker cache `v97`.

### Changed - notifications, bell and reload (2026-12-25)

- **Push tap opens the right place**: one new deletion opens that exact message (`/#/chats/<chat id>/m/<message id>`), several in one chat open the chat, several chats open the chat list. The two numbers travel only inside the end-to-end encrypted payload; still no chat name, username or text. New query `db.read_queries.deleted_since_summary`.
- **"Mark all read" closes the bell's pop-up.**
- **A reload on the Admin tab comes back to it** (Admin is added after login, so it is restored once it exists; the first version of this did not work at all, see "a reload always landed on the Chats tab" below). Service worker cache `v96`.
- **Quieter Windows console**: the harmless `ConnectionResetError [WinError 10054]` traceback from `_ProactorBasePipeTransport._call_connection_lost` (a browser or phone that vanished) is filtered out of the asyncio log; every other asyncio error still shows.

### Added - Web Push: "a message was deleted" notifications on your phone or browser (2026-12-24)

- **What**: Settings -> Notifications turns notifications on for the device you are using. When messages are deleted in Telegram, that device gets one notification ("3 messages were deleted") even with TeleVault closed. Deleted messages only for now. The text is fixed words and a count - never a chat name, a username or message text - and it is end-to-end encrypted to the device, so Google / Mozilla / Apple only see that something was sent.
- **How**: the API server runs a small loop (`api/push_dispatcher.py`, every `PUSH_POLL_SECONDS`, default 15, `0` = off) that counts deletions newer than each device's own cursor and sends one push per device. The cursor moves before sending (compare-and-set), so a deletion is announced at most once; a device whose push service answers 404/410 is forgotten. Switching a device on never replays history. The server's key (`DATA_DIR/vapid_private.pem`) is created on first use. New table `push_subscriptions` (**control database migration `a2c7e9b4d160`: run `alembic -c alembic_control.ini upgrade head`**; until then the card answers 503 `control_database_not_migrated`, the loop skips quietly). Keys of each device are Fernet-encrypted at rest. New routes: `GET /api/push/key`, `POST` / `DELETE /api/push/subscriptions`, `POST /api/push/test`. New dependency `pywebpush` (pinned in `constraints.txt`); new settings `PUSH_POLL_SECONDS`, `VAPID_CONTACT`.
- **Security**: the server posts to an address the browser supplies, so only the push services of Google, Mozilla, Apple and Microsoft are accepted (`utils/push_endpoints.py`; https, port 443, no credentials in the URL). At most 10 devices per account; the test button is rate-limited.
- **Needs a secure page**: https or `http://localhost`. Over plain `http://<ip>` the card says so; an iPhone also needs the app on the Home Screen (iOS 16.4+). The service worker (`web/sw.js`) shows the notification and opens the app when it is tapped.
- **Not done on purpose**: edits, backfill and other bell events do not push; no pushes while the API server is stopped (it catches up afterwards).

### Added - bell notes when the waiting files get saved (2026-12-23)

- **What**: when the archiver works off the files that were waiting for it, the bell says so. Everything saved: "The waiting files are saved: N in total" (leads to the chat list, nothing to check). Some files could not be saved (too big, no room, gone from Telegram): "... N saved, M could not be saved. Open Files to see why." (leads to Settings -> Files). The notes carry counts only - no chat, file or message words - so they are safe for the Web Push step.
- **How**: the downloader remembers which files waited at start-up; when none of them is left it writes a small marker file (`users/<id>/media_catchup.json`, utils/media_catchup.py) and `GET /api/alerts` turns it into a note (kinds `media_saved_all`, `media_saved_partial`; `NoteOut.not_saved_count`). No migration.
- **Limits, on purpose**: only the backlog present when the archiver started is reported, so a live photo never rings the bell; if the archiver is stopped and restarted midway, the next run reports what was left; only the newest run is kept (two runs between visits show as one note). A file deleted or switched off while it downloads is neither saved nor missed.

### Added - "unsaved media" reminder in the chat header (2026-12-23)

- **What**: the line under the chat name now reads `588 messages · 0 edited · 0 deleted · 120 media`, and while files of this chat still wait for the archiver: `... · 7 unsaved media. Run the archiver to save them.` With the archiver running, the sentence is replaced by the same small curve animation Settings -> Files shows while it saves; while the archiver's state is not known yet (the first answer is a moment away) only the count is shown. A chat without files shows no media part. There is no new button on purpose (the sidebar has one); it is a reminder.
- **"Unsaved" means `pending` only**: a refused (too large, disk full), failed, skipped or removed file would not be saved by running the archiver, so it is not counted as unsaved. A removed file still counts as media.
- **Live**: the numbers ride on the chat record the live refresh already re-reads (about every 10 s), so they fall as files are saved and the wording changes the moment the archiver is started or stopped.
- **API**: `GET /api/chats/{id}` gained `media_count` and `media_unsaved_count` (null in the chat list on purpose: the list stays a constant-cost read; null on an archive without the media table). Computed per request with one indexed join, not stored as counter columns, which every status change would have to maintain.
- **The order, in words** (tooltip on the reminder, and a plain paragraph in Settings -> Files while files wait, because a phone has no tooltips): waiting files are saved in ONE queue for the whole account, in the order TeleVault first recorded their messages (`ORDER BY` the media row id) - not chat by chat and not by message date. It is not random. With waiting files in several chats, older files of one chat can come after newer files of another.

### Fixed - tab-icon dot and title count appeared only when the tab was clicked (2026-12-22)

- **Cause**: `poll()` in `web/js/lib/alerts.js` returned at once while `document.hidden`, so a background tab never asked for notes and caught up only when it became visible - exactly when the bell is in plain sight.
- **Fix**: hidden tabs poll too (browsers slow a background timer to about once a minute, which is the poll interval). A phone may freeze a background page entirely; only Web Push can reach that. Guarded by a test, and by a real-browser run in which the page loads "hidden" and must still show `(1) TeleVault`.

### Changed - "Remove files" moved to the Admin Storage card; Storage follows the Users list (2026-12-22)

- **Moved**: the button is now next to "Change limit" in each account's Storage row (only for accounts that have an archive; `GET /api/admin/storage` rows gained `has_archive`), no longer in the Users list. Same typed confirmation and rules as before.
- **Fixed**: locking, unlocking or deleting an account, and removing its files, now re-read the Storage card too. Before, its "Locked" badge and numbers changed only after a reload or "Refresh" (the files wipe even said in a comment that it re-read the card, which it did not).
- Cache v93. Tests: `tests/unit/test_chat_header_js.py`, `tests/api/test_chat_media_counts_api.py`, additions to `test_admin_storage_js.py` and `test_alerts_js.py`.

### Added - the administrator can remove an account's saved files (2026-12-22)

- **What**: Admin -> Users has a **Remove files** button per account. It deletes every file TeleVault saved for that account (photos, videos, voice messages, audio, documents, and the kept files of earlier versions of edited messages) to free disk space. The **messages, their words, edit history and deletion flags stay**. Nothing is read or opened: the admin sees counts, never content.
- **Guards** (it is somebody else's data): the admin types the account's username (checked again by the server); refused with 409 while that account's archiver or a backfill runs (same wording as deleting an account), for an account without an archive and for an archive that has not been migrated yet (`archive_outdated`); an admin cannot wipe their own files here or another admin's (Settings -> Files is for one's own). `POST /api/admin/users/{id}/wipe-files`; `ADMIN_ONLY` is now 10.
- **A new media status, `removed`** (archive migration `k8f2b6d0e359`, both `message_media` and `message_media_history`). Deliberately not `skipped`: switching a file type back on re-queues `skipped` rows, which would quietly download a wiped file again, and the chat would claim the owner switched the type off. Nothing re-queues a `removed` row. The chat view says "removed by the administrator to free disk space"; Settings -> Files counts them. **Existing archives need `python scripts/migrate_archives.py`**; until then the button answers 409 instead of failing. Downgrading turns `removed` into `unavailable` (never `pending`).
- **The owner is told**: a note in the bell ("The administrator removed your saved files to free disk space. Your messages are kept.") that opens Settings -> Files, built from one audit event (`media_files_wiped_by_admin`: who and when, no counts, no names). No new table.
- **Order of events**: the archive transaction commits, the files are deleted, the audit event is written last. A crash in between leaves unreferenced files, which the archiver's start-up sweep removes, never a record pointing at a missing file. `pending` downloads are left alone and start again with the archiver.
- **Irreversible**: files of messages already deleted in Telegram can never be saved again; the confirmation says so.
- Tests: `tests/api/test_admin_wipe_files_api.py`, `tests/integration/test_media_removed_status_db.py` (the declared status words are compared with the migrated ones directly: Alembic's own drift check ignores CHECK constraints), the notes and chat-view texts in the Node tests. Verified in a real browser against the real app (admin and owner both logged in over HTTP). Cache v92.

### Fixed - the notes bell and alert banners never polled (2026-12-19)

- **Cause**: `getCurrentUserId()` (`web/js/lib/auth.js`) read a `user_id` claim, but the server's access token carries the id as the standard `sub` claim (a string). In a real browser it therefore always answered `null`, and the alerts code (2026-12-17 banners and the 2026-12-18 notes) skipped every poll because it needs the id for its per-account storage key. Hand-written test tokens had a `user_id` claim, so every mocked browser check passed. Side effect found on the way: Admin's "this row is you" marker used the same helper and never matched.
- **Fix**: read `sub` first. `tests/unit/test_auth_claims_js.py` builds the token with the server's own `create_access_token`, so the test cannot drift from the real shape again. A real-browser run against the real app (login form, real API, events written through the real query functions) now shows the deleted, edited and finished-backfill notes, the tab-icon dot and the click-through.
- **Changed**: a finished-backfill note opens the **Backfill** tab (it opened Settings -> Files; the storage notes still do).
- **Added**: a scarlet dot on the browser tab's icon while there are unread notes (drawn over `/favicon.ico` on a canvas; the original icon returns when everything is read), next to the existing `(N)` title prefix. A browser that will not read the icon back keeps just the title prefix.
- Cache v91.

### Added - notes (the bell) (2026-12-18)

- **What**: a bell in the nav lists one note per event, each opening the place it is about. The old "N new deleted messages" banner is replaced by these notes; the two banners for "the archiver is stopped" and "Telegram ended the session" stay.
  - a deleted or edited message -> opens that chat at that message ("A message was deleted in Family": the chat and the action, never the words or the sender);
  - a finished backfill ("Backfill finished: 42 messages saved", or stopped with an error; a cancelled run is not news) -> Settings -> Files ("Storage and queue");
  - your storage almost full (from 90 % of the account's limit) or full (at the limit, or files already refused for lack of room) -> Settings -> Files;
  - admin only: another account's storage almost full or full -> Admin; an account blocked by the failed-password login throttle (one note per account per hour, with the number of blocked attempts; no address or user agent) -> Admin.
- **Unread** is per browser and account (localStorage `televault:notes:<user id>`: a floor time taken from the server's clock plus the ids already opened). Opening a note marks it read; "Mark all read" moves the floor. Opening Chats -> Deleted marks the deletion notes read. A first run on a new browser lists no events. The floor saved by the 2026-12-17 alerts (`televault:deleted-seen:<id>`) is picked up once.
- **State notes come back only when the level changes**: "storage almost full" read once stays read until it becomes "full" (a different id). If it falls below 90 % and rises again it is not announced a second time.
- **API**: `GET /api/alerts` gained `notes` (newest first) and `notes_omitted`, and the optional `notes_since`. Events are listed only with `notes_since`; storage notes are always evaluated. At most 15 deletions, 15 edits and 15 backfill runs are listed, the rest is counted in `notes_omitted` ("and N more not shown"). `deleted_since` / `deleted_count` still work (nothing uses them now). The admin's per-account storage numbers need a directory walk per account, so they are cached for 5 minutes in the process.
- **Privacy**: notes name the person's own chat (for their own eyes) and, for an admin, a username. A future Web Push must not carry the chat name: a push service is a third party.
- Cache v90. Tests: `tests/api/test_alerts_api.py` (notes, storage, admin notes), `tests/unit/test_alerts_js.py`.

### Added - in-app alerts (2026-12-17)

- **What**: while TeleVault is open it now tells you three things without you having to look for them: how many messages were flagged as deleted since you last looked, that the archiver is stopped (so nothing is being saved), and that Telegram ended the linked session. They appear as floating banners (top right on a computer, full width on a phone), as a number on the Chats tab, as a prefix in the page title (`(3) TeleVault`) and, in an installed PWA on a browser that supports the Badging API, as the app-icon badge. "Show" opens Chats -> Deleted and clears everything.
- **API**: `GET /api/alerts?deleted_since=<ISO time>` returns only counts and states (`server_time`, `deleted_count`, `deleted_latest_at`, `archiver`: running / stopped / session_ended / not_ready). It never carries message text, chat names or senders. It answers 200 for every account state (an unlinked account is `not_ready`, not an error); 401 only for a bad token; 422 for an unreadable or over-long timestamp.
- **"Seen" is per browser and uses the server's clock**: the last `server_time` this browser got is stored in localStorage per account, so a wrong device clock cannot hide or invent alerts, and the phone and the laptop each report what they have not shown you yet. The first run on a browser announces nothing (it just records the time). No migration.
- **Not a push notification**: this works only while the app is open (it asks once a minute, not while the tab is hidden). Web Push is the next step and needs keys and, on real phones, HTTPS.
- The "Start" button on the stopped-archiver banner clicks the nav's own Start/Stop button, so confirmation and error handling are not duplicated. "Hide" lasts for the browser tab's session and the banner returns after the archiver has run and stopped again; the session-ended banner cannot be hidden.
- Cache v89 (`js/lib/alerts.js` is precached). Tests: `tests/api/test_alerts_api.py`, `tests/unit/test_alerts_js.py`.

### Added / changed - admin Storage: layout, TeleVault's own share, per-account limits (2026-12-17)

- **Layout**: on a wide screen the Admin tab is two columns, Users and Invites on the left, Storage on the right (no more gap between Users and Invites); one stack on a phone. Both lists show 4 per page (was 10). Users rows no longer squeeze their facts line beside the buttons on a phone.
- **TeleVault's share vs the whole disk**: the Storage card used to show only the disk's own "used", which counts everything on the server. It now first shows TeleVault's own total (account files + every archive database + the control database) and then the whole disk, with a note. New optional `STORAGE_BUDGET_GB`: with it, the share is measured against that budget (a yardstick, not a quota). A hard share of a disk is an operating-system job (RUNBOOK.md).
- **Per-account limit for stored files**: Admin -> Storage -> "Change limit" (whole GB, 1 to 100000, counted like `MEDIA_ACCOUNT_LIMIT_GB`) and "Use default". New column `users.media_limit_bytes` (**control database migration `f1a6c3d58e92`: run `alembic -c alembic_control.ini upgrade head`**; until then the button answers 503 `control_database_not_migrated` and everything else works as before). `PUT /api/admin/users/{id}/media-limit`; audit events `media_limit_set_by_admin (<bytes> bytes)` / `media_limit_reset_by_admin`. The account's own Settings -> Files bar uses it at once; the downloader reads it when that account's archiver starts. Files already stored are never removed.
- Cache v88 (css and strings; `admin.js` and `admin-storage.js` are lazy and not precached).

### Added - admin Storage overview (2026-12-16)

- **Admin → Storage card**: how full the server disk is (used / total / free) and, for every account, what its downloaded files take against the per-account limit plus the size of its archive database, biggest first. A row at 80% of the limit or more says "Near the limit", at 100% or more "Over the limit" (in words, not only colour); a disk at 80% or more says "Disk almost full". Backed by `GET /api/admin/storage` (admin only), the numbers by `utils/storage_usage.py`, the markup by `web/js/lib/admin-storage.js` (loaded only for the admin, so not precached; cache v87 because of the strings and CSS).
- **Privacy**: only byte counts leave the server. The files are measured by walking the account's folder (sizes only, symlinks not followed), the database size comes from the server's catalogue (`pg_database_size`), and no archive is opened: the admin still cannot read anyone's messages or file names.
- **Limits are still one value for everybody** (`MEDIA_ACCOUNT_LIMIT_GB`); the card says so. A per-account limit would need a control-database column and an editing control (not built; see the roadmap discussion).
- Numbers are read from the disk, so a half-finished download counts and the percentage can differ a little from the one the downloader enforces (it sums the archive's records).

### Changed - owner feedback after the first Guide / deployment rehearsal (2026-12-14)

- **Settings → Chats not archived is now a multi-select.** The one-chat dropdown and its "Stop archiving" button are replaced by the same checkbox picker Auto-read and Backfill use: a search box, the chats grouped (private chats, channels, groups, supergroups), "N selected", and one **Do not archive** button that blocks every ticked chat. It sends one request per chat (the API is unchanged: its limits and errors stay per chat); the first failure stops the run, chats already blocked leave the selection and the rest stay ticked. Private chats appear here (under the owner's own labels) though Auto-read never offers them. `GET /api/chats/options` now also returns each chat's `chat_type` (additive; `null` when unknown).
- **A clear "x" in every search box** (chat panel, in-chat search, Backfill / Auto-read / Blocklist pickers, ignore-rule picker, the two admin lists): shared `web/js/lib/search-clear.js` plus one CSS rule that shows the button only while the field has text. The browser's own cancel button is hidden so it never doubles up. A test fails if a search box without the button is added.
- **An edited message shows the time of its LAST edit**, with a hover that gives both dates ("Original message: ... / Last edited: ..."). Before, a message edited once showed its sending time everywhere, because the history panel lists only the original after one edit. New `web/js/lib/edit-time.js`; an edit on another day shows date and time.
- **Guide tab:** the admin section ("For the admin: users and invites", now two steps) is drawn only for the admin account, together with its picture; every picture opens larger in a pop-up (click or Enter; Esc, the x or a click outside closes it); the pictures are one English set in `web/img/guide/<shot id>.png` for every language (per-language folders and the English fallback are gone); the back-to-top button sits clear of the section border. `sw.js` is `v86`.
- **"Linked" is only TeleVault's own record.** The UI never knew the moment Telegram (or the owner) ends the session elsewhere: it finds out when the archiver next tries to connect, so the status can say linked until the owner presses Start. That is now explained where it matters: the Settings status strip, the Telegram tile hover, the Telegram setup page, the Telegram devices card, the Guide (status and "session ended" steps), the Terms of Service and the Privacy Policy. Behaviour is unchanged.
- **Terms of Service** now also says plainly that the one action on messages the Service can take is the optional Auto-read (it marks chosen channels and groups as read; off by default, never for private chats). The documents moved to version `2026-12-16` (`CURRENT_TERMS_VERSION`, "Last updated: December 2026"). Accounts created from now on are stamped with it; existing accounts keep the version they registered under, because nothing asks an existing account to accept an updated version yet (a future "please accept the updated terms" prompt is what the stamp makes possible).

### Fixed

- **`scripts/backup.py` ignored `TELEVAULT_BACKUP_RECIPIENT` in `.env`** (found in the deployment rehearsal): it read only the shell environment, although the docs say `.env` works, and answered "No age recipient given". It now reads that one line from `.env` itself, without importing `config` (so `--verify` still needs no secrets); a variable really set in the shell wins. Tests: `tests/unit/test_backup.py::TestRecipientFromTheEnvFile` (6). `RUNBOOK.md` notes that `--verify` needs `pg_restore` (`postgresql-client`).

### Added - a Guide tab: what each part of the app does and how to use it, in English and Ukrainian

- **What it is:** a new tab in the left menu (after Settings) with 8 themed sections: Getting started, Reading the archive, Choosing what is saved, Backfill, Auto-read, Storage and cleanup, Your account and safety, When something looks wrong. Each step has a number, a title, a "where to click" line when needed, a short text and an optional screenshot. A contents row at the top jumps to a section.
- **Static, nothing to fetch:** the structure (ids only) is `web/js/lib/guide-content.js`, the words are i18n strings (`guide.*` in `en.js` and `uk.js`), the page is `web/js/views/guide.js`. No API, no database, no change to the archiving logic.
- **Screenshots are the owner's:** a step with a picture shows `/img/guide/<shot id>.png` (see the later entry: one English set for every language). A picture that is missing never shows as a broken image: the figure is simply hidden, so the guide reads fine while the screenshots are made one by one. Pictures are lazy-loaded and deliberately NOT in the service worker's cache list. The shot list (page, clicks, what to circle) is a project document.
- **Also:** the two empty-list messages of the Settings pickers no longer say "No archived chats" (wrong since the chat list is fetched at linking); they now say the list appears once Telegram is linked. `sw.js` cache is `v84` (new files `guide.js` and `guide-content.js` are in `SHELL_FILES`).
- **Back-to-top button:** a round arrow in the corner that appears once the contents row has scrolled out of view and scrolls the tab back to its heading (works on both the desktop pane and the phone page). `sw.js` is `v85`; its header comment lists versions in ascending order again, and a test keeps it that way.
- **Tests:** `tests/unit/test_guide_js.py` (16): every guide string exists in both languages, no stray "where" line, unique screenshot ids and per-language URLs, both pages render every step and picture, text escaping, the service-worker list, the nav wiring.

### Added - your Telegram chat list is available right after linking, so chats can be blocked before their first message

Until now the pickers in Settings ("Chats not archived", "Ignore rules") offered only chats the archive had already stored a message from, so nothing could be blocked from the very first message: the owner had to start the archiver, wait for a message in each chat, and only then block it.

- **The list is taken at the moment of linking** (`api/routes/telegram.py`, `_publish_chat_list`, shared by the code flow and the QR flow). While the request still holds the one live client, it asks Telegram for the chat list once (`iter_dialogs`, the same passive request the archiver already makes at start-up; nothing is read, marked or sent) and stores it in the existing chat-list snapshot (`dialog_catalog.py`). Best effort and bounded: a failure is logged and swallowed, a slow list is abandoned after 15 s, and linking never fails or hangs because of it (the archiver publishes the list later anyway, as before). Names stay in a file next to the account's other runtime files and are returned only to their owner.
- **The pickers offer those chats** (`GET /api/chats/options?include_not_archived=true`, used by the two Settings pickers; the Messages/Deleted filter does not pass the flag because a chat with no stored messages is pointless there). Archived chats keep the archive's name and appear once.
- **They can be blocked or ignored before their first message.** `PUT /api/ingest/blocklist/{id}` and `POST /api/ingest/ignore-rules` used to answer 404 `chat_not_found` for a chat the archive had never seen; they now also accept a chat that is in the CALLER'S OWN chat list. The client still sends only an id; the name is copied from our own list, and an id that is in nobody's list, or only in another account's, is refused as before. Both rule tables have no foreign key to `chats`, so nothing else changed, and no archiving code was touched.
- **Flow for a new account:** link Telegram, create the archive, open Settings, block the chats you do not want, then press Start.
- **Upgrading:** nothing to migrate. Accounts that linked before this release get the same list as soon as their archiver has run for a minute (as for the Backfill picker). Reload the page once (cache v83).
- **Tests:** `tests/api/test_chat_list_after_linking.py` (the merge and its order, one entry per chat, no list = archive only, another account's list never offered or accepted, block and ignore-rule from the own list, an unknown id still refused, the list stored after a QR scan, a failing or slow list does not break linking).
- **Not verified:** a real Telegram login (only a fake client was used), how long the list takes for an account with thousands of chats (the 15 s limit abandons it and the archiver publishes it later).

### Added - a clear "database not set up" answer instead of a bare 500

Found by running the deployment guide's rehearsal: with the control database created but not migrated, every sign-in and registration answered `500 Internal Server Error` and a traceback that looks like a bug in the app. Postgres' "table does not exist" (and only that) is now answered `503` with the reason `database_not_migrated`, translated in the web UI (EN/UK), and the log says once which command to run (`alembic -c alembic_control.ini upgrade head` for the control database, `python scripts/migrate_archives.py` for archives). The log never holds the query or what the person typed. Any other database error is still an ordinary, logged 500. Tests: `tests/api/test_database_not_migrated.py`.

### Added - Auto-read: mark chosen channels and groups as read automatically (Settings -> Telegram -> Auto-read)

For wanted-but-quiet channels and groups (the owner's example: a public news group that is rarely needed and should not be left): for every chat you choose, TeleVault from time to time tells Telegram the chat is read up to its newest message - the same as opening the chat and reading the unread messages. The unread badge disappears on all your devices and the read marker moves to the end. **It is the first feature that ACTS on your real Telegram account by itself, automatically and in the background** (archiving only listens; the one other action, ending a device session in Settings, is a click you make yourself), so it is built around consent and restraint:

- **Consent first.** The pop-up opens with a highlighted warning, a plain description of what it does, and why some chats cannot be chosen. A first-time user must tick "I understand..." before the chat list unlocks; the server then records WHEN (`auto_read_settings.terms_accepted_at`, stamped by the database clock, written once and never moved) and the pop-up shows "You accepted these terms on <date>" from then on (the warning itself is shown every time). With no recorded acceptance the worker acts on nothing, whatever else is in the table, and the API refuses to store chats without it.
- **Which chats.** Channels, groups and supergroups of your own Telegram chat list (the same snapshot the Backfill picker uses, so a never-archived chat is offered too; this settles the "picker source" open problem). **Private chats and bots are never offered or accepted** - a read there sends the other person a receipt (the API refuses a hand-made request, the database has a CHECK, and the handler skips private chats again). Secret chats cannot be reached. A chat can only be ADDED from your own list; one you already chose may stay if you left it. At most 50 chats.
- **Pacing.** Never one call per message: the first new message waits 5 s (a burst becomes one read), then a chat is acknowledged at most once per 45 s, always up to the newest message seen. The backlog older than that message is covered by the same read. Incoming messages only.
- **Mentions stay unread.** The read does not clear @mentions or reaction notifications (Telethon's defaults, checked in the installed version), so something addressed to you is not silently marked as handled.
- **Works for blocked chats** (the main use: read it, store nothing). The handler is separate (`handlers/on_auto_read.py`) and never stores anything.
- **Settings only take effect while the archiver runs.** A change in Settings applies on the very next message (one indexed lookup per incoming message, like the blocklist - no stale copy).
- **The web "Unread messages" bar follows.** Telegram does not report a read to the session that made it, so the handler records the new position itself (not for blocked chats, like `on_read.py`).
- **UI.** A tile in the Telegram group of the Settings hub opens the pop-up (a full page on a phone): warning, description, acceptance tick or acceptance date, search box, scrollable list of ticks (channels first, then groups; the look of the Backfill picker, in the new `web/js/lib/chat-picker.js`), a counter, Cancel and Save. **Save is live only when the chosen set differs from the saved one** (compared as a set: ticking a chat and unticking it again is no change) and, for a first-time user, the acceptance is ticked. Cancel discards. Unticking everything turns the feature off and keeps the acceptance on record.
- **API.** `GET /api/auto-read` (the chat list with the saved choice marked, the acceptance time, the limit) and `PUT /api/auto-read` (`{chat_ids, accept_terms}` replaces the whole set; 409 reasons `terms_required`, `chat_list_unavailable`, `chat_not_allowed`, `archive_outdated`).
- **Telegram terms.** Section 1.4 of core.telegram.org/api/terms forbids acting on a user's behalf without their consent and tampering with read statuses to hide activity. This is a read you configured, were told about in plain words and accepted with a recorded date; it hides nothing. That is the project's reading, not legal advice; the owner decides. Not verified: whether, in a small group, a read can show your name under someone's "seen by" - the warning says what it does, check it in the real app before relying on it for a group.

- **Fixed the same day: a chat chosen while already unread was only read after somebody posted again.** The first version reacted to NEW messages only, so a quiet channel (or one whose update never reached the archiver) could stay unread for hours, and a read always came at least 5 s and at most about a minute after a message that had to arrive first. Now the archiver also **sweeps once a minute** (`sweep_loop`, started in `main.py`): ONE passive request (`messages.getPeerDialogs`) for all chosen chats, and every chat that still has unread messages goes through the same coalescing and per-chat gap. Reads of different chats are also spaced at least 2 s apart, so choosing many unread chats at once is not a burst. Every successful read is logged at INFO (`Auto-read: chat <id> marked as read up to message <id>`; ids only), the sweep logs how many chats it scheduled, and a chat the session cannot resolve is logged as a warning.

**Upgrading:** run `python scripts/migrate_archives.py` once (migration `j7e1a5c9d248`: tables `auto_read_chats` and `auto_read_settings`; nothing migrates existing archives by itself). Until then the pop-up says the archive needs updating and the worker acts on nothing. Restart the archiver to load the new handler, and reload the page once (cache v81; `js/lib/chat-picker.js` added).

**Tests:** `tests/unit/test_on_auto_read.py` (which chats, never private, never outgoing, bursts, the minimum gap, the periodic sweep (an already-unread chat, a chat not chosen, an unresolvable chat, no burst), newest id, the unread-bar position, blocked chats, failures and outages), `tests/integration/test_auto_read_db.py` (migration and round trip, no read without the recorded acceptance, set-style saving, acceptance written once, survives "Delete stored data"), `tests/api/test_auto_read_api.py` (listing, consent, private refused, only your own list, nothing changes on a refused request, limits, isolation between accounts, an un-migrated archive), `tests/unit/test_chat_picker_js.py` and additions to `tests/unit/test_settings_hub_js.py` (strings in both languages, error reasons mapped). Each guarantee was shown to fail with its code removed (consent gate, private refusal, pacing, set comparison). Checked once in a real Chrome at 1440 px and 390 px against a throwaway server: locked list, unlock, the Save rule (tick and untick = no change), search, 3 chats saved, the date line, Cancel, reopen, turning off. Not verified: a real Telegram account (an actual read, the "seen by" question above), Windows, Firefox/Safari, a very long real chat list, the Ukrainian wording by eye.

### Changed - Settings is a hub of grouped tiles; Health moved into it; Admin has two columns

**Settings.** The tab was one tall column of cards of different widths. It is now a **status strip** (the former Health tab) above three themed groups of tiles: *Telegram* (connection & archive, devices), *What is archived* (chats not archived, ignore rules, files) and *Storage & cleanup* (automatic cleanup, delete all stored data - the one dangerous tile keeps a red border). Each tile shows a one-line live summary (e.g. "3 active", "Off"). A tile opens its card in a **pop-up** on a wide screen and as a **full-screen page with a back arrow** on a phone (the same markup; CSS decides). The cards themselves, their handlers and their behaviour are unchanged. Escape, the x, a click outside, and the browser's Back button all close the pop-up; the Back button works through one history entry per open pop-up (`pushState`, same address, so the chat view's hash routes are untouched), and a confirmation dialog opened from a pop-up sits above it and takes Escape first. "Telegram connection & archive" stays a link to the `telegram-setup.html` wizard (QR polling, code, 2FA password): moving a multi-step login into a pop-up carries the most risk for the least gain. The future auto-read setting will be one more tile.

**Health tab removed.** It showed four lines on an otherwise empty page. Its content (database readable, Telegram session found/ended, archived message count, the relink and create-archive messages) is now the strip, built by the new `web/js/lib/health-strip.js` and refreshed every 30 s while Settings is visible and on every return to the tab, as before. `web/js/views/health.js` is deleted. No API change.

**Admin.** On a screen wider than about 1000 px the Users and Invites cards sit side by side; below that they stack as before.

**Docs.** The README said photos, stickers and voice notes were skipped; corrected: stickers, GIFs and animated emoji are not stored at all (a sticker-only message leaves no row), while photos, video, voice, audio and documents are.

**Upgrading:** reload the page once (cache v80; `js/lib/health-strip.js` added, `js/views/health.js` removed). Delete `web/js/views/health.js` from the repository.

### Added - chat view: show only messages with a certain kind of file

A new **File type** dropdown in the chat's tools row (next to All / Edited / Deleted and the search box) holds five tick boxes: Photos, Videos, Voice messages, Audio and Files (documents). Tick one or several and the conversation shows only the messages whose file is ANY of them (a message has one file at most). It narrows the same window as the other filters, so it **combines** with All / Edited / Deleted and the search (for example: deleted photos), scrolling, "Jump to date" and "Show in context" keep working inside it, and "Show all messages" clears it with the rest. A message counts by the kind of its file whatever the file's state: a "Photo - waiting to be saved" placeholder is still a photo message. Only the file a message has now counts; an earlier file that an edit replaced is not matched. Ticking several boxes in a row makes one request, after the same short pause as typing in the search box. The banner above the list gains a sentence ("File type: Photos, Videos.") instead of a new text per combination.

API: `GET /api/chats/{id}/window` takes `media` (repeat it: `media=photo&media=video`; kinds `photo`, `video`, `voice`, `audio`, `document`; at most five, anything else is a 422). On an archive that has not been migrated to hold files it answers 409 `archive_outdated` rather than ignoring the filter. The queries are served by the existing unique index on `message_media.message_id`; no migration and no new index. The cross-chat Messages and Deleted lists are not narrowed by file type.

**Upgrading:** restart the API server; reload the page once (cache v79, new `js/lib/file-filter.js`).

### Fixed - the admin's account list said "linked" for a Telegram session that had ended

When a person ended TeleVault's session under Telegram's Settings -> Devices, Health and the setup page were corrected in the previous change, but the admin's list of accounts still read "Telegram linked", because it only asked whether a session string was saved. `GET /api/admin/users` now also says `telegram_session_ended` (the same mark Health and the setup page use) and the list reads "Telegram session ended" for such an account; an account with no session still reads "Telegram not linked", and a working one "Telegram linked". Still never returned: the session itself. Cache v78; reload the page once.

**Upgrading:** restart the API server (the list needs the new field). No migration: it uses the column added by `d5e8a2b70c14`, and on a control database that has not been upgraded yet the list simply keeps saying "linked" for every saved session, as before.

### Fixed - a Telegram session ended from Telegram looked fine everywhere

Ending TeleVault's session under Telegram's Settings -> Devices left Health with a green "session found", the setup page saying "Linked", the archiver starting and silently stopping, and a backfill failing with only "Error": "linked" meant only "a session is saved". TeleVault now remembers that Telegram rejected the session. Health shows "Telegram session ended" with a link to the setup page, which offers to link again; Start archiver and Start backfill answer with that explanation (409 `telegram_session_ended`); a backfill's history line and the note under the Start button say why. The mark is set when a worker is refused at startup, when the session dies while the archiver or a backfill is running, and when the Devices list gets that answer; it is set only when Telegram names a dead session, never for a network failure, a rate limit or a Telegram server error. Linking again, unlinking or saving new API credentials clears it. Only a time is stored, no session data. A session that was ended before this update is marked the first time something tries to use it. Also fixed on the way: the note under Start backfill for a run too quick for a progress bar was worked out after the page had been drawn, so it did not appear. Cache v77; reload the page once.

**Upgrading:** run `alembic -c alembic_control.ini upgrade head` (a new column `users.telegram_session_ended_at`; nothing migrates it automatically), then restart the API server. Until then everything behaves as before.

### Fixed - a chat could open at some photo instead of the newest message

Opening a chat scrolled to the newest message at once, but the photos in it are fetched afterwards and have no known height until they arrive; each one pushed the messages below it further down, so the view ended up part-way up the history, parked at a photo. The view is now held at the newest message (or at the message a link points to) while the content is still growing, and let go the moment you scroll, touch, press a key or click, after 15 seconds at the latest, or when another conversation opens. New `web/js/lib/scroll-hold.js` (added to the service worker's file list, cache v76); reload the page once. This is the cause I found by reading the code and reproducing the effect with late-loading images in a test page; it has not been confirmed in your own chats yet.

### Changed - edits of a message whose words were not saved are now recorded

3.2.0 skipped an edit of a message recorded without its words (Text switched off), because without the old words an edit cannot be told from a background update. It is now recorded when Telegram's own edit date is present and newer than the last edit seen: the history shows that the message was edited and when ("Text not saved" on both sides), never the words. A repeated delivery of the same event, or an event with no edit date, is still not counted. Side effect: a bot changing its own inline keyboard also moves Telegram's edit date, so that counts as an edit. No migration.

---

## [3.2.0] - 2026-12-05

The **files and display names** release. A minor release: nothing existing was broken or removed, and a great deal was added on top of 3.1.0 - about thirty changes, listed below.

- **Files are archived.** Photos, videos, voice messages, audio and documents are downloaded and kept (live and from a backfill), shown in the chat view, saved under readable names, counted against a storage limit, retried, dismissed or skipped for good, and deleted together with their messages. Settings -> Files switches each type on or off, and now also the **message text** itself.
- **Edits are versions of the words and the file**, with the replaced file kept in the edit history.
- **Display names and name history** (Roadmap Phase 3): give any sender your own label ("Mum"), and see the names TeleVault has seen them under.
- **Reading state:** the "Unread messages" bar and its Dismiss button, unread badges in the chat list, read receipts (check marks) on your own messages in private chats.
- **Data control:** delete all stored data, message ignore rules, an automatic cleanup (retention policy), and encrypted database backups (`scripts/backup.py`).
- **Backfill:** a chat picker, several chats at once, modes, a cooldown, gentler pacing, and files of old messages.
- **Telegram rules:** what the app says about itself to Telegram, and gentler requests.

**Upgrading from 3.1.0** (each step is safe to repeat):
1. `python scripts/migrate_archives.py --dry-run`, then without `--dry-run`. It adds, to every existing archive: the two sender-name tables, the two ignore-rule tables, the retention table, four columns on `chats` (your reading position, a local "dismissed up to" position, how far the other person has read, and how far a backfill has walked the chat), one index on `messages`, the file tables and columns (`message_media`, `media_skipped_kinds`, the file name, the "dismissed" and "skipped for good" marks) and the Text switch / edit-history columns and table. The index is built in a moment but blocks writes while it is built, so run this with the archiver stopped; **nothing migrates archives automatically**. The control database needs no new migration for this release; `alembic -c alembic_control.ini upgrade head` is safe to run anyway.
2. Restart the archiver once: it copies your Telegram reading positions, and how far each private chat's other person has read your messages, into the new columns when it starts, and starts the automatic-cleanup job (the name-history, ignore-rule, badge and Dismiss features need no restart; the cleanup does nothing until you turn it on in Settings).
3. Reload the web page once (the service worker cache is now v75; it updates itself, a reload just makes it immediate).
4. Expect the **first backfill of each chat after migrating to be a full walk** (the new "how far was this chat backfilled" column starts empty; earlier runs recorded nothing per chat). It is safe - stored messages are skipped, never duplicated - and later backfills are incremental. For a large archive that first pass takes a while: it now pauses between pages and chats (see below).
Until step 1 is done nothing breaks: the archiver downloads no files and the Settings -> Files switches answer 409 `archive_outdated`, edits record only words, the archiver records no name history, ignores no message and tracks no reading position (one warning), labels read as "none", the chat view draws no unread bar, the chat list shows no unread badges, no check marks are drawn on your messages, "Dismiss" answers 409 `archive_outdated`, saving a label, an ignore rule or the cleanup policy answers 409 `archive_outdated`, and the archiver logs one line and skips the cleanup.

### Added - a Text switch, and edits that include files

- **Settings -> Files has a new tick, "Message text".** Unticked, new messages are recorded **without their words**: who wrote, when, in which chat, the file placeholders, edits and deletions are still saved, but a deleted message can no longer be shown as text. The chat says "Text not saved (switched off in Settings)". It only affects new messages: text already saved stays, and words that were not saved cannot be brought back by ticking it again. Call records (`[Missed call]`, ...) are labels TeleVault makes itself and are always kept. Unticking everything records only who wrote, when and where.
- **Edits are now versions of the words AND the file.** Replacing a photo with a video, adding or removing a file, or changing both at once is recorded as an edit, even when the words stayed the same. Every edit is judged by the settings of that moment: an audio file added while Audio is off is shown everywhere as "Audio - not saved (switched off or stopped in Settings)", and the next edit that adds a video is saved normally. A message with text and a file shows both, and all of its edits are counted.
- **The replaced file is kept** (new table `message_media_history`): the edit history shows each earlier file next to its words and opens it from the kept copy (`GET /api/media/history/{id}/file`, served by the same safety rules as any file). Kept files count in the storage figures, go away with their message (purge, clear, automatic cleanup) and are never removed by the orphan sweep. A file that was replaced before it was downloaded says "replaced before it was saved".
- **Limits, stated plainly:**
  - while Text is off, a pure words-only edit of a message whose words were not saved was not counted in 3.2.0 (fixed afterwards, see Unreleased);
  - files archived before this release have no fingerprint yet, so an edit that keeps the same kind of file is not seen as a replacement until the fingerprint is learned from the next edit event;
  - only messages that arrive from now on are tracked this way.
- **Upgrading:** one new archive migration (`i6d0f4b8c137`: `messages.text_withheld`, `message_media.tg_media_id`, three columns on `message_edits`, the `message_media_history` table, and `text` accepted in `media_skipped_kinds`): run `python scripts/migrate_archives.py`. Until then the Text switch answers 409 `archive_outdated` when you try to turn it off, edits record only words as before, and everything else works. Restart the archiver and reload the page once (service worker cache v75).
- The file id key used for files in the chat view is now strictly digits (optionally `h` + digits); anything else becomes `0`, so a bad value can no longer reach a URL or the markup.

### Added - sender, date and "Go to" in the dismissed files list

- Each row of "Show dismissed" now also shows who sent the file and the message's date and time (your own labels for people are used, as in the chat view), and has a **Go to** link that opens that message in its chat and closes the window. `GET /api/media/dismissed` items gained `chat_type` and `sender`. Reload the page once (service worker cache v74); no migration.

### Added - readable names for nameless files, "Dismiss" and "Show dismissed" for files that could not be saved

- **Files without a name of their own** (photos, voice messages, audio, video) are saved as `televault-<chat>-<type>-<DDMMYY_HHMMSS>.<ext>`, for example `televault-bogdan-audio_message-011226_234412.ogg`, instead of `televault-<number>.<ext>`. The chat part keeps letters and digits of any script (at most 30 characters), the time is the message's in your browser's time zone. Files that have the sender's own name keep it. Done in the browser (`generatedBaseName` in `web/js/lib/media-view.js`); the server's name is only the fallback.
- **New "Dismiss" button** next to "Try again" in Settings -> Files, and `POST /api/media/dismiss`. Files that were too large, did not fit the storage or failed stop being counted as a problem, so the note no longer shows every time. Nothing is deleted: the chat still says why each such file is missing. "Try again" still queues dismissed files (see "Show dismissed" below); a dismissed file that is requeued loses the mark, so if it fails again it is reported again.
- **"Show dismissed"** (`GET /api/media/dismissed`, `POST /api/media/give-up`, `web/js/lib/dismissed-dialog.js`): a window listing every dismissed file with its chat, type, size, name and reason. Each has one button, **Skip for good**: "Try again" never queues that file, and there is no undo button (the way back is deleting the chat's stored data and backfilling it again). Every file you do not skip stays in the list and is retried by "Try again" - so after freeing disk space or raising a limit you only skip the files you do not want. The list shows at most 500 files (the window says "Showing 500 of N"). Settings -> Files keeps showing the button while any file is dismissed or skipped for good.
- **Video calls** already have their own label (`[Video call · 4 min 32 sec]`, same rules as voice calls), so nothing changed there. Missed and declined video calls are labelled like missed and declined voice calls (`[Missed call]`): Telegram's outcome does not say which kind it was in our label; say if you want that distinguished.
- **Upgrading:** two new archive migrations (`message_media.dismissed_at`, `message_media.given_up_at`): run `python scripts/migrate_archives.py`. Until then "Dismiss" / "Skip for good" answer 409 `archive_outdated` and everything else works. Reload the page once (service worker cache v73).

### Added - files in the chat view, a disk usage bar, translated call messages

- **Files are shown in the chat** (`web/js/lib/media-view.js`). Photos load by themselves when they scroll near the screen; video, voice messages and audio play after a click; other files are offered as a download. A message with text and a file shows both. A file that was not saved says why in the message (waiting, type switched off, too large, storage full, gone from Telegram, failed). The interim "Photo" label is no longer used where the real file or reason is known.
- **New API:** `GET /api/media/file/{message_id}` serves one stored file of the caller's own archive. The type is decided from the file's first bytes, never from a name or from what Telegram claimed; only an allow-list of image/video/audio/PDF types is sent inline, everything else (HTML, SVG, unknown) as an attachment, with `nosniff` and a sandbox CSP. `GET /api/media/usage` returns stored bytes against the limits and counts per status. Messages now carry `media_status` and `media_size`. The path must match `users/<id>/media/<number>` exactly (`utils/media_files.resolve_media_file`), so a tampered row can never serve another file.
- **Settings -> Files** shows how much of the account's storage is used, counts of saved / waiting / refused files, and a **Try again** button (the existing `POST /api/media/retry`).
- **Call messages are translated** when shown: `[Voice call - 35 sec]`, `[Video call ...]`, `[Missed call]`, `[Declined call]` and the rest follow the interface language (`web/js/lib/call-labels.js`). The archive keeps the English text, so search and exports are unchanged. A test runs the real JS against every label `format_call_text` can produce.
- **The "latest messages" button** in a chat is centred instead of sitting on the right edge where it hid message text.
- Web shell: service worker cache **v66**; two new shell files (`media-view.js`, `call-labels.js`). Nothing to migrate (step 5 reads columns that already exist).
- Known limits: the original file name of a document is not stored; a PDF is downloaded, not opened in the page; backup of `data/` is still not part of `scripts/backup.py`.

### Fixed - "Try again" no longer downloads a switched-off file type; clearer notes

- **"Try again" obeys the file-type choice.** It put every refused or failed file back in the queue, including files of a type switched off in Settings -> Files, which were then downloaded. Such files now go to "not saved (switched off or stopped)" like any new file of that type.
- **What happens to a file that is downloading when you press "Stop saving" or switch its type off:** it is discarded and its row stays "not saved"; the code comment claimed the opposite and the log line called it a deleted message. Both now say what happens (behaviour unchanged, now covered by tests).
- The note after Save now says which files it queues: everything set aside earlier (a switched-off type, a text-only backfill or "Stop saving") whose type is now on, not only the type you just ticked.
- Service worker cache is now v71.

### Changed / fixed - Files card regrouped, Save under photos, "?" on every document, small settings fixes

- **Files card.** The queue part (disk bar, counts, "Stop saving", "Try again", their notes) is now its own "Storage and queue" section *below* the file-type ticks and their Save button, with a divider; before, "Try again" and its hint sat directly above that Save and looked like one group. Each action keeps its note, button and explanation together, and the texts that said "Save below" now say "above". The disk bar got a thin border (it vanished into the background in the dark theme).
- **Files saved without a stored name** (before the migration, or an archive not migrated yet) with a text MIME type now get that type's extension: `text/markdown` is `.md`, no longer `.txt`. Saving hands the browser the file as `application/octet-stream` so it cannot choose an extension by type (defensive; the rename was not reproduced in Chrome on Linux).
- **Chat view.** The "?" is on every document and now says which files open (PDF and plain text) and why the rest can only be saved. A photo has a Save button under it, as wide as the picture.
- **Settings.** The Telegram devices card says that ending a session signs the device out of Telegram, not out of TeleVault. The buttons in Automatic cleanup are spaced apart. The file-type ticks line up with their labels (1 px).
- Service worker cache is now v70.

### Added / changed - saving a file under its own name, opening photos and PDFs, a hint why some files can only be saved

- **The sender's file name is kept.** New column `message_media.file_name` (migration `f3a9c1e7d482`; **run `python scripts/migrate_archives.py` once** to add it to existing archives - until then everything works, files just have no name). The downloader records the name Telegram reports, cleaned (`utils.media_files.clean_file_name`: path parts, control and right-to-left-override characters, Windows-forbidden characters and over-long names are dealt with). Files saved before the migration keep no name; nothing goes back to Telegram for them.
- **Save means one file, with its real name and extension.** `GET /api/media/file/{id}` sends `Content-Disposition` with the name (UTF-8, so Ukrainian names survive); a file without one is `televault-<id>.<ext>`, the extension now also taken from its saved MIME type (a nameless zip is `.zip`, not `.bin`). Message lists carry the name as `media_name`.
- **Plain text opens as text.** `.txt`, `.md`, `.csv` and `.log` are allowed inline, but only as `text/plain` and only when the bytes really are UTF-8 text; HTML, spreadsheets, Word files and archives are still never opened inside the app, only saved.
- **Chat view.** A document shows its name and size with "Save" and, for PDF and text, "Open" (a new tab); other files get a "?" that says why they can only be saved. Clicking a photo opens it large with Save and Close; videos, voice messages and audio get a small "Save" under the player. The old two-step "Open file" then "Save to this device" is gone.
- Service worker cache is now v69.

### Fixed / changed - a backfill that visibly keeps running, small Files card touch-ups

- **Backfill progress while messages are skipped.** The progress bar counts finished chats and the status file was only written between chats, so a long chat whose messages were all skipped (already archived, outside the mode, ...) showed no movement for minutes and looked hung. The run now publishes `messages_checked` and `messages_stored` every 100 messages (one page of history), the Backfill tab shows "Messages checked: N · saved: M", and a light band slides across the bar while a run is going (off with "reduce motion"). Nothing to migrate; a run started before the update simply has no counter line.
- **Files card.** The archiver note lost its coloured left stripe, "Stop saving" and "Try again" got space above and below, and the Ukrainian note now reads "Архіватор зберігає файли по одному і неквапливо...".
- Service worker cache is now v68.

### Added / Fixed - saving files you can follow, backfill of several chats, reload and chat-view fixes

- **Settings -> Files says who saves the files.** Files are downloaded by the archiver only while it runs; the card now says so, framed in red when it is stopped (and follows the sidebar button at once). While files are waiting and the archiver runs, a small animated curve (`web/js/lib/curve-loader.js`, the "Original Thinking" loader from paidax01's math-curve-loaders, free to use) sits beside the counts, and the card re-reads them every 30 seconds without redrawing the rest of the page. When nothing waits any more it says "Finished", also when some files could not be saved.
- **Stop saving** (`POST /api/media/stop`): takes the files that are waiting out of the queue (`pending` -> `skipped`). Nothing is deleted, a download in progress finishes, new files are still queued. Saving the file types again puts them back. The "skipped" label now reads "switched off or stopped".
- **Sizes keep one decimal** (`10.7 GB`, `12.3 MB`): a 10 GiB limit used to be rounded to "11 GB".
- **Backfill: tick several chats.** The chat dropdown is a list of ticks with a search box ("All chats" while none is ticked). `POST /api/backfill/start` accepts `chats` (a list; `chat` still works), `backfill.py --chat` can be repeated; one run, one history line, one cooldown. Each id is length-bounded and the list is capped at 500 (`utils/validation.py`).
- **Backfill: a quick run is no longer silent.** A run that ends before any poll saw it running now refreshes the history table by itself and shows a one-line note instead of nothing.
- **Reload no longer throws you into the last chat.** A reload (F5) drops `#/chats/<id>/m/<id>` from the address and comes back to the tab that was open (kept per browser tab). A pasted link or bookmark still opens its chat.
- **"Latest messages" also appears when you scroll far up** a chat that is fully loaded (before it only appeared after "show in context"); pressing it scrolls to the end.
- **Photos:** the message bubble now hugs the picture instead of being as wide as the original image (the picture sat to the left of a wide empty bubble).
- **Log wording:** `Media 2095: stored.` is now `Media record 2095: stored.` - it is a database row number, not a count.
- Web shell: service worker cache **v67**; one new shell file (`curve-loader.js`). Nothing to migrate.

### Added - a chat picker for the backfill (replaces the "@username or numeric ID" field)

- The start dialog now has a **dropdown**: "All chats (except blocked ones)" by default, then Private chats, Groups and Channels, sorted by name (so typing a letter jumps to it). A private chat shows **your own label** for that person (the one from the chat view), otherwise Telegram's name. **Blocked chats are not listed.** The chat id the picker sends is the one `backfill.py --chat` already took.
- **Source of the list: Telegram's own chat list, not the archive**, because a backfill exists mainly to import chats the archive has never seen a message from. The live archiver (`dialog_catalog.py`, started by `main.py`) writes `data/users/<id>/dialogs.json` (chat id, name, type, in Telegram's order; at most 5000 chats, names cut at 256 characters) 60 seconds after it starts and again every 6 hours, through the same atomic-write helper as the other status files. The API (`GET /api/backfill/chats`, caller's own account only) reads it and applies the blocklist and the labels at answer time, because both change independently. A failed refresh keeps the previous file; names are never logged. No migration.
- Until the archiver has published a list (a fresh install, or one that has not run since this update) the picker offers "All chats" only and says why. A chat joined in the last hours may be missing until the next refresh; "All chats" always includes it.
- **Fix in `backfill.py`:** `--chat <numeric id>` is now looked up in the account's chat list first, and only then by `get_entity()`. A fresh process has an empty entity cache, and Telegram resolves a bare group or channel id only with an access hash that the chat list brings along. `@username` and chats outside the list behave as before. **Unverified against real Telegram** (no real login in the sandbox).
- Web shell: service worker cache **v63**. Nothing to migrate. Existing tests changed: the fake Telegram client got `not_in_dialogs`/`entity_lookups`, and the flood-wait test for "looking up a named chat" now hides the chat from the chat list so it still exercises the `get_entity()` path.

### Added - downloaded files are deleted with the messages they belong to

- **What removes files:** automatic cleanup, "Delete this chat" and "Delete all stored data". Each database function now also returns `media_paths` (the stored files of the rows it deleted, collected before the rows went); the caller deletes them AFTER the commit via the new `utils/media_files.py`, so a crash leaves at worst an unreferenced file, never a record pointing at a missing one. The paths are dropped by the response models and never sent to the client.
- **Messages deleted in Telegram keep their files** (unchanged: that is what the archive is for).
- **Start-up sweep:** before its first download the media downloader deletes files nothing refers to (crash between commit and delete, duplicates dropped while merging a migrated chat, half-finished `.partial` downloads). Safe at that moment because the downloader is the only creator of files and has not started.
- **Safety:** only exact `users/<this account>/media/<number>` paths are removed (nothing from a corrupted row or another account); logs carry counts only.
- `retention_loop`/`apply_policy_once` take the account id so a run can delete the files. No migration.

### Fixed - leftover previews of emptied chats, file kind in edit history

- **Fix: chats emptied by automatic cleanup before the previous fix still showed their old preview.** The archiver now repairs such entries once at start (`queries.repair_stale_chat_summaries`, called from `retention.retention_loop`): chats with no messages left get no preview and no dates. A healthy archive is untouched. No migration.
- **Fix: edit history names the file kind.** A version with no text (a caption removed by an edit) showed "(no text)" while the message itself says "Photo"; it now shows the same label. The kind is the message's current one; a file replaced by an edit is still not tracked.
- Web shell: service worker cache **v65**.

### Added - backfill modes, file types, fixes found while testing them

- **Backfill modes.** "What to fetch" in the start dialog (replaces the "also record files" tick) and `--mode all|text|media`: messages and files / text only (files recorded as `skipped`, a message with no text not saved) / only messages that carry a file. `POST /api/backfill/start` accepts `mode` (default `all`; anything else is 422). `full` is still accepted by the API and the command line.
- **Two walk markers.** New column `chats.media_walked_id` next to `backfill_covered_id`: text walks move the first, file walks the second, "all" resumes from the lower one. A text-only run can therefore never make a later files run skip what it passed. After migrating, every chat's file marker is empty, so the first "all"/"files" run per chat is a full walk (that is how old messages get their file records).
- **File types (Settings -> Files).** New table `media_skipped_kinds` (a row per switched-off kind; empty = everything stored), `GET/PUT /api/media/policy`, a card with five ticks and Save. Applies to the live archiver and every backfill. New media status `skipped`: recorded, deliberately not downloaded. Saving re-sorts waiting files in one transaction (`pending` <-> `skipped`); stored files are never touched. 409 `archive_outdated` before migrating.
- **Migration `e2b7c4d9a613`** (archive databases): the column, the table and the `skipped` status. **Existing archives need `python scripts/migrate_archives.py`.** Until then everything works as before and the `text`/`media` modes refuse to start.
- **Fix: a chat emptied by automatic cleanup kept its old preview** and sorted as recent: the counters trigger cannot know the new last message. `refresh_chat_summaries()` recomputes first/last date and preview of every chat the cleanup touched (NULLs when nothing is left).
- **Backfill log explains skips.** Each chat now logs a count per reason (already archived, self-destruct timer, ignore rule, older than the retention cutoff, nothing to store, outside the chosen mode), and a line when automatic cleanup is ON. Counts only.
- **Fix (UI): the chat dropdown in the start dialog was about 200px tall** (a row-oriented flex rule inside a column layout); the media warning now has a border on all sides instead of a left bar only.
- Web shell: service worker cache **v64**.

### Fixed / changed - edits of messages with files, edit history, backfill media warning

- **Fix: removing the text of a message that has a file is now recorded as an edit.** `handlers/on_edit.py` used to skip `record_edit` whenever the new text was empty (the terminal showed the edit, the database got nothing). It now records old text -> NULL, sets `is_edited` and keeps the row in `message_edits`; an event that changes nothing (NULL -> NULL, link previews, markup) is still ignored by `record_edit`. A later caption added back is recorded as the next edit. The archive keeps one edit row per real text change, nothing is copied per edit and no file is touched.
- **Not tracked yet:** a file REPLACED by an edit (another photo, same caption) - the archive stores no fingerprint of the file that would reveal it. Needs a migration; see the open question in the handoff.
- **Edit history no longer repeats the newest version.** The panel opened by "Edited N times" lists only the EARLIER versions (original and intermediate), newest first, because the newest is the message already shown in its bubble. No more "Current" label (`cv.versionCurrent` removed from en/uk). The API is unchanged (`edits` still holds every edit).
- **Backfill tab: a highlighted warning** that downloading files takes a long time and much disk space, that one chat with a vast history can use up everything the per-account limit allows, and that files are fetched slowly by the live archiver after the import. Ukrainian label of the full-walk option reworded ("Також записати файли для вже заархівованих повідомлень").
- Web shell: service worker cache **v62**. Nothing to migrate.

### Added - media archiving, step 3 of the build order: backfill cooldown, files of old messages, retry

- **Global backfill cooldown.** After a backfill *completes*, no new one may start for `BACKFILL_COOLDOWN_HOURS` (default 24, `0` = off, at most 168; a bad value stops startup naming the variable). It applies to every backfill of the account, whichever chat it covers, from the web UI and from `python backfill.py`. No migration: the rule reads the archive's existing `backfill_runs` table (end of the last `completed` run, with the database's own clock). A run that was **cancelled, stopped by a long flood wait or failed does not start it**, so resuming one counts as the same run, as designed. `POST /api/backfill/start` answers **429** `backfill_cooldown` with `retry_after_seconds` (also as the `Retry-After` header) before anything is spawned; `backfill.py` prints the time left and exits without touching Telegram or writing a run row. The Backfill tab shows the time left (en/uk).
- **Changed:** a run in which a chat was **given up on after repeated flood waits** (`MAX_FLOOD_RETRIES`) is now recorded as `error` instead of `completed`. It is unfinished work, and as `completed` it would have started the cooldown and blocked the very retry the log message recommends. The status shown in the Backfill history changes accordingly.
- **Files of already-archived messages.** A message archived before media support is a text-only row. A walk that looks at files (see "Backfill modes" below; also `--full`) gives such a message its media row (`add_missing_media_row`); the message itself is left exactly as it was and an existing media row is never reset, except that a `skipped` one is queued by a later non-text-only run. The backfill downloads nothing: the live archiver does, at its usual pace.
- **Retry.** `POST /api/media/retry` (optionally `{"statuses": [...]}` from `too_large`, `disk_full`, `failed`) puts refused or failed files back in the queue; `unavailable` and stored files are never requeued. The declared size is kept, so a file still over a limit is refused again with no request to Telegram. No button yet (the media settings view, step 5).
- **Fix: a photo is now checked against the disk limit BEFORE it is downloaded.** A photo has no single declared size, so it used to be measured only after the download (the file was then discarded if over a limit, so nothing stayed on disk, but one photo could briefly exceed the limit). `media_size()` now reads the photo's renditions and uses the heaviest one, which is what Telethon downloads. An unknown size (a photo with no usable rendition) is still checked after download. The size stored with a new message's media row is that estimate as well.
- Web shell: service worker cache **v61**. Nothing to migrate; set `BACKFILL_COOLDOWN_HOURS` in `.env` only if 24 h does not suit you.
- Not yet: removing media files together with their messages (step 4), the web UI for viewing media, disk usage and a retry button (step 5), media in `scripts/backup.py`.

### Added - encrypted database backups (`scripts/backup.py`)

Backups were a manual `pg_dump` with no restore procedure; now there is one command, and the result is safe to keep outside the server.
- `python scripts/backup.py` dumps the control database and every account's archive into a dated folder, each file encrypted with [age](https://age-encryption.org) *as it is written* - no readable dump ever touches the disk. Encryption is public-key: the server holds only the public key, so it can make backups but never open them (the script refuses a private key). The private key is kept offline by you. `FERNET_KEY` is deliberately not reused for this.
- Each folder gets a `MANIFEST.sha256`, written last: a folder without it is a failed run, is not counted as a backup, and never causes an older backup to be deleted. Old backups are rotated (`--keep`, default 14) only after a fully successful run. One archive failing (e.g. its stored login no longer decrypts) does not stop the others; the exit status is then 1.
- `python scripts/backup.py --verify <folder> --identity <key file>` (on the machine with the private key) checks every file against the manifest, decrypts it and confirms `pg_restore` can read it, without restoring anything.
- Requires the `age` and `pg_dump` programs (or `--docker-service postgres` for `pg_dump`). Optional setting `TELEVAULT_BACKUP_RECIPIENT` in `.env`.
- RUNBOOK.md section 5 is rewritten: what is encrypted where (Fernet columns, encrypted volume, closed database port, encrypted backups), the restore procedure - rehearsed once end to end in a Linux sandbox with PostgreSQL 16, **not** on Windows or through Docker - and a warning that `docker-compose.yml` publishes port 5432 on all interfaces (development only). Downloaded media (`data/`) is not covered by the script yet.
- `backups/` is git-ignored.
- `docker-compose.yml` now publishes PostgreSQL on the loopback interface only (`127.0.0.1:5432:5432`; it used to be every interface) and reads the password from `POSTGRES_PASSWORD` in `.env`, defaulting to the old development value. **Existing development setups are unaffected**: the app and `psql` on the same machine still connect, and a password change only takes effect on a newly created data volume. Reaching the dev database from another computer on your network no longer works by design (use an SSH tunnel instead).
- README "Routine maintenance" no longer suggests plain-text `pg_dump` files; it points to `scripts/backup.py`.

### Added - media archiving, step 2 of the build order: the live download queue

- New `media_downloader.py`, started by `main.py` next to the retention job. It takes the oldest `pending` row of `message_media`, asks Telegram for the message again, downloads the file to `<DATA_DIR>/users/<id>/media/<row id>` (via a `.partial` file and a rename, so a cut-short file never looks stored) and records `stored`, or why not: `too_large`, `disk_full`, `unavailable` (deleted/changed on Telegram), `failed`. The database is the queue, so a restart or crash loses nothing.
- Gentle by design: one file at a time, 2 s after every download, a Telegram flood wait is obeyed plus 1 s, and a refusal decided from the declared size costs no traffic. A photo has no declared size, so its size is checked after download.
- New settings `MEDIA_MAX_FILE_MB` (default 50) and `MEDIA_ACCOUNT_LIMIT_GB` (default 10); a bad value stops startup naming the variable. Defaults are the project's choice, not Telegram's.
- A file whose message was deleted from the archive during its download is discarded. Files are named by row id only (nothing from Telegram reaches the file system); `file_path` is relative to `DATA_DIR`.
- Not yet: the web UI does not show or serve the files (step 5), media of already-archived or backfilled messages is not downloaded (done in step 3, above), files are not deleted with their messages (a later step) and are not in `scripts/backup.py`. A refused or failed file is not retried yet.

### Added - media archiving, step 1 (continued): media-only messages are archived

- A photo, video, voice message, audio file or document sent **without a caption** used to be dropped, because the archiver only stored messages with text. It is now stored with text empty plus a `pending` row in `message_media` (written in the same transaction as the message), by the live handler, by edit events for a message we never saw, and by backfill. No file is downloaded yet - that is the next step.
- Such messages count in the chat's `message_count`; the chat list shows "Media" when the newest message is media-only, and the chat view labels the message with its kind ("Photo", "Video", "Voice message", "Audio", "File") instead of "(no text)". Messages API: new `media_kind` field.
- Stickers, GIFs, link previews and view-once media are still not stored, as before.
- Archives without the `message_media` table (migration `c8a4e1f7b265`) keep working: the message is stored, just with no media row. Run `python scripts/migrate_archives.py` to add it.
- Limits for now: a chat already backfilled will not get its historical media-only messages until the media backfill step; an edit that only removes a caption is not recorded; a captioned photo shows its caption only (the file itself appears in a later step). Web shell cache bumped to v60.

### Added - media archiving, step 1: which media is stored, and where its record lives

First building block of media archiving (Phase 4); nothing downloads yet, so there is no change you can see in the app.
- `handlers/media_filter.py`: `media_kind(message)` says whether a message's file is stored and as what: photo, video (round videos included), voice, audio or document. GIFs, stickers and animated emoji are NOT stored (owner's decision; a "store GIFs" setting may come later). `media_size(message)` reads the size Telegram declares, so a too-large file can be refused without downloading a byte.
- New archive table `message_media` (migration `c8a4e1f7b265`): one row per message with a stored kind of file, and a status that says what became of it (`pending`, `stored`, `too_large`, `disk_full`, `unavailable`, `failed`), so the app can later say WHY a file is missing. The database itself refuses unknown kinds, unknown statuses, a stored file without a path, and a path on a file that was not stored. Deleting a message deletes its row (the file on disk must be removed by the caller; that is step 4).
- **Existing archives need `python scripts/migrate_archives.py`** (RUNBOOK.md, "Updating existing archives"). Nothing uses the table yet, so skipping it breaks nothing until step 2.

### Changed - Telegram rules, gentler backfill, and what the app says about itself
- **Self-destructing messages are never archived.** A message with an auto-delete timer (`ttl_period`) or view-once / timed media (`media.ttl_seconds`) is skipped by the live archiver, by edits (an edit of an unknown message used to be inserted as a new row) and by backfill.
  Telegram's API Terms forbid keeping self-destructing content from disappearing, and a timer firing arrives as an ordinary delete event that cannot be told apart from a manual one - so the decision is made when the message arrives (`handlers/ingest_filter.py`, `is_self_destructing`).
  Messages archived *before* this change cannot be recognised afterwards (the timer was never stored). The backfill page and the Terms ("Limits of the archive") now say so.
- **The client names itself plainly to Telegram.** Every Telethon client (archiver, backfill, both login routes, session checks) is built with the same device model (`TeleVault Server`), the host OS and TeleVault's own version instead of Telethon's defaults (CPU architecture, kernel string, Telethon's version),
  which is what Settings -> Devices shows. Overridable with `TELEGRAM_DEVICE_MODEL`, `TELEGRAM_SYSTEM_VERSION`, `TELEGRAM_APP_VERSION` (`.env.example`). `flood_sleep_threshold=60` is now passed explicitly (it was already Telethon's default).
  Sessions created before this keep their old device strings in Telegram's list; whether a later connect refreshes them was not verified - linking the account again creates the session under the new values.
- **Backfill is paced.** 1 s between pages of 100 messages (`wait_time`, explicit now; Telethon only did it for walks over 3000 messages) and a random 2-5 s between chats (none for blocked chats), both ending early on Cancel.
- **Backfill handles every kind of flood wait.** The chat list, a `--chat` lookup, the migration probe (its `except Exception` used to swallow the wait and carry on) and the history are all waited out and retried; the web UI shows "Telegram asked to slow down - waiting N s" meanwhile (`flood_wait_seconds` in the status file);
  a wait over an hour stops the run with state `error` instead of sleeping through it; Cancel works during a wait; and after Cancel the remaining chats no longer each send one more request.
- **The app no longer describes itself as built to keep deleted messages.** README, the web manifest and the Settings option for the cleanup ("Keep messages that were deleted in Telegram when cleaning up") no longer say so, and the chat chip reads "Deleted <time>". The deletion record itself is unchanged and still described in the Terms and the Privacy page.

### Fixed - "Show in context" near the end of a chat jumped to an old date after a few seconds
- **What was seen:** in a chat whose last messages are deleted, open the **Deleted** filter and click "Show in context" on one of them. The message is shown correctly, and after a few seconds the chat jumps to an older date and ends there - no messages below it, though newer ones exist. Switching tabs or reloading the page repaired it.
- **Cause:** the live refresh (every 10 s, and on every tab switch) merges the newest 50 messages into the open chat and appended every one that was not loaded yet. That is only right when the loaded list reaches back at least as far as the newest window.
  A chat opened in context holds about 25 messages before the anchor, so when the anchor is within ~25 messages of the chat's end, the newest window also contains older messages that are not loaded; they were appended **after** the newest ones.
  The list then ended on the message just before the loaded part started - the same date every time. Nothing was lost or changed in the archive; only what the page showed was out of order. The same happened after a search hit or "Jump to date" near the end.
- **Fix (`web/js/views/chat-view.js`, `mergeNewest()`):** only messages **newer than the last loaded one** are appended; loaded messages are still updated in place (a message deleted or edited meanwhile). If more than a window's worth of messages arrived since (a gap), nothing is appended - appending would leave a hole - and the "Latest" button is offered instead, so scrolling down fetches them in order.
- **Verified** in a real browser (Chromium) against the real `web/` files with a mocked API in four scenarios - the reported case, a new message arriving, a message deleted meanwhile, and a gap of 60 new messages: the old code passes 3 of 6 checks, the fixed code 6 of 6. This is not part of the repo's test suite (it has no browser tests).

### Fixed - incremental backfill skipped the history of chats first seen live
- The "already covered" point of a chat used to be the highest message id stored, which the live archiver raises too: a chat whose first message arrived live (say id 1000) never got its messages 1-999 from an incremental backfill unless `--full` was used.
  It is now its own column, `chats.backfill_covered_id` (migration `b6f2a8d1c394`), written only by backfill in the same transaction as the messages it covers, and also kept when a run is cancelled partway.
  `db.queries.get_last_archived_message_id` is removed; `get_backfill_covered_id` / `record_backfill_covered_id` replace it. An archive without the column is walked in full every time (one warning) until `scripts/migrate_archives.py` is run.

### Added - display names and name history
- **Your own name for a sender.** Click a name (it carries a small pencil) above a message bubble (someone else's; "You" and channel posts have nothing to rename) to open a dialog: type your label, or remove it.
  The label replaces Telegram's name in the bubbles and in the Messages/Deleted rows of the panel. It is a display preference only: nothing is sent to Telegram and archived messages are not touched.
  Search matches Telegram's names and the message text, **not** your labels (the message endpoints do not know about them, which keeps paging and search unchanged).
- **Names seen over time.** The same dialog lists every name (first name, last name, `@username`) the archiver has seen a sender under, newest first, ending with the one they were first seen under.
  The date is when TeleVault *saw* the name, not when the person changed it: a change is noticed when they write next (or a backfill reads them), and a backfill reads the sender's *current* name even for old messages.
  Only changes seen from this release on exist; nothing is reconstructed for the past.
- **Labels also name private chats.** A private chat's id is the other person's id, so their label replaces the chat name in the chat list, the Messages/Deleted rows, the chat header and the Settings "chats not archived" list and picker (shown as "label (Telegram name)" there) - so three friends called "Kyrylo" can be told apart. Groups and channels keep their own name; their members are labelled above their messages. Search does not match labels.
- **Name history from the chat header.** In a private chat the header has a pencil (rename) and a history button (the names seen, read-only). In groups the history stays in the rename dialog of a member's name. A person you wrote to but who never wrote back has no sender record yet, so the buttons answer "not in your archive" until they do.
- **A removed username is not recorded.** Telegram sends partial ("min") users without a username in many events, which looks exactly like a removal. A field that arrives empty therefore means "not provided" and never overwrites the last known value.
- New archive tables (migration `a3f81c5d7e92`): `sender_name_history` and `sender_display_names`, both deleted with the sender (so "Delete stored data" on a chat also removes the names and label of people who then have no message left).
- New API: `GET /api/senders/display-names`, `GET /api/senders/{id}`, `PUT` and `DELETE /api/senders/{id}/display-name` (limits in `utils/validation.py`: 64 characters, 2000 labels, 100 history entries per response).
  Writes answer 404 `sender_not_found`, 409 `display_names_full` and 409 `archive_outdated`; the two GETs stay quiet on an archive that has not been migrated.
- `upsert_sender()` compares a known sender with the latest known identity in one statement inside a SAVEPOINT. Recording a name can never cost a message, and an un-migrated archive is detected with `to_regclass()` (no failed statement, no log noise) and re-checked until the table appears, so migrating a running system needs no restart.
- UI: a text-field dialog (`showFieldDialog` in `web/js/lib/dialog.js`), English and Ukrainian strings, `web/sw.js` cache v50.

### Added - delete all stored data
- **Settings -> "Delete all stored data"** empties your archive: every message (with edit history and the copies of deleted messages), chat, group-migration record, backfill run, and every person seen - **except** what is a setting of yours: the "chats not archived" list, your display names and which Telegram account the archive belongs to.
  The person has to type a phrase (`DELETE ALL` / `ВИДАЛИТИ ВСЕ`) and the request carries its own fixed confirmation (`DELETE /api/archive/data?confirm=delete-all-data`, 422 without it), so neither a stray click nor a stray request can do it. There is no undo.
- A person who has a display name keeps their `senders` row (the label has a foreign key to it and would be deleted with it): only the name they were first seen under stays; their recorded name history is removed. When they write again the label applies again.
- The live archiver can keep running: the clear locks `chats`, `senders` and `messages` (in the order the archiver touches them, so no deadlock); a message that arrives meanwhile waits and is stored afterwards into the empty archive, so none is lost. Refused with 409 `backfill_running` while a backfill runs, like deleting one chat.
- This is **not** account deletion: erasing the TeleVault account, its archive database and its Telegram session (GDPR) is a separate, later feature.
- New: `db.queries.clear_all_data()`, `DELETE /api/archive/data`, `ArchiveClearedOut`; no migration (the sender-name tables are optional: an archive without them clears too). `web/sw.js` cache v51.
- Tests: `tests/integration/test_clear_all_data_db.py`, `tests/api/test_clear_archive_api.py` (including a test that the clear waits for a message being stored); each rule was shown to fail with its code reverted. The Settings card was exercised in Chromium against a mocked API, not against a real server.

### Added - message ignore rules
- **Settings -> "Ignore rules"**: a phrase, and either *All chats* or *Only these chats* (a searchable list of checkboxes). From the next message on, a message whose **text contains the phrase** is not archived.
  It is a plain substring, **ignoring case** (also for Cyrillic): `оголошена повітряна тривога` matches `🚨 М. ХАРКІВ - ОГОЛОШЕНА ПОВІТРЯНА ТРИВОГА`, and the emoji need not be in the rule.
  Everything else counts: word endings (the all-clear needs its own rule), spelling, spaces, and `тривога` vs `тревога` are two phrases. **Not a regular expression** (a bad one could hang the archiver on every message; characters like `.*` are ordinary characters).
- **Text only** (owner's decision): a photo, file or voice note is never matched, **not even by its caption**, and neither are call labels or service messages. A pasted link is still plain text. The phrase is compared with Telegram's raw text, so bold or links in the message do not break a match.
- **New messages only** (owner's decision): messages already archived stay as they are, and what was ignored is never stored, so removing a rule does not bring it back.
- **Edits**: an edit that makes the text match a rule is dropped (the stored version keeps its last text); an edit that makes an ignored message stop matching is stored like an edit of a message we never held, i.e. it arrives as a new record.
- **Backfill** applies the rules to the history it fetches (otherwise every backfill would bring back what a rule keeps out). The rules of a chat are read once per chat; a read failure fails that chat instead of archiving it.
- A rule limited to a group follows it when it is upgraded to a supergroup (as the blocklist does). A rule survives its chat's data being deleted, and "Delete all stored data" keeps the rules (they are settings, like the blocklist).
- **Failure policy** as for the blocklist: if the rules cannot be read the message is skipped, never archived on a guess; an archive without the tables has no rules (one warning). The missing table is found with a quiet `to_regclass()` probe, like the name-history table, so an un-migrated archive does not make Postgres log an error per message, and an archive migrated while the archiver runs starts applying rules on the next message without a restart.
- **Privacy**: neither a rule's phrase nor any message text is ever logged; the log lines carry chat and message ids only (tests check this).
- Limits (`utils/validation.py`): 200 characters per phrase (trimmed first), 200 rules, 200 chats per rule; a NUL character is refused (Postgres cannot store it). The web form takes the limits from the API response and repeats no number.
- New archive tables (migration `b94e2d7a1c63`, **run `python scripts/migrate_archives.py`**): `ingest_ignore_rules` (the phrase as typed, its folded key, which is UNIQUE, so `Тривога` and `тривога` are one rule) and `ingest_ignore_rule_chats` (no foreign key to `chats`, on purpose).
  Matching is done in Python (`utils/text_matching.py`: NFC + `casefold()`), not in SQL, because Postgres' case-insensitive operators depend on the database's locale.
- New API: `GET /api/ingest/ignore-rules`, `POST /api/ingest/ignore-rules` (404 `chat_not_found`, 409 `ignore_rule_exists`, 409 `ignore_rules_full`, 422), `DELETE /api/ingest/ignore-rules/{id}`; 409 `archive_outdated` on an archive that has not been migrated.
- UI: English and Ukrainian strings, `web/sw.js` cache v52.
- **A small "?" hint, "How rules affect edits"**, sits under the card's intro (added after the owner's test): hover it, focus it with the keyboard, or tap it, and it explains the two edit rules above in plain words. A real button with `aria-describedby`, not a native `title` (which cannot hold two paragraphs and does not work on touch or keyboard); Escape or a click elsewhere closes it, and Escape works even while the pointer is still on it. Cache v53.
- Not verified: a real Telegram account (live messages, edits, a group upgrade), a real server-backed browser (the card was exercised in Chromium against a mocked API), Windows, Docker.

### Added - automatic cleanup (retention policy)
- **What it does:** Settings -> **Automatic cleanup** deletes archived messages that were **sent** more than N months ago (1 to 120), once a day. **Off until you turn it on.** Roadmap Phase 3 item "TTL / retention policy".
- **Deleting is irreversible, so it cannot be done blind.** You press **Preview**: the server counts what would go right now (how many, of how many stored, and the dates of the oldest and newest) and deletes nothing. Only then can you turn it on, after a confirmation dialog, and the previewed number is sent back as your confirmation. The server counts again and **refuses a stale number** (409 `preview_outdated`, with the new count). Changing the months or the checkbox throws the preview away.
- **Messages deleted in Telegram are kept by default** (a tick box, on): they are what this archive is for. Untick it and they go like any other old message.
- **Two safeguards against a wipe:** the first run may delete about what you confirmed (plus 10%, at least 1000 for messages that aged in between); later runs only the usual day's worth - at most 10% of the archive, never less than 10 000. A run that would delete more is **blocked**: nothing is deleted, the card shows a warning ("Stopped on ...: nothing was deleted, check the preview and save again"), and it stays blocked until you save again. This is what stops a wrong server clock, or an archiver left off for months, from deleting years in one go.
- **Where it runs:** inside the archiver (`retention.py`), so **only while the archiver is running**; it looks once a minute whether a run is due, runs at most once a day, and at once after you save. Deleting goes in batches of 1000 (short locks; it never waits on a message the archiver is writing).
- **What goes:** the old messages with their edit history and deletion copies, and people who are left with no message and no name of your own. **What never goes:** the chats themselves (a chat can end up empty), the blocklist, ignore rules, your own names for people. "Delete all stored data" does not remove the setting either.
- **A backfill will not bring it back:** with the policy on, a backfill skips messages older than the cutoff. (The archiver and a backfill cannot run at the same time, so a cleanup never collides with one.)
- **Privacy:** logs and API answers carry counts and dates only - never message text, names or ids. Nothing is sent to Telegram.
- **Storage:** migration `a9d2e5c7b814` adds the one-row table `retention_policy` (the setting, and when and how the last run ended: `ok`, `blocked`, `error`; a CHECK keeps the months between 1 and 120). API: `GET /api/archive/retention`, `POST /api/archive/retention/preview`, `PUT /api/archive/retention` (the save is the write route). **Run `python scripts/migrate_archives.py`, then restart the archiver.** An un-migrated archive answers 409 `archive_outdated`.
- **Assumptions to check:** "N months" are calendar months, counted by the database from the message's **sent** date (not the date it was archived); an archive older than the policy keeps nothing older than the cutoff after the first run; a run that fails (database down) is recorded as `error` and retried at the next daily slot.
- UI: English and Ukrainian, `web/sw.js` cache v56.
- Not verified: a real archive of hundreds of thousands of messages (speed of the batches; only small data sets were run), a real Telegram account, a real server-backed browser (exercised in Chromium against a mocked API: 29 checks), Windows, Docker.

### Added - "Dismiss" on the unread bar
- **The problem (owner's report):** a message that was deleted before you read it can leave Telegram's reading position short of that message for good. The bar (and the chat list's badge) then sat above it indefinitely, and every later message looked unread.
- **A "Dismiss" button on the bar** says "treat everything shown here as read" - **in TeleVault only**. Nothing is marked as read in Telegram, so the other person sees no read receipt (the button's tooltip says so). The bar and the chat's badge disappear at once; a message that arrives later is unread as usual. English and Ukrainian ("Закрити").
- **How it works:** the archive keeps one extra number per chat (`chats.unread_dismissed_id`, migration `e4a8c2b6d913`). A chat counts as read up to the LARGER of Telegram's position and that number, in the bar and the badge alike (the API's `read_inbox_max_id` is now this effective position). Telegram's own number is never touched, so when Telegram catches up the dismissal simply stops mattering.
- **Safeguards:** `POST /api/chats/{id}/unread/dismiss` takes the Telegram id of the newest message the page shows; the server clamps it to the newest archived message (a larger number could hide future messages for good), it only moves forward, an unknown chat is a 404, an archive that has not been migrated is a 409 `archive_outdated`, and `up_to` is bounded (`utils/validation.py`). It is the second write route of the chat API (the other is "Delete stored data"); a test pins that every GET stays on the read-only connection.
- The bar is no longer `role="separator"` (a separator may not hold a control).
- **Not done, deliberately:** hiding deleted messages from the bar and the badge automatically. That would fix this exact case without a click, but it would also stop flagging a message that was deleted before you saw it, which is what an archive is for; say so if you want it as an option.

### Added - read receipts (check marks) in private chats
- **Your own messages in a private chat show Telegram's check marks:** one tick = sent, two = read by the other person. They update with the live refresh without redrawing the chat. English and Ukrainian names for assistive technology and the tooltip.
- **Private chats only (owner's decision):** in a group the same feature means following many people's reading (flood limits, legal exposure). Three independent guards: the live handler ignores anything that is not a private chat, the database layer refuses to store anything else, and the API reports the position only for private chats; the page also draws nothing for a group or for your own Saved Messages.
- **How it works:** `chats.read_outbox_max_id` (migration `f1c6d8a39b27`) is Telegram's own "how far the other person has read your messages", mirrored by the archiver from the updates Telegram already delivers (`handlers/on_outbox_read.py`) and once at start-up from the chat list (the same single pass that syncs your own reading position). Only that one number per chat is kept: no read times, no history. It never moves backwards and never creates a chat.
- **TeleVault sends nothing:** no request of its own and no read receipt; it listens and stores a number. A blocked chat records nothing.
- **Limits you should know:** with no number yet (a fresh archive, an archive that has not been migrated, an older server) no marks are drawn at all, never a guessed "not read". If the other person has turned off read receipts, Telegram does not report their reading, so their chat shows one tick forever; the tooltip says "or the person has hidden their read receipts" - this is how Telegram's own apps behave, as far as I know, but I have not seen it on a real account. Messages you sent while the archiver was not running still get the right marks, because the mark is derived from the message id.
- API: `read_outbox_max_id` (integer or null) on the chat record.
- Not verified: a real Telegram account (that read events from the other person arrive and that the start-up numbers are what Telegram's apps show), a real server-backed browser (exercised in Chromium against a mocked API), Windows, Docker.

### Added - unread badges in the chat list
- Each chat row shows a small badge with the number of messages you have not read **in Telegram** and did not write yourself, next to the preview (`999+` from 1000 on). Same definition as the "Unread messages" bar, so the two always agree; it updates with the list's 10-second refresh, and a chat with nothing unread shows no badge.
- **Counted from the archive, not asked of Telegram**, so it can be lower than the number in the Telegram app: messages skipped by an ignore rule, received while the chat was blocked, or older than the archive are not in it. Deleted messages still count (for an archive of deleted messages, a missed one is the point).
- **No badge means "nothing to show", never a false zero:** the API answers `unread_count: null` when the reading position or your own Telegram id is not known yet, or the archive has not been migrated. Neither the chat's read position nor any message text is logged.
- Cost: counted after pagination, for the visible page only, in one statement, with a limit per chat (so a chat with a huge unread backlog stops counting at 1000). New migration `d7b3f9a2e154` adds `idx_messages_chat_tg_id (chat_id, tg_message_id)`: the existing index starts with the message id alone, which would scan other chats' messages for a small-numbered chat such as a channel. **Run `python scripts/migrate_archives.py`**; an archive that is not migrated still works (the same numbers, only slower). No archiver restart is needed for this part.
- API: `unread_count` (integer or null) on the chat record (`GET /api/chats`, `GET /api/chats/{id}`).
- UI: the badge uses the accent colour with the page background as text (readable in both themes) and is announced as "Unread: 5" / "Непрочитані: 5"; English and Ukrainian strings, `web/sw.js` cache v54.
- Not verified: a real Telegram account (that the badge tracks reads made on the phone; it uses the same stored position as the bar), a real server-backed browser (exercised in Chromium against a mocked API: counts, `999+`, null, live refresh, English/Ukrainian, phone width, light and dark), Windows, Docker.

### Added - the "Unread messages" bar
- In a chat, a full-width bar labelled **Unread messages** (*Непрочитані повідомлення*) is drawn before the first message you have not read **in Telegram itself** and did not write yourself (owner's decision: Telegram's own read state, not a TeleVault-side "last looked here"). It is a mirror: read the chat on your phone and the bar moves (the open chat checks every 10 s, like new messages do, and moves only the bar, without redrawing the messages); read everything and it disappears.
- **It never marks anything as read.** TeleVault only listens to what Telegram reports and stores one number per chat; no read acknowledgement is ever sent. (Marking chats read on a schedule stays the separate, last item of Phase 3.)
- Kept up to date from two sources (`handlers/on_read.py`): the chat list (`iter_dialogs`), read once in the background when the archiver starts, picks up whatever was read while it was off; the live `MessageRead(inbox=True)` event follows reads made on another device afterwards. A read made while the archiver was disconnected is only picked up at its next start (there is no periodic re-sync; say if you want one).
- Handled on purpose (each has a test): playing a voice note produces the same Telegram event with that one message's id, which is **not** a reading position, so it is ignored; reads of *other people* (outbox) are not recorded; a chat on the blocklist is not recorded; the position only moves **forward**; a chat the archive does not hold is never created from a read report; a report under the old id of an upgraded group is not written onto the supergroup (its message ids use another numbering).
- Where the bar is **not** drawn: the position is unknown; the owner's own Telegram id is unknown; the list is narrowed (Edited / Deleted / in-chat search); every loaded message is unread but older ones exist (the real boundary is further up, in a page not loaded yet); or nothing unread was written by somebody else (your own messages are never "unread"). Deleted messages count like any other.
- Storage: migration `c5e9a1d3f742` (**run `python scripts/migrate_archives.py`, then restart the archiver**): a nullable `chats.read_inbox_max_id` (NULL = not known yet; adding it is instant). A quiet `pg_attribute` probe, cached once seen, finds an un-migrated archive (one warning; the chat list then reports `null`), like the ignore-rule tables. API: `read_inbox_max_id` on the chat record (`GET /api/chats`, `GET /api/chats/{id}`). "Delete all stored data" and deleting one chat remove the chat's row and with it the position; the next archiver start fills it again for chats that are archived again.
- Neither the position nor any message text is logged (chat ids and counts only). The number is the owner's own data, kept in their own archive and returned only to them.
- UI: English and Ukrainian strings, `web/sw.js` cache v53.
- Known limits: in a chat that was once a basic group, older messages carry ids of the old numbering, so the bar is placed by the unbroken unread run at the end of the chat, not by comparing every id; forum-style supergroups (topics) have a reading position per topic in Telegram and I have not checked which one the chat-level value reflects. Both would need a real account to confirm.
- Not verified: a real Telegram account (that reads on another device reach the archiver as the Telethon documentation says, channels, forum chats), a real server-backed browser (the bar was exercised in Chromium against a mocked API, light and dark, desktop and phone width), Windows, Docker.

### Changed
- Roadmap: **Phase 3 is finished and Phase 4 has started** (owner's decision, 2026-11-18). The auto-read scope now includes channels, and the "unchecked" note about self-destructing messages is replaced by what was done (see "Planned - Last").
- Roadmap: the auto-read policy moved from the end of "Phase 3" to a new "Planned - Last" section after Phase 4 (owner's decision), with the decided design, the Telegram-terms reading and the open problems written down there.
- **"Chats not archived": the list of blocked chats is hidden by default** (owner's request, same as the ignore rules: many blocked chats stretched the page). A text button, **Show all blocked chats (N)** / **Hide blocked chats**, opens and closes it (a real button with `aria-expanded`; kept while you stay in the app, not across a reload; no button when nothing is blocked). Blocking or unblocking a chat shows a short "Chat blocked." / "Chat is archived again." line instead, which disappears when you toggle the list or pick another chat. English and Ukrainian strings, cache v57.
- Roadmap: "TTL / retention policy" is done and removed from "Planned - Phase 3".
- **Ignore rules: the list of rules is hidden by default** (owner's request: it grew the card with every rule added). A text button, **Show all rules (N)** / **Hide rules**, opens and closes it (a real button with `aria-expanded`; the choice is kept while you stay in the app, not across a reload). Adding or removing a rule now shows a short "Rule added." / "Rule removed." line instead, which disappears when you type, toggle the list or change another rule. With no rules the empty message shows and there is no button. English and Ukrainian strings, cache v54.
- Roadmap: "Show the last read message" is done (the "Unread messages" bar) and removed from "Planned - Phase 3".
- Roadmap: "Message ignore rules" is done and removed from "Planned - Phase 3"; the dropped item **"delete for everyone after deleting for me"** is recorded there (see "Dropped").
- Roadmap: "Data management: clear all data" is done and removed from "Planned - Phase 3".
- The "archive database needs updating" message is no longer specific to blocking chats (it now also covers naming a sender and ignore rules).
- Roadmap: dropped the chat allowlist and the `deletions_only` storage mode (reasons in "Planned - Phase 3"), added "Show the last read message", and moved auto-read policies to the end of Phase 3.
- Removed four items from "Planned - Phase 3" that had shipped or were stale: the chat view (3.1.0), display name overrides and username change tracking (this release), and the `resolved_name` item (already a computed API field).

### Tests
- New for media step 1: `tests/unit/test_media_filter.py` (real Telethon types: every kind, GIF-with-video-attribute, stickers, empty media; the kinds match the database CHECK), `tests/integration/test_message_media_db.py` (defaults, five refused rows, one row per message, cascade, migration chain and round trip, model and migration carry the same CHECKs); the shared test table list and `make_old_archive()` know the table, and `test_backfill_coverage.py` no longer pins the exact migration head. Five deliberate breakages (GIF order, voice flag, cascade, path CHECK, unique) each turned a test red.
- New `tests/integration/test_sender_names_db.py` and `tests/api/test_senders_api.py`; `tests/conftest.py` and `make_old_archive()` know the new tables. Each rule was shown to fail with its code reverted.
- New for the ignore rules: `tests/unit/test_text_matching.py`, `tests/integration/test_ignore_rules_db.py`, `tests/integration/test_backfill_ignore_rules.py`, `tests/api/test_ingest_ignore_rules.py`; extended `test_ingest_filter.py`, `test_event_handlers.py` (an autouse fixture keeps every other test free of rules), `test_clear_all_data_db.py`, `tests/conftest.py`'s table list, and `FakeTelegram` in `test_backfill_blocklist.py` (a message may carry media). Every piece of the feature was reverted once and its tests went red; two first survived (a test that used an empty text to check a guard, and a mutation that changed nothing) and were fixed.
- New for Dismiss and read receipts: `tests/integration/test_unread_dismiss_db.py` (migration, clamp, forward-only, the larger of the two positions, the badge, an archive without the column), `tests/integration/test_read_outbox_db.py` (migration, private chats only in the write path AND the read path, forward-only, no chat created, an archive without the column), `tests/unit/test_on_outbox_read.py` (real Telethon updates: outbox only, groups and channels ignored, blocklist, outages), and additions to `test_on_read.py` (start-up sync takes receipts from private chats only; both read handlers registered), `tests/api/test_chat_view_api.py` (the dismiss route, receipts in the record, the write-route guard) and `test_migrate_archives.py` (`make_old_archive()` drops both columns). The browser behaviour (the Dismiss button 18 checks, the check marks 17) was exercised in Chromium against a mocked API, not committed as tests. Each rule was broken once and a test or check went red (one equivalent CSS mutant aside); the empty-chat clamp bug (`LEAST(5, NULL)` is 5 in PostgreSQL) was found this way.
- New for the automatic cleanup: `tests/unit/test_retention_rules.py` (the confirmation tolerance, the first-run and steady-state limits, when a run is due, a blocked run stays blocked), `tests/integration/test_retention_db.py` (migration chain, round trip and CHECKs; the setting; the preview; the batch purge: only expired messages, edit history and deletion copies, deleted messages spared, the limit, batches, counters, senders and labels, untouched blocklist and rules; the job: confirmed first run, blocked runs, release by saving, error, counts-only logs; an un-migrated archive), `tests/integration/test_backfill_retention.py`, `tests/api/test_retention_api.py` (preview deletes nothing, the confirmation, stale refusal, validation, isolation, 409 `archive_outdated`, which connection each route uses) and `tests/unit/test_retention_wiring.py` (main.py starts and stops the job; a syntax-tree check, modest by design); `make_old_archive()` and the test table list know the new table. 33 deliberate breakages of the code were each caught by a test (three first survived: one equivalent early `break` was removed, and two real gaps - "switching off keeps a stale confirmation" and "main.py never starts the job" - got tests). The Settings card (29 checks) was exercised in Chromium against a mocked API, not committed as tests.
- New for the unread badges: `tests/integration/test_unread_count_db.py` (migration chain and round trip, the index's column order in both the migration and the model, what is counted and what is not, the cap, null versus zero, one statement per page, an un-migrated archive); extended `tests/api/test_chat_view_api.py` and `test_migrate_archives.py` (`make_old_archive()` drops the index). The badge and the collapsible rules list (19 + 29 checks) were exercised in Chromium against a mocked API, not committed as tests. Each piece was reverted once and its check went red; two mutants survived: one is equivalent (the SQL guard against an unknown position repeats a filter done in Python), the other showed that nothing compared `db/schema.py` with the migration (a test now does).
- New for the unread bar: `tests/unit/test_on_read.py` (real Telethon updates through the real builder: a played voice note, outbox reads, blocked chats, the start-up sync, cancellation), `tests/integration/test_read_state_db.py` (migration round trip, forward-only, no chat created, an un-migrated archive, migrated while running); extended `tests/api/test_chat_view_api.py` and `test_migrate_archives.py` (`make_old_archive()` drops the column). The bar's placement rules (44 checks) were exercised in Chromium against a mocked API, not committed as tests (the repository has no browser test harness).
- Not verified: a real Telegram account (names seen live), a real server-backed browser session (the dialog was exercised in Chromium against a mocked API), Windows, Docker.

## [3.1.0] - 2026-11-07

The **chat view** release. The Chats, Messages and Deleted pages are replaced by one Telegram-like view (chat list, conversation, edit history, filters, search, jump to date, block and delete),
the navigation became a collapsible icon rail, every archive got its own Postgres login, chats can be excluded from archiving, and your own messages show on the right. The entries below are in reverse order of work.

**Upgrading from 3.0.0** (in this order; each step is safe to repeat):
1. `pip install -r requirements.txt -c constraints.txt`
2. `alembic -c alembic_control.ini upgrade head` (control database: adds the per-archive login columns)
3. `python scripts/secure_archives.py --dry-run`, then without `--dry-run` (gives every existing archive its own login; until then they keep working with the server login). The server's Postgres login now also needs `CREATEROLE`.
4. `python scripts/migrate_archives.py --dry-run`, then without it (archive tables added since 3.0.0: the blocklist and the owner id).
5. Restart the archiver and backfill workers (they record your Telegram id on start, which is what moves your messages to the right).
6. Reload the web page once (the service worker cache is now v47; it updates itself, a reload just makes it immediate).
Nothing is migrated automatically. Until steps 3 and 4 are done the app keeps working, with the blocklist section and the right-hand messages unavailable.

### Changed - polish before the release
- **The jumped-to message is marked much more clearly.** The thin outline is replaced by a wash across the whole row that pulses slowly three times and fades out over 6 s (it was a 2.5 s outline); with "reduce motion" set it is a steady wash for the same time.
- **Jump to date is one button** (Lucide `calendar-days`) that opens the date picker wherever you click; the bare date field only opened it from its tiny inner icon. The field is emptied after a pick so the same day can be chosen twice.
- **The archiver button uses two clearly different icons**: the closed box with an x when stopped, the open box (Lucide `package-open`, green) while running. It was a box with a plus.
- **Log out moved to its own row at the bottom of the rail** (below theme and language), expanded or collapsed. In the expanded rail it shows its words.
- **Stats and Health refresh themselves** while they are the visible tab (every 60 s and 30 s), by the same quiet refresh as a revisit: it redraws only when the data changed and makes no requests from a background tab.
- **The 404 folder is taller and narrower** (it looked squashed).
- Web shell cache v47 (no file added or removed).
- Checked in Chrome against a mocked API (the same 42-check script plus new checks for each item above, each also shown to fail when the change is broken). **Not checked:** how the pulse looks on a real iPhone and in Safari (`color-mix()` needs Safari 16.2 or newer), and a screen reader on the date button.

### Changed / Fixed - live refresh, "Show in context", theme icons on every page, phone fixes
- **Live refresh of the Chats tab** (`web/js/views/chat-view.js`). While the tab is visible the app re-reads, every 10 s, what the archiver stored: the chat list previews and counts, and - when the reader is at the end of a chat -
  new messages and messages that became deleted or edited. It reuses the tab-switch refresh, so it still redraws only when the answer differs and never moves a reader who has scrolled up.
  Nothing is requested while the page is in a background tab or another tab of the app is open; coming back to the page refreshes at once. The earlier "no timer" rule in `app.js` is replaced by this one.
- **Archiver status follows other devices** (`web/js/archiver-toggle.js`): polled every 5 s (was 15 s) while the page is visible, plus an immediate re-check when the page becomes visible again
  (phones freeze timers in the background). Starting or stopping on one device now shows on the other within a few seconds without a reload.
- **Fix: "Show in context" did nothing the second time.** It is a link to `#/chats/<id>/m/<message>`; after the first click the address bar already holds that hash, narrowing the list again does not change it,
  and a link to the current hash fires no `hashchange`. Clicks on a chat link that equals the current hash are now opened directly.
- **Fix: the theme button on login, register, Telegram setup, the legal pages and 404 still showed the old text glyph.** New `web/js/page-icons.js` draws the same SVG icons there; added to the precache list.
- **Removed the thin patina bar on the left of edited messages.** It was easy to mistake for a role marker in busy group chats; the "Edited N times" chip stays as the one cue.
- **Backfill history table scrolls inside its own box** on a narrow screen instead of making the whole page scroll sideways.
- **Fix: `scripts/toggle_archiver.ps1` stopped at start-up** on a launch where PowerShell gave the script an empty `$PSScriptRoot` ("Cannot bind argument to parameter 'Path' because it is an empty string").
  The project root is now worked out in the script body with fallbacks (and a readable message if none works), and `toggle_archiver.bat` passes it explicitly.
- Web shell cache v46 (one file added: `js/page-icons.js`).
- Tests: browser check (Chrome, mocked API) 42 checks, each of the main changes also shown to fail when deliberately broken (live refresh off, refresh while hidden, same-hash link, status polling, table wrapper, icons script on four pages).
  **Not verified:** the PowerShell fix (no PowerShell here, and CI does not run it); the real archiver and a second real device; Safari, iPhone and Windows.
- Documented in `RUNBOOK.md`: stopping the API server does not stop archivers by design; Ctrl+C in the same terminal does, via the operating system.

### Added - chat view follow-ups: block/unblock toggle, own messages on the right, softer light theme
Three changes after trying steps C and D.
- **The header's block button is a toggle** (`web/js/views/chat-view.js`). On a blocked chat it reads "Archive this chat again" (new `unblock` icon) and calls the existing idempotent `DELETE /api/ingest/blocklist/{id}`;
  its dialog is not a danger dialog and says what unblocking cannot do (nothing that arrived while blocked was stored). Blocking still asks first, as before.
  The Settings "Chats not archived" list used to load once per page visit, so a chat blocked from the chat view only showed up after a reload. The two places now tell each other
  (a `televault:blocklistchanged` event): Settings re-reads its list, and the chat view re-reads its own copy when Settings changes it. Blocking or unblocking in either place is visible in both without a reload.
- **Own messages on the right.** The archive had no way to tell the owner's messages from the rest (`messages` has no "outgoing" flag, and adding one would leave every stored message unflagged).
  New table **`archive_owner`** (one row, enforced by the database: `singleton` primary key with a `CHECK`) holds the Telegram user id of the account the archive belongs to.
  The archiver records it at start-up from Telegram's own answer (`main.py`, best effort: a failure logs a warning and never stops archiving), `GET /api/archive/owner` returns it (`owner_id`, or `null` while unknown),
  and the chat view draws a message whose `sender.sender_id` equals it on the right with a blue-grey tint, labelled "You" / "Ви". Works for messages archived before this release too, because it compares ids instead of reading a per-message flag.
  A deleted own message keeps the seal tint (what the archive preserved matters more than who wrote it); channel posts have no sender and stay on the left.
  New migration `7c1d4a9e2b35`. **Existing archives need it: run `python scripts/migrate_archives.py` once, then restart the archiver** so it records the id. Until then nothing breaks - the endpoint answers `null` and every message stays on the left.
  Privacy: the id is the owner's own and is returned only for the calling account's own archive; it is not logged.
  Known edge: re-linking the archiver to a *different* Telegram account overwrites the id, so the earlier account's messages stop counting as "own".
- **Softer light theme** (`web/css/variables.css`): the page was about 83% relative luminance with near-black borders; it is now about 62%, panels one step lighter, borders a slate grey (3:1 against the panel), text pairs re-measured
  (ink 9.1-10.4:1, muted 5.1-6.5:1, seal and patina on their tints 5.4:1 and 7.1:1). Seal = deleted and patina = edited are unchanged. New token `--color-own-bg` in both themes. The dark theme is unchanged.
- Web shell cache v45 (no file added or removed); new strings `cv.unblock*` and `cv.you` in `en.js` and `uk.js`.
- Tests: 17 new (`tests/integration/test_archive_owner_db.py`, `tests/api/test_archive_owner.py`); `make_old_archive` in `test_migrate_archives.py` and the head-revision check in `test_ingest_blocklist_db.py` now cope with a newer migration.
  Each new backend test was shown to fail against a deliberately broken implementation (no recording at start-up, no rollback on a missing table). Browser check (Chrome, mocked API): 131 checks, including the toggle both ways,
  Settings following the chat view and the reverse, the bubble sides and the light theme screenshots; four deliberate UI breakages (Settings not listening, own class never set, wrong HTTP method, bubble on the wrong side) were each caught.
- **Not done / not checked**: the archiver's real start-up against Telegram (only the wiring and the database half are tested), Safari, a touch device, a screen reader, Windows, and the colours on other monitors - the light theme is a judgement call, tell me if it is still too bright or too dull.

### Added - chat view step D: filter, in-chat search, jump to date, resizable and overlay panel
Fourth step of the chat view (`claude/chat-view-spec.md`). Builds on step C (listed below in this same section until both are committed).
- **API: `GET /api/chats/{id}/window` takes `kind` and `q`** (`api/routes/chats.py`, `db/read_queries.get_chat_window`). `kind` is `all` (default), `edited` or `deleted`; `q` is a case-insensitive literal substring of the text
  (`%` and `_` search for themselves; at most `SEARCH_QUERY_MAX_LENGTH` characters; an unknown `kind` is a 422). One helper (`_window_filter`) feeds every read of the window - newest page, both scroll directions and the date jump -
  so a narrowed conversation can never mix filtered and unfiltered rows. Rules for the corner cases, all covered by tests: the anchor of `around` is always returned even if it does not match (the caller asked for that very message);
  `around_date` anchors on the first MATCHING message at or after the date (the last matching one when the date is later than all of them; an empty window when nothing matches); a cursor only has to be a message of the chat.
  Jump-to-date itself needed no backend work: `around_date` has existed since step A. `q` is message-derived text, so it travels in the query string of a GET like the search of `/api/messages` and, like there, belongs in no URL the UI shows.
- **All / Edited / Deleted switch** under the conversation header: the list becomes the matching messages in order (scrolled and paged like the full conversation), with a line saying what is shown and a "Show all messages" button.
  Every bubble of a narrowed list has "Show in context", an ordinary `#/chats/<id>/m/<messageId>` route that also clears the narrowing. Opening another chat clears it too.
- **Search in this chat**: the same narrowing by text (300 ms after typing stops), matches highlighted. Nothing typed ever reaches the address bar.
- **Jump to date**: a date field in the same row. The picked day is sent as the start of THAT DAY IN THE BROWSER'S TIME ZONE (`around_date=<instant>`); a bare date would mean midnight UTC to the API and could land hours off the intended day.
  The window centres on the first message at or after it, the address is rewritten to that message's id with `history.replaceState` (so the Back button does not collect one entry per jump), and "Latest messages" brings you back.
- **Resizable panel**: drag the panel's right edge (or focus it and use the arrow keys, Home/End; double-click resets). 240-560 px, remembered in this browser (`localStorage`, wrapped in try/catch).
  A saved width can never leave the conversation less than 40% of the view.
- **Tablet layout (641-1100 px)**: the panel is an overlay, opened from a button in the conversation header, closed by Escape, a click outside it, or choosing a chat; while no chat is open it is shown on its own. On phones (up to 640 px)
  it stays one pane at a time with a back arrow; the new controls wrap into the header's second row and the avatar is dropped to make room. Transitions respect `prefers-reduced-motion`.
- New strings in `en.js` and `uk.js` (`cv.kind.*`, `cv.filter*`, `cv.chatSearch*`, `cv.dateLabel`, ...); new Lucide icons `calendar` and `panel-left`; web shell cache v44 (no file added or removed).
- Tests: 13 new query tests (`TestWindowFilters` in `tests/integration/test_chat_view_queries.py`) and 7 HTTP tests (`tests/api/test_chat_view_api.py`), each shown to fail against the previous backend; full suite 1034 passed, `pyright` clean.
  Browser check (Chrome, mocked API, throwaway script): 116 checks including the narrowing, search, both kinds of date jump, resizing, the tablet overlay and a 390px phone; four deliberate breakages of the UI (filter not sent, bare date sent,
  narrowing not cleared, saved width clamped while hidden) were each caught - the last one was a real bug the check found in the first version.
- **Not done**: the final icon decisions of the spec, whole-word search and sort order of the old pages, a "N matches" count (the window API has none),
  virtual scrolling for very long loaded lists. The date field is the browser's own control, so its format and picker text follow the BROWSER's language, not the app's (a native control cannot be translated from the page).
  Not checked: Safari/Firefox, a real touch device (drag-resizing with a finger), a screen reader, Windows, the live API with a large archive.

### Added - the chat view: panel, conversation, edit history, block and delete (chat view, step C)
Third step of the chat view (`claude/chat-view-spec.md`). The Chats tab is now a panel beside a read-only conversation, and it replaces the old Chats, Messages and Deleted pages.
- **Panel** (`web/js/views/chat-view.js`): a switch between *Chats*, *Messages* and *Deleted* and one search box. Chats are listed by recent activity with their edited/deleted counts (`edited_count` and `deleted_count` from `GET /api/chats`);
  the chat search is a name filter in the browser (the chats endpoint has no search), so while it is active the remaining pages are fetched too. Messages and Deleted are the cross-chat lists (`GET /api/messages`, `GET /api/deleted`) searched with
  the same text search as before, 30 per "Load more"; a result opens its chat at that message.
- **Conversation**: `GET /api/chats/{id}/window` drives it. It opens on the newest messages (or around one message), loads older ones when scrolling up (`before=<first id>`, the reader's place is kept) and newer ones when scrolling down (`after=<last id>`);
  a "Latest messages" button appears while newer messages exist beyond what is loaded. Day headings follow the browser's local day. Deleted messages keep their place with a seal-tinted bubble and a chip "Deleted <time> - preserved"
  (date and time when the deletion was another day than the message); edited ones carry a patina edge and a chip "Edited N times" (Ukrainian plural forms included). Clicking a chip fetches `GET /api/messages/{id}` **once** and shows the version history
  (current on top, original at the bottom) or the deletion note; the answer is cached, a failed fetch is retried on the next click.
- **Routes**: `#/chats`, `#/chats/<chatId>` and `#/chats/<chatId>/m/<messageId>` (`web/js/lib/router.js`). Hash, not path: the app is static files, so a path would be a 404 on reload. A route holds internal ids only, never text or a search term,
  because URLs end up in history and bookmarks. A route in the address bar brings the Chats tab forward. Unknown chat or message: a translated message (`chat_not_found`, new `message_not_found`) and a way back.
- **Block this chat** (`PUT /api/ingest/blocklist/{id}`, after a confirmation that says what it does and does not do - nothing already archived is removed, nothing arriving meanwhile is saved) and **Delete stored data**
  (`DELETE /api/chats/{id}`, a danger dialog: irreversible, Telegram untouched, the chat is archived again from its next message unless blocked). When the chat is blocked the dialog shows a tick box
  "Also stop blocking this chat", **off by default**, which sends `?also_unblock=true`; the result dialog says when the block rule was kept. A running backfill answers 409 `backfill_running`, shown translated.
  `lib/dialog.js` gained `showConfirmWithCheckbox()` for this (the tick only counts when the action is confirmed).
- Switching back to the Chats tab quietly re-fetches the panel (only redrawn when the answer differs) and merges new messages into the open chat when it is at its newest end; messages that became deleted or edited are updated in place.
- **Not in this step** (step D): jump-to-date, search inside a chat, the All/Edited/Deleted filter in the header, the resizable panel, the final phone layout (for now a phone shows one pane at a time with a back arrow), final icons.
  The old pages' "whole word", "edited only", sort-order and chat-filter controls are not carried over.
- New strings in `en.js` and `uk.js` (`cv.*`, `error.messageNotFound`), new Lucide icons (`ban`, `trash`, `search`, `arrow-left`, `chevrons-down`); web shell cache v43.

### Removed - the old Chats, Messages and Deleted pages
- `web/js/views/chats.js`, `messages.js`, `deleted.js` and the helpers only they used, `web/js/lib/chat-filter.js` and `web/js/lib/order-toggle.js`; the Messages and Deleted entries of the navigation rail; their CSS rules and 17 i18n keys
  (`nav.messages`, `nav.deleted`, `chatFilter.*`, `common.newestFirst`/`oldestFirst`, `chats.messagesLabel`/`deletedLabel`/`mostRecentFirst`/`leastRecentFirst`, `messages.editedLabel`/`onlyEditedLabel`/`wholeWordLabel`, `deleted.viewDetails`/`hideDetails`).
  The API endpoints they used are unchanged and still serve the new panel.
- Checked in a real browser (Chrome, mocked API, throwaway script - the repo still has no browser tests): 64 checks covering the panel, scrolling both ways, anchored windows, chips and lazy history, search, unknown chat/message, block, delete with and without the tick box,
  language switch, both themes and a 400px phone. **Not checked**: Safari/Firefox, a real touch device, a screen reader, the live API (the mock follows the response models by hand), a very long chat (thousands of loaded messages are all kept in the DOM - no virtual scrolling yet).

### Changed - navigation rail: icons, collapsing, one-button language (chat view, step B)
Second step of the chat view (`claude/chat-view-spec.md`): the shell around the future chat panel. The pages themselves are unchanged.
- **Every tab has an icon** and a text label (`web/js/lib/icons.js`, inline SVG - no CDN, no icon font). Chats, Messages, Deleted, Stats and Health use the paths drawn in the approved mockup; Settings, Backfill, Admin, the archiver states, log out, language and collapse/expand are Lucide icons, first candidate of each shortlist
  (cog, rotate-ccw-clock, user-star, package-x / package-plus, log-out, earth, fold-horizontal / unfold-horizontal). Lucide is ISC-licensed and the icons it took from Feather (log-out is one) are MIT-licensed:
  both notices are kept in `web/icons/LICENSE-lucide.txt`. The theme button shows Lucide `sun` (light theme) or `moon` (dark theme): both SVGs sit in the button and CSS shows the one matching `<html data-theme>`,
  so there is no flash and no script swap; the other pages keep the text glyph.
- **The rail collapses to a 64px icon strip and back** (button beside the wordmark; the choice is remembered per browser in `localStorage`, which may be unavailable - then it simply starts expanded).
  In the collapsed rail every label is *visually* hidden, not removed, so each button keeps its accessible name, and each tab shows its name as a tooltip in the app language.
  The collapse button names the action ("Collapse the sidebar" / "Expand the sidebar", `aria-expanded` carries the state).
- **Bottom controls**: the archiver button (state icon + the existing dot/ring + label; in the collapsed rail the dot moves onto the icon and the label becomes the tooltip), then log out, theme and language as icon buttons.
  **Language is now one button** that switches to the next language (shows `EN` / `UK`; its label names the current and the next language). The other pages keep their `<select>`; `i18n.js` supports both.
- **Phones**: the rail is a two-row top bar (brand, username and the four controls on top, all tabs as icons below); no collapse button there. New strings in `en.js` and `uk.js`; web shell cache v42.
- Messages and Deleted stayed in the rail in this step - they were the old pages; they went with step C (see above).
- Checked in a real browser (Chromium, mocked API, throwaway script - the repo still has no browser tests): collapse/expand, persistence across a reload, language and theme switching, every tab opening, accessible names while collapsed, archiver icon per state,
  the non-admin DOM, no horizontal scroll, no console errors, in dark and light and at 390px. Not checked: Safari/Firefox, a real touch device, a screen reader.

### Added - chat view backend (step A) and "delete everything stored for a chat"
First step of the chat view (the design is in `claude/chat-view-spec.md`); nothing in the web UI changes yet - these are the API pieces the new panel will stand on.
- **`edit_count` on every message row** (feed, per-chat list, detail) and **`edited_count` on chats**, so a list can say "Edited 3 times" without one request per message. The per-message
  count is a correlated count over `idx_message_edits_message_id`; a page is at most 200 rows. `edited_count` already existed as a trigger-maintained column - it is now simply exposed.
- **`GET /api/chats/{chat_id}/window`** - one chat's conversation as a window addressed by message instead of page number: no anchor = the newest messages, `around=<message id>`,
  `around_date=<ISO 8601>`, `before=<id>` (scroll up), `after=<id>` (scroll down). Rows come oldest-first with `has_older` / `has_newer` / `anchor_id`. It is keyset pagination on `(date, id)`:
  the id breaks ties between messages with an identical timestamp (a backfill stores whole bursts of them), and unlike `OFFSET` it stays correct when rows appear between two requests.
  At most one anchor (422 `too_many_anchors`), every number bounded (limit 1-200, ids 1..2^63-1, 422 not a Postgres overflow), a bad date is 422 `invalid_date` (no offset = UTC).
  A message id from another chat or another account is indistinguishable from a missing one (404 `message_not_found`). Read-only connection. The old page-number endpoints stay until the panel replaces them.
- **`DELETE /api/chats/{chat_id}`** - removes everything stored for a chat, **irreversibly**, in one transaction: messages, edit history, deletion snapshots (their text goes too), the `chats` row,
  group-migration records that mention it, backfill runs aimed only at that chat (by id or `@username`; a run over every chat stays), and every sender who appears in no other chat.
  Meant for chats whose Telegram account no longer exists (they show as a bare number and clutter every picker).
  - **An ingest-blocklist rule is kept by default** (`block_rule_kept` in the response) - the rule has no foreign key to `chats` for exactly this reason; "forget and keep ignoring" must not quietly stop ignoring.
    **`?also_unblock=true` removes it in the same transaction**:
    forget the chat AND archive it again if it writes to you. Only that chat's rule goes, and a failed purge leaves the rule in place (never "unblocked but not purged").
  - **The archiver may keep running.** The chat row is locked first, so a message being written at that moment waits for the purge and is removed with the rest. If the chat receives a new message
    afterwards it is created again, empty, from that message on. One message already past its chat upsert and waiting on the lock can fail its foreign key and is lost (a few-millisecond window per purge).
  - **Refused while this account's backfill runs** (409 `backfill_running`): it could store the removed history again. A stale status file from a crashed backfill does not block it.
  - Only the caller's own archive is reachable; another account's chat id is "not found". It is the one write route in `api/routes/chats.py`; the test suite pins that no GET uses the write connection.
  - Not done yet: the button and confirmation dialog (they arrive with the chat view), and automatic detection of deleted Telegram accounts.
- Tests: 100+ new ones in `tests/integration/test_chat_view_queries.py` and `tests/api/test_chat_view_api.py`, including a real two-connection test of the lock and a rollback test using a trigger that makes the last step fail.
  Each rule was broken on purpose once (no id tie-break, no chat filter on the anchor, a shared sender deleted, the block rule removed, no backfill guard, no row lock) and a test went red every time.

### Security - every archive has its own Postgres login
Until now all archives were reached with the one login in `CONTROL_DATABASE_URL`, so Postgres could not stop a connection meant for one account from opening another's archive - only the
application's care kept them apart. The isolation tests showed the application itself never mixes them up (each request resolves the caller's own archive from their account row), but
nothing below the application enforced it. Now:
- **Provisioning creates a role per archive** (`db/provisioning.py`): named like the database, `LOGIN` only (no superuser, `CREATEDB`, `CREATEROLE`, replication), the owner of its one
  database, with a random password. `CONNECT` is revoked from `PUBLIC` on the archive **and on the control database** (password hashes, Telegram sessions), so no archive role can open anything but its own archive.
  The password is stored Fernet-encrypted in new columns `users.archive_db_user` / `users.archive_db_password` (control migration `c4a1f7d29b58`), never logged, never in a response, never on a command line;
  the one statement that carries it runs on the raw psycopg connection because SQLAlchemy would copy it into an exception message.
- The connection layer takes the login (`db.ArchiveLogin`, password hidden from `repr`): the API (`api/dependencies.py`, health, backfill cancel) and both workers (`utils/account.py`) open
  each archive as its own role. Pools are per (database, role). **An unusable stored login is a 503 / a worker that refuses to start - never a quiet fall-back to the server login.**
- **Existing archives**: `python scripts/secure_archives.py` (`--dry-run` first) gives each one a role, hands it the tables, proves the login works and only then stores it; `--repair` replaces a stored
  login that no longer works (e.g. a lost `FERNET_KEY`). Until it is run they keep working with the server login. Restart the workers afterwards. `scripts/migrate_archives.py` migrates each archive as its own role.
- Deleting an account drops its role with its database. `set-archive` (manual attach) clears any stored login. The server login now needs `CREATEROLE` as well as `CREATEDB` (tested with a non-superuser that has exactly those).
- Tests: a role cannot connect to another archive or the control database and has no extra power; securing an existing archive keeps its data and lets the role migrate and write (trigger functions included);
  requests and workers authenticate as the right role; a broken login fails closed; the script's dry run / repeat / failure handling; least-privileged server login. Each safeguard was broken on purpose once to see a test catch it.
- `provision_archive_database()` now returns a `ProvisionedArchive(db_name, login)` instead of the bare name. See RUNBOOK.md, "Who can open an archive".

### Added - ingestion-time chat blocklist ("Chats not archived")

- **Settings -> Chats not archived** lists the chats TeleVault must not archive and lets you add or remove one. A chat on the list gets no new messages and no edits stored.
  Everything else is archived as before - **a new chat is always allowed until you block it**, so there is no allowlist to maintain. This is a different thing from the
  display-time chat filter on the Messages/Deleted views (shipped in [2.1.0]), which only changes what is *shown* from what is already archived.
- **The decision is made before anything is read or written.** The live handlers (`handlers/on_message.py`, `handlers/on_edit.py`) ask `handlers/ingest_filter.py` right after
  they have the chat id: before the message text is resolved, before `get_chat()`/`get_sender()` (which can cost Telegram API calls), before any database write.
  `backfill.py` applies the same rule per chat, before a single message of it is requested - also when the chat is named with `--chat`: the run says so and archives nothing
  instead of quietly overriding your rule.
- **Edits are filtered too, on purpose.** The edit handler stores the new text of a known message and *inserts* a message it has never seen, so filtering only new messages would have
  let a blocked chat keep leaking through edits.
- **Takes effect on the next message, no restart.** The rule is one primary-key lookup per event in the account's own archive, not a copy held in memory. A short-lived
  in-memory cache was considered and left out: the live handler is low-volume and already does several round-trips per archived message, and a lookup has no refresh interval, no stale copy that can
  disagree with the Settings page, and no invalidation to get wrong. If an account's traffic ever makes it show up in a profile, a cache is a small change inside `should_skip()`.
- **When the rules cannot be read, the event is skipped, not archived.** A lost message is the ordinary cost of the database being down (the insert would have failed too); guessing
  "not blocked" could store a chat you asked never to store. The one exception is an archive without the table (below).
- **Blocking only stops FUTURE archiving.** Messages already archived stay and remain visible; removing them is a separate destructive action: `DELETE /api/chats/{chat_id}` (see "chat view backend" above).
  Deletion events are deliberately *not* filtered: a deletion adds no content, only flags a row already stored, and for private chats and legacy groups Telegram does not say which
  chat it came from. What arrives while a chat is blocked is never stored and cannot be recovered by unblocking.
- **A blocked group stays blocked when it is upgraded to a supergroup.** The upgrade gives the chat a new id; `record_chat_migration()` now *moves* the rule to the new id, and the
  lookup canonicalizes through `chat_migrations` first, so "is this blocked?" and "which chat would this be stored under?" cannot disagree. The migration service message itself is
  still processed for a blocked chat (it holds no text; it is what carries the rule over).
- **A rule has no foreign key to `chats`** and keeps its own copy of the chat's name, so "delete everything stored for this chat" can leave the block (and a readable list
  entry) in place instead of silently lifting it.
- API: `GET /api/ingest/blocklist`, `PUT` and `DELETE /api/ingest/blocklist/{chat_id}` (both idempotent). Only chats the archive already knows can be blocked (404 `chat_not_found`),
  so the client never sends free text. Bounded: the chat id must fit 64 bits (422 otherwise, not a database overflow error), at most 2000 rules per account (409 `blocklist_full`).
  Both limits live in `utils/validation.py`. Each account sees and changes only its own list; being the admin changes nothing.
- **Existing archives need one migration** (revision `0e528a688c4c`): run `python scripts/migrate_archives.py` once (`--dry-run` first to only see which archives are out of date;
  RUNBOOK.md, "Updating existing archives"). Nothing applies it automatically. Until it is applied nothing breaks: the workers treat the missing table as "no rules" (they log one warning) and
  archive as before, and the blocklist endpoints answer 409 `archive_outdated`, which the Settings card shows in plain words. Archives created from now on already have it.
- **`scripts/migrate_archives.py`** migrates every archive in one go. The manual `alembic -x url=...` needed a password nobody has: archives have no password of their own, they all
  share the app's role from `CONTROL_DATABASE_URL`, which the script reads from `.env`. It prints no URL or password, is safe to repeat and to run while the app runs, keeps going
  past an archive that fails (exit status 1), and has a `--dry-run`. Supporting pieces: `control_db.queries.list_archive_databases()` (reads no secrets) and
  `db.provisioning.migrate_archive_database()` / `head_revision()` / `archive_revision()`.
- The API gained its second archive write path, `get_archive_write_connection()` (the first is `cancel_backfill`). Routes that only read keep the read-only connection, and a test pins
  which routes use which, so a read route cannot quietly gain write access.
- New error reasons, translated in both languages: `archive_outdated`, `blocklist_full`, `chat_not_found`. Web shell cache v40.
- Tests: the migration (including a downgrade/upgrade round trip), the queries, the group-upgrade rule move, the unmigrated-archive behaviour, both handlers (a blocked chat's content is
  never read and Telegram is never asked about it), the failure policy, a full `backfill.run()` against a real archive with a fake Telegram, and the API (limits, cap, isolation, outdated
  archive). Each rule was shown to fail when its code was reverted once. Not covered by automated tests: real Telegram events and the UI in a real browser - see TESTING.md.
- Not done, by design: allowlist mode (it needs "seen but not archived" metadata about chats you chose not to store), blocking from inside a chat's own view, and
  per-chat data removal (the backend shipped afterwards, see above; its button comes with the chat view).

### Changed - roadmap and legal texts brought up to date

- Removed three stale items from "Planned - Phase 3". They stayed listed only because nobody removed them when the work shipped:
  the **admin API endpoints** (invite creation, listing/locking users; in use as `/api/admin/*` and the Admin tab), the **Saved Messages actor inference**
  (shipped: `flag_deleted()` sets `deleted_by_inference = 'self'` for the account's own Saved Messages chat, and the Deleted view shows it; it is the one chat where the actor is certain,
  every other private/group chat stays `unknown` because a deletion event carries no actor), and the **Deleted-view expanded-panel** item (already implemented).
- Privacy Policy and Terms: describe the new Telegram devices card (what is fetched, that it is shown but not stored or logged, that nothing is ended without confirmation)
  and that unlinking now ends the session in Telegram. Both documents move to version `2026-10-22` (`CURRENT_TERMS_VERSION`); the wording change is material because it covers a
  new kind of action, as the policy's own section 12 promises.

### Changed - account linking page layout

- The three blocks on the linking page (the "all set" banner, the Telegram card, the archive card) are now the same width, 560px instead of up to 420px, and the QR code is centered in its card.

### Changed - relink Cancel is now a bar above the step

- While relinking, a bar at the top of the Telegram card says "You are relinking your Telegram account." and carries a filled, danger-styled Cancel button on every step
  (QR, phone, code, password, credentials). The old Cancel sat among the form buttons and read as one more option. Cancelling from the QR step also tells the server to drop the QR login.

### Added - end Telegram devices from Settings, and unlinking ends TeleVault's own session

- Every link (QR or code, first time or relink) creates a new session in the person's Telegram account, and nothing ever ended the old ones.
  **Settings -> Telegram devices** now lists them (the same list as Telegram's Settings -> Devices: device, app, system, place, IP, dates) and ends one
  device or all devices except TeleVault's own. TeleVault's own entry carries a badge and no button; ending it is "Unlink Telegram".
- **Unlink Telegram** now also logs TeleVault's session out inside Telegram (`auth.logOut`), so it no longer lingers in the device list. It stays best
  effort: if Telegram cannot be reached the account is still unlinked here and the response/UI says `ended_in_telegram: false`, telling the person to remove
  the entry in Telegram themselves. A session Telegram already ended counts as ended.
- New endpoints: `GET /api/telegram/sessions`, `DELETE /api/telegram/sessions/{id}`, `DELETE /api/telegram/sessions` (all others). `DELETE /api/telegram/session`
  (unlink) now returns `ended_in_telegram`. Logic lives in `utils/telegram_sessions.py`; routes in `api/routes/telegram_sessions.py`.
- **This is the first time the API process connects to Telegram with a stored session** (until now only the archiver and backfill workers did, and the API only
  linked new sessions). Hence the guards: the account must be linked, its archiver and any backfill must be stopped (409, the same rule unlink already had),
  and only one device operation per account runs at a time. A worker started in the few seconds between the check and the end of the request is an accepted race.
- Privacy: the list contains IP addresses and places of the person's own sessions. It is sent to that account only with `Cache-Control: no-store`,
  kept in browser memory only (never localStorage), and never logged (log lines carry the user id and a count).
- New error reasons, translated in both languages: `telegram_session_invalid` / `telegram_session_unreadable` (link again), `telegram_session_too_new`
  (Telegram refuses to end other devices while TeleVault's own session is young - Telegram documents about a day),
  `telegram_device_not_found`, `telegram_cannot_end_current`, `telegram_unreachable` (502). The "already running" reason, which read "It's already running." on
  the unlink button, now says to stop the archiver first wherever Telegram is involved.
- A corrupted saved session string used to be able to raise inside Telethon's `StringSession()`; the new code reports it (`telegram_session_unreadable`) instead of a 500.
- The link-step and relink notes no longer say TeleVault cannot remove old sessions; they point to the new card. Saving new API credentials still clears the stored
  session (so TeleVault can no longer end it): the relink credentials form now says to end it first. Web shell cache v37.
- Not covered by automated tests: the real Telegram calls. See TESTING.md for the manual checks.

## [3.0.0] - 2026-10-21

### Summary

Multi-user TeleVault. Every account now has its own Telegram link (QR code or login code), its own archive database, and its own archiver and
backfill workers, all managed from the web UI; Telegram credentials no longer live in `.env`. **Breaking:** the `.env` variables and worker command lines
changed (see "per-account workers" below), and new usernames must match a stricter format (existing accounts keep working). Upgrading from 2.1.0:
update `.env` (a fresh clone needs only `CONTROL_DATABASE_URL`, `FERNET_KEY`, `JWT_SECRET`), run `pip install -r requirements.txt` (new `qrcode`
dependency), run `alembic -c alembic_control.ini upgrade head`, and relink Telegram in the web UI. Nothing migrates existing archive databases automatically.

### Changed - relinking starts with the QR code and can be cancelled

- "Relink a different account" now opens the same QR-first step as a first-time link instead of the API id/hash form; the credentials form is still
  reachable as a fallback ("Use different credentials"). A **Cancel - keep the current link** button is shown on the way, and the current link stays
  untouched until a new one succeeds. Saving new API credentials is the one step that signs the account out (the server clears the saved session),
  so that form says so first.
- The "linked", relink and unlink texts now say that none of this ends the session in Telegram itself: it stays under Settings -> Devices until it is
  terminated there. Web shell cache v36.

### Fixed - backfill progress bar could not be read

- The bar's empty track used `--color-border`, which is identical to the fill colour in the dark theme and nearly so in the light one, so progress was invisible.
  New token `--color-track` (`#0f172a` dark, `#e7e5fe` light) plus a thin outline so the track also shows against the light page. Web shell cache v35.

### Added - warning about leftover Telegram devices

- The link step now says that every link (QR or code, first time or relink, same computer or not) adds a new entry under Telegram's Settings -> Devices,
  and that TeleVault cannot remove the old ones. TeleVault only stores the session; it never logs one out of Telegram. Ending sessions from inside
  the app is planned separately.

### Changed - QR code is the primary way to link Telegram

- On the Telegram setup page the link step now leads with the QR code (a filled "Link with a QR code" button and a one-line explanation);
  the phone number + login code form sits below an "or" divider with a plain "Send code" button. Nothing about the code flow changed.
  The QR is still shown only when the button is pressed, not automatically: starting one opens a Telegram connection on the server for up to
  5 minutes, which should be a deliberate act (and must not restart by itself after an expired or failed attempt).
- An error from either method now appears at the top of the step instead of between the form and its buttons.

### Fixed - "archive hasn't been set up yet" blamed the wrong step

- With Telegram already linked but no archive database yet, starting the archiver or a backfill (and opening Chats, Messages, Deleted, Stats or
  Health) said "Finish linking your Telegram account to start archiving", sending people back to a step they had completed. The message now says
  "Your archive database hasn't been created yet." (English and Ukrainian) and offers a **Create archive database** link to the setup page - inline
  on the tabs and in the alert dialog the archiver button and the backfill start show. Only this one error gets a link; transient or
  admin-only errors (`archive_unavailable`, `archive_misconfigured`) stay plain text.
- The API's English `message` for `archive_unattached` changed the same way (`reason` and the 409 status are unchanged, so clients keyed on those are not
  affected). The "Go to settings" string is gone from both languages (it had no other use).
- `lib/dialog.js`'s `showAlert()` takes an optional `link: { href, label }` for this.

### Fixed - the completion banner touched the Telegram card

- The green "all set" banner on the setup page had no bottom margin, so it sat flush against the "Connect your Telegram account" card. It now has the
  same 20 px gap the two cards have between them.

### Changed - health marks and the archiver button's dot

- A passing health-check row now carries a green **✓** badge (accessible name "Yes" / "Так") like the red **No** badge failing rows already had,
  instead of an empty gap that made the rows look broken.
- New design token `--color-ok` (green; contrast 5.4:1 light, 6.8:1 dark) used for those marks and for the archiver button: **running** is a filled
  green dot, **stopped** a hollow grey ring (they differ in shape as well as colour). Before, both were a filled grey-teal that was nearly the same
  colour in the dark theme.

### Fixed - tabs did not show new messages until the page was reloaded

- Chats, Messages, Deleted, Stats and Health each loaded once, on first open, and never again, so messages stored by the running archiver were
  invisible until a full reload (Health only changed when its Refresh button was pressed). Switching back to one of these tabs now re-fetches it
  quietly: the old content stays on screen (no "Loading..." flash), nothing is redrawn when the answer is identical (so rows expanded in Deleted stay open),
  and a failed request keeps what is shown instead of replacing it with an error. Filters, search text and the current page are kept.
  There is no timer; clicking the tab you are already on refreshes it too. New `lib/refresh.js`.
- Each load now ignores its response if a newer request has started since, so a slow older answer (an old search term, say) can no longer overwrite
  newer results - this race existed before and the quiet refresh would have made it easier to hit.
- Known gap, unchanged: the chat filter's list of chats is fetched once per page load, so a chat that first appears after that is missing from the
  filter dropdown until a reload.
- Web shell cache bumped to v34.

### Added - link Telegram with a QR code

- Settings -> Telegram setup has a way to link an account without a login code: "Link with a QR code" (now the primary method, see above). It matters because
  Telegram decides whether and how a code is delivered (for some accounts it never arrives). Scan the picture in Telegram on your phone
  (Settings -> Devices -> Link Desktop Device). Two-step verification is handled by the same password form as the code flow.
- New endpoints `POST /api/telegram/qr/start`, `POST /api/telegram/qr/poll`, `DELETE /api/telegram/qr`. The server waits for the scan in a background task
  (Telethon only notices a scan while a wait is running) and the page polls every 2 s; the picture refreshes itself as Telegram rotates the token (~30 s).
  An attempt lasts at most 5 minutes. Session saving is shared with the code flow (`_save_session_and_discard`).
- Privacy: the QR token is a login secret. It is rendered server-side to an SVG (no third-party QR script sees it), sent only to the account that asked,
  with `Cache-Control: no-store`, and never logged. The page warns to scan only codes generated on that page.
- New dependency `qrcode` (pure Python; SVG output needs no Pillow), pinned in `constraints.txt`. Run `pip install -r requirements.txt` after updating.
- Web shell cache bumped to v33.

### Added - input limits (breaking for registration: stricter usernames)

- New `utils/validation.py`: one place for every limit. Usernames are 3-32 characters of `A-Z a-z 0-9 . _ -`; passwords 8-128 characters;
  invite tokens, Telegram api_id / api_hash / phone / code / 2FA password, search text, date filters and the chat-id filter list are all capped.
  Violations are a 422, never a 500 (a password over 4096 characters used to crash registration and login with a 500).
- Format rules apply to **new** accounts only (web registration and `manage_admin.py create`). Login only caps lengths, so existing accounts
  with older names keep working. The HTML forms carry matching `maxlength` / `pattern` attributes.
- A 422 from any form now shows a generic localized "values are not valid" message instead of "Something went wrong".

### Fixed

- **Telegram credentials form always failed with 422:** the handler read the input fields after re-rendering the form (which empties them), so it sent
  empty strings. It now reads them first, like the phone and code forms already did.
- **Unknown `/api/` paths returned the HTML 404 page on Windows** instead of the JSON 404: Starlette passes `api\foo` there and the guard only compared `api/`.
- **Theme icon showed the sun after a hard reload in dark mode:** the icon was set before the button existed. It is now synced on `DOMContentLoaded`.
  (Service worker cache bumped to v30 so browsers pick up the changed files.)
- **Docker created a second, unused `televault` database.** The container now creates only `televault_control` (`POSTGRES_DB`), and the extra init script is gone.
  Existing volumes keep the old empty database; see RUNBOOK section 2 for how to drop it.
- **Chat renames were never recorded:** `upsert_chat` now updates a chat's name and @handle when they change (and never blanks them when a lookup fails).

### Changed - the code step says where Telegram put the login code

- `POST /api/telegram/link/send-code` now also returns `delivery` (`app`, `sms`, `call`, `email` or `other`; a coarse category only, nothing about the code).
  The code step shows a matching explanation instead of the generic "Telegram sent a code to <number>": for `app` it says the code is a message in the
  chat named "Telegram" inside an app where the account is logged in, and that it is not an SMS. Text in English and Ukrainian; service worker cache v32.

### Fixed - the API server never logged anything below WARNING

- `api/server.py` now calls `setup_logging()` at startup, like `main.py` and `backfill.py` always did. uvicorn configures only its own loggers, so every
  INFO line from `api.*`, `db.*` and `control_db.*` (including the send-code delivery line below) was silently dropped. `LOG_LEVEL` and `LOG_FILE` now apply
  to the API server too. Verified against a real uvicorn: no SQL statements or parameters appear at INFO.
- Archive provisioning (alembic run inside the API process) no longer replaces the root logger's handlers and level with `alembic.ini`'s
  (`WARNING` + its own handler); it passes `configure_logger=False`. The standalone `alembic` command still configures logging as before.

### Changed - health panel wording, localized username hint, login-code diagnostics

- The health panel marks a failed check with a red **No** badge and a passed check with nothing, instead of an identical-looking ✓ / ✗ pair
  (an ✗ next to "Telegram session found" read like "found" to someone who had never connected Telegram).
- The username format hint shown by the browser on a rejected registration now follows the app language (`data-i18n-title`); before, the browser's own
  half of the message was localized and ours was always English. Service worker cache bumped to v31.
- `POST /api/telegram/link/send-code` logs how Telegram chose to deliver the code (`delivery=SentCodeTypeApp` = an in-app message from the
  official "Telegram" chat, `...Sms`/`...Call` = phone network, `...SetUpEmailRequired` = Telegram wants an e-mail step this flow cannot do).
  The phone number and anything code-related are never logged. This is how to diagnose "the request succeeded but no code arrived".

### Added - dependency pinning and CI

- `constraints.txt`: exact tested versions of every dependency (install with `pip install -r requirements.txt -c constraints.txt`).
- `.github/workflows/ci.yml`: full suite + pyright on Linux with a PostgreSQL service, database-free unit tests on Windows.
- `pyrightconfig.json`: type-checks application code only (the tests pass fakes and deliberately wrong types).
- Every fix above has a test that fails without it.

### Added - automated test suite

- `tests/` with 621 tests (`pip install -r requirements-dev.txt && python -m pytest`), documented in `tests/README.md`.
  Covers auth and throttling, refresh-token rotation and reuse detection, the gate chain on every endpoint, tenant isolation
  between accounts, secret leakage (credentials, sessions, hashes and tokens in responses, logs and storage), admin and
  provisioning flows, the event handlers and the worker coordination files.
- The suite is hermetic: fresh secrets, a temporary `DATA_DIR`, uniquely named throwaway databases (the drop helper refuses
  any other name), and real Telegram connections / worker launches are blocked.
- `TESTING.md` rewritten as the manual checklist only; it still described a removed `promote` command and hand-inserted invites.

### Fixed - Alembic silenced application logging

- `alembic/env.py` and `alembic_control/env.py` called `fileConfig(...)` with its default `disable_existing_loggers=True`,
  so running a migration in-process (as archive provisioning does) disabled every logger created before it. Now passes
  `disable_existing_loggers=False`. Covered by a regression test.

### Changed - type checking

- Pyright reports 0 errors in the application code (was 33 across 12 files; the test files, which pass fakes and deliberately wrong types, are not type-clean). Telethon's loose annotations are bridged in the new
  `utils/telethon_compat.py`; behaviour is unchanged.

### Changed - first-run admin guard

- **The API server now refuses to start on an instance where nobody could ever become the admin:** no admin account exists
  *and* `TELEVAULT_BOOTSTRAP_ADMIN_TOKEN` is unset. Previously that combination started fine and then rejected every
  registration with no hint why. The error names both fixes (set the token, or run `scripts/manage_admin.py create`).
  The token is still not needed once an admin exists. If the control database can't be reached (or isn't migrated), the
  check is skipped with a warning instead of blocking startup.

### Changed - per-account workers (breaking: `.env` and command lines)

- **Telegram credentials no longer live in `.env`.** `TG_API_ID`, `TG_API_HASH`, `TG_PHONE`, `SESSION_NAME`,
  `DATABASE_URL` and `DB_PATH` are gone. A fresh clone now needs only `CONTROL_DATABASE_URL`, `FERNET_KEY`,
  `JWT_SECRET` (+ optionally `TELEVAULT_BOOTSTRAP_ADMIN_TOKEN`); `alembic -c alembic_control.ini upgrade head`
  works with exactly those. Every account links its own Telegram in the web UI, stored encrypted in the control DB.
  Previously `config.py` demanded the Telegram values at import time, so even `alembic` refused to run.
- **`main.py` and `backfill.py` are per-account workers:** `python main.py --user-id N` /
  `python backfill.py --user-id N`. They read that account's decrypted credentials + archive database from the control
  DB (`utils/account.py`), connect with a `StringSession` and **never prompt** - a revoked/invalid session exits with a
  clear message (a backfill also records an `error` run) instead of hanging on a login prompt. Only the id is passed on
  the command line, never the session.
- **Heartbeat and backfill-status files are per account** (`data/users/<id>/`, new `DATA_DIR` setting, `utils/worker_paths.py`),
  so several accounts can archive at once and every "is something running?" check (start, unlink, delete account) answers
  for the right account only.
- `/api/telethon/*` and `/api/backfill/*` act on the calling account; **starting** requires finished setup
  (`require_archiving_ready`: 409 `telegram_not_linked` / `archive_unattached`). `session_exists` on `/api/health` now
  reflects the account's own saved Telegram session.
- The API process has no "primary" archive: `db.init_server()` + `db.server_database_url()` derive each account's
  database from `CONTROL_DATABASE_URL`; the server also derives its CREATE/DROP DATABASE connection from it.
- The archive Alembic env no longer imports `config.py`; target a database explicitly:
  `alembic -x url=postgresql+psycopg://USER:PASS@HOST:5432/DBNAME upgrade head` (provisioning does this itself).
- `scripts/migrate_sqlite_to_postgres.py` takes `--sqlite-path` and `--target-db`.
- `scripts/toggle_archiver.ps1/.bat` take `-UserId` (not exercised in CI - Windows only).
- Subprocesses are launched with absolute script paths and `cwd` = repo root, so the API can be started from any directory.

### Removed

- The "instance owner" concept: `require_instance_owner`, `db.get_primary_database_name`, `HealthOut.is_instance_owner`,
  the `not_instance_owner` error and the "session not applicable" health text. Service worker cache bumped to `v29`.

### Fixed

- Invites created through the web UI were audited as `invite_created_via_script`; they are now `invite_created`
  (the script still logs the `_via_script` variant). Existing audit rows are not rewritten.

### Added

- **Multi-user authentication (backend)** - `POST /auth/register` (invite-token based),
  `/auth/login`, `/auth/refresh`, `/auth/logout`, `GET /auth/me`. Backed by a new, separate
  control database (`control_db/`, `alembic_control/` - see `control_db/schema.py` for why
  account data lives in its own database rather than alongside the per-user archive schema)
  - Refresh tokens rotate on every use and record *why* a token was revoked
    (`refresh_tokens.revoked_reason`: `rotated` / `logout` / `reuse_detected` / `account_locked`).
    Redeeming an already-rotated or already-reuse-flagged token revokes every other active
    session for that account (a legitimate client always moves on to its replacement, so seeing
    an old one again is a theft signal) - but an ordinary logout is recognized as exactly that,
    and does *not* trigger the same account-wide revocation
  - Login throttling is keyed per-account (5 failed attempts / 15 minutes blocks further attempts
    on that account specifically) rather than per-IP, so one person mistyping their password on a
    shared network/VPN can never lock anyone else's account out. A narrower IP-keyed fallback
    only applies to repeated guesses against usernames that don't exist at all, where there's no
    real account for it to affect
- `scripts/manage_admin.py` - `create`/`promote` subcommands to bootstrap or grant the first
  admin account outside the invite flow (which otherwise has no way to create user #1, since
  every invite must itself be created by an existing user)
- **Archive access is now gated to its owning account** - `require_owner` (`api/dependencies.py`)
  restricts `/api/chats`, `/messages`, `/deleted`, `/stats`, `/telethon/*`, and `/backfill/*` to
  the single account named by the new required `OWNER_USER_ID` setting. Deliberately NOT "any
  authenticated user" and NOT "any admin" - this archive is one person's private message
  history, and admin status (account management) is kept fully independent of archive access, so
  promoting a second admin (`manage_admin.py promote`) never grants them your messages. `/auth/*`
  and `/health` remain open, since they're what let an account prove who it is in the first
  place. `OWNER_USER_ID` has no default; the app refuses to start without it set correctly
  (see `.env.example`)
  - **Known gap this introduced, now closed (see login/register UI entry below):** the frontend
    initially had no login page or token storage, so Chats/Messages/Deleted/Stats/Backfill would
    have shown errors - `apiFetch()` (`web/js/lib/auth.js`) never attached the `Authorization`
    header `require_owner` needs
- Login/register UI (`web/login.html`, `web/register.html`, `web/js/views/{login,register}.js`) -
  closes the gap noted above: `web/js/lib/auth.js`'s `apiFetch()` now holds the access token in
  memory and attaches `Authorization: Bearer <token>` to every request, silently refreshing via
  the httpOnly refresh-token cookie first if none is held yet, and redirecting to `/login.html`
  only if that refresh itself fails
- Telegram/archive setup page (`web/telegram-setup.html`, `web/js/views/telegram-setup.js`) -
  standalone page (same pattern as `login.html`/`register.html`, not an in-SPA tab) driving the
  existing Telegram-linking flow (`POST /telegram/credentials` -> `/telegram/link/send-code` ->
  `/telegram/link/confirm`, including the 2FA password fork) and archive provisioning
  (`POST /archive/provision`), gated on the new `GET /telegram/status` endpoint below so a
  returning, already-linked account opens straight to its actual state instead of restarting the
  wizard from scratch. Shows a completion banner with a "Continue to Chats" link once both are done
  - The credentials step opens with a numbered walkthrough for getting an API ID/hash from
    my.telegram.org (links open in a new tab; Telegram's own labels such as "API development tools"
    are kept in English in every language, since that's what the person has to match on its page)
  - The archive card offers "Create archive database" only when the API reports `unattached`. Not
    for `unavailable` (a reference already exists, so `POST /archive/provision` would always 409)
    and not when the status couldn't be fetched at all. Its buttons sit in one row with any error
    shown beneath them, so an error no longer rearranges or crowds the buttons
  - `POST /auth/register` now redirects here instead of `/index.html` (`web/js/views/register.js`),
    since a brand-new account can't do anything useful until this is done. A CLI-created account
    (`manage_admin.py create`/`promote`) is unaffected - it never goes through `/auth/register` -
    and reaches the same page later via the Settings link below if it needs to
- Settings tab (`web/js/views/settings.js`) - kept deliberately lean: today it's a single card
  linking to the setup page above. This tab is where future account-settings features (change
  password, etc.) will land one at a time, without ever having to hold the Telegram wizard's state
  machine alongside them
- `GET /telegram/status` (`api/routes/telegram.py`) - read-only `{has_credentials, has_session}`
  summary backing the setup page above, added specifically so a UI could ask "how far did this
  account get?" without exposing the encrypted values themselves (see `TelegramStatusOut`'s own
  docstring)
- Wired the 11 Telegram-flow and 2 archive-provisioning error `reason` codes into
  `web/js/lib/errors.js` / `i18n/{en,uk}.js` - previously deferred until there was a UI to show
  them on; the setup page above is that UI
- **Unlink Telegram** - `DELETE /telegram/session` (`api/routes/telegram.py`,
  `control_db.queries.clear_telegram_session`) clears only the saved session, deliberately keeping
  `telegram_api_id`/`telegram_api_hash` and `archive_db_ref` untouched, so relinking skips the
  credentials step and no archived history is affected. Idempotent - calling it with nothing to
  unlink still succeeds. `web/js/views/telegram-setup.js`'s "Linked" step gained an "Unlink
  Telegram" button (confirmed via `window.confirm()`, same pattern as the archiver Stop button) next
  to the existing "Relink a different account" one
- **Admin badge next to the "TeleVault" wordmark** - a small "Admin" pill (`#admin-badge`, reusing
  the existing `.info-badge` style) on both `index.html`'s nav rail and `telegram-setup.html`'s
  header, shown for accounts whose access token carries `is_admin: true` (decoded client-side purely
  for this display - never a substitute for the server-side check every admin-only endpoint already
  does). Both wordmarks are now also links back to `/index.html`

### Fixed

- Health tab (`web/js/views/health.js`) showed a red "✗ Database readable" for an account whose
  archive simply isn't set up yet (`archive_status: "unattached"`), directly above a message saying
  exactly that. That state now gets a neutral "·" row ("Archive database not set up yet"), the same
  treatment the session row already used for "not applicable". `unavailable` (a ref exists but
  couldn't be reached) is a genuine failure and keeps the ✗
- **A misconfigured `archive_db_ref` (one that names a database that was never actually `CREATE
  DATABASE`'d) was indistinguishable from an ordinary, transient "Postgres is briefly unreachable"
  outage** - both surfaced as `archive_status: "unavailable"` and told the person to "try again
  shortly", which can never work for the former. `db.is_missing_database_error()`
  (`db/connection.py`) tells the two apart via the underlying Postgres SQLSTATE (`3D000`,
  invalid_catalog_name); `GET /api/health`, `get_archive_connection()`
  (`api/dependencies.py`), and the Health tab / setup page's archive card now surface a distinct
  `"misconfigured"` status with "contact your administrator immediately" wording instead
- `telegram-setup.html`'s header read as glued to its own intro paragraph - `.auth-card__subtitle`'s
  `-8px` top margin (tuned for the compact login/register card it was designed for) pulled the
  subtitle up almost onto the wordmark's own line-height. Scoped override
  (`.setup-page__header .auth-card__subtitle`) removes just that negative margin on this page
- `db/connection.py`'s new `is_missing_database_error()` referenced `OperationalError` in its own
  signature without importing it - would have raised `NameError` at import time and taken the whole
  app down on startup. Added the missing `sqlalchemy.exc.OperationalError` import
- The four archive-reading tabs (`chats.js`/`messages.js`/`deleted.js`/`stats.js`) tracked only the
  last *successful* page for their `televault:langchange` reactive re-render, silently doing nothing
  for an error state - so an error message (e.g. "archive not set up yet") stayed frozen in whatever
  language was active when it first appeared, only picking up a language change on the next real
  reload or tab re-entry (which re-fetches). All four now track a single tagged-union
  `lastRender` (`data` / `error` / `networkError`) and share one `redraw()` used by both the initial
  load and the langchange listener, so every state - not just the successful one - re-renders
  immediately on a language switch
- `web/sw.js`'s `CACHE_NAME` was never bumped across several commits that changed precached shell
  files (`errors.js`, `i18n/{en,uk}.js`, `health.js`, `app.js`, `base.css`) - the service worker's
  fetch handler is strict cache-first with no revalidation, and the browser only re-runs `install`
  (which is what actually re-fetches `SHELL_FILES`) when `sw.js` itself changes byte-for-byte, so
  those edits could sit silently stale through any number of ordinary reloads. Bumped to v19 (fixes
  the staleness) and added `login.html`/`register.html`/`telegram-setup.html` and their own JS,
  `lib/auth.js`, `lib/chat-filter.js`, and the new `lib/archive-error.js` below, all previously
  missing from `SHELL_FILES` entirely (never stale, just never precached)

### Added (continued)

- **License: PolyForm Noncommercial 1.0.0** (`LICENSE`, verbatim from the PolyForm project) plus `NOTICE` with the
  required copyright line; README gets a License section. Use, modification and sharing are allowed for
  noncommercial purposes; commercial use needs a separate agreement
- **Instance-specific legal pages:** `/tos` and `/privacy` now serve `instance/legal/<name>.html` when it exists,
  falling back to the tracked placeholder templates in `web/`. `instance/` is git-ignored, so an operator's real
  name/contact/jurisdiction never reach the public repo. A startup warning is logged while a template is being served

- **Terms of Service and Privacy Policy** pages at `/tos` and `/privacy` (`web/tos.html`, `web/privacy.html`;
  clean URLs served by explicit routes in `api/server.py`, since `StaticFiles` only maps real file names).
  Written against what the code actually stores and does (Argon2 password hashes, encrypted Telegram
  credentials/session, IP + user-agent in the security log, edit history, Google Fonts). Contain highlighted
  `[PLACEHOLDER]` fields the instance operator must fill in (name, contact email, jurisdiction, hosting)
- **Site footer** on every page: `TeleVault © 2026 | Private Beta | Terms of Service | Privacy Policy`
- **Mandatory consent checkbox on registration** ("I agree to the Terms of Service and acknowledge the Privacy
  Policy", both names link to the documents in a new tab). Enforced server-side (`accepted_terms`, 400
  otherwise) and recorded per account in new `users.terms_accepted_at` / `users.terms_version` columns
  (migration `b7d2e91f4a63`; `CURRENT_TERMS_VERSION` in `api/routes/auth.py` is the version stamp - bump it
  when the documents change materially). Existing accounts and shell-created admins have NULL = no recorded
  acceptance

- **Non-affiliation disclaimer** (EN/UK) on the sign-in and register cards, at the bottom of Settings, and
  at the top of the README

- **Custom 404 page** (`web/404.html`): unknown non-API URLs now get a themed, bilingual "This page wasn't
  archived" page with a link back to `/`, served with a real 404 status (Starlette's `StaticFiles` does this
  automatically once the file exists). `api/server.py`'s `_WebStaticFiles` keeps unknown `/api/...` paths on
  the plain JSON 404 that `apiFetch` and scripts expect. The page makes no API calls, so it works signed in,
  signed out, or with the API down
- **Copy button for new invite tokens** in the admin panel (Clipboard API, with a select-the-text fallback
  on plain HTTP / refused permission). Worth having because the token is shown exactly once

- **Admin panel: search, pagination, invite status and cleanup** - both lists get a client-side search box
  (users by name; invites by redeemer's name or `#id` - never by token, which the API deliberately never
  returns again) and the shared pager. Invites now show Active / Expired / Used, and unused ones (expired
  or still valid) can be deleted via `DELETE /admin/invites/{id}` (404 unknown, 409 already used -
  used invites stay as registration history). Deleting doubles as revoking a leaked token. There is
  intentionally no "revive expired invite"
- **In-app dialogs** (`web/js/lib/dialog.js`: `showAlert` / `showConfirm` / `showTypedConfirm`) replace every
  native `alert()` / `confirm()` / `prompt()`, so a browser's "stop showing dialogs" checkbox can no longer
  silently disable a destructive-action guard. The typed-username delete confirmation now explains a
  blank/mismatched entry inline instead of doing nothing

- **Single-admin model.** TeleVault now has exactly one admin account, enforced at the database level
  by a partial unique index (`ix_users_single_admin` on `users.is_admin WHERE is_admin = true` -
  `control_db/schema.py`, migration `e7e73e114fac`). The old `promote_user_to_admin()` query function
  and `scripts/manage_admin.py`'s `promote` subcommand are removed entirely - there is no "grant admin"
  path any more, by design
- **Bootstrap-admin-token registration** - solves the chicken-and-egg problem of the very first admin
  needing an invite that only an admin could have created. An operator sets
  `TELEVAULT_BOOTSTRAP_ADMIN_TOKEN` in `.env` (`config.py`); the first person to register through the
  ordinary `POST /auth/register` with that exact value (constant-time compared) becomes the admin
  automatically, indistinguishably from an ordinary registration from the caller's point of view. Works
  exactly once per instance - `control_db.queries.admin_exists()` gates it, and the underlying unique
  index makes a second admin impossible even under a race. `scripts/manage_admin.py`'s `create`
  subcommand remains as a shell-access fallback and now refuses if an admin already exists
- **Admin panel API** (`api/routes/admin.py`, all routes gated on the new `require_admin` dependency in
  `api/dependencies.py`): `GET /admin/users` (list every account), `POST /admin/users/{id}/lock` and
  `/unlock`, `DELETE /admin/users/{id}` (full account deletion, see below), `POST /admin/invites` and
  `GET /admin/invites` - bringing most of `scripts/manage_admin.py`'s capabilities into the API/UI.
  `create` (bootstrapping), `delete-admin`, and `set-archive` deliberately remain CLI-only
- **Full, irreversible account deletion** - `control_db.queries.delete_user_completely()` removes the
  `users` row itself (so the username becomes reusable), every refresh token (`ON DELETE CASCADE`), and
  nulls out (not deletes) any invite `used_by`/audit-log `user_id`/`actor_id` reference that pointed at
  the account (`ON DELETE SET NULL` - migration `e7e73e114fac`), keeping invite/audit history intact
  without it pointing at a row that no longer exists. `db/deprovisioning.py`'s new
  `drop_archive_database()` then drops the account's archive database entirely, mirroring
  `db/provisioning.py`'s create path. Reachable via `DELETE /admin/users/{id}` for ordinary accounts, or
  `scripts/manage_admin.py delete-admin` (never wired to HTTP) for the admin account itself
- **Safety check before Telegram unlink or account deletion**: `api/process_utils.py`'s new
  `running_process_reason()` refuses (409, reusing the existing `already_running`/`backfill_running`
  reasons) to unlink a Telegram session (`DELETE /telegram/session`) or delete an account
  (`DELETE /admin/users/{id}`, `scripts/manage_admin.py delete-admin`) while the live userbot or a
  backfill is running against this instance - pulling a session or dropping a database out from under
  either would corrupt or crash it
- **Self-fix links for recoverable errors.** New `web/js/lib/archive-error.js`, shared by
  `chats.js`/`messages.js`/`deleted.js`/`stats.js`, and `health.js`'s own archive message: an
  `archive_unattached` error now includes a "Go to settings" link to `telegram-setup.html`. Deliberately
  never shown for `archive_unavailable` (transient - nothing to click) or `archive_misconfigured`
  (admin-only - the database was never created; a settings link couldn't fix it)

- **Admin panel UI** (`web/js/views/admin.js`, new "Admin" nav tab in `index.html`, hidden for non-admins):
  wires `api/routes/admin.py` into the app - a Users card (lock/unlock, and delete with a
  type-the-username-to-confirm prompt, same posture as `scripts/manage_admin.py`'s own `delete-admin`) and
  an Invites card (create a token with a configurable expiry, shown once; a history list of past invites)
- **Current username shown under the "TeleVault" wordmark** on both `index.html` and `telegram-setup.html` -
  plain, muted text, deliberately not a link or button, so it's easy to tell which test account you're
  logged in as without it competing for attention. Fetched once via `GET /auth/me` and cached
  (`lib/auth.js`'s new `fetchCurrentUser()`) rather than added as a JWT claim, to avoid touching token
  issuance for a purely cosmetic reminder
- `.env.example` was missing `TELEVAULT_BOOTSTRAP_ADMIN_TOKEN` entirely - added, with the same
  `openssl rand` convention as `FERNET_KEY`/`JWT_SECRET`

### Changed (continued)

- **New colour palette** (light: lavender, dark: midnight + orange) in `variables.css`; every text pair passes
  WCAG AA. The `seal-bg` / `patina-bg` tints are now faint tints of their accents (they had been set equal to the
  panel colour, which would have erased the deleted/edited row highlighting), and links in the legal pages /
  registration checkbox are underlined, because the light-theme accent is almost as dark as body text
- **Self-hosted fonts** replace Google Fonts: Tektur (display), Sofia Sans (UI), IBM Plex Mono (mono), all SIL OFL
  1.1, subsetted to Latin + Cyrillic woff2 in `web/fonts/` with their license texts, declared in `css/fonts.css`
  and precached by the service worker. No page makes a third-party font request any more; the Privacy Policy no
  longer mentions Google Fonts or a hosting provider by name

- **Deleting an account now purges its security-log rows** (`auth_audit_log` rows with that `user_id`,
  which carry its IP address and user-agent) instead of just de-linking them; only a minimal, IP-less
  `user_deleted` record remains. Privacy Policy updated to match
- Footer credits the author: `TeleVault © 2026 gvneshv` (links to the GitHub profile)

- **API docs are now opt-in:** `/api/docs`, `/api/redoc` and `/api/openapi.json` are only served when
  `ENABLE_API_DOCS=true` is set in `.env` (default off - they publish a full map of the API). Add that line
  to your local `.env` to keep using Swagger UI while developing

### Fixed (continued)

- **Sign-in / registration errors are now localized.** `api/routes/auth.py` returned plain English strings, so
  "Incorrect username or password." etc. appeared in English in the Ukrainian UI. They now use the project's
  `{message, reason}` shape (`_auth_error()`), and `lib/errors.js` + `i18n/{en,uk}.js` translate the reason codes
- **Footer sits at the bottom of every tab** (column-flex `.app-main`; `telegram-setup` page likewise). The Admin
  tab's section was being appended after the footer, which put the footer above its content; it is now inserted before it
- Removed the in-app non-affiliation disclaimer (sign-in/register cards, Settings): the Terms of Service now carry it

- `db/queries.py`: `get_message()` and `get_deletion_record()` now return a plain `dict` (as annotated) instead of
  SQLAlchemy's `RowMapping`, which fixes the type-checker error

- Sign-in/registration no longer show "[object Object]" when the server rejects input with a structured
  validation error (HTTP 422); the page now falls back to a localized "please check your input" message

- A failed sign-in (401) now clears the password field and refocuses it; the username is kept. Not done for
  403 (locked) or 429 (rate limited), where the password was correct. Registration keeps all fields on
  errors about other fields (username taken, bad invite) and clears only the passwords when the server
  rejects the password itself (422). `lib/auth.js` now attaches the HTTP status to errors thrown by
  `login()` / `register()` so pages can tell these cases apart
- Small gap between the invite hours/Create row and the token result / search box in the admin panel

- The Admin tab was visible to non-admins: `.app-nav__link { display: flex }` overrides the `hidden`
  attribute. Added a global `[hidden] { display: none !important }` and, beyond that, the tab (button,
  section, and `views/admin.js` itself) is now created/loaded only for the admin account instead of shipped
  hidden in `index.html`
- Visual polish: `.info-badge` pills (Admin / Locked) vertically centered; invite hours field and Create
  button share one height; user metadata is " · "-separated

- Three pre-existing static-typing gaps in `api/routes/telegram.py` (not runtime bugs, but real strict-mode
  type-checker complaints): `encrypt_secret()`/`decrypt_secret()`'s generic `str | None -> str | None`
  signature was triggering `str | None` vs `str` mismatches at every call site in this file (the only
  caller of either function anywhere in the codebase) even though each call site already guarantees a
  non-`None` input - added explicit `assert ...is not None` at each site, which satisfies the type checker
  and doubles as a real guard (these are nullable columns; a silent `None` getting through would otherwise
  store `NULL` instead of failing loudly). Telethon's own type stubs separately mistype
  `TelegramClient.disconnect()` and `.session` as non-awaitable/`None` - narrow, commented
  `# type: ignore[...]` added at each of those four call sites instead, since that one's a stub gap, not
  ours to fix
- Migration `e7e73e114fac`'s `ix_users_single_admin` can fail with a `UniqueViolation` on an instance that
  has more than one `is_admin = true` row already (e.g. from testing `scripts/manage_admin.py create`
  before the single-admin model existed) - resolve by demoting every row but the one real admin
  (`UPDATE users SET is_admin = false WHERE id <> <id>;`) before re-running `alembic upgrade head`; this
  is a one-time manual data-cleanup step, not something the migration itself should paper over

### Phase 3 (Advanced Features) - finished 2026-11-18

Nothing is left in this phase: its last open item, the auto-read policy, was moved to "Planned - Last" at the end of this list.

Dropped (decided, do not re-add): the **chat allowlist** (the blocklist already covers "do not archive
this chat", and an allowlist would only be its mirror image) and the **`deletions_only` storage mode**
(Telegram's deletion event carries only message ids, never the text, so a deleted message can be
recovered only if it was stored BEFORE the deletion, and any message, even one years old, can be
deleted later: "store only what will be deleted" cannot be known in advance. What it was meant to
save is what the TTL / retention policy does, openly - now built) and **"delete for everyone after deleting for
me"** (the owner's conclusion, not verified: Telegram checks the caller's own history first, so
`revoke=true` on an id already deleted for oneself does nothing; the update carries no revoke flag
either, so TeleVault also cannot tell "deleted for me" from "deleted for everyone").

### Planned - Phase 4 (Infrastructure & Expansion) - started 2026-11-18

- **Media archiving with disk management** (design agreed, 2026-11-18). Built in this order:
  1. Schema: a media record per message (kind, size, file path, status) and media-only messages getting a row (today they leave no trace).
  2. Live download of new media, through a background queue with gentle pacing so a large file never delays live archiving.
  3. Backfill of media, under the **global backfill cooldown** below.
  4. Media files removed together with their messages (retention, per-chat delete, "delete all stored data").
  5. Web UI: view media (en/uk strings, cache bump).
  - **Stored:** photos, videos (including round videos), voice messages, audio, documents. **Not stored:** GIFs, stickers, animated emoji (a "store GIFs" setting may come later, off by default); view-once and timed media stay excluded by the self-destruct rule.
  - **Limits:** a per-file size cap (default 50 MB, configurable) and a per-account disk limit. A file that is over a limit is NOT saved, its message text still is, and the message says WHY (`file too large` / `disk limit reached`) instead of silently having no file. Nothing already stored is deleted automatically.
  - **Global backfill cooldown:** one backfill per cooldown period (default 24 h, configurable up to several days) for ALL backfills, text and media. A run paused by a Telegram flood wait and resumed counts as ONE run.
  - **Encryption at rest** (decided 2026-11-19): no per-row or per-file encryption in the application. Reasons: the archive search is a PostgreSQL trigram index directly on `messages.text`, so encrypting that column would break search; and Fernet encrypts one whole file in memory at a time. Instead the protection is at the storage level: the volume that holds the PostgreSQL data and `data/` (media) is encrypted (LUKS/BitLocker or an encrypted cloud volume), and database backups are encrypted before they leave the machine. This covers a stolen or copied disk and a leaked backup; it does NOT cover a compromised running server or SQL access to the live database (the key is then available to the attacker). The Telegram credentials stay Fernet-encrypted in the application (a leaked control database must not hand out live logins). To do: describe this in RUNBOOK.md and in the privacy policy.
  - **Disk usage in Settings** (next to "delete data"): a bar with used / available space for media; later an expandable per-chat list with its own bars. Whether to also count text is open.
  - **Policy and terms update** once the limits exist: describe every limit and why, and that abusing the app can get the user's API id restricted by Telegram.
- Orphan cleanup scheduler: reconcile DB records vs files on disk
- Notifications: Web Push via service worker (requires HTTPS, so after deployment)
- Read receipts in GROUPS: deliberately not planned (owner's decision: flood limits and legal exposure). Private chats are done; see "Added - read receipts".
- ~~Reactions tracking (`message_reactions` snapshot table)~~ - dropped by the owner.
- **Parked** (owner's decision, 2026-12-08): deleting only part of a chat's data (text only / media only) and per-chat file rules. Deleting a whole chat already exists; text is tiny, so the real gain would be freeing disk space (media); and removing text collides with the rule that the fact of an edit is kept even when the words are not. If it comes back, media only comes first: delete the files, keep the row with a "file removed" label.

### Ideas (not scheduled)

- **Fun statistics about auto-read** (owner, 2026-12-10): for example how many chats and messages were marked as read automatically (a counter per chat and in total, maybe "time saved"). Needs a small table or counters written by `handlers/on_auto_read.py` after each successful read (the unread count is available from the chat-list request the sweep already makes), and a tile or a line on the Stats view. Privacy: counts only, never text.

### Planned - Last (owner's decision 2026-11-16; reordered 2026-12-08)

**Order of the rest of the work (owner, 2026-12-08):** the chat-view file-type filter (done), then the auto-read policy below (done), then a test of the whole app with another real Telegram account on web, phone and TV, and only then deployment (and Web Push, which needs HTTPS).

**BUILT 2026-12-10 (see "Unreleased"): channels, groups and supergroups, private chats excluded. The notes below are the original design, kept for the reasoning; open problem (1) was solved by reusing the archiver's published chat list (`dialog_catalog.py`).**

- **Auto-read policy: mark chosen CHANNELS (and possibly GROUPS) as read automatically.** Wanted for one public news group the owner rarely needs but does not want to leave; the goal is zero unread without opening it. Moved to the very end because it is the first feature that **acts on the real Telegram account** (everything else only listens), and it needs its own disclosure UI and a chat picker (below).
  - **Decided:** private chats and secret chats are excluded (a read in a private chat sends the other person a receipt; secret chats: Telethon, I believe, cannot read them at all - not verified); **channels are in scope** (owner, 2026-11-18: build it for channels, or for groups and channels - which of the two is settled when the feature is designed); acts only for chats the owner chose, in their own instance (nobody, admins included, can act for another user); the Settings card carries a clear notice that the feature acts on their Telegram account like they would, **shown every time the card is opened** (not once; it is rarely visited, so repeating it costs nothing), plus a confirmation when a chat is added. Trigger: when a new message arrives in the chat, **coalesced** (at most one read acknowledgement per short interval, e.g. every 30-60 s, never one per message - Telegram's flood limits); a fixed schedule/interval can come later as a second mode.
  - **Telegram terms (read 2026-11-16, core.telegram.org/api/terms, section 1.4):** forbids actions on the user's behalf without their knowledge and consent, and tampering with read statuses ("ghost mode"). A read the owner configured and can see hides nothing; this is my reading, not legal advice, and the owner decides. The same section also forbids stopping self-destructing content from disappearing - **handled 2026-11-17:** messages that carry an auto-delete timer or view-once media are no longer archived (see "Changed - Telegram rules, gentler backfill..."). The owner has also re-read the terms (2026-11-16) and concludes TeleVault does not do anything they describe; that is the owner's reading, not legal advice.
  - **Works with blocked chats, without touching the existing logic (verified in the code, not yet built):** the blocklist is checked INSIDE the archiving handlers (`handlers/ingest_filter.py` called by `on_message.py` / `on_edit.py`), and Telethon delivers `NewMessage` to every registered handler, blocked chat or not. So a separate handler (new `handlers/on_auto_read.py`, own table of chosen chat ids) can react to new messages in a chat that is blocked and store NOTHING about them - which is what the owner wants (no disk use). Existing handlers stay as they are.
  - **Open problems:** (1) the chat picker today lists archived chats (`GET /api/chats/options`); a chat that was never archived appears neither there nor in the blocklist, so the picker needs another source (e.g. the archiver writing its dialog list, or entering a chat from a blocked/archived one) - to be designed. (2) ~~A public news group is often a **channel**, so "groups only" would exclude it~~ - settled 2026-11-18: channels are in scope (see **Decided**). (3) The unread bar and badges mirror Telegram, so they clear by themselves for these chats (intended). (4) A chat that is blocked has no row in `chats`, so the effective read position is simply Telegram's own.

---

## [2.1.0] - 2026-09-13

### Summary

Reliability fixes for the Postgres migration shipped in [2.0.0] - several
of which only surfaced under real usage after that release (a stopped
Docker container, a deleted `data/` directory, Postgres disappearing
mid-run) - plus two new features: a chat filter for the Messages and
Deleted views, and pagination for the Backfill history table.

### Added

- Chat filter dropdown (Messages, Deleted views) - checkbox multi-select
  across every archived chat, with a pinned "All chats" default, in-panel
  search, and a per-view persisted selection (`localStorage` - Messages
  and Deleted deliberately keep independent selections). Backed by a new
  `GET /api/chats/options` endpoint (unpaginated `{chat_id, name}` list)
  and a repeatable `chat_ids` query param on `/api/messages` and
  `/api/deleted`
- Pagination for the Backfill history table - `GET /api/backfill/history`
  now takes `page`/`per_page` (default 20) and returns the same
  `PaginatedResponse` envelope every other list endpoint uses, replacing
  an unpaginated `LIMIT 50`
- `db/connection.py`'s `check_connection()` - lets `main.py`/`backfill.py`
  verify Postgres is actually reachable immediately at startup, instead of
  only discovering it's not on the first real query

### Fixed

- **Heartbeat file crash on shutdown, and a resulting false "not running"
  status** - nothing ensured `data/` existed before writing into it; this
  was previously an implicit side effect of SQLite living there, and broke
  once storage moved to Postgres and that directory was later deleted. The
  very first heartbeat write then failed with `FileNotFoundError`, an
  exception that only surfaced on shutdown (when it was finally awaited),
  while the heartbeat file itself was never actually written - so the web
  UI never showed the archiver as running, and the single-instance guard
  (which reads that same file) let a second `main.py` start and corrupt
  Telethon's own session file. Fixed by ensuring `data/` exists before
  every heartbeat/status write (`main.py`, `utils/atomic_write.py`)
- **`main.py`/`backfill.py` reporting healthy with no reachable
  Postgres** - `init_db()` only builds the SQLAlchemy `Engine`, it never
  opens a connection, so a stopped Docker container went unnoticed until
  the first real query hung. Both now call `check_connection()` right
  after `init_db()` and exit with a clear message if it fails
- **Multi-minute hang, then a forced double Ctrl-C, when Postgres
  disappeared mid-run** - the `connect_timeout` added alongside
  `check_connection()` only bounds establishing a *new* connection; an
  already-open one that goes dead without a clean FIN/RST fell back to the
  OS's own TCP retransmission timeout (on the order of minutes). Added TCP
  keepalives (`keepalives_idle`/`interval`/`count`) so a dead connection is
  noticed in roughly 14 seconds instead
- **DB-connectivity failures logged as a full connection-pool traceback**
  in `handlers/on_message.py`, `on_edit.py`, `on_delete.py` - now caught
  specifically as `sqlalchemy.exc.OperationalError` and logged as one
  readable line; genuinely unexpected errors still get the full traceback.
  `on_delete.py`'s `_persist_deletions()` additionally had no exception
  handling at all around its DB connection, so a failure there escaped to
  Telethon's own generic handler instead of TeleVault's own logging - now
  caught the same way

### Changed

- Active nav-tab styling (Chats/Messages/Deleted/Stats/Health) - replaced
  the plain inset left-border accent with a glowing ring
  (`--color-focus-glow`, a new per-theme CSS variable), in both light and
  dark themes
- **Breaking (internal API):** `/api/messages` and `/api/deleted` no
  longer accept the singular `chat_id` query param - replaced by a
  repeatable `chat_ids`, matching the new chat-filter dropdown. Not
  externally versioned (single-user, self-hosted), but noted here since
  it's a genuine parameter removal, not an addition

---

### Summary

Full migration of the storage layer from SQLite to PostgreSQL (SQLAlchemy
Core + Alembic + psycopg v3). A major-version bump rather than a minor one:
this is not a drop-in upgrade - existing installs need Postgres running
(Docker Compose provided), `alembic upgrade head` run once, and, for anyone
with an existing SQLite archive, a one-time data migration script. The
application's own behavior (archiving, search, the web UI) is functionally
unchanged; what changed is entirely underneath it. See README's updated
setup steps 2–4.

### Added

- `alembic/` - Alembic initialized, pointed at `db/schema.py`'s metadata and
  `config.py`'s `DATABASE_URL` (not duplicated into `alembic.ini`)
- `alembic/versions/..._baseline_schema.py` - baseline migration: all 7
  tables and 9 indexes (autogenerated from `db/schema.py`), plus
  hand-written `CREATE EXTENSION pg_trgm` and 6 PL/pgSQL trigger functions
  maintaining `chats`' denormalized counters (`message_count`,
  `deleted_count`, `edited_count`, `first_message_at`, `last_message_at`,
  `last_message_preview`) - ported from the old SQLite migration 005's
  triggers. Two genuine (not just syntactic) translation issues: SQLite's
  2-argument `MIN`/`MAX` scalar functions have no Postgres equivalent
  (Postgres's are aggregate-only) - replaced with `LEAST`/`GREATEST`; and
  `is_edited`/`is_deleted` are native `BOOLEAN` now, so counter arithmetic
  needs an explicit `::int` cast. Verified end-to-end against a live
  Postgres instance (upgrade, trigger behavior under real writes,
  downgrade, re-upgrade).
- `scripts/migrate_sqlite_to_postgres.py` - one-time data migration for
  existing SQLite archives. Per-chat atomic transactions make it safely
  resumable after any interruption - verified with a real simulated
  mid-chat crash (confirmed zero partial rows persist, and a re-run cleanly
  completes only the interrupted chat). Handles two distinct datetime
  string formats present in the same source database, verified against the
  actual pre-migration code rather than assumed. `--dry-run` and `--verify`
  modes; built-in post-migration row-count verification across all 7 tables.
- `docker-compose.yml`, `docker/init/01-extensions.sql` - local dev Postgres
  16 instance with `pg_trgm` enabled on first start
- `db/connection.py`'s `get_readonly_connection()` - read-only session
  enforcement via `SET default_transaction_read_only`, replacing SQLite's
  `file:...?mode=ro` URI trick

### Changed

- `db/schema.py` - rewritten from raw SQLite DDL strings to SQLAlchemy Core
  `Table` objects. `BigInteger` for every Telegram ID column (SQLite's
  `INTEGER` was already 64-bit, silently hiding the fact that Postgres's
  plain `integer` is only 32-bit), `TIMESTAMPTZ` replacing TEXT-stored ISO
  datetimes, native `BOOLEAN` replacing `INTEGER` 0/1, and a single
  `pg_trgm` GIN index directly on `messages.text` replacing the FTS5
  virtual table + 3 sync triggers
- `db/connection.py` - single global `sqlite3.Connection` replaced with a
  SQLAlchemy `Engine` + connection pool (psycopg v3). `get_connection()` is
  now "checkout, use, close" rather than "the one connection held open for
  the app's lifetime" - a real contract change, not just an implementation
  swap; verified against live Postgres, including a rollback-ordering bug
  caught in testing (a rejected write on a read-only connection left it in
  an aborted-transaction state that had to be explicitly cleared before
  returning it to the pool)
- `db/queries.py`, `db/read_queries.py` - ported to SQLAlchemy Core.
  `INSERT OR IGNORE` → `ON CONFLICT DO NOTHING`, `cursor.lastrowid` →
  `RETURNING id`, `UPDATE OR IGNORE` (no Postgres equivalent) → a
  `NOT EXISTS`-guarded bulk `UPDATE` in `merge_chat()`. FTS5 `MATCH` search
  replaced with `ILIKE` + `pg_trgm` - verified wildcard-escaping actually
  works (a bare `%` or `_` search matches only literal characters, not
  every row) rather than assumed
- `handlers/on_message.py`, `on_delete.py`, `on_edit.py` - DB writes now run
  via `asyncio.to_thread()` rather than inline: a Postgres round-trip would
  otherwise block Telethon's entire event loop for its duration, unlike
  SQLite's negligible local file I/O. Verified DB work genuinely runs off
  the event-loop thread, not just wrapped
- `api/dependencies.py` - `get_db()` now yields from
  `get_readonly_connection()` instead of opening a raw `sqlite3` connection
  in `ro` URI mode
- `main.py`, `backfill.py` - `init_db()` now takes a `DATABASE_URL`, not a
  file path; schema application is `alembic upgrade head` (a deploy step),
  not a function called at every startup
- `api/routes/backfill.py` - cancel endpoint's write path fixed: it was
  opening a raw `sqlite3` connection directly in a route file, which would
  have broken outright with SQLite gone, and was also a genuine write that
  can't go through `get_db()`'s now-read-only connection

### Fixed

- `handlers/on_delete.py`'s no-`chat_id` fallback path
  (`_flag_deleted_without_chat`) had its own untouched raw SQL using SQLite
  `?` placeholders and `is_deleted = 0` - would have errored immediately
  against Postgres's native `BOOLEAN` column type the first time a
  private-chat deletion arrived with no `chat_id`
- `handlers/on_edit.py` - sender-upsert guard condition was inverted
  (`is None` instead of `is not None`), passing `None` into a non-optional
  parameter. Pre-existing bug, unrelated to this migration; found and fixed
  while already touching this file
- 5 route files (`deleted.py`, `messages.py`, `stats.py`, `chats.py`,
  `health.py`) had stale `sqlite3.Connection` type hints left over from
  before `api/dependencies.py`'s return type changed - cosmetic only (these
  routes never touch `sqlite3` directly; `db/read_queries.py` handles their
  actual queries), corrected for accuracy

### Schema (Postgres baseline)

```
chats             (chat_id PK, name, username, chat_type, first_seen,
                   message_count, deleted_count, edited_count,
                   first_message_at, last_message_at, last_message_preview)
senders           (sender_id PK, username, first_name, last_name, first_seen)
messages          (id PK IDENTITY, tg_message_id, chat_id FK, sender_id FK,
                   text, date, is_edited BOOLEAN, edited_at,
                   is_deleted BOOLEAN, deleted_at, archived_at)
                  UNIQUE INDEX on (tg_message_id, chat_id)
                  GIN index (pg_trgm) on text
message_edits     (id PK IDENTITY, message_id FK, old_text, new_text, edited_at)
message_deletions (id PK IDENTITY, message_id FK, text_snapshot, deleted_at,
                   deleted_by_inference, inference_confidence)
chat_migrations   (old_chat_id PK, new_chat_id, migrated_at)
backfill_runs     (id PK IDENTITY, started_at, finished_at, status,
                   chat_selector, chats_total, chats_done,
                   messages_stored, messages_skipped, error_message)
```

### Technical decisions

- SQLAlchemy Core (not the ORM) + psycopg v3 + Alembic
- `asyncio.to_thread()` wraps only the 3 live-handler DB call sites - not a
  move to full async, since API routes are sync (`def`) and don't need
  converting
- `pg_trgm` chosen for full-text search over native Postgres `tsvector`,
  which can't do mid-word/substring/Cyrillic matching
- Denormalized `chats` counters maintained via Postgres triggers (ported
  from the equivalent SQLite ones), not recomputed in application code
- Existing SQLite archives are migrated via a dedicated one-time script
  with its own atomicity/resumability guarantees, not folded into
  `db/queries.py`'s normal write path
- `is_edited`/`is_deleted` moved from `INTEGER` 0/1 to native `BOOLEAN` -
  decided over keeping 0/1 for parity, since psycopg maps `BOOLEAN` straight
  to Python `True`/`False`

---

## [1.2.0] - 2026-09-07

Last release on the SQLite-based storage layer - the PostgreSQL migration
begins from here (see "Planned - Phase 4" above).

### Fixed

- Backfill progress bar sometimes failing to appear when starting a run,
  requiring a manual tab switch to recover. Caused by an `awaitingStart`
  guard (added to protect against a stale-terminal-state race) being reset
  on the very first post-start poll, which almost always still reads
  `"idle"` before the new subprocess has written anything.
- `main.py` and `backfill.py`, when launched directly from a terminal,
  bypassed the mutual-exclusion checks that only fired when started through
  the API/web UI - allowing two live Telethon sessions, or a session and an
  in-progress backfill, to run concurrently. Most likely cause of a spurious
  2FA re-prompt seen in practice. Both entry points now guard themselves
  directly, via a new shared `is_archiver_running()` / `is_backfill_running()`
  pair in `api/process_utils.py`.
- `utils/__inti__.py` typo corrected to `utils/__init__.py`. The package init
  was never actually being loaded (the app only worked because Python 3.3+
  namespace packages don't require one) - its intended
  `from utils import setup_logging` re-export was dead code.

### Added

- `scripts/toggle_archiver.ps1` / `.bat` - a double-click Windows shortcut
  that starts or stops the live archiver directly (reads/writes the same
  heartbeat file `main.py` itself uses; no API server required).

---

## [1.1.0] - 2026-07-09

### Summary

Phase 2 complete: a read-only REST API and a full vanilla-JS/HTML/CSS PWA
web UI, covering all five planned views (Chats, Messages, Deleted, Stats,
Health). Backward-compatible with Phase 1 - the userbot process is
unchanged; the API server is a separate process that only reads the
shared SQLite file.

### Added - Archiving (`handlers/`)

- Call service messages now stored with humanized text labels (e.g.
  `[Missed call]`, `[Voice call · N min]`) instead of `NULL`

### Added - API (`api/` package)

- FastAPI + Uvicorn REST API, mounted under `/api`, with the static web UI
  served from `/` by the same process (`api/server.py`)
- Read-only DB access via `api/dependencies.py`'s `get_db()` - opens SQLite
  in `mode=ro` URI mode so the driver hard-errors on any accidental write,
  since the userbot and API share one file
- Routes: `GET /api/chats`, `/api/chats/{id}`, `/api/chats/{id}/messages`,
  `/api/messages`, `/api/messages/{id}`, `/api/deleted`, `/api/stats`,
  `/api/health`
- `db/read_queries.py` - read-only query layer backing all routes above;
  returns plain dicts, no ORM
- Pydantic v2 response schemas (`api/schemas/`): `ChatOut`, `ChatSummary`,
  `MessageOut`, `MessageDetail`, `SenderOut`, `EditOut`, `DeletionOut`,
  `StatsOut`, `ChatStatRow`, `PaginatedResponse`, `HealthOut`
- `LOWER_UNICODE()` custom SQL function registered per-connection - SQLite's
  built-in `LOWER()` only folds ASCII case, so this was needed for
  case-insensitive search across non-Latin scripts (e.g. Cyrillic)

### Added - Web UI (`web/` package)

- App shell: nav-rail + content-pane layout, "archive paper" (light) /
  "vault steel" (dark) themes via CSS custom properties, EN/UK i18n
  persisted to `localStorage`, PWA manifest + service worker (deliberately
  excludes `/api/*` from the cache - this is private data, and stale cached
  results would be actively misleading, not just stale)
- **Chats** view: paginated list with per-chat message/deleted counts and a
  last-message preview
- **Messages** view: global feed with text search (debounced) and an
  edited-only filter; search matches highlighted inline via `<mark>`
- **Deleted** view: paginated feed of deleted messages with the same search;
  each row expands (lazy-fetched, cached) to show the deletion record
- **Stats** view: global totals as stat cards (with client-computed
  deleted/edited percentages) plus a per-chat breakdown table
- **Health** view: liveness checklist (DB readable, session exists, message
  count) with manual refresh - no polling
- Shared `web/js/lib/`: `dom.js` (`escapeHtml`, `highlightMatches`),
  `pagination.js` (render + wire-up) - extracted once a second view needed
  identical logic, rather than duplicated per view
- The "wax-seal" `seal-badge` signature element, reused for deleted-message
  counts

### Added - Deletion actor inference (channel-only)

- `deleted_by_inference` now actually computes something: `'channel_admin'`
  for messages deleted from a broadcast channel, since regular subscribers
  cannot delete channel posts - only admins can, making this a structural
  fact rather than a guess
- Deliberately **not** implemented for private/group/supergroup chats -
  Telegram allows any party to delete a message for everyone with no time
  limit and no record of who did it, so a sender_id/timing guess there
  would be closer to a coin flip than a signal. This was the original
  Phase 1 plan (see migration 001); reviewed and dropped during Phase 2 in
  favor of leaving those permanently `'unknown'`
- New migration `db/migrations/002_channel_admin_only_inference.py` -
  rebuilds `message_deletions`' CHECK constraint from
  `('self', 'other', 'unknown')` (never actually used - see Fixed below) to
  `('channel_admin', 'unknown')`

### Fixed

- **`chat`/`sender` always null in `/api/messages`, `/api/deleted`, and
  `/api/messages/{id}`** - the SQL correctly joined `senders`/`chats`, but
  nothing reshaped the flat, prefixed columns (`sender_id`, `chat_name`...)
  into the nested objects `MessageOut` expects, so Pydantic silently
  defaulted both to `null` on every row. Added `_shape_message_row()` in
  `db/read_queries.py`; `get_message_detail()` also gained a `chats` join
  it was missing entirely. Verified against a live SQLite DB, not just
  parse-checked
- **Docstrings describing deletion-actor inference as implemented when it
  wasn't** - migration 001's and `DeletionOut`'s docstrings both described
  a "best-effort guess based on sender_id and timing" that, on inspection,
  no code anywhere actually computed; every row got `'unknown'` purely from
  the column default. Corrected to describe the actual (and, since this
  release, final) channel-only design
- **Page-breaking `const` redeclaration** between `messages.js` and
  `deleted.js` (both declared an unprefixed `SEARCH_DEBOUNCE_MS`) - none of
  `web/js/*.js` use ES modules, so top-level `const`/`let` share one global
  lexical scope across every `<script>`-loaded file; the second file to
  load threw a `SyntaxError` at parse time, breaking the entire page.
  Renamed to per-view-prefixed constants; see Phase 3's planned ES-module
  migration above for the structural fix
- Favicon 404 - file was placed at the project root, which `uvicorn` never
  serves (only `web/` is mounted); moved to `web/favicon.ico`, added an
  explicit `<link rel="icon">` tag
- `seal-badge`'s signature tilt (`rotate(-1.5deg)`) misaligning rows in the
  Chats view - a fixed rotation angle displaces wider boxes higher than
  narrower ones, and badge width varies with the deleted-count text.
  Scoped `transform: none` override for that context only; the tilt is
  unchanged everywhere it's used in isolation
- Chats-view labels (deleted count, chat type, pagination) not re-translating
  on a language switch - they're built dynamically from fetched data, not
  marked `data-i18n`, so `applyTranslations()` had no way to reach them.
  `i18n.js` now dispatches a `televault:langchange` event after switching;
  views listen and re-render their cached data

### Changed

- `.chat-type-badge` renamed to `.info-badge` - needed as a generic neutral
  pill by a third, unrelated use (deletion actor-inference labels), not
  just chat type
- `.chat-pagination*` CSS classes and `chats.pageOf`/`prev`/`next`/`type.*`
  i18n keys renamed to `common.*` / `.pagination*` once the Messages view
  needed the identical logic

### Schema

```
message_deletions (id PK, message_id FK, text_snapshot, deleted_at,
                    deleted_by_inference, inference_confidence)
    deleted_by_inference CHECK IN ('channel_admin', 'unknown')  -- was
    ('self', 'other', 'unknown') in migration 001, never populated with
    those values; see migration 002
```

### Known Telegram protocol behaviours (documented)

- `updateDeleteChannelMessages` (the event type that carries a `chat_id`)
  fires for **both channels and supergroups**, not channels exclusively -
  important because they have different deletion permissions (channels:
  admins only; supergroups: members can typically delete their own
  messages). The channel-only actor inference above checks `chat_type`
  explicitly rather than assuming from which event type fired

---

## [1.0.0] - 2026-05-30

### Summary

Phase 1 complete. Real-time text message archiving across all chat types.
Deleted messages are flagged and preserved. Edit history is tracked.
Stable enough for always-on deployment.

### Added

- `main.py` - async entry point; graceful shutdown on Ctrl-C (all platforms) and SIGTERM (Unix)
- `config.py` - frozen `Settings` dataclass loaded from `.env` via `python-dotenv`
- `db/connection.py` - SQLite connection with WAL mode, FK enforcement, and ISO 8601 datetime adapter
- `db/schema.py` - DDL for `chats`, `senders`, `messages`, `message_edits`, `message_deletions` tables; applied on every startup
- `db/queries.py` - all read/write operations with explicit `commit` / `rollback` (no context-manager transactions)
- `db/__init__.py` - package interface re-exporting `init_db`, `get_connection`, `close_db`, `apply_schema`
- `handlers/on_message.py` - `NewMessage` handler; upserts chat and sender rows defensively before inserting the message
- `handlers/on_delete.py` - `MessageDeleted` handler; falls back to `tg_message_id`-only lookup for private/group chats where `chat_id` is absent
- `handlers/on_edit.py` - `MessageEdited` handler; skips recording when `old_text == new_text` (Telegram fires edits for non-text changes)
- `handlers/helpers.py` - shared utilities: `get_chat_type()`, `get_sender_fields()`
- `utils/logging_setup.py` - console + rotating file handler (5 MB × 3 backups); Telethon pinned to WARNING
- `.env.example` - documented environment variable template
- `.gitattributes` - enforces LF line endings on Windows checkouts
- `requirements.txt` - pinned dependencies: `telethon`, `python-dotenv`
- `README.md` - setup guide, smoke test instructions, project structure, Telegram ToS note

### Schema (v3)

```
chats          (chat_id PK, name, username, chat_type, first_seen)
senders        (sender_id PK, username, first_name, last_name, first_seen)
messages       (id PK, tg_message_id, chat_id FK, sender_id FK, text,
                date, is_edited, edited_at, is_deleted, deleted_at, archived_at)
               UNIQUE INDEX on (tg_message_id, chat_id)
message_edits  (id PK, message_id FK, old_text, new_text, edited_at)
message_deletions (id PK, message_id FK, text_snapshot, deleted_at)
```

### Known Telegram protocol behaviours (documented)

- `MessageDeleted` carries no `chat_id` in private/group chats - fallback searches by `tg_message_id` alone
- Scheduled/auto-posted messages bypass `NewMessage`; arrive only as edit events - handled by defensive upsert
- Anonymous admin posts use the group's own (negative) ID as `sender_id` - stored as-is
- `MessageEdited` fires for link preview attachment, keyboard updates, view count increments - skipped when text is unchanged

### Technical decisions

- All datetimes stored as local-timezone ISO 8601 strings without milliseconds
- `detect_types` removed from SQLite connection - converter does not fire reliably in Python 3.14 module context
- `with conn:` (context manager) replaced with explicit `commit` / `rollback` - Python 3.12+ changed context manager semantics, breaking FK visibility across sequential writes
- Each DDL statement committed individually to avoid FK constraint failures under WAL snapshot isolation
- `upsert_chat` / `upsert_sender` accept `commit=False` to allow grouping all inserts into one transaction
- `loop.add_signal_handler(SIGTERM)` wrapped in `try/except NotImplementedError` for Windows compatibility

---

[Unreleased]: https://github.com/gvneshv/TeleVault/compare/v3.2.0...HEAD
[3.2.0]: https://github.com/gvneshv/TeleVault/compare/v3.1.0...v3.2.0
[3.1.0]: https://github.com/gvneshv/TeleVault/compare/v3.0.0...v3.1.0
[3.0.0]: https://github.com/gvneshv/TeleVault/compare/v2.1.0...v3.0.0
[2.1.0]: https://github.com/gvneshv/TeleVault/compare/v2.0.0...v2.1.0
[2.0.0]: https://github.com/gvneshv/TeleVault/compare/v1.2.0...v2.0.0
[1.2.0]: https://github.com/gvneshv/TeleVault/compare/v1.1.0...v1.2.0
[1.1.0]: https://github.com/gvneshv/TeleVault/compare/v1.0.0...v1.1.0
[1.0.0]: https://github.com/gvneshv/TeleVault/releases/tag/v1.0.0