/**
 * Settings view.
 *
 * A hub, not a column of cards.
 * The top is a status strip (the former Health tab, lib/health-strip.js);
 * below it, tiles in three themed groups (Telegram / What is archived / Storage & cleanup).
 * A tile opens its card in a pop-up, which is a full-screen page on a phone - see SHEETS below.
 * The tab's sections, in the order the cards were built:
 *   1. A link out to the dedicated telegram-setup.html page
 *      (see that file's own module docstring for why the Telegram/archive wizard lives there instead of here).
 *   2. "Chats not archived": the ingestion blocklist (api/routes/ingest.py, policy in handlers/ingest_filter.py) -
 *      pick an already-archived chat to stop archiving it, or take one off the list.
 *      It is a cheap database read, so unlike the devices card it loads as soon as the tab opens.
 *      Only chats the archive already knows are offered: a new chat is always archived until you block it here.
 *   3. "Ignore rules": message ignore rules (api/routes/ingest.py, policy in handlers/ingest_filter.py) -
 *      a phrase, and either every chat or the chats ticked in the form.
 *      A message whose TEXT contains the phrase (ignoring case; plain substring, never a regex; captions are not matched) is no longer archived.
 *      Only future messages are affected.
 *      Loads with the tab like the blocklist card.
 *      The form's own state (what was typed, ticked, filtered) lives in settingsViewState so a re-render does not reset it;
 *      typing, ticking and filtering update the page directly instead of re-rendering,
 *      so focus and the scroll position of the chat list are never lost mid-edit.
 *      The size limits come from the server's response (max_length, max_chats, max_count) - nothing here repeats utils/validation.py's numbers.
 *   3b. "Automatic cleanup" (retention policy, api/routes/archive.py, applied by retention.py inside the archiver):
 *      delete archived messages older than N months.
 *      Irreversible, so the card never lets a number be saved blind: "Preview" asks the server how many messages WOULD go (nothing is deleted),
 *      only then can the policy be switched on, and the previewed count is sent back as the confirmation (the server counts again and refuses a stale one).
 *      Changing the months or the checkbox throws the preview away.
 *      Off by default; messages deleted in Telegram are kept unless the owner unticks the box.
 *   3c. "Files" (file-type policy, api/routes/media.py):
 *      which of photo / video / voice / audio / document are stored at all, and whether the message text is kept.
 *      One account-wide choice for the live archiver and every backfill; everything on by default.
 *      A type that is off is still recorded, just not downloaded.
 *      Plain checkboxes plus one Save button (a click on a box changes nothing by itself);
 *      the server answers with how many waiting files the change re-sorted.
 *   4. "Telegram devices": the account's Telegram sessions (the same list as Telegram's own Settings -> Devices)
 *      with buttons to end one device or every device except TeleVault's own.
 *      Every link creates a new Telegram session and nothing used to end the old ones, so they piled up.
 *
 * The devices card is deliberately NOT loaded when the tab opens: loading it connects to Telegram as the account,
 * which needs the archiver and any backfill to be stopped and shows IP addresses - a person should ask for that,
 * not have it happen (or fail with a 409) every time they glance at Settings.
 * So it starts as a single "Show my devices" button, and its list lives in memory only (never localStorage: it contains locations).
 *
 * This tab is where future account-settings features land as they're built - change password, and whatever else comes up - each as its own card.
 * Lazy-initialized by app.js on first tab open, same pattern as the other non-landing views.
 */

import { t, getCurrentLang } from "../i18n.js";
import { escapeHtml } from "../lib/dom.js";
import { formatBytes } from "../lib/media-view.js";
import { curveLoaderMarkup, startCurveLoaders } from "../lib/curve-loader.js";
import { apiFetch } from "../lib/auth.js";
import { describeError, describeSessionError } from "../lib/errors.js";
import { archiveFixLink } from "../lib/archive-error.js";
import { showAlert, showConfirm, showTypedConfirm } from "../lib/dialog.js";
import { showDismissedDialog } from "../lib/dismissed-dialog.js";
import { chatDisplayName, fetchDisplayNames } from "../lib/display-names.js";
import { fetchHealth, renderHealthStrip } from "../lib/health-strip.js";
import { isUnchanged } from "../lib/refresh.js";
import { renderIcons } from "../lib/icons.js";
import {
  chatKey,
  renderChatPicker,
  sameSelection,
  wireChatPicker,
} from "../lib/chat-picker.js";
import { clearButtonHtml } from "../lib/search-clear.js";
import {
  PushError,
  disablePush,
  enablePush,
  readPushState,
  resyncPush,
  sendTestPush,
} from "../lib/push.js";

const settingsViewState = {
  initialized: false,
  // The key of the section open in the pop-up (a SHEETS key), or null for the bare hub.
  // Kept here, not in the DOM, because renderRoot() redraws the whole page from state on every load and every action.
  sheet: null,
  // The status strip's last answer: {type: "loading"} | {type: "error", message} | {type: "data", data}.
  health: { type: "loading" },
  // Auto-read (see renderAutoReadCard).
  // `saved` is what the server holds, `selected` what is ticked right now; Save is live only while they differ.
  // `accept` is the unsaved "I understand" tick of a first-time user; once the server has an acceptance time it is never needed again.
  autoRead: {
    status: "loading", // "loading" | "ready" | "error"
    error: null,
    fix: null,
    notice: null,
    data: null,
    saved: new Set(),
    selected: new Set(),
    accept: false,
    filter: "",
    saving: false,
  },
  blocklist: {
    // null = not loaded (yet, or the load failed - see `error`), otherwise the rules from GET /api/ingest/blocklist.
    items: null,
    // Every chat as {chat_id, name} (GET /api/chats/options?include_not_archived=true: the archived ones plus the rest of the account's Telegram chat list) -
    // what the picker offers, minus what is already blocked.
    chats: [],
    // sender id -> the owner's own label (lib/display-names.js); a private chat is shown under its person's label, then Telegram's name in brackets.
    labels: new Map(),
    maxCount: null,
    loading: false,
    // The chat id (string) being blocked/unblocked, or null.
    busy: null,
    // The chats ticked in the picker (chat ids as strings) and the picker's search text;
    // kept here so a re-render (language change, a finished request) does not reset them.
    selected: new Set(),
    filter: "",
    // How many chats the last "Do not archive" press blocked (for the confirmation line).
    noticeCount: 0,
    // Whether the list of blocked chats is open.
    // Closed by default so a long list does not stretch the page (same as the ignore rules);
    // kept while the app stays open, not across a reload.
    showList: false,
    // "blocked" | "unblocked" | null: a one-line confirmation of the last change, because the list that shows it is usually closed.
    notice: null,
    error: null,
    // {href, label} when the error is one the person can fix themselves (no archive database yet), else null.
    fix: null,
  },
  ignore: {
    // null = not loaded (yet, or the load failed - see `error`), otherwise the rules from GET /api/ingest/ignore-rules.
    items: null,
    // Every chat as {chat_id, name} (GET /api/chats/options?include_not_archived=true): what the "only these chats" list offers.
    chats: [],
    // Same as blocklist.labels: the owner's own names for private chats.
    labels: new Map(),
    // {maxCount, maxLength, maxChats} from the same response; null until loaded.
    limits: null,
    loading: false,
    // "add" while a rule is being created, the rule id (string) while one is being removed, or null.
    busy: null,
    // The form, kept here so a re-render (language change, a finished request) does not reset what was typed or ticked.
    form: { pattern: "", scope: "all", chatIds: new Set(), filter: "" },
    // The list of existing rules is collapsed until asked for ("Show all rules"):
    // with a few dozen rules it pushed the rest of Settings off the screen and grew with every rule added.
    // Not remembered across page loads on purpose - collapsed is the default every time.
    showList: false,
    // "added" | "removed" | null: a one-line confirmation of the last change.
    // With the list collapsed, adding a rule would otherwise change nothing the person can see but a number on a button.
    // Cleared by the next change, by typing in the phrase field, and by opening or closing the list.
    notice: null,
    error: null,
    // {href, label} when the error is one the person can fix themselves (no archive database yet), else null.
    fix: null,
  },
  retention: {
    // null = not loaded (yet, or the load failed - see `error`), otherwise the answer of GET /api/archive/retention.
    policy: null,
    loading: false,
    // "preview" | "save" | "off" while that request runs, else null.
    busy: null,
    // The form, kept here so a re-render does not reset it.
    // Seeded once from the saved policy.
    form: { months: "6", keepDeleted: true },
    seeded: false,
    // The last preview {months, keepDeleted, count, total, oldest, newest}, or null.
    // Valid only for the form values it was made with.
    preview: null,
    // "saved" | "off" | null: a one-line confirmation of the last change.
    notice: null,
    error: null,
    // {href, label} when the error is one the person can fix themselves (no archive database yet / not migrated), else null.
    fix: null,
  },
  // Web Push for THIS device (see renderPushCard and lib/push.js).
  push: {
    // "loading" until the browser has been asked, then a lib/push.js status: "on" | "off" | "blocked" | "unsupported" | "insecure" | "ios_install".
    status: "loading",
    // "enable" | "disable" | "test" while a request runs, else null.
    busy: null,
    // A one-line result of the last action: "denied" | "testSent" | "testNotSent", or null.
    notice: null,
    error: null,
  },
  files: {
    // null = not loaded (yet, or the load failed - see `error`),
    // otherwise the answer of GET /api/media/policy ({photo, video, voice, audio, document, text}).
    policy: null,
    loading: false,
    busy: false,
    // The ticks, kept here so a re-render does not reset them.
    // Seeded from the saved policy on every load.
    form: {
      photo: true,
      video: true,
      voice: true,
      audio: true,
      document: true,
      text: true,
    },
    // {skipped, queued} of the last save, or null: a one-line confirmation.
    notice: null,
    error: null,
    // {href, label} when the error is one the person can fix themselves (not migrated yet), else null.
    fix: null,
    // The answer of GET /api/media/usage (stored_bytes, limit_bytes, counts, ...), or null when not loaded / failed.
    // Never blocks the ticks.
    usage: null,
    // Is the account's archiver running? "running" | "stopped" | null (not known).
    // Only a running archiver saves files, and Settings says so.
    archiver: null,
    // True while the "Stop saving" request runs, and how many files it took out of the queue ({n}) afterwards - a one-line result like `retried`.
    stopping: false,
    stopped: null,
    // True while the "Try again" request runs, and its one-line result ({requeued}) afterwards.
    retrying: false,
    retried: null,
    // Same for "Dismiss" (stop reporting the files that could not be saved): the request is running / how many it dismissed.
    dismissing: false,
    dismissedNow: null,
  },
  data: {
    // True while DELETE /api/archive/data runs (it can take a while on a big archive); the button is disabled meanwhile.
    busy: false,
    error: null,
  },
  devices: {
    // null = never loaded (only the "Show my devices" button), otherwise the last list from GET /api/telegram/sessions.
    list: null,
    loading: false,
    // Id of the device being ended, "others" while ending all other devices, or null.
    busy: null,
    error: null,
  },
};

/** A date-time in the UI language's own style (device sessions and blocklist entries share it). @param {string | null} iso @returns {string} */
function formatDate(iso) {
  if (!iso) return "-";
  const locale = getCurrentLang() === "uk" ? "uk-UA" : "en-US";
  try {
    return new Date(iso).toLocaleString(locale, {
      dateStyle: "medium",
      timeStyle: "short",
    });
  } catch {
    return iso;
  }
}

/** "Pixel 8" for the title, "Telegram Android 10.1" for the subtitle - either may be empty for odd sessions. */
function deviceTitle(d) {
  return d.device_model || d.platform || t("settings.deviceUnnamed");
}

function renderDeviceRow(d) {
  const busy = settingsViewState.devices.busy !== null;
  const app = [d.app_name, d.app_version].filter(Boolean).join(" ");
  const system = [d.platform, d.system_version].filter(Boolean).join(" ");
  const place = [d.country, d.region].filter(Boolean).join(", ");
  const facts = [
    app,
    system,
    place,
    d.ip,
    `${t("settings.deviceSignedIn")}: ${formatDate(d.created_at)}`,
    `${t("settings.deviceLastActive")}: ${formatDate(d.active_at)}`,
  ].filter(Boolean);

  // TeleVault's own session gets a badge and NO button: ending it is "Unlink Telegram" (setup page), and the server refuses it too.
  const action = d.current
    ? `<span class="patina-badge">${t("settings.deviceThisSession")}</span>`
    : `<button type="button" class="modal__btn modal__btn--danger" data-device-id="${escapeHtml(d.id)}" ${busy ? "disabled" : ""}>
         ${settingsViewState.devices.busy === d.id ? t("settings.deviceEnding") : t("settings.deviceEnd")}
       </button>`;

  return `
    <li class="device-row">
      <div class="device-row__body">
        <div class="device-row__name">${escapeHtml(deviceTitle(d))}</div>
        <div class="device-row__meta">${facts.map(escapeHtml).join(" · ")}</div>
      </div>
      <div class="device-row__action">${action}</div>
    </li>
  `;
}

