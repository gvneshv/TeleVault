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

/** The bounds of the limit editor: the same as the server's (utils/validation.py MEDIA_LIMIT_MIN_GB / MEDIA_LIMIT_MAX_GB). */
const LIMIT_MIN_GB = 1;
const LIMIT_MAX_GB = 100000;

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

/** The big block: TeleVault's own share (files + databases) against the budget or the whole disk, then the whole disk's own numbers. */
function renderServerBlock(server) {
  const mine = server.accounts_files_bytes + server.databases_bytes;
  // With a budget the share is measured against it ("this is what TeleVault may take"); without one, against the whole disk.
  const hasBudget = server.budget_bytes != null;
  const capacity = hasBudget ? server.budget_bytes : server.total_bytes;
  const sharePercent = percentOf(mine, capacity);
  const shareLevel = usageLevel(sharePercent);
  const shareText = fill(
    t(hasBudget ? "admin.storageShareBudget" : "admin.storageShareDisk"),
    {
      used: formatBytes(mine),
      capacity: formatBytes(capacity),
      percent: sharePercent,
    },
  );
  const shareWord = levelWord(shareLevel);
  const breakdown = fill(t("admin.storageBreakdown"), {
    files: formatBytes(server.accounts_files_bytes),
    databases: formatBytes(server.databases_bytes),
  });

  const diskPercent = percentOf(server.used_bytes, server.total_bytes);
  const diskLevel = usageLevel(diskPercent);
  const diskText = fill(t("admin.storageServerLine"), {
    used: formatBytes(server.used_bytes),
    total: formatBytes(server.total_bytes),
    free: formatBytes(server.free_bytes),
    percent: diskPercent,
  });
  const diskWord = levelWord(diskLevel, true);
  return `
    <div class="admin-storage__server">
      <h3 class="files-usage__title">${t("admin.storageShareTitle")}</h3>
      ${bar(sharePercent, shareLevel, shareText)}
      <p class="settings-help">${escapeHtml(shareText)}${shareWord ? ` <strong>${escapeHtml(shareWord)}</strong>` : ""}</p>
      <p class="settings-help">${escapeHtml(breakdown)}</p>
    </div>
    <div class="admin-storage__server">
      <h3 class="files-usage__title">${t("admin.storageServerTitle")}</h3>
      ${bar(diskPercent, diskLevel, diskText)}
      <p class="settings-help">${escapeHtml(diskText)}${diskWord ? ` <strong>${escapeHtml(diskWord)}</strong>` : ""}</p>
      <p class="settings-help">${t("admin.storageDiskNote")}</p>
    </div>`;
}

/** The inline editor that replaces a row's "Change limit" button.
 *  The number is whole GB, counted like MEDIA_ACCOUNT_LIMIT_GB. */
function renderLimitEditor(user, busy) {
  const current = Math.max(1, Math.round(user.limit_bytes / 1024 ** 3));
  const reset = user.limit_is_custom
    ? `<button type="button" class="modal__btn" data-limit-reset="${user.id}" ${busy ? "disabled" : ""}>${t("admin.limitUseDefault")}</button>`
    : "";
  return `
    <form class="admin-limit-form" data-limit-form="${user.id}">
      <label class="admin-limit-form__label">${t("admin.limitLabel")}
        <input type="number" inputmode="numeric" min="${LIMIT_MIN_GB}" max="${LIMIT_MAX_GB}" step="1" value="${current}" required ${busy ? "disabled" : ""} />
      </label>
      <span class="admin-limit-form__buttons">
        <button type="submit" class="modal__btn modal__btn--primary" ${busy ? "disabled" : ""}>${t("admin.limitSave")}</button>
        ${reset}
        <button type="button" class="modal__btn" data-limit-cancel ${busy ? "disabled" : ""}>${t("admin.limitCancel")}</button>
      </span>
    </form>`;
}

function renderUserRow(user, ui) {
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
  const custom = user.limit_is_custom
    ? ` <span class="info-badge">${t("admin.limitCustomBadge")}</span>`
    : "";
  const editing = ui.editingId === user.id;
  const control = editing
    ? renderLimitEditor(user, ui.busyId === user.id)
    : `<button type="button" class="modal__btn" data-limit-edit="${user.id}">${t("admin.limitChange")}</button>`;
  // "Remove files" (POST /api/admin/users/{id}/wipe-files): only for an account that has an archive and is not an admin (the server refuses admins,
  // including the caller's own account, with a 400 - a button there could only fail).
  // Its typed confirmation lives in views/admin.js.
  const wipe =
    user.has_archive && !user.is_admin
      ? `<button type="button" class="modal__btn" data-wipe-files="${user.id}" data-username="${escapeHtml(user.username)}" ${ui.wipeBusyId === user.id ? "disabled" : ""}>${t("admin.wipeFilesButton")}</button>`
      : "";
  return `
    <li class="admin-storage-row admin-storage-row--${level}">
      <div class="admin-user-row__top"><span class="admin-user-row__name">${escapeHtml(user.username)}</span>${locked}${custom}</div>
      ${bar(user.files_percent, level, `${user.username}: ${files}`)}
      <div class="admin-user-row__meta">${escapeHtml(files)}${word ? ` · <strong>${escapeHtml(word)}</strong>` : ""} · ${escapeHtml(db)}</div>
      <div class="admin-storage-row__actions">${control}${wipe}</div>
    </li>`;
}

/**
 * The inside of the Storage card for a loaded result.
 * @param {{server: object, default_limit_bytes: number, users: object[]}} data the response of GET /api/admin/storage
 * @param {{editingId?: number|null, busyId?: number|null, wipeBusyId?: number|null}} [ui] which account's limit editor is open, whether it is saving,
 *   and which account's files are being removed right now
 */
function renderStorageBody(data, ui = {}) {
  const rows = data.users.map((u) => renderUserRow(u, ui)).join("");
  const note = fill(t("admin.storageLimitNote"), {
    default: formatBytes(data.default_limit_bytes),
  });
  return `
    ${renderServerBlock(data.server)}
    <h3 class="files-usage__title">${t("admin.storageAccountsTitle")}</h3>
    <ul class="admin-user-list">${rows}</ul>
    <p class="settings-help">${escapeHtml(note)}</p>`;
}

export {
  renderStorageBody,
  usageLevel,
  percentOf,
  NEAR_PERCENT,
  LIMIT_MIN_GB,
  LIMIT_MAX_GB,
};
