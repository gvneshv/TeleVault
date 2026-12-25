/**
 * In-app alerts and notes: what is worth interrupting the person for while the app is open.
 *
 * Asks GET /api/alerts about once a minute (api/routes/alerts.py decides what counts) and shows the answer in these places:
 *   - the NOTES bell in the nav: one note per event
 *     (a deletion or edit, a finished backfill, storage almost full or full and, for an admin, another account's storage or a blocked login).
 *     Each note opens the place it is about: the exact message, Settings -> Files, or Admin;
 *   - floating banners for the two STATES that mean "nothing is being saved": the archiver is stopped, Telegram ended the session;
 *   - a number on the bell, the page title ("(3) TeleVault"), a scarlet dot on the tab's icon (drawn over the favicon on a canvas) and,
 *     in an installed PWA, the app-icon badge (Badging API where the browser has it).
 *
 * What a note says: only WHAT happened and WHERE ("A message was deleted in Family"). Never the words of a message, never the sender.
 *
 * "Unread" is kept per browser and account in localStorage (`televault:notes:<user id>`): a FLOOR (a server time; events before it are not listed)
 * plus the ids of notes already opened.
 * The floor is always a SERVER time (`server_time` of an answer), never the device's clock, so a phone with a wrong clock can neither hide nor invent notes.
 * "Mark all read" moves the floor to the latest server time and forgets the ids.
 * The first run on a browser has no floor: it takes the server's time and lists nothing, so a new device does not announce the whole history.
 * (A floor saved by the first version of this file, `televault:deleted-seen:<user id>`, is picked up once.)
 *
 * Nothing here is a Web Push notification: it works only while the app is open.
 * Push needs a push service, keys and (on real phones) HTTPS.
 *
 * The decisions (which banners, who is unread, what a note says, where it leads) are pure functions at the top so they can be tested without a browser;
 * the DOM part is below them.
 */

import { t } from "../i18n.js";
import { apiFetch, getCurrentUserId } from "./auth.js";
import { escapeHtml } from "./dom.js";
import { chatRouteHash } from "./router.js";

const POLL_MS = 60000;
const STATE_KEY_PREFIX = "televault:notes:";
const LEGACY_SEEN_KEY_PREFIX = "televault:deleted-seen:";
const HIDE_STOPPED_KEY = "televault:alert-hide-stopped";
// Ids of opened notes are remembered up to here; the oldest go first.
// Plenty: the server lists at most a few dozen per answer.
const MAX_READ_IDS = 400;

/** Replaces {name} placeholders (the same small helper the other views use). */
const fill = (text, values) =>
  text.replace(/\{(\w+)\}/g, (_, k) => String(values[k] ?? ""));

/**
 * Which STATE banners to show for an /api/alerts answer (events are notes, not banners).
 * @param {{archiver: string}|null} alerts the last answer, or null before the first one
 * @param {{hideStopped?: boolean}} [prefs] what the person already dismissed in this tab
 * @returns {string[]} banner ids, most important first: "session_ended", "stopped"
 */
function decideBanners(alerts, prefs = {}) {
  if (!alerts) return [];
  if (alerts.archiver === "session_ended") return ["session_ended"];
  if (alerts.archiver === "stopped" && !prefs.hideStopped) return ["stopped"];
  return [];
}

/** The notes of an answer that were not opened yet, in the server's order (newest first). */
function unreadNotes(alerts, readIds) {
  const read = new Set(readIds);
  return (alerts?.notes ?? []).filter((note) => !read.has(note.id));
}

/** "(3) TeleVault" for 3 unread, plain "TeleVault" for none.
 *  Any earlier "(n) " prefix is replaced, never stacked. */
function titleWithCount(baseTitle, count) {
  const clean = baseTitle.replace(/^\(\d+\)\s+/, "");
  return count > 0 ? `(${count}) ${clean}` : clean;
}

/** The sentence of one note.
 *  Says what happened and where, nothing else. */