/** "Your stored data": the one irreversible button of the page.
 *  What it removes and keeps is spelled out BEFORE the person clicks. */
function renderDataCard() {
  const s = settingsViewState.data;
  const error = s.error
    ? `<p class="settings-error" role="alert">${escapeHtml(s.error)}</p>`
    : "";
  return `
    <section class="settings-card settings-card--danger" id="data-card">
      <h2>${t("settings.dataTitle")}</h2>
      <p class="settings-help">${t("settings.dataIntro")}</p>
      <div class="settings-actions">
        <button type="button" id="data-clear" class="modal__btn modal__btn--danger" ${s.busy ? "disabled" : ""}>${s.busy ? t("settings.dataClearing") : t("settings.dataClear")}</button>
      </div>
      ${error}
    </section>
  `;
}

function renderDevicesCard() {
  const s = settingsViewState.devices;
  const busy = s.loading || s.busy !== null;

  let body = "";
  if (s.list !== null) {
    const others = s.list.filter((d) => !d.current);
    body = s.list.length
      ? `<ul class="device-list">${s.list.map(renderDeviceRow).join("")}</ul>`
      : `<p class="settings-help">${t("settings.devicesEmpty")}</p>`;
    if (others.length > 0) {
      body += `
        <button type="button" id="devices-end-others" class="modal__btn modal__btn--danger" ${busy ? "disabled" : ""}>
          ${s.busy === "others" ? t("settings.deviceEnding") : t("settings.devicesEndOthers")}
        </button>`;
    }
  }

  const error = s.error
    ? `<p class="settings-error" role="alert">${escapeHtml(s.error)}</p>`
    : "";
  const label = s.loading
    ? t("common.loading")
    : s.list === null
      ? t("settings.devicesLoad")
      : t("settings.devicesRefresh");

  return `
    <section class="settings-card settings-card--devices" id="devices-card">
      <h2>${t("settings.devicesTitle")}</h2>
      <p class="settings-help">${t("settings.devicesIntro")}</p>
      <p class="settings-help">${t("settings.devicesLogoutNote")}</p>
      <div class="settings-actions">
        <button type="button" id="devices-load" class="${s.list === null ? "modal__btn modal__btn--primary" : "settings-refresh-btn"}" ${busy ? "disabled" : ""}>${label}</button>
      </div>
      ${error}
      ${body}
    </section>
  `;
}

/**
 * A chat as the owner knows it: "label (Telegram name)" for a private chat that has a label, otherwise its name, otherwise `fallback`.
 * `labels` is the card's own copy of the owner's labels (each card loads its own); the blocklist's by default.
 */
function labelled(chat, fallback, labels = settingsViewState.blocklist.labels) {
  const name = chat.name || "";
  const label = chatDisplayName(labels, chat, "");
  if (!label) return name || fallback;
  return name ? `${label} (${name})` : label;
}

/** One blocked chat: its name (as it was when blocked), id and date, and the button that lifts the block. */
function renderBlockedRow(rule) {
  const s = settingsViewState.blocklist;
  const id = String(rule.chat_id);
  const busy = s.busy !== null || s.loading;
  const facts = [
    `ID ${id}`,
    `${t("settings.blocklistBlockedOn")}: ${formatDate(rule.blocked_at)}`,
  ];
  return `
    <li class="device-row">
      <div class="device-row__body">
        <div class="device-row__name">${escapeHtml(labelled(rule, t("settings.blocklistUnnamed")))}</div>
        <div class="device-row__meta">${facts.map(escapeHtml).join(" · ")}</div>
      </div>
      <div class="device-row__action">
        <button type="button" class="modal__btn" data-unblock-id="${escapeHtml(id)}" ${busy ? "disabled" : ""}>
          ${s.busy === id ? t("settings.blocklistRemoving") : t("settings.blocklistRemove")}
        </button>
      </div>
    </li>
  `;
}

/** One line confirming the last block or unblock (always in the markup, hidden when empty, so it can be cleared without a re-render). */
function renderBlocklistNotice() {
  const s = settingsViewState.blocklist;
  const key = {
    blocked:
      s.noticeCount > 1
        ? "settings.blocklistBlockedMany"
        : "settings.blocklistBlocked",
    unblocked: "settings.blocklistUnblocked",
  }[s.notice ?? ""];
  const text = key ? t(key).replace("{n}", String(s.noticeCount)) : "";
  return `<p class="settings-help ignore-notice" id="blocklist-notice" role="status" ${key ? "" : "hidden"}>${text}</p>`;
}

/** The label of the show/hide button: the count belongs on the closed state, where the chats themselves are out of sight. */
function blocklistToggleLabel() {
  const s = settingsViewState.blocklist;
  return s.showList
    ? t("settings.blocklistHide")
    : t("settings.blocklistShowAll").replace(
        "{n}",
        String(s.items?.length ?? 0),
      );
}

/**
 * The blocked chats behind a "Show all blocked chats (N)" button - the same pattern as the ignore rules.
 * The list is always in the markup and only hidden, so aria-controls points at a real element and opening it needs no re-render (the button keeps focus).
 */
function renderBlockedList() {
  const s = settingsViewState.blocklist;
  return `
    <button type="button" class="ignore-toggle" id="blocklist-toggle" aria-expanded="${s.showList}" aria-controls="blocklist-list">${escapeHtml(blocklistToggleLabel())}</button>
    <ul class="device-list" id="blocklist-list" ${s.showList ? "" : "hidden"}>${(s.items ?? []).map(renderBlockedRow).join("")}</ul>
  `;
}

function renderBlocklistCard() {
  const s = settingsViewState.blocklist;
  const busy = s.busy !== null || s.loading;

  const error = s.error
    ? `<p class="settings-error" role="alert">${escapeHtml(s.error)}${
        s.fix
          ? ` <a href="${s.fix.href}" class="settings-fix-link">${escapeHtml(s.fix.label)}</a>`
          : ""
      }</p>`
    : "";

  let body =
    s.loading && s.items === null
      ? `<p class="settings-help">${t("common.loading")}</p>`
      : "";
  if (s.items !== null) {
    const blockedIds = new Set(s.items.map((r) => String(r.chat_id)));
    const choices = s.chats.filter((c) => !blockedIds.has(String(c.chat_id)));
    // A stale tick (the chat was just blocked, or vanished from the list) must not stay selected.
    const offered = new Set(choices.map((c) => chatKey(c.chat_id)));
    for (const id of [...s.selected])
      if (!offered.has(id)) s.selected.delete(id);
    // The picker lists a chat under the owner's own label (private chats), like the rest of this card.
    const named = choices.map((c) => ({
      ...c,
      name: labelled(c, `ID ${c.chat_id}`),
    }));

    body = choices.length
      ? `<fieldset class="backfill-chats blocklist-picker" id="blocklist-picker" ${busy ? "disabled" : ""}>
           <legend>${t("settings.blocklistChatLabel")}</legend>
           ${renderChatPicker(named, s.selected, s.filter, "blocklist", { includePrivate: true })}
           <p class="backfill-chats__count" id="blocklist-count"></p>
         </fieldset>
         <div class="settings-actions">
           <button type="button" id="blocklist-add" class="modal__btn modal__btn--primary" ${busy || s.selected.size === 0 ? "disabled" : ""}>
             ${s.busy === "add" ? t("settings.blocklistAdding") : t("settings.blocklistAdd")}
           </button>
         </div>`
      : `<p class="settings-help">${t("settings.blocklistNoChats")}</p>`;

    body += renderBlocklistNotice();
    body += s.items.length
      ? renderBlockedList()
      : `<p class="settings-help">${t("settings.blocklistEmpty")}</p>`;
  }

  return `
    <section class="settings-card settings-card--blocklist" id="blocklist-card">
      <h2>${t("settings.blocklistTitle")}</h2>
      <p class="settings-help">${t("settings.blocklistIntro")}</p>
      ${error}
      ${body}
    </section>
  `;
}

/**
 * The sections of the hub.
 *
 * Settings used to be one tall column of cards of different widths.
 * It is now a hub of tiles grouped by theme; each tile opens its card in a pop-up (a full-screen page on a phone, see .settings-sheet in base.css).
 * The cards themselves (their markup, state and handlers) are unchanged: the open one is simply drawn inside the sheet.
 * Only the OPEN section is rendered and wired, so a closed card costs nothing and can never act on elements that are not there.
 *
 * `summary()` is the one line under a tile's title, built from state the card already loads (it is "" until that state arrives).
 */
const SHEETS = {
  devices: {
    title: "settings.devicesTitle",
    render: () => renderDevicesCard(),
    attach: (root) => attachDevicesHandlers(root),
    // The device list is deliberately not loaded with the page (see the module docstring), so there is nothing live to summarise.
    summary: () => t("settings.tileDevices"),
  },
  blocklist: {
    title: "settings.blocklistTitle",
    render: () => renderBlocklistCard(),
    attach: (root) => attachBlocklistHandlers(root),
    summary: () => {
      const items = settingsViewState.blocklist.items;
      if (items === null) return "";
      return items.length === 0
        ? t("settings.tileNone")
        : t("settings.tileBlocklist").replace("{n}", String(items.length));
    },
  },
  ignore: {
    title: "settings.ignoreTitle",
    render: () => renderIgnoreCard(),
    attach: (root) => attachIgnoreHandlers(root),
    summary: () => {
      const items = settingsViewState.ignore.items;
      if (items === null) return "";
      return items.length === 0
        ? t("settings.tileNone")
        : t("settings.tileIgnore").replace("{n}", String(items.length));
    },
  },
  files: {
    title: "settings.filesTitle",
    render: () => renderFilesCard(),
    attach: (root) => attachFilesHandlers(root),
    summary: () => {
      const policy = settingsViewState.files.policy;
      if (policy === null) return "";
      const on = FILE_KINDS.filter((k) => policy[k] ?? true).length;
      return t("settings.tileFiles")
        .replace("{n}", String(on))
        .replace("{total}", String(FILE_KINDS.length));
    },
  },
  notifications: {
    title: "settings.pushTitle",
    render: () => renderPushCard(),
    attach: (root) => attachPushHandlers(root),
    summary: () => {
      const status = settingsViewState.push.status;
      if (status === "loading") return "";
      return t(
        status === "on" ? "settings.tilePushOn" : "settings.tilePushOff",
      );
    },
  },
  autoread: {
    title: "settings.autoReadTitle",
    render: () => renderAutoReadCard(),
    attach: (root) => attachAutoReadHandlers(root),
    summary: () => {
      const a = settingsViewState.autoRead;
      if (a.status !== "ready") return "";
      return a.saved.size === 0
        ? t("settings.tileAutoReadOff")
        : t("settings.tileAutoRead").replace("{n}", String(a.saved.size));
    },
  },
  retention: {
    title: "settings.retentionTitle",
    render: () => renderRetentionCard(),
    attach: (root) => attachRetentionHandlers(root),
    summary: () =>
      settingsViewState.retention.policy === null ? "" : retentionStatusText(),
  },
  data: {
    title: "settings.dataTitle",
    render: () => renderDataCard(),
    attach: (root) => attachDataHandlers(root),
    summary: () => t("settings.tileData"),
    danger: true,
  },
};

/** The hub's layout: groups of tiles, in reading order. "connection" is not a sheet: it leads to the telegram-setup.html wizard (see renderTile). */
const SETTINGS_GROUPS = [
  {
    title: "settings.groupTelegram",
    tiles: ["connection", "devices", "autoread"],
  },
  { title: "settings.groupArchived", tiles: ["blocklist", "ignore", "files"] },
  { title: "settings.groupNotifications", tiles: ["notifications"] },
  { title: "settings.groupStorage", tiles: ["retention", "data"] },
];

/** One line for the Telegram-connection tile, from the status strip's data ("" until it has arrived). */
function connectionSummary() {
  const h = settingsViewState.health;
  if (h.type !== "data") return t("settings.telegramCardLink");
  if (h.data.session_ended) return t("health.sessionEnded");
  return h.data.session_exists
    ? t("settings.tileLinked")
    : t("settings.tileNotLinked");
}

