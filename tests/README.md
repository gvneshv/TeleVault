# TeleVault automated tests

```bash
pip install -r requirements-dev.txt
python -m pytest                 # whole suite: ~5 min on a 2-core cloud VM (1149 tests), 10 min on an HDD machine - see "How long it takes"
python -m pytest tests/unit      # no database needed, a few seconds
python -m pytest -k leakage      # one topic
```

## What it needs

* **Unit tests** (`tests/unit/`) need nothing but Python.
* **Integration and API tests** (`tests/integration/`, `tests/api/`) need a real PostgreSQL server, because the code
  relies on things no fake provides (`pg_trgm`, triggers, a partial unique index, read-only sessions). By default they use
  the docker-compose Postgres on `localhost:5432` (`docker compose up -d postgres`). Point at another server with
  `TELEVAULT_TEST_SERVER_URL=postgresql+psycopg://user:pass@host:5432/postgres`; the role needs `CREATEDB`.
* With no reachable server the database tests are **skipped** with a message. Set `TELEVAULT_TEST_REQUIRE_DB=1` (e.g. in CI)
  to turn that into a failure, so a missing database can't silently look like a green run.

## How long it takes
The whole suite takes **minutes, not one minute**: about 5 minutes (1149 tests, 290 s) on a 2-core cloud VM, and about 10 minutes (1059 tests, 593 s) reported on a machine with a hard disk.
Most of it is not the tests themselves but their setup: each API test provisions real accounts and a real archive database (about 1 s each), and creating a database is bound by disk syncs, so an SSD should help a lot on a spinning disk; the exact gain has not been measured.
Use `python -m pytest tests/unit` (seconds) or `-k <topic>` while working, and run the whole suite before delivering a change.

## Why it is safe to run next to real data

`tests/conftest.py` explains this in full. In short: fresh secrets and a temporary `DATA_DIR` are set before `config.py`
is imported (your `.env` cannot leak in); every database is named `televault_test_<run>_...` and the drop helper refuses any
other name; opening a real Telegram connection or launching `main.py` / `backfill.py` raises instead of happening.
Leftover test databases from a killed run are harmless and can be dropped by name prefix.

## Layout