function noteText(note) {
  const chat = note.chat_name || t("notes.unnamedChat");
  const user = note.username ?? "";
  const n = note.count ?? 0;
  switch (note.kind) {
    case "deleted":
      return fill(t("notes.deleted"), { chat });
    case "edited":
      return fill(t("notes.edited"), { chat });
    case "backfill_done":
      return fill(t("notes.backfillDone"), { n });
    case "backfill_failed":
      return t("notes.backfillFailed");
    case "disk_almost_full":
      return t("notes.diskAlmost");
    case "disk_full":
      return t("notes.diskFull");
    case "admin_disk_almost_full":
      return fill(t("notes.adminDiskAlmost"), { user });
    case "admin_disk_full":
      return fill(t("notes.adminDiskFull"), { user });
    case "admin_login_throttled":
      return fill(t("notes.adminThrottled"), { user, n });
    case "files_wiped":
      return t("notes.filesWiped");
    case "media_saved_all":
      return fill(t("notes.mediaSavedAll"), { n });
    case "media_saved_partial":
      return fill(t("notes.mediaSavedPartial"), {
        n,
        missed: note.not_saved_count ?? 0,
      });
    default:
      return "";
  }
}

/**
 * Where a note leads.
 * @returns {{to: "chat", hash: string} | {to: "backfill"} | {to: "settings-files"} | {to: "admin"}}
 */
function noteTarget(note) {
  switch (note.kind) {
    case "media_saved_all":
      // Nothing to check: the list of chats is just a friendly place to land.
      return { to: "chat", hash: chatRouteHash(null, null) };
    case "deleted":
    case "edited":
      return {
        to: "chat",
        hash: chatRouteHash(note.chat_id ?? null, note.message_id ?? null),
      };
    case "admin_disk_almost_full":
    case "admin_disk_full":
    case "admin_login_throttled":
      return { to: "admin" };
    case "backfill_done":
    case "backfill_failed":
      return { to: "backfill" };
    default:
      // The person's own storage: Settings -> Files ("Storage and queue").
      return { to: "settings-files" };
  }
}

/** Events carry a time worth showing; a state ("storage is full") is true NOW, so a time would only mislead. */
function noteHasTime(note) {
  return ![
    "disk_almost_full",
    "disk_full",
    "admin_disk_almost_full",
    "admin_disk_full",
  ].includes(note.kind);
}

// ---------------------------------------------------------------------------
// DOM part
// ---------------------------------------------------------------------------

const state = {
  alerts: null,
  baseTitle: "",
  timer: null,
  started: false,
  panelOpen: false,
};

/** localStorage can be missing or throw (private windows): every access is wrapped and the feature degrades to "nothing read yet". */
function loadStored() {
  const uid = getCurrentUserId();
  try {
    const raw = localStorage.getItem(STATE_KEY_PREFIX + uid);
    if (raw) {
      const parsed = JSON.parse(raw);
      if (parsed && typeof parsed.floor === "string") {
        return {
          floor: parsed.floor,
          read: Array.isArray(parsed.read)
            ? parsed.read.filter((x) => typeof x === "string")
            : [],
        };
      }
    }
    const legacy = localStorage.getItem(LEGACY_SEEN_KEY_PREFIX + uid);
    if (legacy) return { floor: legacy, read: [] };
  } catch {
    // Unreadable storage is the same as an empty one.
  }
  return { floor: null, read: [] };
}

function saveStored(stored) {
  try {
    const read = stored.read.slice(-MAX_READ_IDS);
    localStorage.setItem(
      STATE_KEY_PREFIX + getCurrentUserId(),
      JSON.stringify({ floor: stored.floor, read }),
    );
  } catch {
    // Without storage the notes simply come back after a reload; they still clear for this page.
  }
}

function hideStopped() {
  try {
    return sessionStorage.getItem(HIDE_STOPPED_KEY) === "1";
  } catch {
    return false;
  }
}

function setHideStopped(on) {
  try {
    if (on) sessionStorage.setItem(HIDE_STOPPED_KEY, "1");
    else sessionStorage.removeItem(HIDE_STOPPED_KEY);
  } catch {
    // Same as above: the banner just comes back at the next change.
  }
}

function markRead(ids) {
  const stored = loadStored();
  const merged = new Set([...stored.read, ...ids]);
  saveStored({ ...stored, read: [...merged] });
  render();
}

