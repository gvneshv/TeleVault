/**
 * Minimal service worker: caches the static app shell only.
 *
 * Deliberately does NOT cache /api/* responses.
 * This is a personal archive of private message data - serving stale or cached API responses
 * (especially across the deleted-messages and search endpoints) would be actively misleading, not just stale.
 * Only the shell (HTML/CSS/JS) is cached, so the app *loads* offline;
 * it still needs a live connection to the API to show real data.
 *
 * Bump CACHE_NAME whenever shell files change, so old caches are evicted on the next visit instead of silently serving outdated JS/CSS.
 * This is NOT automatic and NOT enforced by anything -
 * a shell file changing without this being bumped in the SAME commit is exactly what happened across several earlier commits
 * (errors.js, i18n/{en,uk}.js, health.js, app.js, base.css all changed while this stayed at v18):
 * the fetch handler below is strict cache-first with no revalidation,
 * and the browser only re-runs `install` (which is what actually re-fetches SHELL_FILES) when it notices sw.js ITSELF changed byte-for-byte -
 * so a shell file edit with no accompanying CACHE_NAME bump can sit silently stale through any number of ordinary page reloads,
 * only fixable once a future commit happens to touch this file for an unrelated reason.
 * v19 fixes that specific staleness (bumped here for that reason alone, nothing else in this file's logic changed)
 * and also adds every shell file that had been missing from SHELL_FILES entirely
 * (login.html/register.html/telegram-setup.html and their own JS, lib/auth.js, lib/chat-filter.js, lib/archive-error.js) -
 * those were never stale, just never precached/offline-capable at all, which is a smaller gap but the same kind of drift.
 * v20 bumps again for the same reason as v19 (shell files changed: index.html, telegram-setup.html, app.js, auth.js, telegram-setup.js, base.css, i18n/{en,uk}.js)
 * and adds the new admin.js to SHELL_FILES.
 * v21 bumps for the same reason (index.html, app.js, base.css, i18n/{en,uk}.js, archiver-toggle.js, backfill.js, telegram-setup.js changed),
 * adds the new lib/dialog.js, and REMOVES admin.js from SHELL_FILES again: it is now only loaded (dynamic import) for the admin account,
 * so precaching it on every device would put the admin UI's code into every user's browser cache for no benefit.
 * Not precached means the fetch handler below simply falls through to the network for it - the admin panel needs the live API anyway.
 * v22 bumps for base.css (404 + invite spacing) and i18n/{en,uk}.js (notFound.* strings). 404.html itself is deliberately NOT in SHELL_FILES:
 * it is only ever the server's answer to an unknown URL, and the fetch handler below passes that response straight through.
 * v23 bumps for lib/auth.js, views/login.js, views/register.js, css/base.css and i18n/{en,uk}.js (copy-token button, clear-password-on-failed-login).
 * v24 bumps for index.html, login.html, register.html (disclaimer), css/base.css, lib/auth.js, views/login.js, views/register.js and i18n/{en,uk}.js.
 * v25 bumps for the footer (index/login/register/telegram-setup/404 .html), the registration consent checkbox (register.html, views/register.js, lib/auth.js),
 * css/base.css and i18n/{en,uk}.js. tos.html / privacy.html are deliberately NOT in SHELL_FILES: legal text must always be the live version,
 * never a stale cached copy.
 * v26 bumps for the author link added to the footer of index/login/register/telegram-setup/404.html.
 * v27 bumps for the new palette + self-hosted fonts: variables.css, base.css, new css/fonts.css, every .html (Google Fonts links removed), privacy.html.
 * v28 bumps for the footer-to-bottom layout (base.css, app.js),
 * the removed in-app disclaimer (index/login/register.html, i18n) and localized sign-in errors (lib/auth.js, lib/errors.js, i18n).
 * v30 bumps for the theme-icon fix (theme.js), the credentials-form fix (views/telegram-setup.js),
 * the 422 message (lib/errors.js, i18n/{en,uk}.js) and the input length limits (login.html, register.html).
 * v31 bumps for the health-row "No" badge (views/health.js, base.css), the localized username hint (i18n.js, register.html) and i18n/{en,uk}.js.
 * v32 bumps for the code-step explanation of where Telegram delivered the code (views/telegram-setup.js, i18n/{en,uk}.js).
 * v33 bumps for QR-code login (views/telegram-setup.js, lib/errors.js, base.css, i18n/{en,uk}.js).
 * v34 bumps for QR as the primary link method (views/telegram-setup.js), the "archive database not created yet" wording and link
 * (lib/archive-error.js, lib/dialog.js, archiver-toggle.js, views/backfill.js, i18n/{en,uk}.js), the green check marks and archiver dot
 * (views/health.js, base.css, variables.css), the gap under the completion banner (base.css), and quiet re-fetching when a data tab is switched back to
 * (app.js, views/{chats,messages,deleted,stats,health}.js, and the new lib/refresh.js, which is added to SHELL_FILES).
 * v35 bumps for the backfill progress-bar colours (base.css, variables.css) and the leftover-Telegram-device note on the link step
 * (views/telegram-setup.js, i18n/{en,uk}.js).
 * v36 bumps for the relink flow (views/telegram-setup.js, i18n/{en,uk}.js: QR-first relink, cancel button, session wording).
 * v37 bumps for Telegram device management (views/settings.js, views/telegram-setup.js, lib/errors.js, css/base.css, i18n/{en,uk}.js).
 * v38 bumps for the relink bar (views/telegram-setup.js, css/base.css, i18n/{en,uk}.js: Cancel moved to a prominent bar above every relink step).
 * v39 bumps for the setup page layout (css/base.css: wider, equal-width cards; centered QR code).
 * v40 bumps for the "Chats not archived" blocklist card (views/settings.js, lib/errors.js, css/base.css, i18n/{en,uk}.js).
 * v41 bumps for the new navigation rail (index.html, css/base.css, css/variables.css, app.js, i18n.js, archiver-toggle.js, i18n/{en,uk}.js):
 * icons, a rail that collapses to icons, and a one-button language toggle.
 * Adds the new lib/icons.js to SHELL_FILES.
 * v42 bumps for the theme button's SVG sun/moon icons (index.html, css/base.css, js/theme.js, js/lib/icons.js).
 * v43 bumps for the chat view (step C of claude/chat-view-spec.md): new views/chat-view.js and lib/router.js (both added to SHELL_FILES),
 * changed index.html, app.js, lib/dialog.js (tick box), lib/icons.js, lib/errors.js, css/base.css and i18n/{en,uk}.js;
 * the old views/{chats,messages,deleted}.js and lib/{chat-filter,order-toggle}.js are gone and are REMOVED from SHELL_FILES.
 * v44 (chat view step D): changed index.html (panel resizer, scrim, overlay state), css/base.css, js/views/chat-view.js, js/lib/icons.js and i18n/{en,uk}.js
 * for the All/Edited/Deleted switch, in-chat search, jump to date, the resizable panel and the tablet overlay; no file was added or removed.
 * v45 (chat view follow-ups): changed css/variables.css (softer, dimmer light theme + the --color-own-bg token), css/base.css (own messages on the right),
 * js/views/chat-view.js (block/unblock toggle, owner lookup), js/views/settings.js (re-reads the blocklist when the chat view changes it),
 * js/lib/icons.js and i18n/{en,uk}.js;
 * no file was added or removed.
 * v46 (live refresh and polish): ADDED js/page-icons.js (SVG icons on login/register/setup/legal/404 pages - and it is in SHELL_FILES below);
 * changed login.html, register.html, telegram-setup.html (and the uncached privacy/tos/404 pages) for the theme button, css/base.css (no edited-bubble bar,
 * backfill table scroll, auth-page button), js/views/chat-view.js (10 s live refresh),
 * js/archiver-toggle.js (5 s status poll + visibility catch-up), js/views/backfill.js, js/app.js (comment only).
 * v47 (3.1.0, polish): changed 404.html (upright folder), index.html (Log out on its own bottom row), css/base.css (jump highlight, date button, logout row),
 * js/lib/icons.js (package-open for a running archiver, calendar-days), js/views/chat-view.js (date button, 6 s highlight),
 * js/app.js and js/views/health.js (auto-refresh of Stats and Health);
 * no file was added or removed.
 * v48 (3.2.0, display names): changed js/lib/dialog.js (text-field dialog), js/views/chat-view.js (labels applied to sender names, rename dialog),
 * js/lib/errors.js, css/base.css and i18n/{en,uk}.js; no file was added or removed.
 * v49 (display names, discoverability): changed js/views/chat-view.js (pencil on a renameable sender name) and css/base.css; no file was added or removed.
 * v50 (display names on chats): ADDED js/lib/display-names.js (in SHELL_FILES below);
 * changed js/views/chat-view.js (labels in the chat list and header, rename and name-history buttons),
 * js/views/settings.js (labels in the blocklist), js/lib/dialog.js, js/lib/icons.js, css/base.css and i18n/{en,uk}.js.
 * v51 (clear all data): changed js/views/settings.js (the "Delete all stored data" card), js/views/chat-view.js (drops the open chat after a clear),
 * css/base.css and i18n/{en,uk}.js; no file was added or removed.
 * v52 (message ignore rules): changed js/views/settings.js (the "Ignore rules" card), js/lib/errors.js (two new error reasons),
 * css/base.css and i18n/{en,uk}.js; no file was added or removed.
 * v53 (unread bar, ignore-rule edit hint): changed js/views/chat-view.js (the "Unread messages" bar drawn from the chat's read position),
 * js/views/settings.js (the "?" hint on how ignore rules treat edits), css/base.css and i18n/{en,uk}.js; no file was added or removed.
 * v54 (unread badges, collapsible ignore rules): changed js/views/chat-view.js (the unread-count badge on each chat row),
 * js/views/settings.js (the rules list is hidden behind a "Show all rules" button), css/base.css and i18n/{en,uk}.js; no file was added or removed.
 * v55 (unread bar "Dismiss", read receipts): changed js/views/chat-view.js (the Dismiss button on the bar, the check marks on your own messages in private chats),
 * css/base.css and i18n/{en,uk}.js; no file was added or removed.
 * v58 (wording, backfill status): changed js/views/backfill.js
 * (a "waiting for Telegram" line while a run sits out a flood wait, and a note that self-destructing messages are not archived),
 * js/views/chat-view.js (comment only), css/base.css, manifest.webmanifest and i18n/{en,uk}.js
 * (the app no longer describes itself as built to keep deleted messages); no file was added or removed.
 * v59 (chat view fix): changed js/views/chat-view.js (mergeNewest() no longer appends messages that are OLDER than the last loaded one -
 * after "Show in context" near the end of a chat
 * the live refresh used to put older messages below the newest and the view ended on an old date); no file was added or removed.
 * v60 (media-only messages): changed js/views/chat-view.js (a message with no text but a stored kind of file reads "Photo"/"Video"/... instead of "(no text)",
 * and a chat whose newest message is media-only reads "Media" instead of "No messages yet") and i18n/{en,uk}.js; no file was added or removed.
 * v61 (backfill cooldown, files of archived messages): changed js/views/backfill.js (the start dialog gets an "also record the files of messages already archived" option,
 * and a refused start says how long the cooldown has left), js/lib/errors.js (the new "backfill_cooldown" reason) and i18n/{en,uk}.js; no file was added or removed.
 * v62 (edit history, media warning): changed js/views/chat-view.js (the version history no longer repeats the newest version, which is the message itself),
 * js/views/backfill.js (a highlighted warning that downloading files takes long and much disk space), css/base.css and i18n/{en,uk}.js; no file was added or removed.
 * v63 (backfill chat picker): changed js/views/backfill.js (the start dialog's free-text chat field becomes a dropdown of the account's chats, "All chats" first),
 * css/base.css (the picker's width) and i18n/{en,uk}.js; no file was added or removed.
 * v64 (backfill modes, file types): changed js/views/backfill.js
 * (the "also record files" tick becomes a "What to fetch" select: messages and files / text only / files only),
 * js/views/settings.js (a "Files" card to choose which file types are stored), css/base.css (that card's tick list) and i18n/{en,uk}.js; no file was added or removed.
 * v65: changed js/views/chat-view.js (a version in the edit history that has no text now names the file kind, "Photo", instead of "(no text)"); no file added or removed.
 * v66 (file previews, call labels, centred "latest" button): ADDED js/lib/media-view.js (files shown in chat: photos load by themselves, other kinds on click)
 * and js/lib/call-labels.js (call messages such as "[Voice call · 35 sec]" are translated when shown);
 * changed js/views/chat-view.js, js/views/settings.js (disk usage bar, counts and a "Try again" button in the Files card), css/base.css and i18n/{en,uk}.js.
 * Both new files are in SHELL_FILES below.
 * v67 (files progress, multi-chat backfill, reload and "latest" fixes): ADDED js/lib/curve-loader.js (the animated mark in Settings -> Files); in SHELL_FILES below.
 * Changed js/app.js (a reload drops the chat route from the address and returns to the open tab), js/archiver-toggle.js (announces start/stop),
 * js/lib/media-view.js (sizes with one decimal), js/views/{settings,backfill,chat-view}.js, css/base.css and i18n/{en,uk}.js.
 * The four woff2 files are precached so the UI keeps its typefaces offline; the OFL-*.txt license texts next to them are not (nothing in the UI loads them).
 * v68 (small Files and backfill UI fixes): changed js/views/backfill.js (live "messages checked" line and a moving band on the progress bar while a run is going),
 * css/base.css (no left stripe on the archiver note, spacing around "Stop saving"/"Try again", the moving band) and i18n/{en,uk}.js; no file added or removed.
 * v69 (saving and opening files): changed js/lib/media-view.js (document box with name, Save/Open and the "?" hint, photo large view, Save under players),
 * css/base.css and i18n/{en,uk}.js (the removed media.download.document / media.saveToDevice, the new media.open/save/close/zoom/why.*); no file added or removed.
 * v70 (Files card regrouped, photo Save button, "?" on every document):
 * changed js/views/settings.js (queue section apart from the file-type Save, devices note, cleanup buttons),
 * js/lib/media-view.js, css/base.css and i18n/{en,uk}.js (new settings.filesQueueTitle / settings.devicesLogoutNote, reworded media.why.*); no file added or removed.
 * v71 (clearer "files set aside" note): changed only i18n/{en,uk}.js (settings.filesSavedQueued); no file added or removed.
 * v72 (readable names for nameless files, "Dismiss" for files that could not be saved): changed js/lib/media-view.js, js/views/chat-view.js,
 * js/views/settings.js and i18n/{en,uk}.js (new settings.filesDismiss*); no file added or removed.
 * v73 ("Show dismissed"): ADDED js/lib/dismissed-dialog.js; changed js/views/settings.js, css/base.css and i18n/{en,uk}.js.
 * v74 (dismissed files: sender, date and a "Go to" link): changed js/lib/dismissed-dialog.js, css/base.css and i18n/{en,uk}.js (new settings.dismissedGoTo).
 * v75 (Text switch, file-aware edit history): changed js/views/settings.js (a "Message text" tick), js/views/chat-view.js (files and "text not saved" in the edit history),
 * js/lib/media-view.js (keys for files of earlier versions, "replaced" status, stricter id key) and i18n/{en,uk}.js; no file added or removed.
 * v76 (chat opens where it should): ADDED js/lib/scroll-hold.js (keeps the view at the newest message / the anchor while photos finish loading),
 * changed js/views/chat-view.js.
 * v77 (a Telegram session ended from Telegram is said out loud): changed js/views/{health,telegram-setup,backfill}.js, js/archiver-toggle.js,
 * js/lib/errors.js and i18n/{en,uk}.js; no file added or removed.
 * v78 (the admin's account list no longer says "linked" for an ended session): changed js/views/admin.js and i18n/{en,uk}.js (new admin.tgSessionEnded);
 * no file added or removed.
 * v79 (chat view: "File type" dropdown): ADDED js/lib/file-filter.js (in SHELL_FILES below);
 * changed js/views/chat-view.js, css/base.css and i18n/{en,uk}.js.
 * v80 (Settings hub, Health folded in): ADDED js/lib/health-strip.js; REMOVED js/views/health.js (the Health tab is gone);
 * changed js/views/settings.js, js/app.js, index.html, css/base.css and i18n/{en,uk}.js.
 * v81 (Auto-read): ADDED js/lib/chat-picker.js; changed js/views/settings.js, js/lib/errors.js, css/base.css and i18n/{en,uk}.js.
 * v82 (Auto-read sweep): changed i18n/{en,uk}.js only (the description now says the chats are checked about once a minute).
 * v83 (chat list before the first message): changed js/views/settings.js (the two pickers pass include_not_archived),
 * js/lib/errors.js and i18n/{en,uk}.js (the "database not set up" message).
 * v84 (Guide tab): ADDED js/views/guide.js and js/lib/guide-content.js (both in SHELL_FILES);
 * changed index.html, js/app.js, js/lib/icons.js, css/base.css and i18n/{en,uk}.js.
 * Screenshots under /img/guide/ are deliberately NOT precached: they load lazily and a missing one hides itself.
 * v85 (Guide back-to-top button): changed js/views/guide.js, css/base.css and i18n/{en,uk}.js.
 * v86 (multi-select blocklist, search clear button, edit times, Guide pop-up/admin section): ADDED js/lib/search-clear.js and js/lib/edit-time.js (both in SHELL_FILES);
 * changed index.html, js/app.js, js/lib/{chat-picker,guide-content}.js, js/views/{settings,chat-view,admin,backfill,guide}.js, css/base.css and i18n/{en,uk}.js.
 * v87 (admin Storage card): changed css/base.css and i18n/{en,uk}.js.
 * The new js/lib/admin-storage.js is NOT in SHELL_FILES: like js/views/admin.js it is only loaded (dynamic import) for the admin account.
 * v88 (admin layout + limit editor): changed css/base.css and i18n/{en,uk}.js (admin.js and admin-storage.js are lazy, not precached).
 * v89 (in-app alerts): ADDED js/lib/alerts.js (in SHELL_FILES); changed js/app.js, css/base.css and i18n/{en,uk}.js.
 * v90 (notes): changed index.html (the bell), js/lib/alerts.js (notes list), js/lib/icons.js (bell), css/base.css and i18n/{en,uk}.js.
 * v91 (notes fix): changed js/lib/auth.js (getCurrentUserId read a claim real tokens lack, so no poll ever ran) and js/lib/alerts.js (tab-icon dot, backfill link).
 * v92 (files wipe): changed js/lib/alerts.js (note "the administrator removed your files"),
 * js/lib/media-view.js and js/views/settings.js (the new "removed" file status) and i18n/{en,uk}.js;
 * the admin button itself is in js/views/admin.js, which is deliberately NOT precached.
 * v93 (media reminder): changed js/views/chat-view.js (the header's "N media · N unsaved media" line),
 * js/archiver-toggle.js (exports the archiver's state), js/lib/alerts.js (a hidden tab polls, so the tab-icon dot no longer waits for a click),
 * js/views/settings.js, i18n/{en,uk}.js and css/base.css; js/views/admin.js and js/lib/admin-storage.js move the files-wipe button to the Storage card.
 * v94 (saved-files notes): changed js/lib/alerts.js (two notes for "the waiting files were saved"), js/i18n/en.js, js/i18n/uk.js
 * v95 (web push): ADDED js/lib/push.js (in SHELL_FILES); the push and notificationclick handlers below;
 * changed js/views/settings.js (Settings -> Notifications), js/lib/errors.js, js/i18n/{en,uk}.js
 * v96 (reload + notes): changed js/app.js (a reload on the Admin tab comes back to it), js/lib/alerts.js ("Mark all read" closes the pop-up)
 * v97 (pinned chats + reload fix): changed js/app.js (the start-up default no longer overwrites the remembered tab), js/views/chat-view.js (pin button, pin mark),
 * js/lib/icons.js, js/lib/errors.js, js/lib/push.js (unsubscribe sends the address in the body), js/i18n/{en,uk}.js and css/base.css
 */