function renderTile(key) {
  if (key === "connection") {
    // A plain link: the wizard (QR polling, code, 2FA password) is a page of its own with its own sign-in gate, see telegram-setup.html.
    return `
      <a class="settings-tile" href="/telegram-setup.html">
        <span class="settings-tile__title">${t("settings.telegramCardTitle")}</span>
        <span class="settings-tile__summary" title="${escapeHtml(t("settings.linkedNote"))}">${escapeHtml(connectionSummary())}</span>
      </a>`;
  }
  const sheet = SHEETS[key];
  const summary = sheet.summary();
  return `
    <button type="button" class="settings-tile${sheet.danger ? " settings-tile--danger" : ""}" data-sheet="${key}" aria-haspopup="dialog">
      <span class="settings-tile__title">${t(sheet.title)}</span>
      <span class="settings-tile__summary">${escapeHtml(summary)}</span>
    </button>`;
}

/** The open section, as a pop-up (a full-screen page on a phone: CSS decides, the markup is the same). */
function renderSheet() {
  const key = settingsViewState.sheet;
  if (key === null || !SHEETS[key]) return "";
  const sheet = SHEETS[key];
  return `
    <div class="settings-sheet" id="settings-sheet" data-sheet-key="${key}">
      <div class="settings-sheet__panel" role="dialog" aria-modal="true" aria-labelledby="settings-sheet-title">
        <header class="settings-sheet__head">
          <button type="button" class="settings-sheet__back" data-sheet-close aria-label="${escapeHtml(t("settings.sheetClose"))}"><span class="nav-icon" data-icon="back"></span></button>
          <h2 id="settings-sheet-title">${t(sheet.title)}</h2>
          <button type="button" class="settings-sheet__close" data-sheet-close aria-label="${escapeHtml(t("settings.sheetClose"))}">×</button>
        </header>
        <div class="settings-sheet__body">${sheet.render()}</div>
      </div>
    </div>`;
}

function renderRoot(root) {
  // A redraw replaces the sheet's DOM, so its scroll position is carried over by hand
  // (a finished request while someone is scrolled down a long list must not throw them back to the top).
  const body = root.querySelector(".settings-sheet__body");
  const scrollTop = body ? body.scrollTop : 0;

  root.innerHTML = `
    <div id="settings-status-slot">${renderHealthStrip(settingsViewState.health)}</div>
    ${SETTINGS_GROUPS.map(
      (group) => `
      <section class="settings-group">
        <h2 class="settings-group__title">${t(group.title)}</h2>
        <div class="settings-tiles">${group.tiles.map(renderTile).join("")}</div>
      </section>`,
    ).join("")}
    ${renderSheet()}
  `;

  const key = settingsViewState.sheet;
  if (key !== null && SHEETS[key]) {
    SHEETS[key].attach(root);
    const newBody = root.querySelector(".settings-sheet__body");
    if (newBody) newBody.scrollTop = scrollTop;
  }
  attachHubHandlers(root);
  renderIcons(root);
  startCurveLoaders(root);
}

// ---------------------------------------------------------------------------
// Hub: tiles, pop-up open/close, the status strip
// ---------------------------------------------------------------------------

/** The tile that opened the sheet, so closing it can give the focus back (the tile is redrawn, so it is found again by its key). */
let lastOpenerKey = null;

function attachHubHandlers(root) {
  root
    .querySelectorAll("[data-sheet]")
    .forEach((tile) =>
      tile.addEventListener("click", () => openSheet(root, tile.dataset.sheet)),
    );
  root
    .querySelectorAll("[data-sheet-close]")
    .forEach((btn) => btn.addEventListener("click", () => closeSheet(root)));
  // A click on the dimmed area around the pop-up closes it; a click inside the panel never reaches this (target check).
  root.querySelector("#settings-sheet")?.addEventListener("click", (e) => {
    if (e.target === e.currentTarget) closeSheet(root);
  });
  root
    .querySelector("#health-refresh")
    ?.addEventListener("click", () => loadHealth(root));
  if (settingsViewState.sheet !== null) {
    // The first focus goes into the pop-up (the visible close/back button), but only when it was just opened, not on every redraw.
    if (root.dataset.sheetFocus === "1") {
      delete root.dataset.sheetFocus;
      const visible = [
        ...root.querySelectorAll(".settings-sheet__head button"),
      ].find((b) => b.offsetParent !== null);
      visible?.focus();
    }
  }
}

/**
 * Open a section.
 *
 * Also adds a history entry (pushState, same URL - so the hash router of the chat view never notices),
 * which is what makes the phone's Back button close the page instead of leaving Settings.
 */
function openSheet(root, key) {
  if (!SHEETS[key]) return;
  lastOpenerKey = key;
  settingsViewState.sheet = key;
  root.dataset.sheetFocus = "1";
  // Auto-read is read fresh on every open: the chat list changes on Telegram's side, and an abandoned (cancelled) selection must not come back.
  if (key === "autoread") settingsViewState.autoRead.status = "loading";
  try {
    history.pushState({ tvSheet: key }, "");
  } catch {
    /* no History API access: the close buttons still work */
  }
  renderRoot(root);
  if (key === "autoread") loadAutoRead(root);
  if (key === "notifications") {
    // Housekeeping first (heals a device the server dropped, carries a changed app language over), then read what the browser says.
    resyncPush(getCurrentLang()).then(() => loadPush(root));
  }
}

/**
 * Close the open section.
 * Goes through history.back() when this sheet owns the latest history entry, so the entry is consumed instead of piling up;
 * the popstate listener below then does the actual closing.
 */
function closeSheet(root) {
  if (settingsViewState.sheet === null) return;
  if (history.state?.tvSheet) {
    history.back();
    return;
  }
  hideSheet(root);
}

function hideSheet(root) {
  settingsViewState.sheet = null;
  renderRoot(root);
  if (lastOpenerKey) {
    root.querySelector(`[data-sheet="${lastOpenerKey}"]`)?.focus();
    lastOpenerKey = null;
  }
}

/** (Re)load the status strip. `quiet` = the timer/tab-switch refresh: keep what is shown while fetching and redraw only when the answer differs. */
async function loadHealth(root, { quiet = false } = {}) {
  const s = settingsViewState;
  if (!quiet) {
    s.health = { type: "loading" };
    patchHealthStrip(root);
  }
  const result = await fetchHealth();
  if (quiet) {
    // A failed quiet refresh keeps the last good report (a network blip must not wipe it); an unchanged one needs no redraw.
    if (result.type === "error" && s.health.type === "data") return;
    if (isUnchanged(s.health, result.data)) return;
  }
  s.health = result;
  patchHealthStrip(root);
  // The Telegram tile's line comes from the same data.
  root
    .querySelector(
      'a.settings-tile[href="/telegram-setup.html"] .settings-tile__summary',
    )
    ?.replaceChildren(document.createTextNode(connectionSummary()));
}

/** Swap just the strip, so a pop-up that is open (and its scroll, focus and typed text) is not redrawn by a health refresh. */
function patchHealthStrip(root) {
  const slot = root.querySelector("#settings-status-slot");
  if (!slot) return;
  slot.innerHTML = renderHealthStrip(settingsViewState.health);
  slot
    .querySelector("#health-refresh")
    ?.addEventListener("click", () => loadHealth(root));
}

// ---------------------------------------------------------------------------
// Auto-read
// ---------------------------------------------------------------------------
// The one setting that makes TeleVault ACT on the real Telegram account by itself (archiving only listens):
// for the chosen channels and groups the archiver marks new messages as read, as if the owner opened the chat.
// So the pop-up is built around informed consent: a highlighted warning, what it does in plain words, why some chats cannot be chosen,
// and a tick that must be set once (the server records WHEN, api/routes/auto_read.py).
// The list stays locked until that tick is set.
// The worker side: handlers/on_auto_read.py.

/** The ids the server marks as chosen, as the picker's string keys. */
function savedAutoReadKeys(data) {
  return new Set(
    data.chats.filter((c) => c.selected).map((c) => chatKey(c.chat_id)),
  );
}

/** A date and time in the app language, the way the rest of the page shows them. */
function formatAcceptedAt(iso) {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "-";
  return date.toLocaleString(getCurrentLang() === "uk" ? "uk-UA" : "en-US", {
    dateStyle: "medium",
    timeStyle: "short",
  });
}

/** Whether the owner has accepted the terms: on record already, or ticked just now. */
function autoReadConsented() {
  const a = settingsViewState.autoRead;
  return Boolean(a.data?.terms_accepted_at) || a.accept;
}

function renderAutoReadCard() {
  const a = settingsViewState.autoRead;
  if (a.status === "loading") {
    return `<section class="settings-card settings-card--autoread" id="autoread-card"><h2>${t("settings.autoReadTitle")}</h2>${curveLoaderMarkup()}</section>`;
  }
  if (a.status === "error" || !a.data) {
    return `<section class="settings-card settings-card--autoread" id="autoread-card"><h2>${t("settings.autoReadTitle")}</h2>
      <p class="settings-error" role="alert">${escapeHtml(a.error ?? t("common.error"))}${
        a.fix
          ? ` <a href="${a.fix.href}" class="settings-fix-link">${escapeHtml(a.fix.label)}</a>`
          : ""
      }</p></section>`;
  }

  const data = a.data;
  const agreed = Boolean(data.terms_accepted_at);
  const consent = agreed
    ? `<p class="autoread-agreed" id="autoread-agreed">${escapeHtml(t("settings.autoReadAgreed").replace("{date}", formatAcceptedAt(data.terms_accepted_at)))}</p>`
    : `<label class="autoread-accept"><input type="checkbox" id="autoread-accept" ${a.accept ? "checked" : ""}><span>${t("settings.autoReadAccept")}</span></label>`;

  let chooser;
  if (!data.catalog_available && data.chats.length === 0) {
    chooser = `<p class="settings-help">${t("settings.autoReadNoList")}</p>`;
  } else if (data.chats.length === 0) {
    chooser = `<p class="settings-help">${t("settings.autoReadNoChats")}</p>`;
  } else {
    chooser = `<fieldset class="backfill-chats autoread-picker" id="autoread-picker" ${autoReadConsented() && !a.saving ? "" : "disabled"}>
        <legend>${t("settings.autoReadChats")}</legend>
        ${renderChatPicker(data.chats, a.selected, a.filter, "autoread")}
        <p class="backfill-chats__count" id="autoread-count"></p>
      </fieldset>
      <p class="settings-help" id="autoread-lock-hint" hidden>${t("settings.autoReadLockHint")}</p>`;
  }

  const notice = a.notice
    ? `<p class="settings-help autoread-notice" role="status">${escapeHtml(a.notice)}</p>`
    : "";
  const error = a.error
    ? `<p class="settings-error" role="alert">${escapeHtml(a.error)}${
        a.fix
          ? ` <a href="${a.fix.href}" class="settings-fix-link">${escapeHtml(a.fix.label)}</a>`
          : ""
      }</p>`
    : "";

  return `
    <section class="settings-card settings-card--autoread" id="autoread-card">
      <h2>${t("settings.autoReadTitle")}</h2>
      <div class="autoread-warning" role="note">
        <strong>${t("settings.autoReadWarningTitle")}</strong>
        <p>${t("settings.autoReadWarning")}</p>
      </div>
      <p class="settings-help">${t("settings.autoReadWhat")}</p>
      <p class="settings-help">${t("settings.autoReadWhyNot").replace("{max}", String(data.max_count))}</p>
      ${consent}
      ${chooser}
      ${notice}${error}
      <div class="settings-actions">
        <button type="button" class="modal__btn" id="autoread-cancel">${t("settings.autoReadCancel")}</button>
        <button type="button" class="modal__btn modal__btn--primary" id="autoread-save" disabled>${a.saving ? t("settings.autoReadSaving") : t("settings.autoReadSave")}</button>
      </div>
    </section>`;
}

/**
 * Bring the controls in line with the state WITHOUT redrawing the card (a redraw would drop the search box's focus and the list's scroll while someone is ticking):
 * the list is locked until the terms are accepted, Save is live only when something actually changed AND the terms are accepted, the counter follows the ticks.
 */
function syncAutoReadControls(root) {
  const a = settingsViewState.autoRead;
  if (!a.data) return;
  const consent = autoReadConsented();
  const dirty = !sameSelection(a.selected, a.saved);
  const save = /** @type {HTMLButtonElement | null} */ (
    root.querySelector("#autoread-save")
  );
  if (save) save.disabled = !(dirty && consent) || a.saving;
  const picker = /** @type {HTMLFieldSetElement | null} */ (
    root.querySelector("#autoread-picker")
  );
  if (picker) picker.disabled = !consent || a.saving;
  const hint = root.querySelector("#autoread-lock-hint");
  if (hint) /** @type {HTMLElement} */ (hint).hidden = consent;
  const count = root.querySelector("#autoread-count");
  if (count) {
    count.textContent = t("settings.autoReadSelected")
      .replace("{n}", String(a.selected.size))
      .replace("{max}", String(a.data.max_count));
  }
}