/** "Mark all read": the floor moves to the server's latest time, so everything listed so far (and its ids) can be forgotten. */
function markAllRead() {
  if (!state.alerts) return;
  const stored = loadStored();
  // Event notes are forgotten with the old floor; a state note (storage full) has no floor to move, so its id stays "read" until the level changes.
  const stateIds = (state.alerts.notes ?? [])
    .filter((n) => !noteHasTime(n))
    .map((n) => n.id);
  const keptStateIds = stored.read.filter(
    (id) => id.startsWith("disk:") || id.startsWith("adm-disk:"),
  );
  saveStored({
    floor: state.alerts.server_time,
    read: [...new Set([...keptStateIds, ...stateIds])],
  });
  state.alerts = {
    ...state.alerts,
    notes: (state.alerts.notes ?? []).filter((n) => !noteHasTime(n)),
    notes_omitted: 0,
  };
  render();
}

function ensureContainer() {
  let box = document.getElementById("alert-banners");
  if (!box) {
    box = document.createElement("div");
    box.id = "alert-banners";
    box.className = "alert-banners";
    box.setAttribute("role", "region");
    box.setAttribute("aria-live", "polite");
    box.setAttribute("aria-label", t("alerts.region"));
    document.body.appendChild(box);
  }
  return box;
}

function bannerHtml(id) {
  const button = (action, label) =>
    `<button type="button" class="alert-banner__btn" data-alert-action="${action}">${escapeHtml(label)}</button>`;
  if (id === "stopped") {
    return `<div class="alert-banner alert-banner--warn" data-alert="stopped">
      <p class="alert-banner__text">${escapeHtml(t("alerts.stopped"))}</p>
      <div class="alert-banner__buttons">${button("start", t("alerts.start"))}${button("hide-stopped", t("alerts.hide"))}</div>
    </div>`;
  }
  return `<div class="alert-banner alert-banner--warn" data-alert="session_ended">
    <p class="alert-banner__text">${escapeHtml(t("alerts.sessionEnded"))}</p>
    <div class="alert-banner__buttons">${button("open-settings", t("alerts.openSettings"))}</div>
  </div>`;
}

function formatWhen(iso) {
  try {
    return new Date(iso).toLocaleString(
      localStorage.getItem("televault:lang") === "uk" ? "uk-UA" : "en-GB",
      {
        day: "numeric",
        month: "short",
        hour: "2-digit",
        minute: "2-digit",
      },
    );
  } catch {
    return "";
  }
}

function panelHtml(unread) {
  const omitted = state.alerts?.notes_omitted ?? 0;
  const items = unread
    .map((note) => {
      const when = noteHasTime(note)
        ? `<span class="notes-item__when">${escapeHtml(formatWhen(note.at))}</span>`
        : "";
      return `<li><button type="button" class="notes-item" data-note-id="${escapeHtml(note.id)}">
        <span class="notes-item__text">${escapeHtml(noteText(note))}</span>${when}
      </button></li>`;
    })
    .join("");
  const more =
    omitted > 0
      ? `<p class="notes-panel__more">${escapeHtml(fill(t("notes.more"), { n: omitted }))}</p>`
      : "";
  const body = unread.length
    ? `<ul class="notes-list">${items}</ul>${more}`
    : `<p class="notes-panel__empty">${escapeHtml(t("notes.empty"))}</p>${more}`;
  return `<div class="notes-panel__head">
      <h2 class="notes-panel__title">${escapeHtml(t("notes.title"))}</h2>
      <button type="button" class="alert-banner__btn" data-notes-action="mark-all" ${unread.length || omitted ? "" : "disabled"}>${escapeHtml(t("notes.markAll"))}</button>
    </div>${body}`;
}

function ensurePanel() {
  let panel = document.getElementById("notes-panel");
  if (!panel) {
    panel = document.createElement("div");
    panel.id = "notes-panel";
    panel.className = "notes-panel";
    panel.setAttribute("role", "dialog");
    panel.setAttribute("aria-label", t("notes.title"));
    panel.hidden = true;
    document.body.appendChild(panel);
  }
  return panel;
}