const CACHE_NAME = "televault-shell-v97";
const SHELL_FILES = [
  "/",
  "/index.html",
  "/login.html",
  "/register.html",
  "/telegram-setup.html",
  "/favicon.ico",
  "/css/variables.css",
  "/css/base.css",
  "/css/fonts.css",
  "/fonts/tektur.woff2",
  "/fonts/sofia-sans.woff2",
  "/fonts/ibm-plex-mono-400.woff2",
  "/fonts/ibm-plex-mono-500.woff2",
  "/js/theme.js",
  "/js/i18n.js",
  "/js/lib/dom.js",
  "/js/lib/auth.js",
  "/js/lib/pagination.js",
  "/js/lib/errors.js",
  "/js/lib/dialog.js",
  "/js/lib/display-names.js",
  "/js/lib/archive-error.js",
  "/js/lib/refresh.js",
  "/js/lib/icons.js",
  "/js/lib/dismissed-dialog.js",
  "/js/lib/media-view.js",
  "/js/lib/scroll-hold.js",
  "/js/lib/call-labels.js",
  "/js/lib/file-filter.js",
  "/js/lib/chat-picker.js",
  "/js/lib/health-strip.js",
  "/js/lib/curve-loader.js",
  "/js/lib/router.js",
  "/js/archiver-toggle.js",
  "/js/page-icons.js",
  "/js/app.js",
  "/js/views/chat-view.js",
  "/js/views/stats.js",
  "/js/views/backfill.js",
  "/js/views/settings.js",
  "/js/views/guide.js",
  "/js/lib/guide-content.js",
  "/js/lib/search-clear.js",
  "/js/lib/alerts.js",
  "/js/lib/push.js",
  "/js/lib/edit-time.js",
  "/js/views/telegram-setup.js",
  "/js/views/login.js",
  "/js/views/register.js",
  "/js/i18n/en.js",
  "/js/i18n/uk.js",
  "/manifest.webmanifest",
];

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches.open(CACHE_NAME).then((cache) =>
      // cache.addAll() is all-or-nothing: a single 404 among SHELL_FILES fails the *entire* install and leaves this SW with no cache at all, silently.
      // Cache each file independently instead, so one missing or renamed file (easy to hit mid-development) can't take the rest down.
      Promise.allSettled(
        SHELL_FILES.map((file) =>
          cache.add(file).catch((err) => {
            console.warn(`[sw] failed to precache ${file}:`, err);
          }),
        ),
      ),
    ),
  );
  self.skipWaiting();
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches
      .keys()
      .then((keys) =>
        Promise.all(
          keys
            .filter((key) => key !== CACHE_NAME)
            .map((key) => caches.delete(key)),
        ),
      ),
  );
  self.clients.claim();
});