function attachAutoReadHandlers(root) {
  const a = settingsViewState.autoRead;
  if (a.status !== "ready" || !a.data) return;
  root.querySelector("#autoread-accept")?.addEventListener("change", (e) => {
    a.accept = /** @type {HTMLInputElement} */ (e.target).checked;
    syncAutoReadControls(root);
  });
  const picker = root.querySelector("#autoread-picker");
  if (picker) {
    wireChatPicker(picker, a.selected, {
      idPrefix: "autoread",
      max: a.data.max_count,
      onChange: () => syncAutoReadControls(root),
      onFilter: (text) => {
        a.filter = text;
      },
    });
  }
  root
    .querySelector("#autoread-cancel")
    ?.addEventListener("click", () => closeSheet(root));
  root
    .querySelector("#autoread-save")
    ?.addEventListener("click", () => saveAutoRead(root));
  syncAutoReadControls(root);
}

/** Translate a failed auto-read response into the card's error line. */
async function failAutoRead(res) {
  const a = settingsViewState.autoRead;
  const body = await res.json().catch(() => ({}));
  a.error = describeError(body.detail);
  a.fix = archiveFixLink(body.detail);
}

/**
 * (Re)load the chats and the saved choice; the unsaved selection is reset to what the server holds.
 * Never throws; problems land in the card.
 */
async function loadAutoRead(root) {
  const a = settingsViewState.autoRead;
  a.status = "loading";
  a.error = null;
  a.fix = null;
  a.notice = null;
  try {
    const res = await apiFetch("/api/auto-read");
    if (!res.ok) {
      a.data = null;
      a.status = "error";
      await failAutoRead(res);
    } else {
      a.data = await res.json();
      a.saved = savedAutoReadKeys(a.data);
      a.selected = new Set(a.saved);
      a.accept = false;
      a.filter = "";
      a.status = "ready";
    }
  } catch {
    a.data = null;
    a.status = "error";
    a.error = t("common.error");
  }
  renderRoot(root);
}

/** PUT the whole chosen set (and the first-time acceptance); on success the card shows the new state, including the "You agreed on ..." line. */
async function saveAutoRead(root) {
  const a = settingsViewState.autoRead;
  if (!a.data || a.saving) return;
  a.saving = true;
  a.error = null;
  a.fix = null;
  a.notice = null;
  renderRoot(root);
  try {
    const res = await apiFetch("/api/auto-read", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        chat_ids: [...a.selected].map(Number),
        accept_terms: !a.data.terms_accepted_at && a.accept,
      }),
    });
    if (!res.ok) {
      await failAutoRead(res);
    } else {
      a.data = await res.json();
      a.saved = savedAutoReadKeys(a.data);
      a.selected = new Set(a.saved);
      a.accept = false;
      a.notice = t("settings.autoReadSaved");
    }
  } catch {
    a.error = t("common.error");
  }
  a.saving = false;
  renderRoot(root);
}

/** Put an error response into the blocklist card: translated, and with the "create your archive" link when that is what is missing. */
async function failBlocklist(res) {
  const s = settingsViewState.blocklist;
  const body = await res.json().catch(() => ({}));
  s.error = describeError(body.detail);
  s.fix = archiveFixLink(body.detail);
}

/**
 * (Re)load the blocklist and the chats the picker offers.
 * Never throws; problems land in the card.
 *
 * @param {HTMLElement} root
 */
async function loadBlocklist(root) {
  const s = settingsViewState.blocklist;
  s.error = null;
  s.fix = null;
  s.loading = true;
  renderRoot(root);

  try {
    const [rules, chats, labels] = await Promise.all([
      apiFetch("/api/ingest/blocklist"),
      apiFetch("/api/chats/options?include_not_archived=true"),
      fetchDisplayNames(),
    ]);
    if (!rules.ok) {
      s.items = null;
      await failBlocklist(rules);
    } else if (!chats.ok) {
      s.items = null;
      await failBlocklist(chats);
    } else {
      const data = await rules.json();
      s.items = data.items;
      s.maxCount = data.max_count;
      s.chats = await chats.json();
      s.labels = labels;
    }
  } catch {
    s.items = null;
    s.error = t("common.error");
  }
  s.loading = false;
  renderRoot(root);
}

/**
 * Block (PUT) several chats one after another, or unblock (DELETE) one, then reload both lists so the screen shows what the server now holds.
 *
 * One request per chat on purpose: the API stays "one rule at a time" (its limits, 404s and duplicate handling are per chat), and the picker is a convenience over it.
 * The first failure stops the run; chats already blocked stay blocked and leave the selection, the rest stay ticked so a second press finishes the job.
 *
 * @param {HTMLElement} root
 * @param {string[]} chatIds
 * @param {boolean} block
 */
async function changeBlock(root, chatIds, block) {
  const s = settingsViewState.blocklist;
  s.error = null;
  s.fix = null;
  s.notice = null;
  s.busy = block ? "add" : chatIds[0];
  renderRoot(root);

  let done = 0;
  let failed = false;
  for (const chatId of chatIds) {
    try {
      // The id came from the server as a number; encodeURIComponent is belt and braces for the URL.
      const res = await apiFetch(
        `/api/ingest/blocklist/${encodeURIComponent(chatId)}`,
        { method: block ? "PUT" : "DELETE" },
      );
      if (!res.ok) {
        await failBlocklist(res);
        failed = true;
      }
    } catch {
      s.error = t("common.error");
      failed = true;
    }
    if (failed) break;
    done += 1;
    if (block) s.selected.delete(chatId);
  }
  s.busy = null;
  if (done === 0) {
    renderRoot(root);
    return;
  }
  // A failure after some successes keeps its error line; the confirmation counts only what really changed.
  s.noticeCount = done;
  s.notice = block ? "blocked" : "unblocked";
  const keepError = failed ? { error: s.error, fix: s.fix } : null;
  await loadBlocklist(root);
  if (keepError) {
    s.error = keepError.error;
    s.fix = keepError.fix;
    renderRoot(root);
  }
  // The chat view keeps its own copy of the list (its header badge and block button) - tell it to re-read.
  document.dispatchEvent(new CustomEvent("televault:blocklistchanged"));
}

/** Bring the "N chats selected" line and the button in line with the ticks, without redrawing (a redraw would drop the search box's focus and the list's scroll). */
function syncBlocklistControls(root) {
  const s = settingsViewState.blocklist;
  const count = root.querySelector("#blocklist-count");
  if (count) {
    count.textContent = t("settings.blocklistSelected").replace(
      "{n}",
      String(s.selected.size),
    );
  }
  const add = /** @type {HTMLButtonElement | null} */ (
    root.querySelector("#blocklist-add")
  );
  if (add) add.disabled = s.selected.size === 0 || s.busy !== null || s.loading;
  // Ticking after a confirmation was shown makes it stale; the next press brings a fresh one.
  const notice = root.querySelector("#blocklist-notice");
  if (notice && s.selected.size > 0) {
    s.notice = null;
    /** @type {HTMLElement} */ (notice).hidden = true;
    notice.textContent = "";
  }
}

function attachBlocklistHandlers(root) {
  const s = settingsViewState.blocklist;

  const picker = root.querySelector("#blocklist-picker");
  if (picker) {
    wireChatPicker(picker, s.selected, {
      idPrefix: "blocklist",
      max: Infinity,
      onChange: () => syncBlocklistControls(root),
      onFilter: (text) => {
        s.filter = text;
      },
    });
  }
  syncBlocklistControls(root);

  // Show or hide the list without a re-render, so the button keeps focus.
  document
    .getElementById("blocklist-toggle")
    ?.addEventListener("click", (e) => {
      s.showList = !s.showList;
      s.notice = null;
      const notice = document.getElementById("blocklist-notice");
      if (notice) {
        notice.hidden = true;
        notice.textContent = "";
      }
      const list = document.getElementById("blocklist-list");
      if (list) list.hidden = !s.showList;
      const button = /** @type {HTMLElement} */ (e.currentTarget);
      button.setAttribute("aria-expanded", String(s.showList));
      button.textContent = blocklistToggleLabel();
    });

  document.getElementById("blocklist-add")?.addEventListener("click", () => {
    if (s.selected.size > 0) changeBlock(root, [...s.selected], true);
  });

  document.querySelectorAll("[data-unblock-id]").forEach((btn) => {
    btn.addEventListener("click", () =>
      changeBlock(root, [btn.dataset.unblockId], false),
    );
  });
}

// ---------------------------------------------------------------------------
// Ignore rules card
// ---------------------------------------------------------------------------

// A rule limited to many chats would make one row a wall of names; show this many and count the rest.
const IGNORE_CHATS_SHOWN = 5;

/** Where a rule applies, as one line: "All chats", or "Chats: A, B, C and 4 more". */
function ignoreScopeText(rule) {
  if (rule.all_chats) return t("settings.ignoreScopeAll");
  const labels = settingsViewState.ignore.labels;
  const names = rule.chats.map((c) => labelled(c, `ID ${c.chat_id}`, labels));
  const shown = names.slice(0, IGNORE_CHATS_SHOWN).join(", ");
  const rest = names.length - IGNORE_CHATS_SHOWN;
  return `${t("settings.ignoreScopeChats")}: ${shown}${
    rest > 0 ? ` ${t("settings.ignoreMore").replace("{n}", String(rest))}` : ""
  }`;
}

/** One rule: its phrase as typed, where it applies and when it was added, and the button that removes it. */
function renderIgnoreRow(rule) {
  const s = settingsViewState.ignore;
  const id = String(rule.id);
  const busy = s.busy !== null || s.loading;
  const facts = [
    ignoreScopeText(rule),
    `${t("settings.ignoreAddedOn")}: ${formatDate(rule.created_at)}`,
  ];
  return `
    <li class="device-row">
      <div class="device-row__body">
        <div class="device-row__name ignore-rule__pattern">${escapeHtml(rule.pattern)}</div>
        <div class="device-row__meta">${facts.map(escapeHtml).join(" · ")}</div>
      </div>
      <div class="device-row__action">
        <button type="button" class="modal__btn" data-ignore-remove-id="${escapeHtml(id)}" ${busy ? "disabled" : ""}>
          ${s.busy === id ? t("settings.ignoreRemoving") : t("settings.ignoreRemove")}
        </button>
      </div>
    </li>
  `;
}

/** True when the form holds something the server would accept (it still checks everything itself). */
function ignoreFormComplete() {
  const f = settingsViewState.ignore.form;
  return (
    f.pattern.trim().length > 0 && (f.scope === "all" || f.chatIds.size > 0)
  );
}

function renderIgnoreForm() {
  const s = settingsViewState.ignore;
  const f = s.form;
  const busy = s.busy !== null || s.loading;
  const limits = s.limits;
  const filter = f.filter.trim().toLocaleLowerCase();

  const boxes = s.chats
    .map((c) => {
      const id = String(c.chat_id);
      const name = labelled(c, `ID ${id}`, s.labels);
      const shown = !filter || name.toLocaleLowerCase().includes(filter);
      return `<label class="ignore-chat" data-ignore-chat-name="${escapeHtml(name.toLocaleLowerCase())}" ${shown ? "" : "hidden"}>
          <input type="checkbox" value="${escapeHtml(id)}" data-ignore-chat ${f.chatIds.has(id) ? "checked" : ""} ${busy ? "disabled" : ""}>
          <span>${escapeHtml(name)}</span>
        </label>`;
    })
    .join("");

  // With no archived chat to pick there is nothing to limit a rule to: "all chats" is the only choice.
  const canPick = s.chats.length > 0;
  const scope = canPick ? f.scope : "all";

  return `
    <form class="ignore-form" id="ignore-form" novalidate>
      <label class="settings-field ignore-field">
        <span>${t("settings.ignorePatternLabel")}</span>
        <input type="text" id="ignore-pattern" maxlength="${limits.maxLength}" autocomplete="off" spellcheck="false"
               placeholder="${escapeHtml(t("settings.ignorePatternPlaceholder"))}" value="${escapeHtml(f.pattern)}" ${busy ? "disabled" : ""}>
      </label>
      <fieldset class="ignore-scope">
        <legend>${t("settings.ignoreScopeLegend")}</legend>
        <label><input type="radio" name="ignore-scope" value="all" ${scope === "all" ? "checked" : ""} ${busy ? "disabled" : ""}> ${t("settings.ignoreScopeAllChats")}</label>
        <label><input type="radio" name="ignore-scope" value="chats" ${scope === "chats" ? "checked" : ""} ${busy || !canPick ? "disabled" : ""}> ${t("settings.ignoreScopeSelected")}</label>
      </fieldset>
      ${canPick ? "" : `<p class="settings-help ignore-nochats">${t("settings.ignoreNoChats")}</p>`}
      <div class="ignore-chats" id="ignore-chats" ${scope === "chats" ? "" : "hidden"}>
        <div class="search-field"><input type="search" id="ignore-chat-filter" class="ignore-chat-filter" autocomplete="off"
               placeholder="${escapeHtml(t("settings.ignoreFilterPlaceholder"))}" aria-label="${escapeHtml(t("settings.ignoreFilterPlaceholder"))}" value="${escapeHtml(f.filter)}">${clearButtonHtml()}</div>
        <div class="ignore-chat-list">${boxes}</div>
      </div>
      <button type="submit" id="ignore-add" class="modal__btn modal__btn--primary" ${busy || !ignoreFormComplete() ? "disabled" : ""}>
        ${s.busy === "add" ? t("settings.ignoreAdding") : t("settings.ignoreAdd")}
      </button>
    </form>
  `;
}