function placePanel() {
  const bell = document.getElementById("notes-toggle");
  const panel = ensurePanel();
  if (!bell) return;
  const rect = bell.getBoundingClientRect();
  // Beside the rail, level with the bell; a phone's CSS ignores these and docks the panel under the top bar.
  panel.style.setProperty("--notes-left", `${Math.round(rect.right + 8)}px`);
  panel.style.setProperty(
    "--notes-bottom",
    `${Math.max(8, Math.round(window.innerHeight - rect.bottom))}px`,
  );
}

function renderBell(count) {
  const bell = document.getElementById("notes-toggle");
  if (!bell) return;
  let badge = bell.querySelector(".nav-badge");
  if (count <= 0) badge?.remove();
  else {
    if (!badge) {
      badge = document.createElement("span");
      badge.className = "nav-badge";
      bell.appendChild(badge);
    }
    badge.textContent = count > 99 ? "99+" : String(count);
  }
  bell.setAttribute(
    "aria-label",
    count > 0 ? fill(t("notes.unreadLabel"), { n: count }) : t("notes.title"),
  );
  bell.setAttribute("aria-expanded", String(state.panelOpen));
}

function renderAppBadge(count) {
  // Badging API: only an installed PWA on a browser that has it; failures are not interesting.
  try {
    if (count > 0) navigator.setAppBadge?.(count)?.catch?.(() => {});
    else navigator.clearAppBadge?.()?.catch?.(() => {});
  } catch {
    // Not supported here.
  }
}

// The tab icon with a scarlet dot, drawn once per page load and cached; the original href is put back when nothing is unread.
const favicon = { link: null, original: null, withDot: null };

function paintFavicon(count) {
  const link = (favicon.link ??= document.querySelector('link[rel="icon"]'));
  if (!link) return;
  favicon.original ??= link.getAttribute("href");
  if (count <= 0) {
    if (link.getAttribute("href") !== favicon.original) {
      link.setAttribute("href", favicon.original);
      link.removeAttribute("type");
    }
    return;
  }
  const apply = () => {
    link.setAttribute("href", favicon.withDot);
    link.setAttribute("type", "image/png");
  };
  if (favicon.withDot) return apply();
  const img = new Image();
  const draw = (hasImage) => {
    try {
      const canvas = document.createElement("canvas");
      canvas.width = canvas.height = 64;
      const ctx = canvas.getContext("2d");
      if (hasImage) ctx.drawImage(img, 0, 0, 64, 64);
      ctx.beginPath();
      ctx.arc(47, 17, 15, 0, Math.PI * 2);
      ctx.fillStyle = "#e5322d";
      ctx.fill();
      ctx.lineWidth = 4;
      ctx.strokeStyle = "#ffffff";
      ctx.stroke();
      favicon.withDot = canvas.toDataURL("image/png");
      apply();
    } catch {
      // A browser that will not read the icon back (or has no canvas): the title prefix still says it.
    }
  };
  img.onload = () => draw(true);
  img.onerror = () => draw(false);
  img.src = favicon.original;
}

function render() {
  const banners = decideBanners(state.alerts, { hideStopped: hideStopped() });
  ensureContainer().innerHTML = banners.map(bannerHtml).join("");
  const unread = unreadNotes(state.alerts, loadStored().read);
  const panel = ensurePanel();
  panel.hidden = !state.panelOpen;
  if (state.panelOpen) {
    panel.innerHTML = panelHtml(unread);
    placePanel();
  }
  renderBell(unread.length);
  document.title = titleWithCount(state.baseTitle, unread.length);
  renderAppBadge(unread.length);
  paintFavicon(unread.length);
}

async function poll() {
  // No token yet (page load before the silent refresh finished) or signed out: nothing to ask, and no per-account key to use.
  // A HIDDEN tab polls too, on purpose: the tab-icon dot and the "(N)" in the title exist for exactly the person who is looking at another tab.
  // Skipping hidden tabs (the first version did) meant they appeared only once the tab was clicked, when the bell is in plain sight anyway.
  // Browsers slow a background tab's timer down to about once a minute, which matches POLL_MS; a phone may freeze the page entirely (only Web Push can reach that).
  if (getCurrentUserId() === null) return;
  const stored = loadStored();
  const query = stored.floor
    ? `?notes_since=${encodeURIComponent(stored.floor)}`
    : "";
  let body;
  try {
    const res = await apiFetch(`/api/alerts${query}`);
    if (!res.ok) return; // Keep what is shown; the next tick tries again.
    body = await res.json();
  } catch {
    return;
  }
  if (!stored.floor) {
    // First run on this browser: nothing is "new" yet.
    saveStored({ floor: body.server_time, read: [] });
  }
  if (body.archiver === "running") setHideStopped(false);
  state.alerts = body;
  render();
}