| Path | What it checks |
|---|---|
| `unit/test_security.py`, `test_crypto.py` | password hashing, JWT handling, Fernet round-trips and tamper/wrong-key behaviour |
| `unit/test_config.py` | required settings, defaults, `.env` resolution |
| `unit/test_event_handlers.py`, `test_handlers_helpers.py` | Telethon handlers with fake events: media, edits, deletions, privacy of what gets stored |
| `unit/test_worker_guards.py`, `test_runtime_files.py`, `test_atomic_write.py` | heartbeat / backfill status files, stale-file self-healing |
| `unit/test_manage_admin_helpers.py`, `test_read_queries_pure.py`, `test_telethon_compat.py` | CLI helpers, query building, typing shims |
| `integration/test_archive_db.py` | the real archive schema: upserts, deletion flagging, search, read-only role |
| `integration/test_startup_guard.py` | the first-admin startup guard |
| `integration/test_ingest_blocklist_db.py` | the ingest blocklist's table and migration (incl. downgrade round trip), queries, how a rule follows a group's upgrade to a supergroup, and an archive that has not been migrated yet |
| `integration/test_backfill_pacing.py`, `unit/test_backfill_sleep.py` | how gently backfill talks to Telegram: page and chat pauses, every kind of flood wait (retried, over an hour stops the run), a Cancel that really stops |
| `integration/test_backfill_coverage.py` | the incremental marker: a chat first seen live still gets its older history, what moves the marker, `--full`, an archive without the column |
| `integration/test_backfill_ttl.py`, `unit/test_telegram_client.py` | self-destructing messages are never archived (backfill; the live paths are in `test_event_handlers.py`); every Telethon client carries the device identity, checked by reading the source |
| `integration/test_backfill_blocklist.py` | the real `backfill.run()` on a real archive with a fake Telegram: blocked chats are never fetched or stored, also when named explicitly |
| `integration/test_archive_login_isolation.py` | each archive's own Postgres role: it opens only its archive (not another's, not the control DB), has no extra power; securing an existing archive; `scripts/secure_archives.py`; a least-privileged server login |
| `integration/test_account_archive_login.py` | a worker gets its archive's own login from the account row, and refuses to start on an unusable one |
| `unit/test_archive_login.py` | decrypting the stored archive login: none, complete, half-written, undecryptable - and never printing the password |
| `api/test_archive_login_api.py` | provisioning stores the encrypted login; requests authenticate as the archive's role; a broken login is a 503, not a fall-back; deleting an account drops its role |
| `integration/test_migrate_archives.py` | `scripts/migrate_archives.py`: dry run, migrate and repeat, one broken archive does not stop the rest, no URL or password in output |
| `unit/test_ingest_filter.py` | the blocklist's failure policy: unreadable rules mean "skip", never "archive"; which messages an ignore rule may look at (plain text only, never a caption or a service message) and the same failure policy for the ignore rules |
| `unit/test_on_read.py` | the owner's Telegram reading position (handlers/on_read.py): real Telethon updates through the real builder - only inbox reads are listened to, a played voice note is not a position, blocked chats are skipped, the start-up sync, database outages are logged briefly, cancellation still works |
| `integration/test_unread_dismiss_db.py` | the unread bar's local "Dismiss": the `unread_dismissed_id` migration (chain, round trip, model), the stored number (clamped to the newest message, forward-only, no chat created), that the bar and the badge use the LARGER of Telegram's position and the dismissal, an archive without the column |
| `integration/test_read_outbox_db.py` | read receipts (`read_outbox_max_id`): the migration, private chats only in the write path and the read path, forward-only, no chat created, independence from the owner's own position, an archive without the column |
| `unit/test_on_outbox_read.py` | the live "they read your messages" handler, with real Telethon updates: outbox only, private chats only, blocklist, database outages |
| `unit/test_on_auto_read.py` | auto-read (handlers/on_auto_read.py), the handler that acts on the real account: chosen chats only, never private, incoming only, bursts become one read up to the newest id, the minimum gap, the once-a-minute sweep for chats that are already unread, mentions never cleared, the unread-bar position (not for blocked chats), failures and database outages |
| `integration/test_media_removed_status_db.py` | the `removed` media status (`k8f2b6d0e359`): chain, both status constraints, the declared words equal the migrated ones (Alembic's drift check ignores CHECKs), downgrade turns `removed` into `unavailable`, the wipe query, a wiped file is not re-queued by switching a type on |
| `integration/test_auto_read_db.py` | auto-read tables (`j7e1a5c9d248`): chain, round trip, no foreign key to `chats`, no private chat (CHECK), no read without the recorded acceptance, set-style saving, the acceptance written once, survives "Delete stored data", an un-migrated archive |
| `api/test_auto_read_api.py` | `GET`/`PUT /api/auto-read`: private chats never offered or accepted, only your own chat list, consent required, acceptance set once, a refused request changes nothing, limits and 422s, isolation between accounts, an un-migrated archive |
| `unit/test_chat_picker_js.py` | the auto-read chat picker under Node: set comparison for Save, sections, escaping, search narrowing without unticking, the limit |
| `unit/test_guide_js.py` | the Guide tab: every section and step has its text in both languages, unique screenshot ids and one picture set for every language, the admin-only section and its picture shown only to the admin, picture pop-up buttons, the back-to-top button, escaping, the service-worker shell list and its ascending version header, the nav wiring |
| `unit/test_search_clear_and_edit_time_js.py` | the search "x" (markup, click empties the field and fires `input`), which time an edited message shows and its hover, the picker's private-chat option, and a source scan that every search box has the button and a placeholder |
| `unit/test_storage_usage.py` | the byte counting for the admin storage page: nested folders, a missing folder, symlinks not followed, the disk numbers of a folder that does not exist yet |
| `unit/test_chat_header_js.py` | the chat header's counts line and "unsaved media" reminder under Node, both languages: media part only for a chat with files, sentence with the archiver stopped, loader instead while it runs, count alone while unknown, the order tooltip |
| `unit/test_admin_storage_js.py` | the admin Storage card under Node in both languages: levels at 80/100%, percentages rounded down, warnings in words, escaped names, no unfilled placeholder, the new file is not precached |
| `api/test_web_cache_headers.py` | web files are served with `Cache-Control: no-cache` (a lazily loaded module must not stay stale after an update) and an unchanged file answers 304 |
| `unit/test_push_endpoints.py` | which subscription addresses the server will post to: the vendors' push services only (SSRF guard: http, internal addresses, suffix and credential tricks, odd ports, long URLs) |
| `unit/test_push_keys.py` | the server's VAPID key: created once and reloaded unchanged, public form is 65 raw bytes in unpadded urlsafe base64, private file owner-only |
| `unit/test_push_js.py` | Web Push in the browser under Node: support/status decisions (insecure, iPhone tab, blocked, subscribed-but-permission-reset), key conversion, and the service worker's push / click handlers run in a sandbox (always shows something, never follows a foreign URL) |
| `api/test_push_api.py` | `/api/push`: public key, subscribe (encrypted keys, endpoint allowlist, field limits, idempotent refresh keeps the cursor, hand-over between accounts, 10-device limit, not-migrated 503), unsubscribe (own devices only, cascade on account delete), test push (own device, rate limit, dead device forgotten) |
| `integration/test_push_dispatcher.py` | the tap's link (exact message / chat / list), the loop's shutdown (stuck round, failing round), one round of pushing: one notification per device, no private words in the payload, no replay of history, at-most-once cursor, dead and failing push services, locked accounts, per-account isolation |
| `integration/test_push_sender.py` | the real encryption and VAPID signature with a fake network: a generated device key pair DECRYPTS the message; audience and contact claims; 404/410 vs other errors; network failure |
| `unit/test_media_catchup.py` | the catch-up tally (only 'stored' is saved, an unrecorded outcome counts for nothing) and its marker file: round trip, atomic write, damaged or missing file is None, never raises |
| `unit/test_web_wiring_guards.py` | source-level guards: admin.js handles the Storage "Remove files" button and refreshes Storage after user actions; "Mark all read" closes the pop-up; a reload on the Admin tab returns to it |
| `unit/test_logging_noise_filter.py` | the asyncio filter drops only the Windows 10054 reset in `_call_connection_lost`; the access log never prints a query string; both installed once by `setup_logging` |
| `api/test_pin_chat_api.py` | `PUT /api/chats/{id}/pin`: pinned first in the chat list (both orders) and in the Deleted list, never in Messages, unpin, repeat, the limit, another account's chat, bad bodies, login, an un-migrated archive |
| `integration/test_pinned_chats_db.py` | the `pinned_at` column and its migration (chain, round trip), `set_chat_pinned` (order, limit, keeps the first time), an archive without the column |
| `unit/test_alerts_js.py` | the alert and notes decisions under Node (which banners, who is unread, what a note says, where it leads: exact message / Settings -> Files / Admin, events with a time and states without), title prefix replaced not stacked, texts in both languages, shell cache entry, no device clock, escaping |
| `unit/test_auth_claims_js.py` | who the page thinks is signed in, read from a token made by the server's own `create_access_token` (the id is the `sub` claim): user id and admin flag |
| `api/test_admin_storage_api.py` | `GET /api/admin/storage`: admin only, per-account file bytes, biggest first, percent against the limit (also over 100), server block adds up, database size only with an archive, no file names or secrets in the answer |
| `api/test_alerts_api.py` | `GET /api/alerts`: 401 / 422, archiver state, deleted count, and the notes: saved waiting files (all / partial, counts only, per account, stable id), deletions and edits point at the chat and message and never carry words, backfill finished vs cancelled, storage almost full / full / refused files, admin-only notes (other accounts' storage, login throttle per account per hour), no leakage between accounts |
| `api/test_chat_media_counts_api.py` | `GET /api/chats/{id}`: `media_count` / `media_unsaved_count` (only `pending` is unsaved; refused, failed, skipped and removed are not), per chat, never in the chat list; the Storage card's `has_archive` |
| `api/test_admin_wipe_files_api.py` | `POST /api/admin/users/{id}/wipe-files`: files leave the disk and records become `removed`, messages and edit history stay, only `stored` rows change, other accounts untouched, the owner's note and the audit event, every refusal (typed name, own account, admin, running archiver, no or outdated archive) |
| `api/test_admin_media_limit_api.py` | `PUT /api/admin/users/{id}/media-limit`: sets, resets and shows as custom in the Storage numbers, the account's own Files bar follows, audit events carry the value, 422/404/403, 503 before the migration, and the budget and database totals of the server block |
| `unit/test_settings_hub_js.py` | the Settings hub: the status strip (the former Health tab) in each state, the removed tab, every precached file exists, hub and auto-read strings in both languages, auto-read error reasons mapped |
| `integration/test_unread_count_db.py` | the chat list's unread badge (`unread_count`): the `idx_messages_chat_tg_id` migration (chain, round trip, column order in the migration and in `db/schema.py`), what is counted (after the position, own messages left out, deleted and channel posts counted, chats kept apart), the cap, null versus zero, one statement per page, an un-migrated archive |
| `integration/test_read_state_db.py` | the `chats.read_inbox_max_id` column: migration round trip, a position only moves forward, no chat is created from a read report, an upgraded group's old id is not written onto the supergroup, an un-migrated archive (quiet, one warning, migrated while running) |
| `unit/test_retention_rules.py` | the retention policy's pure decisions: the confirmation tolerance, the first-run and steady-state limits, when a run is due, a blocked run stays blocked until saved again |
| `integration/test_retention_db.py` | the automatic cleanup: the `retention_policy` migration (chain, round trip, CHECKs), the setting, the preview count, the batch purge (only expired messages, edits and deletion copies, deleted messages spared, the limit, batches, senders and labels, nothing else touched), the job (confirmed first run, blocked runs, error, counts-only logs), an un-migrated archive |
| `integration/test_backfill_retention.py` | a backfill skips messages older than an active policy's cutoff |
| `api/test_retention_api.py` | `GET/PUT /api/archive/retention` and the preview: nothing deleted by preview or save, the confirmation and the stale refusal, validation, isolation, 409 `archive_outdated`, which connection each route uses |
| `unit/test_retention_wiring.py` | main.py starts the retention job and cancels it on shutdown (a syntax-tree check) |
| `unit/test_text_matching.py` | how an ignore rule matches: substring, ignoring case, Unicode-normalized, spaces and word endings significant, no regex |
| `integration/test_ignore_rules_db.py` | the ignore-rule tables and migration (incl. downgrade round trip and drift check), which rules apply to which chat, how a scoped rule follows a group's upgrade to a supergroup, a rule outliving its chat, and an archive that has not been migrated yet |
| `integration/test_backfill_ignore_rules.py` | the real `backfill.run()` with ignore rules: a matching message is not stored, a caption is not matched, unreadable rules fail the chat instead of archiving it, nothing is logged |
| `api/test_ingest_ignore_rules.py` | ignore-rule API: add / list / remove, limits and 422s, duplicate phrase, unknown chat, per-account isolation, the read-only/write connection split, an unmigrated archive, nothing logged |
| `api/test_chat_list_after_linking.py` | the chat list before the first message: stored at linking (QR flow; a failing or slow list never breaks linking), merged into `GET /api/chats/options?include_not_archived`, blocking and ignore rules for a chat only the own Telegram list knows (another account's list and unknown ids refused) |
| `api/test_database_not_migrated.py` | a missing table answers 503 `database_not_migrated` (control DB without `alembic upgrade`), no query text in the log, other database errors stay 500 |
| `api/test_ingest_blocklist.py` | block / unblock API: idempotency, limits and cap, per-account isolation, the read-only/write connection split, an unmigrated archive |
| `api/test_auth_flow.py` | register / login / throttling / refresh rotation and reuse detection / logout |
| `api/test_gate_chain.py` | every endpoint behind the right gate, with the right status and reason code; the "no archive yet" message is about the database, not about linking Telegram |
| `api/test_tenant_isolation.py` | one account can never read, change or infer another account's archive |
| `api/test_secret_leakage.py` | no credential, session, hash or token appears in any GET response, the audit log or the token table; secrets are encrypted at rest |
| `api/test_admin_api.py` | invites, lock / unlock, deletion rules (including dropping the archive database) |
| `api/test_archive_provision.py` | per-account archive creation |
| `integration/test_logging_configuration.py` | the API server really configures logging (no caplog shortcut), and provisioning does not undo it |
| `api/test_telegram_sessions.py` | Telegram device list / end one / end all others / unlink ending the session, with a fake Telegram client: guards (linked, archiver stopped), own-session protection, Telegram refusals, nothing sensitive logged |
| `api/test_telegram_qr.py` | QR login with a fake Telegram client: start/poll/cancel, rotation, scan, 2FA, expiry, errors, the token never logged or cached |
| `api/test_telegram_send_code.py` | send-code with a fake Telegram client: the delivery type is logged, the phone number never is |
| `api/test_input_limits.py` | every client-supplied value is bounded; login stays lenient about format |
| `unit/test_static_mount_paths.py` | unknown `/api/` paths give a JSON 404 with either path separator (Windows regression) |
| `unit/test_docker_setup.py` | the compose file and init scripts agree with the app's default config |

## Conventions

* Endpoint lists come from `app.openapi()`, so a **new route is automatically included** in the "every route is gated"
  and "no GET leaks a secret" checks. A route that should be public must be added to the `PUBLIC` set in `test_gate_chain.py`
  on purpose.
* Read an archive's name from the API response (`archive_db_ref`); never recompute it - the tests give each one a unique suffix.
* `xfail(strict)` marks a **known bug** with its explanation. When the bug is fixed the test starts passing and strict
  mode fails the run until the marker is removed. There are none at the moment.
* A new bug fix should come with a test that fails when the fix is reverted. Do the revert once by hand to be sure.

## Continuous integration

`.github/workflows/ci.yml` runs on every push to `main` and every pull request: the full suite on Linux against a real
PostgreSQL 16 service container (with `TELEVAULT_TEST_REQUIRE_DB=1`, so a missing database fails instead of skipping),
`pyright` on the application code, and the database-free unit tests on Windows. Dependencies are installed with
`-c constraints.txt`, so CI and your machine use the same versions.

## Not covered

The real Telegram login and network behaviour, a live archiver observing a real deletion, the browser UI, the Windows
toggle scripts, and running the suite on Windows. See `TESTING.md` for the manual checklist.