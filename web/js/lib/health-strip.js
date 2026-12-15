/**
 * The account's health report as the compact status strip at the top of Settings.
 *
 * History: this used to be the "Health" tab (views/health.js).
 * Its whole content was four lines (database readable, Telegram session, message count, a message), which left a wide screen almost empty,
 * and it is account status rather than a feature - so it moved to the top of Settings, next to the Telegram tiles it describes, and the tab was removed.
 *
 * Fetches GET /api/health (via apiFetch, so the backend resolves THIS account's own archive - see api/routes/health.py's module docstring)
 * and renders the API's own liveness report: whether the caller's archive is attached and readable, whether a Telethon session exists,
 * and the archived message count.
 * See api/routes/health.py for exactly what each check does and doesn't cover
 * (notably: it does NOT confirm the userbot is currently connected to Telegram - that needs IPC).
 *
 * This module only fetches and builds markup; views/settings.js owns the state, the Refresh button and the 30 s quiet refresh.
 */

import { t } from "../i18n.js";
import { apiFetch } from "./auth.js";
import { describeError } from "./errors.js";
import { archiveFixLink } from "./archive-error.js";
import { escapeHtml } from "./dom.js";

/**
 * Fetch the health report.
 *
 * Never throws: the strip must stay usable when the request fails.
 * health.py always answers 200, even when status is "degraded" (the body carries the real state, not the HTTP status),
 * so a non-200 means something more serious, e.g. an expired session that apiFetch could not silently refresh.
 *
 * @returns {Promise<{ type: "data", data: object } | { type: "error", message: string }>}
 */
async function fetchHealth() {
  try {
    const res = await apiFetch("/api/health");
    if (!res.ok) {
      const body = await res.json().catch(() => ({}));
      return { type: "error", message: describeError(body.detail) };
    }
    return { type: "data", data: await res.json() };
  } catch {
    return { type: "error", message: t("common.error") };
  }
}

/**
 * One passed/failed check.
 * A failed check is a red "No" badge, a passed one a green ✓ of the same shape: the two differ in colour AND glyph/word, so neither mark is the only signal.
 * Both carry text a screen reader can say ("No" is real text, the ✓ has an aria-label of "Yes").
 */
function checkItem(label, passed) {
  return `
    <li class="health-check">
      <span class="health-check__mark">${
        passed
          ? `<span class="health-check__yes" role="img" aria-label="${t("health.yes")}">✓</span>`
          : `<span class="health-check__no">${t("health.no")}</span>`
      }</span>
      <span>${label}</span>
    </li>`;
}

/**
 * Build the strip.
 *
 * @param {{ type: "loading" } | { type: "error", message: string } | { type: "data", data: object }} state
 * @returns {string} HTML for the whole strip; its id is stable so the caller can swap it in place.
 */
function renderHealthStrip(state) {
  const refresh = `<button id="health-refresh" class="health-refresh-btn" type="button">${t("health.refresh")}</button>`;

  if (state.type === "loading") {
    return `<section class="settings-status" id="health-strip"><span class="settings-help">${t("common.loading")}</span></section>`;
  }
  if (state.type === "error") {
    return `<section class="settings-status" id="health-strip"><span class="settings-help">${escapeHtml(state.message)}</span>${refresh}</section>`;
  }

  const data = state.data;
  const statusLabel =
    data.status === "ok" ? t("health.statusOk") : t("health.statusDegraded");

  // session_ended: a session is saved but Telegram has rejected it - a third state, because "found" would read as healthy.
  const sessionItem = data.session_ended
    ? checkItem(t("health.sessionEnded"), false)
    : checkItem(t("health.sessionExists"), data.session_exists);
  const sessionMessage = data.session_ended
    ? `<p class="health-archive-message health-archive-message--urgent">${t("health.sessionEndedHelp")} <a href="/telegram-setup.html" class="settings-fix-link">${t("health.relink")}</a></p>`
    : data.session_exists
      ? `<p class="settings-help health-session-note">${t("health.sessionExistsNote")}</p>`
      : "";

  // An account with no archive database at all has not FAILED a check, there is simply nothing to check yet:
  // a neutral "·" instead of a red "No" that would read as "your database is broken".
  // "unavailable" (transient) and "misconfigured" (permanent, admin-only fix) ARE failures and keep the "No".
  const dbItem =
    data.archive_status === "unattached"
      ? `
    <li class="health-check health-check--info">
      <span class="health-check__mark" aria-hidden="true">·</span>
      <span>${t("health.dbNotSetUp")}</span>
    </li>`
      : checkItem(t("health.dbReadable"), data.db_readable);

  // Why the database check did not pass decides the wording:
  // "unattached" is the only self-fixable one (finish the setup wizard), so it alone gets a link (same split as lib/archive-error.js);
  // "unavailable" is a transient outage (nothing to click, just wait);
  // "misconfigured" can never be fixed by retrying, so it is an "administrator, now" message, not a "retry" one.
  // "ok" is the only case with a real message count.
  const fix = archiveFixLink({ reason: "archive_unattached" });
  const archiveMessage =
    data.archive_status === "unattached"
      ? `<p class="health-archive-message">${t("health.unattached")} <a href="${fix.href}" class="settings-fix-link">${fix.label}</a></p>`
      : data.archive_status === "unavailable"
        ? `<p class="health-archive-message">${t("health.unavailable")}</p>`
        : data.archive_status === "misconfigured"
          ? `<p class="health-archive-message health-archive-message--urgent">${t("health.misconfigured")}</p>`
          : "";
  const countItem =
    data.archive_status === "ok"
      ? `<li class="health-check health-check--count">${t("health.messageCount")}: <span class="health-message-count">${Number(data.db_message_count).toLocaleString()}</span></li>`
      : "";

  return `
    <section class="settings-status" id="health-strip">
      <span class="info-badge">${statusLabel}</span>
      <ul class="health-check-list">${dbItem}${sessionItem}${countItem}</ul>
      ${refresh}
      ${sessionMessage}${archiveMessage}
    </section>`;
}

export { fetchHealth, renderHealthStrip };