function closePanel({ focusBell = false } = {}) {
  if (!state.panelOpen) return;
  state.panelOpen = false;
  render();
  if (focusBell) document.getElementById("notes-toggle")?.focus();
}

/** Click a nav tab (the app has no router for tabs; the nav buttons are the way). */
function goToTab(view) {
  document.querySelector(`.app-nav__link[data-view="${view}"]`)?.click();
}

/** Run `action` once `selector` exists (a tab draws its content a moment after it is shown).
 *  Gives up after about two seconds. */
function whenPresent(selector, action, tries = 20) {
  const el = document.querySelector(selector);
  if (el) action(el);
  else if (tries > 0)
    setTimeout(() => whenPresent(selector, action, tries - 1), 100);
}

function openNote(note) {
  markRead([note.id]);
  closePanel();
  const target = noteTarget(note);
  if (target.to === "chat") {
    goToTab("chats");
    if (location.hash !== target.hash) location.hash = target.hash;
  } else if (target.to === "admin") {
    document.getElementById("admin-nav-link")?.click();
  } else if (target.to === "backfill") {
    goToTab("backfill");
  } else {
    goToTab("settings");
    whenPresent('.settings-tile[data-sheet="files"]', (tile) => tile.click());
  }
}

function onClick(event) {
  const target = event.target;
  if (!(target instanceof Element)) return;

  if (target.closest("#notes-toggle")) {
    state.panelOpen = !state.panelOpen;
    render();
    return;
  }
  if (state.panelOpen && !target.closest("#notes-panel")) closePanel();

  // Opening the "Deleted" list in the Chats panel is looking at the deletions, however the person got there.
  if (target.closest('.cv-switch__btn[data-mode="deleted"]')) {
    markRead(
      unreadNotes(state.alerts, loadStored().read)
        .filter((n) => n.kind === "deleted")
        .map((n) => n.id),
    );
    return;
  }

  const noteButton = target.closest("[data-note-id]");
  if (noteButton) {
    const note = (state.alerts?.notes ?? []).find(
      (n) => n.id === noteButton.dataset.noteId,
    );
    if (note) openNote(note);
    return;
  }
  if (target.closest('[data-notes-action="mark-all"]')) {
    markAllRead();
    closePanel(); // everything is read: nothing left to look at, so the pop-up gets out of the way
    return;
  }

  const button = target.closest("[data-alert-action]");
  if (!button) return;
  const action = button.dataset.alertAction;
  if (action === "hide-stopped") {
    setHideStopped(true);
    render();
  } else if (action === "start") {
    // The nav's own Start/Stop button already handles confirmation, errors and the "fix your archive" links: use it rather than repeat them.
    document.getElementById("archiver-toggle")?.click();
    setTimeout(poll, 4000);
  } else if (action === "open-settings") {
    goToTab("settings");
  }
}

/** Start polling. Safe to call twice. */
function startAlerts() {
  if (state.started) return;
  state.started = true;
  state.baseTitle = document.title;
  document.addEventListener("click", onClick);
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape") closePanel({ focusBell: true });
  });
  window.addEventListener("resize", () => {
    if (state.panelOpen) placePanel();
  });
  document.addEventListener("visibilitychange", () => {
    if (!document.hidden) poll();
  });
  document.addEventListener("televault:langchange", () => {
    state.baseTitle = document.title;
    render();
  });
  // The first poll cannot succeed before sign-in resolves; this event is what starts it (and wipes the screen on sign-out).
  document.addEventListener("televault:authchange", (event) => {
    if (event.detail?.state === "in") poll();
    else {
      state.alerts = null;
      state.panelOpen = false;
      render();
    }
  });
  state.timer = setInterval(poll, POLL_MS);
  poll();
}

export {
  startAlerts,
  decideBanners,
  unreadNotes,
  titleWithCount,
  noteText,
  noteTarget,
  noteHasTime,
  POLL_MS,
};
