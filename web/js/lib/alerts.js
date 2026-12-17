/**
 * In-app alerts: what is worth interrupting the person for while the app is open.
 *
 * Asks GET /api/alerts about once a minute (api/routes/alerts.py decides what counts) and shows the answer in four places:
 *   - floating banners (top right on a computer, full width on a phone): new deleted messages, "not saving", "Telegram ended the session";
 *   - a badge on the Chats nav item with the number of new deleted messages;
 *   - the page title, "(3) TeleVault", so a pinned or background tab shows it;
 *   - the icon badge of an installed PWA (Badging API, where the browser has it).
 *
 * "New" means flagged as deleted after the last moment THIS BROWSER looked.
 * That moment is kept in localStorage per account (`televault:deleted-seen:<user id>`) and is always a SERVER time (`server_time` of an answer),
 * never the device's own clock.
 * Per browser on purpose: the phone and the laptop each tell you what they have not shown you yet.
 * The first run on a browser has no moment yet: it takes the server's time and shows nothing,
 * so installing the app on a new device does not announce the whole history as news.
 *
 * Nothing here is a Web Push notification: it works only while the app is open.
 * Push needs a push service, keys and (on real phones) HTTPS, and is a separate step.
 *
 * The decisions (which banners, what title) are pure functions at the top so they can be tested without a browser;
 * the DOM part is below them.
 */

import { t } from "../i18n.js";
import { apiFetch, getCurrentUserId } from "./auth.js";
import { escapeHtml } from "./dom.js";

const POLL_MS = 60000;
const SEEN_KEY_PREFIX = "televault:deleted-seen:";
const HIDE_STOPPED_KEY = "televault:alert-hide-stopped";

/** Replaces {name} placeholders (the same small helper the other views use). */
const fill = (text, values) =>
  text.replace(/\{(\w+)\}/g, (_, k) => String(values[k] ?? ""));

/**
 * Which banners to show for an /api/alerts answer.
 * @param {{deleted_count: number|null, archiver: string}|null} alerts the last answer, or null before the first one
 * @param {{hideStopped?: boolean}} [prefs] what the person already dismissed in this tab
 * @returns {string[]} banner ids, most important first: "session_ended", "stopped", "deleted"
 */
function decideBanners(alerts, prefs = {}) {
  if (!alerts) return [];
  const banners = [];
  if (alerts.archiver === "session_ended") banners.push("session_ended");
  else if (alerts.archiver === "stopped" && !prefs.hideStopped)
    banners.push("stopped");
  if (typeof alerts.deleted_count === "number" && alerts.deleted_count > 0)
    banners.push("deleted");
  return banners;
}

/** "(3) TeleVault" for 3 new, plain "TeleVault" for none.
 *  Any earlier "(n) " prefix is replaced, never stacked. */
function titleWithCount(baseTitle, count) {
  const clean = baseTitle.replace(/^\(\d+\)\s+/, "");
  return count > 0 ? `(${count}) ${clean}` : clean;
}

/** The number the badge and title show: new deleted messages only (a state like "not saving" is a banner, not a count). */
function badgeCount(alerts) {
  return alerts && typeof alerts.deleted_count === "number"
    ? alerts.deleted_count
    : 0;
}

// ---------------------------------------------------------------------------
// DOM part
// ---------------------------------------------------------------------------

const state = {
  alerts: null,
  baseTitle: "",
  timer: null,
  started: false,
};

/** localStorage can be missing or throw (private windows): every access is wrapped and the feature degrades to "nothing seen yet". */
function readSeen() {
  try {
    return localStorage.getItem(SEEN_KEY_PREFIX + getCurrentUserId());
  } catch {
    return null;
  }
}