self.addEventListener("fetch", (event) => {
  const url = new URL(event.request.url);

  // Never intercept API calls - always go to the network.
  if (url.pathname.startsWith("/api/")) {
    return;
  }

  event.respondWith(
    caches
      .match(event.request)
      .then((cached) => cached || fetch(event.request))
      .catch((err) => {
        console.warn(`[sw] fetch failed for ${event.request.url}:`, err);
        throw err;
      }),
  );
});

// ---------------------------------------------------------------------------
// Web Push (api/push_dispatcher.py sends, js/lib/push.js subscribes)
// ---------------------------------------------------------------------------

/**
 * Where a tapped notification leads.
 * Only a path of THIS site is followed: the payload is ours, but the handler does not trust it to stay that way
 * (a "//host" or "https://host" value would otherwise open another site from a TeleVault notification).
 */
function safeNotificationUrl(value) {
  return typeof value === "string" &&
    value.startsWith("/") &&
    !value.startsWith("//")
    ? value
    : "/";
}

// A push must always end in a visible notification (browsers penalise or replace a silent one), so a payload that is missing or unreadable still shows the app's name.
// The payload is fixed text and a count written by the server - never a chat name or message text (api/push_dispatcher.py).
self.addEventListener("push", (event) => {
  let data = {};
  try {
    data = event.data ? event.data.json() : {};
  } catch {
    data = {};
  }
  const title =
    typeof data.title === "string" && data.title ? data.title : "TeleVault";
  event.waitUntil(
    self.registration.showNotification(title, {
      body: typeof data.body === "string" ? data.body : "",
      icon: "/icons/icon-192.png",
      // One notification per kind: a newer "N messages were deleted" replaces the older one instead of stacking, and still alerts (renotify).
      tag: typeof data.tag === "string" && data.tag ? data.tag : "televault",
      renotify: true,
      data: { url: safeNotificationUrl(data.url) },
    }),
  );
});

self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  const url = safeNotificationUrl(
    event.notification.data && event.notification.data.url,
  );
  event.waitUntil(
    self.clients
      .matchAll({ type: "window", includeUncontrolled: true })
      .then(async (windows) => {
        // An open TeleVault window is reused (focus, then point it at the chat list); otherwise a new one is opened.
        for (const client of windows) {
          if (new URL(client.url).origin === self.location.origin) {
            await client.focus();
            if ("navigate" in client)
              await client.navigate(url).catch(() => {});
            return;
          }
        }
        await self.clients.openWindow(url);
      }),
  );
});