function renderIgnoreCard() {
  const s = settingsViewState.ignore;

  const error = s.error
    ? `<p class="settings-error" role="alert">${escapeHtml(s.error)}${
        s.fix
          ? ` <a href="${s.fix.href}" class="settings-fix-link">${escapeHtml(s.fix.label)}</a>`
          : ""
      }</p>`
    : "";

  let body =
    s.loading && s.items === null
      ? `<p class="settings-help">${t("common.loading")}</p>`
      : "";
  if (s.items !== null && s.limits) {
    body =
      renderIgnoreForm() +
      renderIgnoreNotice() +
      (s.items.length
        ? renderIgnoreList()
        : `<p class="settings-help">${t("settings.ignoreEmpty")}</p>`);
  }

  return `
    <section class="settings-card settings-card--ignore" id="ignore-card">
      <h2>${t("settings.ignoreTitle")}</h2>
      <p class="settings-help">${t("settings.ignoreIntro")}</p>
      ${renderIgnoreEditTip()}
      ${error}
      ${body}
    </section>
  `;
}

/** One line confirming the last add or remove.
 *  Always in the markup (hidden when empty) so attachIgnoreHandlers can clear it without a re-render. */
function renderIgnoreNotice() {
  const key = {
    added: "settings.ignoreAdded",
    removed: "settings.ignoreRemoved",
  }[settingsViewState.ignore.notice ?? ""];
  return `<p class="settings-help ignore-notice" id="ignore-notice" role="status" ${key ? "" : "hidden"}>${key ? t(key) : ""}</p>`;
}

/** The label of the show/hide button: the count belongs on the collapsed state, where the rules themselves are out of sight. */
function ignoreToggleLabel() {
  const s = settingsViewState.ignore;
  return s.showList
    ? t("settings.ignoreHide")
    : t("settings.ignoreShowAll").replace("{n}", String(s.items?.length ?? 0));
}

/**
 * The existing rules behind a "Show all rules (N)" button.
 * The list is always in the markup and only hidden, so aria-controls points at a real element and opening it does not need a re-render
 * (which would drop focus from the button).
 */
function renderIgnoreList() {
  const s = settingsViewState.ignore;
  return `
    <button type="button" class="ignore-toggle" id="ignore-toggle" aria-expanded="${s.showList}" aria-controls="ignore-list">${escapeHtml(ignoreToggleLabel())}</button>
    <ul class="device-list" id="ignore-list" ${s.showList ? "" : "hidden"}>${(s.items ?? []).map(renderIgnoreRow).join("")}</ul>
  `;
}

/**
 * The small "? How rules affect edits" hint under the card's intro.
 *
 * What an edit does is the least obvious part of the feature and too long for the intro, so it sits behind a button instead.
 * The bubble is shown by CSS on hover and on keyboard focus; a click (the only way on a touch screen) pins it open, see attachIgnoreEditTip().
 * It is a plain button + aria-describedby, not a native title="", because a title cannot hold two paragraphs,
 * is not reachable by touch or keyboard, and cannot be styled.
 */
function renderIgnoreEditTip() {
  return `
    <div class="info-tip" id="ignore-edit-tip">
      <button type="button" class="info-tip__btn" id="ignore-edit-tip-btn"
        aria-expanded="false" aria-describedby="ignore-edit-tip-bubble"
        aria-label="${escapeHtml(t("settings.ignoreEditsLabel"))}">?</button>
      <span class="info-tip__label">${t("settings.ignoreEditsLabel")}</span>
      <div class="info-tip__bubble" id="ignore-edit-tip-bubble" role="tooltip">
        <p>${t("settings.ignoreEditsDropped")}</p>
        <p>${t("settings.ignoreEditsRevived")}</p>
      </div>
    </div>
  `;
}

/** Put an error response into the ignore-rules card: translated, and with the "create your archive" link when that is what is missing. */
async function failIgnore(res) {
  const s = settingsViewState.ignore;
  const body = await res.json().catch(() => ({}));
  s.error = describeError(body.detail);
  s.fix = archiveFixLink(body.detail);
}

/**
 * (Re)load the rules and the chats the form offers.
 * Never throws; problems land in the card.
 * What was typed and ticked is kept, except for chats that no longer exist.
 *
 * @param {HTMLElement} root
 */
async function loadIgnoreRules(root) {
  const s = settingsViewState.ignore;
  s.error = null;
  s.fix = null;
  s.loading = true;
  renderRoot(root);

  try {
    const [rules, chats, labels] = await Promise.all([
      apiFetch("/api/ingest/ignore-rules"),
      apiFetch("/api/chats/options?include_not_archived=true"),
      fetchDisplayNames(),
    ]);
    if (!rules.ok) {
      s.items = null;
      await failIgnore(rules);
    } else if (!chats.ok) {
      s.items = null;
      await failIgnore(chats);
    } else {
      const data = await rules.json();
      s.items = data.items;
      s.limits = {
        maxCount: data.max_count,
        maxLength: data.max_length,
        maxChats: data.max_chats,
      };
      s.chats = await chats.json();
      s.labels = labels;
      const known = new Set(s.chats.map((c) => String(c.chat_id)));
      s.form.chatIds = new Set(
        [...s.form.chatIds].filter((id) => known.has(id)),
      );
    }
  } catch {
    s.items = null;
    s.error = t("common.error");
  }
  s.loading = false;
  renderRoot(root);
}

let ignoreEditTipBound = false;

/** Open or close the edit hint and keep aria-expanded and the CSS state in step.
 *  Opening clears an earlier Escape. */
function setIgnoreEditTip(open) {
  const tip = document.getElementById("ignore-edit-tip");
  const btn = document.getElementById("ignore-edit-tip-btn");
  if (!tip || !btn) return;
  tip.classList.toggle("is-open", open);
  if (open) tip.classList.remove("is-dismissed");
  btn.setAttribute("aria-expanded", String(open));
}

/**
 * Wire the "?" hint. Hover is pure CSS; everything else is here:
 *  - a click pins it open or closed (the only way on a touch screen);
 *  - keyboard focus opens it and leaving the button closes it.
 *    Only focus that matches :focus-visible counts,
 *    so a mouse click (which also focuses a button) is left to the click handler instead of being opened twice;
 *  - Escape closes it, even while the pointer still hovers it (WCAG 1.4.13: a hint must be dismissible without moving the pointer).
 *    CSS alone cannot do that, because the focused button keeps matching :focus-visible after any key press,
 *    so Escape also sets .is-dismissed, which beats :hover until the pointer leaves;
 *  - a click anywhere else closes it.
 * The document-level listeners are added once for the page's lifetime: this runs on every render of the Settings view,
 * and they look the elements up when the event fires, so they keep working after a re-render replaces the markup.
 */
function attachIgnoreEditTip() {
  const tip = document.getElementById("ignore-edit-tip");
  const btn = document.getElementById("ignore-edit-tip-btn");
  btn?.addEventListener("click", (e) => {
    e.stopPropagation();
    setIgnoreEditTip(!tip?.classList.contains("is-open"));
  });
  btn?.addEventListener("focus", () => {
    if (btn.matches(":focus-visible")) setIgnoreEditTip(true);
  });
  btn?.addEventListener("blur", () => setIgnoreEditTip(false));
  tip?.addEventListener("mouseleave", () =>
    tip.classList.remove("is-dismissed"),
  );

  if (ignoreEditTipBound) return;
  ignoreEditTipBound = true;
  document.addEventListener("keydown", (e) => {
    if (e.key !== "Escape") return;
    setIgnoreEditTip(false);
    document.getElementById("ignore-edit-tip")?.classList.add("is-dismissed");
  });
  document.addEventListener("click", (e) => {
    if (!(e.target instanceof Element) || !e.target.closest("#ignore-edit-tip"))
      setIgnoreEditTip(false);
  });
}

/**
 * Create the rule in the form (POST), or remove one (DELETE) - then reload so the screen shows what the server now holds.
 * A rejected request keeps the form exactly as it was, so a typo costs nothing.
 *
 * @param {HTMLElement} root
 * @param {{ remove?: string }} [opts] remove = the id of the rule to remove; omitted = add the form's rule
 */
async function changeIgnoreRules(root, { remove } = {}) {
  const s = settingsViewState.ignore;
  s.error = null;
  s.fix = null;
  s.notice = null;
  s.busy = remove ?? "add";
  renderRoot(root);

  let ok = false;
  try {
    const f = s.form;
    const res = remove
      ? await apiFetch(
          `/api/ingest/ignore-rules/${encodeURIComponent(remove)}`,
          { method: "DELETE" },
        )
      : await apiFetch("/api/ingest/ignore-rules", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            pattern: f.pattern,
            all_chats: f.scope === "all",
            // The form keeps ids as strings (checkbox values); the API wants numbers.
            // Telegram's marked chat ids (the largest, supergroups, are around -1e12) sit far inside the range a JS number holds exactly.
            chat_ids: f.scope === "chats" ? [...f.chatIds].map(Number) : [],
          }),
        });
    if (res.ok) ok = true;
    else await failIgnore(res);
  } catch {
    s.error = t("common.error");
  }
  s.busy = null;
  if (!ok) {
    renderRoot(root);
    return;
  }
  if (!remove)
    s.form = {
      pattern: "",
      scope: s.form.scope,
      chatIds: new Set(),
      filter: "",
    };
  s.notice = remove ? "removed" : "added";
  await loadIgnoreRules(root);
}

function attachIgnoreHandlers(root) {
  const s = settingsViewState.ignore;
  const f = s.form;
  attachIgnoreEditTip();
  const addButton = () => document.getElementById("ignore-add");
  // Enable/disable the button without re-rendering: a re-render would drop focus from the field being typed in.
  const syncAdd = () => {
    const btn = addButton();
    if (btn)
      btn.disabled = s.busy !== null || s.loading || !ignoreFormComplete();
  };

  const clearNotice = () => {
    s.notice = null;
    const el = document.getElementById("ignore-notice");
    if (el) {
      el.hidden = true;
      el.textContent = "";
    }
  };

  document.getElementById("ignore-pattern")?.addEventListener("input", (e) => {
    f.pattern = e.target.value;
    clearNotice();
    syncAdd();
  });

  // Show or hide the list of rules without a re-render, so the button keeps focus.
  document.getElementById("ignore-toggle")?.addEventListener("click", (e) => {
    s.showList = !s.showList;
    clearNotice();
    const list = document.getElementById("ignore-list");
    if (list) list.hidden = !s.showList;
    const button = /** @type {HTMLElement} */ (e.currentTarget);
    button.setAttribute("aria-expanded", String(s.showList));
    button.textContent = ignoreToggleLabel();
  });

  document.querySelectorAll('input[name="ignore-scope"]').forEach((radio) => {
    radio.addEventListener("change", (e) => {
      f.scope = e.target.value;
      const list = document.getElementById("ignore-chats");
      if (list) list.hidden = f.scope !== "chats";
      syncAdd();
    });
  });

  document
    .getElementById("ignore-chat-filter")
    ?.addEventListener("input", (e) => {
      f.filter = e.target.value;
      const needle = f.filter.trim().toLocaleLowerCase();
      document.querySelectorAll("[data-ignore-chat-name]").forEach((label) => {
        label.hidden =
          !!needle && !label.dataset.ignoreChatName.includes(needle);
      });
    });

  document.querySelectorAll("[data-ignore-chat]").forEach((box) => {
    box.addEventListener("change", (e) => {
      if (e.target.checked) f.chatIds.add(e.target.value);
      else f.chatIds.delete(e.target.value);
      syncAdd();
    });
  });

  document.getElementById("ignore-form")?.addEventListener("submit", (e) => {
    e.preventDefault();
    if (ignoreFormComplete() && s.busy === null && !s.loading)
      changeIgnoreRules(root);
  });

  document.querySelectorAll("[data-ignore-remove-id]").forEach((btn) => {
    btn.addEventListener("click", () =>
      changeIgnoreRules(root, { remove: btn.dataset.ignoreRemoveId }),
    );
  });
}

