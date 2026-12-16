/**
 * The admin's Storage card: how full the server disk is and what every account takes (GET /api/admin/storage).
 *
 * Pure markup builders, split out of views/admin.js so they can be run under Node in tests.
 * Loaded only by admin.js (so, like it, only ever fetched for the admin account) and therefore NOT in sw.js's SHELL_FILES.
 *
 * The state is never colour alone: a row near or over the limit also says so in words ("Near the limit" / "Over the limit"),
 * because a bar tinted red is invisible to a colour-blind admin.
 */

import { t } from "../i18n.js";
import { escapeHtml } from "./dom.js";
import { formatBytes } from "./media-view.js";

/** Fills {name} placeholders in a translated string (the same small helper settings.js uses for its own numbers). */
const fill = (text, values) =>
  text.replace(/\{(\w+)\}/g, (_, k) => String(values[k] ?? ""));

/** At or above this share of the limit (or of the disk) a row is flagged "near". */
const NEAR_PERCENT = 80;

/** "ok" | "near" | "over" for a usage percentage (100 and more is over: the account's next download is refused). */
function usageLevel(percent) {
  if (percent >= 100) return "over";
  if (percent >= NEAR_PERCENT) return "near";
  return "ok";
}

/** Whole percent of `part` in `whole`, rounded down, 0 for an empty whole.
 *  Rounded DOWN so "100%" is only ever shown when it is true. */
function percentOf(part, whole) {
  if (!(whole > 0)) return 0;
  return Math.floor((part * 100) / whole);
}

function bar(percent, level, label) {
  const shown = Math.min(100, Math.max(0, percent));
  return `
    <div class="files-usage__bar" role="progressbar" aria-valuemin="0" aria-valuemax="100" aria-valuenow="${shown}" aria-label="${escapeHtml(label)}">
      <div class="files-usage__fill files-usage__fill--${level}" style="width:${shown}%"></div>
    </div>`;
}

/** The words for a warning level; a disk is "almost full", an account is "near the limit". */
function levelWord(level, disk = false) {
  if (level === "over")
    return t(disk ? "admin.storageDiskOver" : "admin.storageOver");
  if (level === "near")
    return t(disk ? "admin.storageDiskNear" : "admin.storageNear");
  return "";
}

/** The disk block: used of total, what is free, and how much of that is accounts' files. */
function renderServerBlock(server) {
  const percent = percentOf(server.used_bytes, server.total_bytes);
  // Free space is what matters for "will the next download fit", so the warning keys off it too.
  const level = usageLevel(percent);
  const text = fill(t("admin.storageServerLine"), {
    used: formatBytes(server.used_bytes),
    total: formatBytes(server.total_bytes),
    free: formatBytes(server.free_bytes),
    percent,
  });
  const word = levelWord(level, true);
  return `
    <div class="admin-storage__server">
      <h3 class="files-usage__title">${t("admin.storageServerTitle")}</h3>
      ${bar(percent, level, text)}
      <p class="settings-help">${escapeHtml(text)}${word ? ` <strong>${escapeHtml(word)}</strong>` : ""}</p>
      <p class="settings-help">${escapeHtml(fill(t("admin.storageAccountsTotal"), { size: formatBytes(server.accounts_files_bytes) }))}</p>
    </div>`;
}

function renderUserRow(user) {
  const level = usageLevel(user.files_percent);
  const word = levelWord(level);
  const files = fill(t("admin.storageUserFiles"), {
    used: formatBytes(user.files_bytes),
    limit: formatBytes(user.limit_bytes),
    percent: user.files_percent,
  });
  const db =
    user.database_bytes == null
      ? t("admin.storageNoArchive")
      : fill(t("admin.storageDatabase"), {
          size: formatBytes(user.database_bytes),
        });
  const locked = user.is_locked
    ? ` <span class="info-badge admin-user-row__locked-badge">${t("admin.statusLocked")}</span>`
    : "";
  return `
    <li class="admin-storage-row admin-storage-row--${level}">
      <div class="admin-user-row__top"><span class="admin-user-row__name">${escapeHtml(user.username)}</span>${locked}</div>
      ${bar(user.files_percent, level, `${user.username}: ${files}`)}
      <div class="admin-user-row__meta">${escapeHtml(files)}${word ? ` · <strong>${escapeHtml(word)}</strong>` : ""} · ${escapeHtml(db)}</div>
    </li>`;
}

/**
 * The inside of the Storage card for a loaded result.
 * @param {{server: object, users: object[]}} data the response of GET /api/admin/storage
 */
function renderStorageBody(data) {
  const rows = data.users.map(renderUserRow).join("");
  return `
    ${renderServerBlock(data.server)}
    <h3 class="files-usage__title">${t("admin.storageAccountsTitle")}</h3>
    <ul class="admin-user-list">${rows}</ul>
    <p class="settings-help">${t("admin.storageLimitNote")}</p>`;
}

export { renderStorageBody, usageLevel, percentOf, NEAR_PERCENT };