function writeSeen(iso) {
  try {
    localStorage.setItem(SEEN_KEY_PREFIX + getCurrentUserId(), iso);
  } catch {
    // Without storage the badge simply cannot be cleared across reloads; it still clears for this page.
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

/** The person has looked: everything up to the server's last answer counts as seen. */
function markSeen() {
  if (!state.alerts) return;
  writeSeen(state.alerts.server_time);
  state.alerts = { ...state.alerts, deleted_count: 0, deleted_latest_at: null };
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
  const n = badgeCount(state.alerts);
  const button = (action, label) =>
    `<button type="button" class="alert-banner__btn" data-alert-action="${action}">${escapeHtml(label)}</button>`;
  if (id === "deleted") {
    return `<div class="alert-banner alert-banner--deleted" data-alert="deleted">
      <p class="alert-banner__text">${escapeHtml(fill(t("alerts.deleted"), { n }))}</p>
      <div class="alert-banner__buttons">${button("show-deleted", t("alerts.show"))}${button("dismiss-deleted", t("alerts.dismiss"))}</div>
    </div>`;
  }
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

function renderNavBadge(count) {
  const link = document.querySelector('.app-nav__link[data-view="chats"]');
  if (!link) return;
  let badge = link.querySelector(".nav-badge");
  if (count <= 0) {
    badge?.remove();
    return;
  }
  if (!badge) {
    badge = document.createElement("span");
    badge.className = "nav-badge";
    link.appendChild(badge);
  }
  badge.textContent = count > 99 ? "99+" : String(count);
  badge.setAttribute("title", fill(t("alerts.deleted"), { n: count }));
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

function render() {
  const banners = decideBanners(state.alerts, { hideStopped: hideStopped() });
  ensureContainer().innerHTML = banners.map(bannerHtml).join("");
  const count = badgeCount(state.alerts);
  renderNavBadge(count);
  document.title = titleWithCount(state.baseTitle, count);
  renderAppBadge(count);
}

async function poll() {
  // No token yet (page load before the silent refresh finished) or signed out: nothing to ask, and no per-account "seen" key to use.
  if (document.hidden || getCurrentUserId() === null) return;
  const seen = readSeen();
  const query = seen ? `?deleted_since=${encodeURIComponent(seen)}` : "";
  let body;
  try {
    const res = await apiFetch(`/api/alerts${query}`);
    if (!res.ok) return; // Keep what is shown; the next tick tries again.
    body = await res.json();
  } catch {
    return;
  }
  if (!seen) {
    // First run on this browser: nothing is "new" yet.
    writeSeen(body.server_time);
    body.deleted_count = 0;
  }
  if (body.archiver === "running") setHideStopped(false);
  state.alerts = body;
  render();
}

function onClick(event) {
  const target = event.target;
  if (!(target instanceof Element)) return;

  // Opening the "Deleted" list in the Chats panel is looking at them, however the person got there.
  if (target.closest('.cv-switch__btn[data-mode="deleted"]')) {
    markSeen();
    return;
  }

  const button = target.closest("[data-alert-action]");
  if (!button) return;
  const action = button.dataset.alertAction;
  if (action === "show-deleted") {
    document.querySelector('.app-nav__link[data-view="chats"]')?.click();
    document.querySelector('.cv-switch__btn[data-mode="deleted"]')?.click(); // also marks them seen (above)
    markSeen();
  } else if (action === "dismiss-deleted") {
    markSeen();
  } else if (action === "hide-stopped") {
    setHideStopped(true);
    render();
  } else if (action === "start") {
    // The nav's own Start/Stop button already handles confirmation, errors and the "fix your archive" links: use it rather than repeat them.
    document.getElementById("archiver-toggle")?.click();
    setTimeout(poll, 4000);
  } else if (action === "open-settings") {
    document.querySelector('.app-nav__link[data-view="settings"]')?.click();
  }
}

/** Start polling.
 *  Safe to call twice. */
function startAlerts() {
  if (state.started) return;
  state.started = true;
  state.baseTitle = document.title;
  document.addEventListener("click", onClick);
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
      render();
    }
  });
  state.timer = setInterval(poll, POLL_MS);
  poll();
}

export { startAlerts, decideBanners, titleWithCount, badgeCount, POLL_MS };