/**
 * Run one request against /api/telegram/sessions..., then reload the list.
 * Errors land in the card (describeSessionError: the archiver-is-running case gets its own wording) and never throw out of here.
 *
 * @param {HTMLElement} root
 * @param {{ method?: string, path?: string, busy?: string | null }} [opts] busy = what to mark as in progress (a device id, "others", or null for a plain load)
 */
async function callDevices(
  root,
  { method = "GET", path = "", busy = null } = {},
) {
  const s = settingsViewState.devices;
  s.error = null;
  if (busy === null) s.loading = true;
  else s.busy = busy;
  renderRoot(root);

  try {
    const res = await apiFetch(`/api/telegram/sessions${path}`, { method });
    if (!res.ok) {
      const body = await res.json().catch(() => ({}));
      s.error = describeSessionError(body.detail);
    } else if (method === "GET") {
      s.list = (await res.json()).devices;
    } else {
      // An end succeeded: fetch the list again so the screen shows what Telegram says now rather than what we assume.
      const list = await apiFetch("/api/telegram/sessions");
      if (list.ok) s.list = (await list.json()).devices;
      else
        s.error = describeSessionError(
          (await list.json().catch(() => ({}))).detail,
        );
    }
  } catch {
    s.error = t("common.error");
  }
  s.loading = false;
  s.busy = null;
  renderRoot(root);
}

// ---------------------------------------------------------------------------
// Automatic cleanup card (retention policy)
// ---------------------------------------------------------------------------

/** The months the form currently holds as a whole number within the server's limits, or null. */
function retentionMonths() {
  const s = settingsViewState.retention;
  const text = String(s.form.months).trim();
  if (!/^\d{1,3}$/.test(text)) return null;
  const n = Number(text);
  const min = s.policy?.min_months ?? 1;
  const max = s.policy?.max_months ?? 120;
  return n >= min && n <= max ? n : null;
}

/** True when the preview on screen was made with exactly the values in the form. */
function retentionPreviewFresh() {
  const s = settingsViewState.retention;
  const p = s.preview;
  return (
    p !== null &&
    p.months === retentionMonths() &&
    p.keepDeleted === s.form.keepDeleted
  );
}

function retentionStatusText() {
  const p = settingsViewState.retention.policy;
  if (!p || !p.configured || !p.enabled) return t("settings.retentionOff");
  return t("settings.retentionOn").replace("{months}", String(p.months));
}

function retentionLastRunText() {
  const p = settingsViewState.retention.policy;
  if (!p || !p.configured || !p.enabled) return "";
  if (!p.last_run_at) return t("settings.retentionNeverRan");
  const when = formatDate(p.last_run_at);
  if (p.last_run_status === "blocked")
    return t("settings.retentionBlocked").replace("{when}", when);
  if (p.last_run_status === "error")
    return t("settings.retentionFailed").replace("{when}", when);
  return t("settings.retentionLastRun")
    .replace("{when}", when)
    .replace("{n}", String(p.last_run_deleted ?? 0));
}

/** The preview result and the save button.
 *  Its own function so typing can swap it without re-rendering the form (focus stays in the field). */
function renderRetentionResult() {
  const s = settingsViewState.retention;
  const busy = s.busy !== null;
  const p = s.preview;
  if (!p || !retentionPreviewFresh()) return "";
  const saveLabel = s.policy?.enabled
    ? t("settings.retentionSave")
    : t("settings.retentionTurnOn");
  if (p.count === 0) {
    return `<p class="settings-help retention-result">${t("settings.retentionNothing")}</p>
      <div class="settings-actions"><button type="button" id="retention-save" class="modal__btn modal__btn--primary" ${busy ? "disabled" : ""}>${saveLabel}</button></div>`;
  }
  const text = t("settings.retentionWould")
    .replace("{count}", String(p.count))
    .replace("{total}", String(p.total))
    .replace("{from}", formatDate(p.oldest))
    .replace("{to}", formatDate(p.newest));
  return `<p class="settings-help retention-result" role="status">${escapeHtml(text)}</p>
    <div class="settings-actions"><button type="button" id="retention-save" class="modal__btn modal__btn--danger" ${busy ? "disabled" : ""}>${
      s.busy === "save" ? t("settings.retentionSaving") : saveLabel
    }</button></div>`;
}

function renderRetentionCard() {
  const s = settingsViewState.retention;
  const busy = s.busy !== null;

  const error = s.error
    ? `<p class="settings-error" role="alert">${escapeHtml(s.error)}${
        s.fix
          ? ` <a href="${s.fix.href}" class="settings-fix-link">${escapeHtml(s.fix.label)}</a>`
          : ""
      }</p>`
    : "";

  let body =
    s.loading && s.policy === null
      ? `<p class="settings-help">${t("common.loading")}</p>`
      : "";
  if (s.policy !== null) {
    const noticeKey = {
      saved: "settings.retentionSaved",
      off: "settings.retentionTurnedOff",
    }[s.notice];
    const lastRun = retentionLastRunText();
    const blocked = s.policy.enabled && s.policy.last_run_status === "blocked";
    const min = s.policy.min_months;
    const max = s.policy.max_months;
    body = `
      <p class="retention-status"><strong>${escapeHtml(retentionStatusText())}</strong></p>
      ${lastRun ? `<p class="${blocked ? "settings-error" : "settings-help"}" ${blocked ? 'role="alert"' : ""}>${escapeHtml(lastRun)}</p>` : ""}
      ${noticeKey ? `<p class="settings-help retention-notice" role="status">${t(noticeKey)}</p>` : ""}
      <form class="retention-form" id="retention-form" novalidate>
        <label class="settings-field">
          <span>${t("settings.retentionMonthsLabel")}</span>
          <input type="number" id="retention-months" min="${min}" max="${max}" step="1" inputmode="numeric" value="${escapeHtml(s.form.months)}" ${busy ? "disabled" : ""}>
        </label>
        <label class="retention-keep">
          <input type="checkbox" id="retention-keep" ${s.form.keepDeleted ? "checked" : ""} ${busy ? "disabled" : ""}>
          ${t("settings.retentionKeepDeleted")}
        </label>
        <button type="submit" id="retention-preview" class="modal__btn" ${busy || retentionMonths() === null ? "disabled" : ""}>
          ${s.busy === "preview" ? t("settings.retentionPreviewing") : t("settings.retentionPreview")}
        </button>
      </form>
      <div id="retention-result">${renderRetentionResult()}</div>
      ${
        s.policy.enabled
          ? `<div class="settings-actions"><button type="button" id="retention-off" class="modal__btn" ${busy ? "disabled" : ""}>${s.busy === "off" ? t("settings.retentionTurningOff") : t("settings.retentionTurnOff")}</button></div>`
          : ""
      }
    `;
  }

  return `
    <section class="settings-card settings-card--retention" id="retention-card">
      <h2>${t("settings.retentionTitle")}</h2>
      <p class="settings-help">${t("settings.retentionIntro")}</p>
      ${error}
      ${body}
    </section>
  `;
}

async function failRetention(res) {
  const s = settingsViewState.retention;
  const body = await res.json().catch(() => ({}));
  const detail = body.detail;
  if (detail && detail.reason === "preview_outdated") {
    // The archive changed between the preview and the save: show the new number and make the person look again.
    s.error = t("settings.retentionOutdated").replace(
      "{actual}",
      String(detail.actual),
    );
    s.fix = null;
    s.preview = null;
    return;
  }
  s.error = describeError(detail);
  s.fix = archiveFixLink(detail);
}

/** (Re)load the saved policy. Never throws; problems land in the card. Seeds the form from the policy the first time only. */
async function loadRetention(root) {
  const s = settingsViewState.retention;
  s.error = null;
  s.fix = null;
  s.loading = true;
  renderRoot(root);
  try {
    const res = await apiFetch("/api/archive/retention");
    if (!res.ok) {
      s.policy = null;
      await failRetention(res);
    } else {
      s.policy = await res.json();
      if (!s.seeded && s.policy.configured) {
        s.form = {
          months: String(s.policy.months),
          keepDeleted: s.policy.keep_deleted,
        };
        s.seeded = true;
      }
    }
  } catch {
    s.policy = null;
    s.error = t("common.error");
  }
  s.loading = false;
  renderRoot(root);
}

/** PUT the policy; on success reload it and show a one-line notice. */
async function saveRetention(root, payload, notice, busy) {
  const s = settingsViewState.retention;
  s.error = null;
  s.fix = null;
  s.notice = null;
  s.busy = busy;
  renderRoot(root);
  let ok = false;
  try {
    const res = await apiFetch("/api/archive/retention", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    if (res.ok) ok = true;
    else await failRetention(res);
  } catch {
    s.error = t("common.error");
  }
  s.busy = null;
  if (!ok) {
    renderRoot(root);
    return;
  }
  s.preview = null;
  s.notice = notice;
  s.seeded = false;
  await loadRetention(root);
}

function attachRetentionHandlers(root) {
  const s = settingsViewState.retention;

  // Typing or ticking throws the preview away, in place: no re-render, so focus stays in the field.
  const invalidate = () => {
    s.notice = null;
    const result = document.getElementById("retention-result");
    if (result) result.innerHTML = renderRetentionResult();
    const btn = document.getElementById("retention-preview");
    if (btn) btn.disabled = s.busy !== null || retentionMonths() === null;
    attachRetentionSave(root);
  };
  document
    .getElementById("retention-months")
    ?.addEventListener("input", (e) => {
      s.form.months = e.target.value;
      invalidate();
    });
  document.getElementById("retention-keep")?.addEventListener("change", (e) => {
    s.form.keepDeleted = e.target.checked;
    invalidate();
  });

  document
    .getElementById("retention-form")
    ?.addEventListener("submit", async (e) => {
      e.preventDefault();
      const months = retentionMonths();
      if (months === null || s.busy) return;
      const keepDeleted = s.form.keepDeleted;
      s.error = null;
      s.fix = null;
      s.notice = null;
      s.busy = "preview";
      renderRoot(root);
      try {
        const res = await apiFetch("/api/archive/retention/preview", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ months, keep_deleted: keepDeleted }),
        });
        if (res.ok) {
          const data = await res.json();
          s.preview = {
            months,
            keepDeleted,
            count: data.count,
            total: data.total,
            oldest: data.oldest,
            newest: data.newest,
          };
        } else {
          s.preview = null;
          await failRetention(res);
        }
      } catch {
        s.preview = null;
        s.error = t("common.error");
      }
      s.busy = null;
      renderRoot(root);
    });

  attachRetentionSave(root);

  document.getElementById("retention-off")?.addEventListener("click", () => {
    const p = s.policy;
    if (!p || s.busy) return;
    saveRetention(
      root,
      { enabled: false, months: p.months, keep_deleted: p.keep_deleted },
      "off",
      "off",
    );
  });
}

/** The save button is re-created whenever the result area is, so its handler is (re)attached separately. */
function attachRetentionSave(root) {
  const s = settingsViewState.retention;
  document
    .getElementById("retention-save")
    ?.addEventListener("click", async () => {
      if (s.busy || !s.preview || !retentionPreviewFresh()) return;
      const p = s.preview;
      const message = t("settings.retentionConfirm")
        .replace("{count}", String(p.count))
        .replace("{months}", String(p.months));
      if (!(await showConfirm(message, { danger: true }))) return;
      saveRetention(
        root,
        {
          enabled: true,
          months: p.months,
          keep_deleted: p.keepDeleted,
          confirmed_messages: p.count,
        },
        "saved",
        "save",
      );
    });
}

/**
 * Clear everything stored.
 * The typed phrase (not just OK) is what keeps a stray click from emptying an archive;
 * the request carries its own fixed confirmation as well (api/routes/archive.py's CLEAR_CONFIRMATION), so a stray request cannot do it either.
 */
function attachDataHandlers(root) {
  document.getElementById("data-clear")?.addEventListener("click", async () => {
    const s = settingsViewState.data;
    if (s.busy) return;
    const phrase = t("settings.dataConfirmPhrase");
    if (
      !(await showTypedConfirm(t("settings.dataConfirm"), phrase, {
        title: t("settings.dataTitle"),
        confirmLabel: t("settings.dataClear"),
      }))
    )
      return;
    s.busy = true;
    s.error = null;
    renderRoot(root);
    try {
      const res = await apiFetch("/api/archive/data?confirm=delete-all-data", {
        method: "DELETE",
      });
      if (res.ok) {
        const done = await res.json();
        s.busy = false;
        renderRoot(root);
        // The chat view holds the old messages in memory (its quiet refresh only adds new ones), so it is told to drop them and leave the open chat.
        // The labels and the block rules are still there.
        window.dispatchEvent(new CustomEvent("televault:archive-cleared"));
        await showAlert(
          t("settings.dataCleared")
            .replace("{messages}", String(done.messages_deleted))
            .replace("{chats}", String(done.chats_deleted)),
        );
        return;
      }
      const body = await res.json().catch(() => ({}));
      s.error = describeError(body.detail);
    } catch {
      s.error = t("common.error");
    }
    s.busy = false;
    renderRoot(root);
  });
}

function attachDevicesHandlers(root) {
  document
    .getElementById("devices-load")
    ?.addEventListener("click", () => callDevices(root));

  document.querySelectorAll("[data-device-id]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const id = btn.dataset.deviceId;
      const device = settingsViewState.devices.list?.find((d) => d.id === id);
      const message = t("settings.deviceEndConfirm").replace(
        "{device}",
        device ? deviceTitle(device) : "",
      );
      if (!(await showConfirm(message, { danger: true }))) return;
      // The id came from the server as a string of digits; encodeURIComponent is belt and braces for the URL.
      callDevices(root, {
        method: "DELETE",
        path: `/${encodeURIComponent(id)}`,
        busy: id,
      });
    });
  });

  document
    .getElementById("devices-end-others")
    ?.addEventListener("click", async () => {
      if (
        !(await showConfirm(t("settings.devicesEndOthersConfirm"), {
          danger: true,
        }))
      )
        return;
      callDevices(root, { method: "DELETE", busy: "others" });
    });
}

// ---------------------------------------------------------------------------
// Files card (file-type policy)
// ---------------------------------------------------------------------------

const FILE_KINDS = ["photo", "video", "voice", "audio", "document"];
// The ticks of the card: the file kinds plus the message text (the server stores "text" next to the kinds, db.queries.save_media_policy).
const POLICY_TICKS = [...FILE_KINDS, "text"];

/** The one-line confirmation after a save: always "Saved", plus what happened to files that were already waiting.
 *  @returns {string} */
function filesNoticeText() {
  const n = settingsViewState.files.notice;
  if (!n) return "";
  let text = t("settings.filesSaved");
  if (n.queued)
    text +=
      " " + t("settings.filesSavedQueued").replace("{n}", String(n.queued));
  if (n.skipped)
    text +=
      " " + t("settings.filesSavedSkipped").replace("{n}", String(n.skipped));
  return text;
}

/** Disk bar + counts + "Try again" for the files that were refused or failed.
 *  Empty until the usage numbers arrive. */
function renderFilesUsage() {
  const s = settingsViewState.files;
  const u = s.usage;
  if (!u) return "";
  const fill = (text, values) =>
    text.replace(/\{(\w+)\}/g, (_, k) => String(values[k] ?? ""));
  const percent =
    u.limit_bytes > 0
      ? Math.min(100, Math.round((u.stored_bytes / u.limit_bytes) * 100))
      : 0;
  const label = fill(t("settings.filesUsage"), {
    used: formatBytes(u.stored_bytes),
    limit: formatBytes(u.limit_bytes),
  });
  const refused =
    (u.counts.too_large || 0) +
    (u.counts.disk_full || 0) +
    (u.counts.failed || 0);
  const lines = [fill(t("settings.filesStored"), { n: u.stored_files })];
  if (u.counts.pending)
    lines.push(fill(t("settings.filesWaiting"), { n: u.counts.pending }));
  if (u.counts.removed)
    lines.push(fill(t("settings.filesRemoved"), { n: u.counts.removed }));
  if (refused)
    lines.push(
      fill(t("settings.filesRefused"), {
        n: refused,
        max: formatBytes(u.max_file_bytes),
      }),
    );
  const waiting = u.counts.pending || 0;
  const working = waiting > 0 && s.archiver === "running";
  // "Is it over?" has an answer even when some files failed: nothing is waiting any more.
  const done =
    waiting === 0 && u.stored_files + refused > 0
      ? `<p class="settings-help" role="status">${escapeHtml(t(refused ? "settings.filesDoneRefused" : "settings.filesDone"))}</p>`
      : "";
  const counts = `<p class="settings-help${working ? " files-progress__text" : ""}">${escapeHtml(lines.join(" "))}</p>`;
  // How the waiting files are ordered, in words: the chat header says it in a tooltip, which a phone does not have.
  const order = waiting
    ? `<p class="settings-help">${escapeHtml(t("settings.filesOrderNote"))}</p>`
    : "";
  const progress = working
    ? `<div class="files-progress">${curveLoaderMarkup(t("settings.filesLoaderLabel"))}<div>${counts}<p class="settings-help files-progress__text">${escapeHtml(t("settings.filesProgress"))}</p></div></div>`
    : counts;
  const stopped =
    s.stopped !== null
      ? `<p class="settings-help retention-notice" role="status">${escapeHtml(fill(t("settings.filesStopped"), { n: s.stopped }))}</p>`
      : "";
  // Each action is its own group: its result note, its button, its explanation - so it is clear which text belongs to which button.
  const stop =
    waiting || stopped
      ? `<div class="files-action">
      ${stopped}
      ${
        waiting
          ? `<div class="settings-actions">
        <button type="button" id="files-stop" class="modal__btn" ${s.stopping ? "disabled" : ""}>${t(s.stopping ? "settings.filesStopping" : "settings.filesStop")}</button>
      </div>
      <p class="settings-help">${t("settings.filesStopHelp")}</p>`
          : ""
      }
    </div>`
      : "";
  const retried =
    s.retried !== null
      ? `<p class="settings-help retention-notice" role="status">${escapeHtml(fill(t("settings.filesRetried"), { n: s.retried }))}</p>`
      : "";
  const dismissedNote =
    s.dismissedNow !== null
      ? `<p class="settings-help retention-notice" role="status">${escapeHtml(fill(t("settings.filesDismissed"), { n: s.dismissedNow }))}</p>`
      : "";
  // "Show dismissed" is there as long as any file is dismissed or skipped for good, even when nothing is refused any more.
  const dismissedTotal = (u.dismissed || 0) + (u.given_up || 0);
  const showDismissed = dismissedTotal
    ? `<div class="files-action"><div class="settings-actions"><button type="button" id="files-show-dismissed" class="modal__btn">${escapeHtml(fill(t("settings.filesShowDismissed"), { n: dismissedTotal }))}</button></div>
      <p class="settings-help">${t("settings.filesShowDismissedHelp")}</p></div>`
    : "";
  const retry =
    refused || retried || dismissedNote || showDismissed
      ? `<div class="files-action">
      ${retried}${dismissedNote}
      ${
        refused
          ? `<div class="settings-actions">
        <button type="button" id="files-retry" class="modal__btn" ${s.retrying ? "disabled" : ""}>${t(s.retrying ? "settings.filesRetrying" : "settings.filesRetry")}</button>
        <button type="button" id="files-dismiss" class="modal__btn" ${s.dismissing ? "disabled" : ""}>${t("settings.filesDismiss")}</button>
      </div>
      <p class="settings-help">${t("settings.filesRetryHelp")}</p>
      <p class="settings-help">${t("settings.filesDismissHelp")}</p>`
          : ""
      }
      ${showDismissed}
    </div>`
      : "";
  return `
    <div class="files-usage">
      <h3 class="files-usage__title">${t("settings.filesQueueTitle")}</h3>
      <div class="files-usage__bar" role="progressbar" aria-valuemin="0" aria-valuemax="100" aria-valuenow="${percent}" aria-label="${escapeHtml(label)}">
        <div class="files-usage__fill" style="width:${percent}%"></div>
      </div>
      <p class="settings-help">${escapeHtml(label)}</p>
      ${progress}
      ${order}
      ${done}
      ${stop}
      ${retry}
    </div>`;
}

/** Who saves the files, and whether that is happening: a one-line note, framed as a warning when the archiver is stopped.
 *  Empty while unknown. */
function renderFilesArchiver() {
  const archiver = settingsViewState.files.archiver;
  if (!archiver) return '<div id="files-archiver"></div>';
  const stopped = archiver === "stopped";
  return `<p class="files-archiver${stopped ? " files-archiver--stopped" : ""}" id="files-archiver" role="${stopped ? "alert" : "note"}">${escapeHtml(t(stopped ? "settings.filesArchiverOff" : "settings.filesArchiverOn"))}</p>`;
}

function renderFilesCard() {
  const s = settingsViewState.files;
  const error = s.error
    ? `<p class="settings-error" role="alert">${escapeHtml(s.error)}${
        s.fix
          ? ` <a href="${s.fix.href}" class="settings-fix-link">${escapeHtml(s.fix.label)}</a>`
          : ""
      }</p>`
    : "";
  let body =
    s.loading && s.policy === null
      ? `<p class="settings-help">${t("common.loading")}</p>`
      : "";
  if (s.policy !== null) {
    const notice = filesNoticeText();
    const none = FILE_KINDS.every((k) => !s.form[k]);
    const nothingAtAll = none && !s.form.text;
    body = `
      ${notice ? `<p class="settings-help retention-notice" role="status">${escapeHtml(notice)}</p>` : ""}
      <div class="files-kinds">
        ${POLICY_TICKS.map(
          (k) => `<label class="retention-keep">
            <input type="checkbox" class="files-kind" data-kind="${k}" ${s.form[k] ? "checked" : ""} ${s.busy ? "disabled" : ""}>
            ${t("settings.filesKind." + k)}
          </label>`,
        ).join("")}
      </div>
      ${!s.form.text ? `<p class="settings-help">${t("settings.filesTextOff")}</p>` : ""}
      ${none ? `<p class="settings-help">${t(nothingAtAll ? "settings.filesNoneAtAll" : "settings.filesNone")}</p>` : ""}
      <div class="settings-actions">
        <button type="button" id="files-save" class="modal__btn modal__btn--primary" ${s.busy ? "disabled" : ""}>
          ${s.busy ? t("settings.filesSaving") : t("settings.filesSave")}
        </button>
      </div>
      ${renderFilesUsage()}
    `;
  }
  return `
    <section class="settings-card settings-card--files" id="files-card">
      <h2>${t("settings.filesTitle")}</h2>
      <p class="settings-help">${t("settings.filesIntro")}</p>
      ${renderFilesArchiver()}
      ${error}
      ${body}
    </section>
  `;
}

async function failFiles(res) {
  const s = settingsViewState.files;
  const body = await res.json().catch(() => ({}));
  s.error = describeError(body.detail);
  s.fix = archiveFixLink(body.detail);
}

/** (Re)load the saved choice into the ticks. Never throws; problems land in the card. @param {HTMLElement} root */
async function loadFiles(root) {
  const s = settingsViewState.files;
  s.error = null;
  s.fix = null;
  s.loading = true;
  renderRoot(root);
  try {
    const res = await apiFetch("/api/media/policy");
    if (!res.ok) {
      s.policy = null;
      await failFiles(res);
    } else {
      s.policy = await res.json();
      for (const k of POLICY_TICKS) s.form[k] = s.policy[k] ?? true;
    }
  } catch {
    s.policy = null;
    s.error = t("common.error");
  }
  s.loading = false;
  renderRoot(root);
  await loadFilesUsage(root);
}

/**
 * The disk numbers and the archiver's state.
 * A nicety: a failure just leaves the bar (or the note) out, the ticks above keep working.
 * `quiet` = a periodic refresh: only the usage block and the archiver note are replaced, never the whole page,
 * so a field the person is typing in (the blocklist, an ignore rule) keeps its text and focus.
 */
async function loadFilesUsage(root, { quiet = false } = {}) {
  const s = settingsViewState.files;
  const [usage, archiver] = await Promise.all([
    apiFetch("/api/media/usage")
      .then(async (res) => (res.ok ? await res.json() : null))
      .catch(() => null),
    apiFetch("/api/telethon/status")
      .then(async (res) =>
        res.ok ? ((await res.json()).running ? "running" : "stopped") : null,
      )
      .catch(() => null),
  ]);
  s.usage = usage;
  // A failed status request keeps the last known answer, like the sidebar button does.
  if (archiver) s.archiver = archiver;
  if (quiet) patchFilesCard(root);
  else renderRoot(root);
}

/** Redraw only the parts of the Files card that change by themselves (see loadFilesUsage).
 *  Falls back to a full draw when the card is not there yet. */
function patchFilesCard(root) {
  // The card exists only while its pop-up is open; a closed one has nothing to patch (and the tile's summary does not show usage).
  if (settingsViewState.sheet !== "files") return;
  const usage = root.querySelector(".files-usage");
  const note = root.querySelector("#files-archiver");
  const html = renderFilesUsage();
  if (!note || (!usage && html)) {
    renderRoot(root);
    return;
  }
  note.outerHTML = renderFilesArchiver();
  if (usage) {
    if (html) usage.outerHTML = html;
    else usage.remove();
  }
  attachFilesQueueHandlers(root);
  startCurveLoaders(root);
}

/** How often the Files card re-reads the numbers while the Settings tab is open.
 *  Files arrive slowly (one at a time with a pause), so this is plenty. */
const FILES_REFRESH_MS = 30000;

/** The buttons inside the usage block ("Try again", "Dismiss", "Stop saving"); split out because that block is redrawn on its own (patchFilesCard). */
function attachFilesQueueHandlers(root) {
  const s = settingsViewState.files;
  document
    .getElementById("files-retry")
    ?.addEventListener("click", async () => {
      if (s.retrying) return;
      s.retrying = true;
      s.retried = null;
      s.dismissedNow = null;
      s.stopped = null;
      s.error = null;
      renderRoot(root);
      try {
        const res = await apiFetch("/api/media/retry", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({}),
        });
        if (res.ok) s.retried = (await res.json()).requeued;
        else await failFiles(res);
      } catch {
        s.error = t("common.error");
      }
      s.retrying = false;
      await loadFilesUsage(root);
    });
  document
    .getElementById("files-dismiss")
    ?.addEventListener("click", async () => {
      if (s.dismissing) return;
      s.dismissing = true;
      s.dismissedNow = null;
      s.retried = null;
      s.stopped = null;
      s.error = null;
      renderRoot(root);
      try {
        const res = await apiFetch("/api/media/dismiss", { method: "POST" });
        if (res.ok) s.dismissedNow = (await res.json()).dismissed;
        else await failFiles(res);
      } catch {
        s.error = t("common.error");
      }
      s.dismissing = false;
      await loadFilesUsage(root);
    });
  document
    .getElementById("files-show-dismissed")
    ?.addEventListener("click", () => {
      // The numbers change when something was skipped for good, so Settings re-reads them when the window closes.
      showDismissedDialog({ onChange: () => loadFilesUsage(root) });
    });
  document.getElementById("files-stop")?.addEventListener("click", async () => {
    if (s.stopping) return;
    s.stopping = true;
    s.stopped = null;
    s.retried = null;
    s.dismissedNow = null;
    s.error = null;
    renderRoot(root);
    try {
      const res = await apiFetch("/api/media/stop", { method: "POST" });
      if (res.ok) s.stopped = (await res.json()).stopped;
      else await failFiles(res);
    } catch {
      s.error = t("common.error");
    }
    s.stopping = false;
    await loadFilesUsage(root);
  });
}

function attachFilesHandlers(root) {
  const s = settingsViewState.files;
  // Ticking only edits the form; nothing is saved (or re-rendered, so focus stays) until "Save".
  root.querySelectorAll(".files-kind").forEach((box) =>
    box.addEventListener("change", (e) => {
      s.form[e.target.dataset.kind] = e.target.checked;
      s.notice = null;
      renderRoot(root);
      root
        .querySelector(`.files-kind[data-kind="${e.target.dataset.kind}"]`)
        ?.focus();
    }),
  );
  attachFilesQueueHandlers(root);
  document.getElementById("files-save")?.addEventListener("click", async () => {
    if (s.busy) return;
    s.busy = true;
    s.error = null;
    s.fix = null;
    s.notice = null;
    renderRoot(root);
    try {
      const res = await apiFetch("/api/media/policy", {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(
          Object.fromEntries(POLICY_TICKS.map((k) => [k, s.form[k]])),
        ),
      });
      if (res.ok) {
        const data = await res.json();
        s.policy = Object.fromEntries(
          POLICY_TICKS.map((k) => [k, data[k] ?? true]),
        );
        s.notice = { skipped: data.skipped, queued: data.queued };
      } else {
        await failFiles(res);
      }
    } catch {
      s.error = t("common.error");
    }
    s.busy = false;
    renderRoot(root);
  });
}

/** Ask the browser where this device stands (permission, subscription).
 *  Never throws. */
async function loadPush(root) {
  settingsViewState.push.status = (await readPushState()).status;
  renderRoot(root);
}

const PUSH_HELP_KEYS = {
  blocked: "settings.pushBlocked",
  insecure: "settings.pushInsecure",
  ios_install: "settings.pushIosInstall",
  unsupported: "settings.pushUnsupported",
};

/** The text for a failed push action: the server's own reason when it gave one, else a generic line. */
function pushErrorText(err) {
  if (err instanceof PushError) {
    if (err.code === "permission_denied") return null; // shown as a notice, not an error
    return describeError(err.detail);
  }
  return t("common.error");
}

/**
 * Settings -> Notifications: Web Push for the browser you are looking at (the card says so).
 * Per device on purpose: a phone and a laptop are switched on separately, and the browser decides - not the server - whether this one can.
 * Unsupported/blocked states are explained instead of hiding the card, because "where did the setting go" is a worse answer than "iPhone needs the Home Screen app".
 */
function renderPushCard() {
  const s = settingsViewState.push;
  const busy = s.busy !== null;
  const error = s.error
    ? `<p class="settings-error" role="alert">${escapeHtml(s.error)}</p>`
    : "";
  const notice = s.notice
    ? `<p class="settings-help" role="status">${t({ denied: "settings.pushDenied", testSent: "settings.pushTestSent", testNotSent: "settings.pushTestNotSent" }[s.notice])}</p>`
    : "";
  const intro = `<p class="settings-help">${t("settings.pushIntro")}</p><p class="settings-help">${t("settings.pushDelay")}</p>`;
  const privacy = `<p class="settings-help">${t("settings.pushPrivacy")}</p>`;

  if (s.status === "loading")
    return `<p class="settings-help">${t("common.loading")}</p>`;
  if (PUSH_HELP_KEYS[s.status]) {
    return `${intro}<p class="settings-help" role="status"><strong>${t(PUSH_HELP_KEYS[s.status])}</strong></p>${error}`;
  }
  if (s.status === "on") {
    return `
      ${intro}
      <p class="retention-status"><strong>${t("settings.pushOn")}</strong></p>
      ${privacy}
      ${notice}${error}
      <div class="settings-actions">
        <button type="button" id="push-test" class="modal__btn" ${busy ? "disabled" : ""}>${t("settings.pushTest")}</button>
        <button type="button" id="push-disable" class="modal__btn modal__btn--danger" ${busy ? "disabled" : ""}>${t("settings.pushDisable")}</button>
      </div>`;
  }
  return `
    ${intro}
    <p class="retention-status"><strong>${t("settings.pushOff")}</strong></p>
    ${privacy}
    ${notice}${error}
    <div class="settings-actions">
      <button type="button" id="push-enable" class="modal__btn modal__btn--primary" ${busy ? "disabled" : ""}>${t("settings.pushEnable")}</button>
    </div>`;
}

function attachPushHandlers(root) {
  const s = settingsViewState.push;
  document
    .getElementById("push-enable")
    ?.addEventListener("click", async () => {
      if (s.busy) return;
      s.busy = "enable";
      s.error = null;
      s.notice = null;
      // No await before enablePush(): the browser shows its permission prompt only for a call made straight from the click.
      const done = enablePush(getCurrentLang());
      renderRoot(root);
      try {
        await done;
      } catch (err) {
        const text = pushErrorText(err);
        if (text === null) s.notice = "denied";
        else s.error = text;
      }
      s.busy = null;
      await loadPush(root);
    });
  document
    .getElementById("push-disable")
    ?.addEventListener("click", async () => {
      if (s.busy) return;
      s.busy = "disable";
      s.error = null;
      s.notice = null;
      renderRoot(root);
      await disablePush();
      s.busy = null;
      await loadPush(root);
    });
  document.getElementById("push-test")?.addEventListener("click", async () => {
    if (s.busy) return;
    s.busy = "test";
    s.error = null;
    s.notice = null;
    renderRoot(root);
    try {
      s.notice = (await sendTestPush()) ? "testSent" : "testNotSent";
    } catch (err) {
      s.error = pushErrorText(err);
    }
    s.busy = null;
    await loadPush(root);
  });
}

function initSettingsView() {
  const root = document.getElementById("settings-root");
  if (!root) return;
  if (settingsViewState.initialized) return;
  settingsViewState.initialized = true;

  renderRoot(root);
  loadHealth(root);
  loadAutoRead(root);
  loadBlocklist(root);
  loadIgnoreRules(root);
  loadRetention(root);
  loadFiles(root);
  loadPush(root);
  // Keep the file counts moving without a page refresh.
  // Nothing runs while the tab is hidden or another tab is open, and a request of the card's own (save, retry, stop) is never overlapped.
  setInterval(() => {
    const s = settingsViewState.files;
    const visible = !document.hidden && !root.closest(".app-view")?.hidden;
    // The status strip follows its own 30 s rhythm (the old Health tab's), whatever the Files card is busy with.
    if (visible) loadHealth(root, { quiet: true });
    if (
      !visible ||
      s.policy === null ||
      s.busy ||
      s.retrying ||
      s.dismissing ||
      s.stopping ||
      s.loading
    )
      return;
    loadFilesUsage(root, { quiet: true });
  }, FILES_REFRESH_MS);
}

/**
 * Called by app.js when the Settings tab is switched back to:
 * the status strip is a live diagnostic, so it is re-read (quietly: it redraws only on a change).
 * Also what the 30 s timer below calls while the tab is visible.
 */
function refreshSettingsView() {
  const root = document.getElementById("settings-root");
  if (!settingsViewState.initialized || !root) return;
  loadHealth(root, { quiet: true });
}

export { initSettingsView, refreshSettingsView };

// Back button / swipe-back: closes the pop-up (see openSheet).
window.addEventListener("popstate", () => {
  const root = document.getElementById("settings-root");
  if (!settingsViewState.initialized || !root) return;
  const open = history.state?.tvSheet ?? null;
  if (open === null && settingsViewState.sheet !== null) hideSheet(root);
});

// Esc closes the pop-up, unless a confirmation dialog is on top of it (that one takes the key itself).
document.addEventListener("keydown", (e) => {
  if (e.key !== "Escape" || settingsViewState.sheet === null) return;
  if (document.querySelector(".modal-overlay")) return;
  const root = document.getElementById("settings-root");
  if (root && !root.closest(".app-view")?.hidden) closeSheet(root);
});

// A chat was blocked or unblocked from the chat view while this page was already loaded: re-read the list instead of showing a stale one.
// Skipped while a request of this page is in flight - that request reloads the list itself, and its own event would otherwise cause a pointless second load.
// The archiver was started or stopped (sidebar button): the Files card says whether files can be saved, so it follows at once instead of waiting for its refresh.
document.addEventListener("televault:archiverchange", (event) => {
  const s = settingsViewState.files;
  const root = document.getElementById("settings-root");
  if (!settingsViewState.initialized || !root) return;
  s.archiver = event.detail?.running ? "running" : "stopped";
  patchFilesCard(root);
});

document.addEventListener("televault:blocklistchanged", () => {
  if (!settingsViewState.initialized) return;
  const root = document.getElementById("settings-root");
  const s = settingsViewState.blocklist;
  if (root && !s.busy && !s.loading) loadBlocklist(root);
});

// Re-render in the new language - same pattern as the other views (e.g. health.js).
// The blocklist and the device list are redrawn from memory, not re-fetched.
// A server error message already shown stays in the language it was produced in until the next action;
// it is short-lived and re-translating it would need the raw `detail` kept around for no real gain.
document.addEventListener("televault:langchange", () => {
  if (!settingsViewState.initialized) return;
  const root = document.getElementById("settings-root");
  if (root) renderRoot(root);
});
