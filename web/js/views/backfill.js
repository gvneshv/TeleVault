/**
 * Backfill view.
 *
 * Lets the user trigger a historical-message backfill from the web UI (previously CLI-only), see its live progress, and review past runs.
 *
 * Polls GET /api/backfill/status every few seconds while a run is active - the backfill process is a separate subprocess from the API server,
 * so polling is the only way the UI learns about progress;
 * there is no push channel.
 *
 * Checks GET /api/telethon/status before allowing a start, since backfill.py and main.py cannot share the Telegram session at the same time.
 */

import { t, getCurrentLang } from "../i18n.js";
import { escapeHtml } from "../lib/dom.js";
import { clearButtonHtml } from "../lib/search-clear.js";
import { describeError } from "../lib/errors.js";
import { archiveFixLink } from "../lib/archive-error.js";
import { apiFetch } from "../lib/auth.js";
import { showAlert } from "../lib/dialog.js";
import {
  render as renderPagination,
  attach as attachPaginationHandlers,
} from "../lib/pagination.js";

const HISTORY_PER_PAGE = 20;

const POLL_INTERVAL_MS = 3000;
// Slower than the backfill-progress poll,
// and runs independently of it - the telethon connection note used to only refresh as a side effect of the backfill-progress poll,
// which only runs while a backfill is actively in progress.
// Starting/stopping the live archiver from the nav button while sitting idle on this tab left the note frozen at whatever it said when the tab was first opened,
// since nothing was polling to notice the change.
const TELETHON_POLL_INTERVAL_MS = 5000;

// A run is only ever truly over once the status file says so explicitly.
// "idle" is NOT one of these - it's also what fetchBackfillStatus() returns on a network hiccup,
// and what the status file briefly still shows in the instant right after a start request,
// before the new subprocess has had a chance to write anything.
// Treating "idle" as terminal caused polling to die moments after starting a run,
// and the progress bar/Start button to look stale until the user manually reopened the modal.
const TERMINAL_STATES = new Set(["completed", "cancelled", "error"]);

// How long to keep giving a just-started run the benefit of the doubt while the status file still reads "idle".
// Must comfortably exceed subprocess spawn latency
// (Windows in particular can be slow here - see process_utils.py notes)
// so the very first poll or two after clicking Start doesn't get mistaken for "this never actually started".
const AWAITING_START_TIMEOUT_MS = 15000;

const backfillViewState = {
  initialized: false,
  pollTimer: null,
  telethonPollTimer: null,
  telethonRunning: null,
  modalOpen: false,
  historyFetchInFlight: false,
  historyEverFetched: false,
  historyHtml: null,
  historyData: null,
  historyPage: 1,
  lastSeenState: null,
  renderGeneration: 0,
  awaitingStart: false,
  awaitingStartAt: null,
  // The chat picker's data (GET /api/backfill/chats), fetched each time the start dialog opens.
  chatChoices: { available: false, updated_at: null, chats: [] },
  // The chats ticked in the start dialog, as id strings.
  // EMPTY = every chat (the "All chats" tick). Kept here so a language switch, which redraws the dialog, does not lose the choice.
  chatSelection: new Set(),
  // Id of the run the status file described when Start was pressed.
  // A different id afterwards means the file now describes the NEW run -
  // the only reliable way to tell "my run already finished" from "that is still the previous run's leftover state".
  startedFrom: null,
  // The id of the run the status file described at the last draw.
  lastRunId: null,
  // History must be re-read as soon as possible (a run was started, or ended without a "running" draw in between).
  historyStale: false,
  // How a run that was over before a progress bar could appear ended ("completed" | "cancelled" | "error"), for the one-line note; null = none.
  quickFinish: null,
};

// This backend emits UTC timestamps in two shapes: SQLite's CURRENT_TIMESTAMP default ("YYYY-MM-DD HH:MM:SS", no offset - used for backfill_runs rows)
// and Python's isoformat() (now fixed to include a real +00:00 offset for the live status file,
// but older cached data or a not-yet-restarted process could still emit the old naive "YYYY-MM-DDTHH:MM:SS.ffffff" form).
// Neither naive form is safe to hand to `new Date()` directly: per the JS Date Time String spec,
// a date-time string with no timezone marker is parsed as LOCAL time, not UTC - silently shifting every duration/ETA calculation by a full timezone offset.
// If the string already carries an explicit offset, trust it as-is;
// otherwise normalize the separator and mark it UTC.
function parseUtc(value) {
  if (!value) return null;
  if (/[zZ]|[+-]\d{2}:\d{2}$/.test(value)) return new Date(value);
  return new Date(value.replace(" ", "T") + "Z");
}

function formatDuration(seconds) {
  if (!seconds || seconds < 0) return "-";
  const h = Math.floor(seconds / 3600);
  const m = Math.floor((seconds % 3600) / 60);
  const s = Math.floor(seconds % 60);
  const hUnit = t("backfill.unitHour");
  const mUnit = t("backfill.unitMinute");
  const sUnit = t("backfill.unitSecond");
  if (h > 0) return `${h}${hUnit} ${m}${mUnit}`;
  if (m > 0) return `${m}${mUnit} ${s}${sUnit}`;
  return `${s}${sUnit}`;
}

// toLocaleString() with no arguments uses the BROWSER's ambient locale, not the app's own EN/UK toggle - and without explicit field widths,
// the output length varies (e.g. a single-digit hour vs a double-digit one), which is what made history rows look inconsistently sized.
// Pinning both the locale and 2-digit widths for every field fixes both at once.
function formatDateTime(date) {
  if (!date) return "-";
  return date.toLocaleString(getCurrentLang(), {
    day: "2-digit",
    month: "2-digit",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
    hour12: false,
  });
}

function renderDisclaimer() {
  return `
    <div class="backfill-disclaimer">
      <h2>${t("backfill.aboutTitle")}</h2>
      <p class="backfill-disclaimer__intro">${t("backfill.aboutIntro")}</p>
      <ul>
        <li>${t("backfill.disclaimerSession")}</li>
        <li>${t("backfill.disclaimerDeleted")}</li>
        <li>${t("backfill.disclaimerEdits")}</li>
        <li>${t("backfill.disclaimerTimer")}</li>
        <li>${t("backfill.disclaimerApprox")}</li>
        <li>${t("backfill.disclaimerBackground")}</li>
      </ul>
      <p class="backfill-disclaimer__warning" role="note">${t("backfill.mediaWarning")}</p>
    </div>
  `;
}

function renderTelethonStatus() {
  const running = backfillViewState.telethonRunning;
  const label =
    running === null
      ? t("backfill.checkingConnection")
      : running
        ? t("backfill.connectionOn")
        : t("backfill.connectionOff");
  // Only call out the row (and only show the second sentence) when the archiver is actually blocking a backfill
  // - a connected archiver isn't inherently a bad state anywhere else in the app, it only matters here.
  const blocked = running === true;
  return `
    <div class="backfill-status-row ${blocked ? "backfill-status-row--blocked" : ""}">
      <span>${label}${blocked ? ` ${t("backfill.blockedNote")}` : ""}</span>
    </div>
  `;
}

/** One line for a run that was over before a progress bar could appear: without it a quick backfill looks like nothing happened.
 *  Empty otherwise. */
function renderQuickFinish(status) {
  const how = backfillViewState.quickFinish;
  if (!how || status.state === "running") return "";
  // A known reason says what to do, which "see the log" does not.
  const key =
    how !== "error"
      ? "backfill.finishedQuick"
      : status.reason === "telegram_session_ended"
        ? "error.telegramSessionEnded"
        : "backfill.finishedQuickError";
  return `<p class="backfill-quick-note" role="status">${escapeHtml(t(key))}</p>`;
}

/** "Messages checked: N · saved: M": moves while a chat is still being walked, even when every message in it is skipped.
 *  Empty for a run whose status file predates the counters. */
function renderLiveCounts(status) {
  if (status.messages_checked == null) return "";
  const text = t("backfill.checked")
    .replace("{checked}", Number(status.messages_checked).toLocaleString())
    .replace("{stored}", Number(status.messages_stored ?? 0).toLocaleString());
  return `<div class="backfill-progress__live">${escapeHtml(text)}</div>`;
}

function renderProgress(status) {
  if (!status || status.state === "idle" || TERMINAL_STATES.has(status.state))
    return "";
  // Primary progress signal: chats completed, not messages processed.
  // overall_total can be dominated by a handful of large, mostly-already-archived chats on an incremental run,
  // which keeps a message-count percentage pinned near 0% for a long stretch even while real progress
  // (chats_done advancing) is happening - chats_done/chats_total doesn't have that problem, since every chat counts the same regardless of size.
  const chatsPercent =
    status.chats_total > 0
      ? Math.min(
          100,
          Math.round((status.chats_done / status.chats_total) * 100),
        )
      : 0;
  const elapsed = status.started_at
    ? (Date.now() - parseUtc(status.started_at).getTime()) / 1000
    : 0;
  const eta =
    chatsPercent > 0
      ? Math.round((elapsed / chatsPercent) * (100 - chatsPercent))
      : null;
  const stateLabel =
    {
      running: t("backfill.stateRunning"),
      completed: t("backfill.stateCompleted"),
      cancelled: t("backfill.stateCancelled"),
      error: t("backfill.stateError"),
    }[status.state] ?? status.state;

  return `
    <div class="backfill-progress">
      <div class="backfill-progress__chat">${stateLabel}${status.current_chat ? ` - ${escapeHtml(status.current_chat)}` : ""}</div>
      <div class="progress-bar${status.state === "running" ? " progress-bar--running" : ""}" style="--sheen-phase: -${Date.now() % 1800}ms"><div class="progress-bar__fill" style="width: ${chatsPercent}%"></div></div>
      <div class="backfill-progress__meta">
        <span>${status.chats_done ?? 0}/${status.chats_total ?? "?"} ${t("backfill.chats")} · ${chatsPercent}%</span>
        <span>${eta !== null && status.state === "running" ? `${t("backfill.eta")}: ~${formatDuration(eta)}` : formatDuration(elapsed)}</span>
      </div>
      ${renderLiveCounts(status)}
      ${status.flood_wait_seconds ? `<div class="backfill-progress__wait">${escapeHtml(t("backfill.floodWait").replace("{seconds}", String(Number(status.flood_wait_seconds))))}</div>` : ""}
      ${status.state === "running" ? `<button id="backfill-cancel-btn" class="backfill-cancel-btn">${t("backfill.cancel")}</button>` : ""}
    </div>
  `;
}

function renderHistory(data) {
  const history = data?.items ?? [];
  if (history.length === 0)
    return `<div class="empty-state">${t("backfill.noHistory")}</div>`;
  const stateLabels = {
    running: t("backfill.stateRunning"),
    completed: t("backfill.stateCompleted"),
    cancelled: t("backfill.stateCancelled"),
    error: t("backfill.stateError"),
  };
  const rows = history
    .map(
      (run) => `
    <tr>
      <td>${formatDateTime(parseUtc(run.started_at))}</td>
      <td>${stateLabels[run.status] ?? run.status}${run.error_message === "telegram_session_ended" ? ` - ${t("health.sessionEnded")}` : ""}</td>
      <td>${run.chats_done ?? 0}</td>
      <td>${run.messages_stored ?? 0}</td>
      <td>${run.messages_skipped ?? 0}</td>
      <td>${run.finished_at ? formatDuration((parseUtc(run.finished_at) - parseUtc(run.started_at)) / 1000) : "-"}</td>
    </tr>
  `,
    )
    .join("");
  return `
    <div class="backfill-history-scroll">
    <table class="backfill-history-table">
      <thead><tr>
        <th>${t("backfill.historyStarted")}</th><th>${t("backfill.historyStatus")}</th>
        <th>${t("backfill.historyChats")}</th><th>${t("backfill.historyStored")}</th>
        <th>${t("backfill.historySkipped")}</th><th>${t("backfill.historyDuration")}</th>
      </tr></thead>
      <tbody>${rows}</tbody>
    </table>
    </div>
    ${renderPagination(data.page, data.pages)}
  `;
}

function renderModal() {
  const running = backfillViewState.telethonRunning;
  return `
    <div class="modal-overlay" id="backfill-modal-overlay">
      <div class="modal">
        <h2>${t("backfill.confirmTitle")}</h2>
        ${running ? `<div class="modal__warning">${t("backfill.warningConnectionOn")}</div>` : ""}
        <p>${t("backfill.confirmBody")}</p>
        <fieldset class="backfill-chats">
          <legend>${t("backfill.chatLabel")}</legend>
          ${renderChatPicker(backfillViewState.chatChoices)}
          <p class="backfill-chats__count" id="backfill-chat-count"></p>
          <p class="backfill-chats__count">${t(backfillViewState.chatChoices.available ? "backfill.chatHint" : "backfill.chatHintUnavailable")}</p>
        </fieldset>
        <div class="modal__field">
          <label for="backfill-limit-input">${t("backfill.limitLabel")}</label>
          <input id="backfill-limit-input" type="number" min="1" placeholder="${t("backfill.limitPlaceholder")}" />
        </div>
        <div class="modal__field">
          <label for="backfill-mode-input">${t("backfill.modeLabel")}</label>
          <select id="backfill-mode-input" class="blocklist-select">
            <option value="all">${t("backfill.modeAll")}</option>
            <option value="text">${t("backfill.modeText")}</option>
            <option value="media">${t("backfill.modeMedia")}</option>
          </select>
          <span>${t("backfill.modeHint")}</span>
        </div>
        <div class="modal__actions">
          <button class="modal__btn" id="backfill-modal-cancel">${t("common.cancel")}</button>
          <button class="modal__btn modal__btn--primary" id="backfill-modal-confirm" ${running ? "disabled" : ""}>
            ${t("backfill.confirmStart")}
          </button>
        </div>
      </div>
    </div>
  `;
}

async function fetchTelethonStatus() {
  try {
    const res = await apiFetch("/api/telethon/status");
    if (!res.ok) throw new Error();
    backfillViewState.telethonRunning = !!(await res.json()).running;
  } catch {
    backfillViewState.telethonRunning = null;
  }
}

async function fetchBackfillStatus() {
  try {
    const res = await apiFetch("/api/backfill/status");
    if (!res.ok) throw new Error();
    return await res.json();
  } catch {
    return { state: "idle" };
  }
}

/** The chats the start dialog may offer.
 *  On any failure the dialog still works with "All chats" only. */
async function fetchBackfillChats() {
  try {
    const res = await apiFetch("/api/backfill/chats");
    if (!res.ok) throw new Error();
    return await res.json();
  } catch {
    return { available: false, updated_at: null, chats: [] };
  }
}

/**
 * The chat picker of the start dialog: a scrollable list of ticks, "All chats" first, then private chats, groups and channels (the server sorts by name).
 * Ticking nothing is the same as "All chats" - that line is ticked for you, and ticking any chat untick it (wireChatPicker keeps the two in step).
 */
function renderChatPicker(choices) {
  const selected = backfillViewState.chatSelection;
  const groups = [
    ["private", "backfill.chatGroupPrivate"],
    ["group", "backfill.chatGroupGroups"],
    ["channel", "backfill.chatGroupChannels"],
  ];
  const kindOf = (chat) =>
    chat.chat_type === "supergroup" ? "group" : chat.chat_type;
  const rowsFor = (kind) =>
    choices.chats
      .filter((chat) => kindOf(chat) === kind)
      .map((chat) => {
        const id = String(Number(chat.chat_id));
        const name = chat.name ?? id;
        return `<label data-name="${escapeHtml(name.toLowerCase())}"><input type="checkbox" class="backfill-chat" value="${id}" ${selected.has(id) ? "checked" : ""}><span>${escapeHtml(name)}</span></label>`;
      })
      .join("");
  const grouped = groups
    .map(([kind, labelKey]) => [labelKey, rowsFor(kind)])
    .filter(([, rows]) => rows)
    .map(
      ([labelKey, rows]) =>
        `<div class="backfill-chats__group" role="presentation">${escapeHtml(t(labelKey))}</div>${rows}`,
    )
    .join("");
  const filter = choices.chats.length
    ? `<div class="search-field"><input type="search" class="backfill-chats__filter" id="backfill-chat-filter" placeholder="${escapeHtml(t("backfill.chatFilter"))}" autocomplete="off">${clearButtonHtml()}</div>`
    : "";
  return `${filter}
    <div class="backfill-chats__box">
      <label><input type="checkbox" id="backfill-chat-all" ${selected.size === 0 ? "checked" : ""}><span>${escapeHtml(t("backfill.chatAll"))}</span></label>
      ${grouped}
    </div>`;
}

/** Make the picker's ticks work together, and keep the choice in backfillViewState.chatSelection. @param {ParentNode} scope */
function wireChatPicker(scope) {
  const selected = backfillViewState.chatSelection;
  const all = /** @type {HTMLInputElement | null} */ (
    scope.querySelector("#backfill-chat-all")
  );
  if (!all) return;
  const boxes = /** @type {HTMLInputElement[]} */ ([
    ...scope.querySelectorAll(".backfill-chat"),
  ]);
  const count = scope.querySelector("#backfill-chat-count");
  const sync = () => {
    // Nothing ticked can only mean "everything": the line cannot be unticked by hand.
    all.checked = selected.size === 0;
    if (count)
      count.textContent = selected.size
        ? t("backfill.chatSelected").replace("{n}", String(selected.size))
        : "";
  };
  all.addEventListener("change", () => {
    selected.clear();
    boxes.forEach((box) => (box.checked = false));
    sync();
  });
  boxes.forEach((box) =>
    box.addEventListener("change", () => {
      if (box.checked) selected.add(box.value);
      else selected.delete(box.value);
      sync();
    }),
  );
  // Hiding a row never unticks it: a chat ticked, then filtered out of sight, is still part of the run (the counter says how many).
  scope
    .querySelector("#backfill-chat-filter")
    ?.addEventListener("input", (e) => {
      const needle = /** @type {HTMLInputElement} */ (e.target).value
        .trim()
        .toLowerCase();
      scope
        .querySelectorAll(".backfill-chats__box label[data-name]")
        .forEach((row) => {
          row.hidden = needle !== "" && !row.dataset.name?.includes(needle);
        });
    });
  sync();
}

async function fetchBackfillHistory(page = 1) {
  try {
    const res = await apiFetch(
      `/api/backfill/history?page=${page}&per_page=${HISTORY_PER_PAGE}`,
    );
    if (!res.ok) throw new Error();
    return await res.json();
  } catch {
    return {
      items: [],
      total: 0,
      page: 1,
      per_page: HISTORY_PER_PAGE,
      pages: 1,
    };
  }
}

/**
 * Wire up the pagination control inside #backfill-history-root (if present) for the given PaginatedResponse.
 * Needed both right after a fresh fetch and after renderRoot() re-inserts previously-cached history HTML
 * (tab revisits, language switches, cancel/start re-renders) - renderPagination()'s markup has no listeners of its own until this runs.
 */
function attachHistoryPagination(data) {
  const historyRoot = document.getElementById("backfill-history-root");
  if (!historyRoot || !data?.items?.length) return;
  attachPaginationHandlers(historyRoot, data.page, data.pages, (page) => {
    loadHistoryPage(page);
  });
}

/** Fetch one page of backfill history, cache it, and paint it into #backfill-history-root. */
async function loadHistoryPage(page) {
  if (backfillViewState.historyFetchInFlight) return;
  backfillViewState.historyFetchInFlight = true;
  backfillViewState.historyPage = page;
  try {
    const data = await fetchBackfillHistory(page);
    backfillViewState.historyData = data;
    backfillViewState.historyHtml = renderHistory(data);
    const historyRoot = document.getElementById("backfill-history-root");
    if (historyRoot) {
      historyRoot.innerHTML = backfillViewState.historyHtml;
      attachHistoryPagination(data);
    }
  } finally {
    backfillViewState.historyFetchInFlight = false;
    // A run started or ended while this read was in flight, so what it returned may predate the new row: read again, from page 1 where the new row is.
    if (backfillViewState.historyStale) {
      backfillViewState.historyStale = false;
      loadHistoryPage(1);
    }
  }
}

/** Re-read the history now (page 1: runs are listed newest first), or right after the read that is running. */
function refreshHistoryNow() {
  if (backfillViewState.historyFetchInFlight) {
    backfillViewState.historyStale = true;
    return;
  }
  backfillViewState.historyEverFetched = true;
  loadHistoryPage(1);
}

async function refreshTelethonStatusRow() {
  await fetchTelethonStatus();
  const row = document.querySelector(".backfill-status-row");
  // Only patch if the row is currently on screen (view still open) - replacing renderTelethonStatus()'s wrapper element in place,
  // not the whole root, so this can't clobber the progress bar/history/modal it happens to run alongside.
  if (row) row.outerHTML = renderTelethonStatus();
}

function startTelethonPolling() {
  if (backfillViewState.telethonPollTimer) return;
  backfillViewState.telethonPollTimer = setInterval(
    refreshTelethonStatusRow,
    TELETHON_POLL_INTERVAL_MS,
  );
}

async function openModal(root) {
  // Before the dialog is drawn, so it never shows a picker that fills in a moment later.
  backfillViewState.chatChoices = await fetchBackfillChats();
  // A chat ticked earlier may have left the list (blocked since, or the list is not available any more): drop it, so it is never sent unseen.
  const offered = new Set(
    backfillViewState.chatChoices.chats.map((chat) =>
      String(Number(chat.chat_id)),
    ),
  );
  backfillViewState.chatSelection = new Set(
    [...backfillViewState.chatSelection].filter((id) => offered.has(id)),
  );
  backfillViewState.modalOpen = true;
  await renderRoot(root);

  const overlay = document.getElementById("backfill-modal-overlay");
  if (!overlay) return;
  wireChatPicker(overlay);
  document
    .getElementById("backfill-modal-cancel")
    .addEventListener("click", () => {
      backfillViewState.modalOpen = false;
      renderRoot(root);
    });
  overlay.addEventListener("click", (e) => {
    if (e.target === overlay) {
      backfillViewState.modalOpen = false;
      renderRoot(root);
    }
  });
  document
    .getElementById("backfill-modal-confirm")
    .addEventListener("click", async () => {
      // Empty = "All chats"; otherwise the ids ticked in the picker.
      const chats = [...backfillViewState.chatSelection];
      const limit =
        document.getElementById("backfill-limit-input").value || null;
      // "all" | "text" | "media" - the server rejects anything else.
      const mode = document.getElementById("backfill-mode-input").value;
      let started = false;
      try {
        const res = await apiFetch("/api/backfill/start", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            chats,
            limit: limit ? Number(limit) : null,
            mode,
          }),
        });
        started = res.ok;
        if (!res.ok) {
          const body = await res.json().catch(() => ({}));
          // Same as the archiver button: only the fixable "archive not created yet" error carries a link (archiveFixLink returns null otherwise).
          // The cooldown carries a number the generic reason text cannot hold: say how long is left.
          const cooldownWait =
            body.detail?.reason === "backfill_cooldown" &&
            body.detail.retry_after_seconds
              ? t("backfill.cooldownWait").replace(
                  "{time}",
                  formatDuration(Number(body.detail.retry_after_seconds)),
                )
              : null;
          await showAlert(cooldownWait ?? describeError(body.detail), {
            link: archiveFixLink(body.detail),
          });
        }
      } catch {
        await showAlert(t("common.error"));
      }
      backfillViewState.modalOpen = false;
      if (started) {
        // The status file still holds the PREVIOUS run's terminal state (completed/cancelled) for a moment,
        // until the new subprocess overwrites it - without this flag,
        // that stale read looks indistinguishable from "this new run already finished" and wrongly clears the poll timer we're about to start.
        backfillViewState.awaitingStart = true;
        backfillViewState.awaitingStartAt = Date.now();
        // What the status file said before this run: if it says something else later, the file belongs to the new run (see renderRoot).
        backfillViewState.startedFrom = backfillViewState.lastRunId;
        backfillViewState.quickFinish = null;
        backfillViewState.chatSelection = new Set();
        startPolling(root);
      }
      await renderRoot(root);
    });
}

async function renderRoot(root) {
  const myGeneration = ++backfillViewState.renderGeneration;

  // Status and telethon-connection checks are fast, file-based reads.
  // History is DB-backed and fetched separately below, once the DOM below already exists - a slow history query (e.g. under heavy write load)
  // must never hold back the progress bar or Start button from updating, which is exactly what happened when all three were awaited together.
  const [status] = await Promise.all([
    fetchBackfillStatus(),
    fetchTelethonStatus(),
  ]);

  // setInterval fires on a fixed clock regardless of whether the previous tick's fetch has resolved yet.
  // If an earlier tick is slow (network jitter) and a later tick's fetch resolves first,
  // the earlier one must not still overwrite the DOM with its now-stale result once it finally resolves
  // - that looked like the progress bar randomly failing to appear (or reverting) until an unrelated re-render
  // (e.g. switching tabs and back) happened to land cleanly.
  if (myGeneration !== backfillViewState.renderGeneration) return;

  root.innerHTML = `
    ${renderDisclaimer()}
    ${renderTelethonStatus()}
    <button id="backfill-start-btn" class="backfill-start-btn" ${status.state === "running" ? "disabled" : ""}>
      ${t("backfill.startButton")}
    </button>
    ${renderProgress(status)}
    <div id="backfill-quick-finish">${renderQuickFinish(status)}</div>
    <h2 class="stats-section-title backfill-history-title">${t("backfill.historyTitle")}</h2>
    <div id="backfill-history-root">${backfillViewState.historyHtml ?? t("common.loading")}</div>
    ${backfillViewState.modalOpen ? renderModal() : ""}
  `;

  document
    .getElementById("backfill-start-btn")
    ?.addEventListener("click", async () => {
      await fetchTelethonStatus();
      await openModal(root);
    });
  document
    .getElementById("backfill-cancel-btn")
    ?.addEventListener("click", async (e) => {
      const btn = e.currentTarget;
      btn.disabled = true;
      btn.textContent = t("common.loading");
      try {
        await apiFetch("/api/backfill/cancel", { method: "POST" });
      } catch {
        // Best-effort - the render below reflects reality either way.
      }
      await renderRoot(root);
    });

  // Reattach pagination click handlers for whatever history HTML was just painted above - renderPagination()'s markup carries no listeners of its own,
  // and this render may be reusing backfillViewState.historyHtml from a previous fetch
  // (tab revisit, language switch, etc.) rather than going through the fresh-fetch path below.
  attachHistoryPagination(backfillViewState.historyData);

  // The status file already describes the run that was just started (a different run id than before Start), and it is over:
  // the run was too quick for any poll to see it "running", so no progress bar was ever drawn and the "just finished" rule below would never fire.
  const ownRunOver =
    backfillViewState.awaitingStart &&
    TERMINAL_STATES.has(status.state) &&
    status.run_id != null &&
    status.run_id !== backfillViewState.startedFrom;
  if (ownRunOver) {
    backfillViewState.awaitingStart = false;
    backfillViewState.awaitingStartAt = null;
    backfillViewState.quickFinish = status.state;
    if (backfillViewState.pollTimer) {
      clearInterval(backfillViewState.pollTimer);
      backfillViewState.pollTimer = null;
    }
    refreshHistoryNow();
  }
  // A start that never produced a new run (the process refused, e.g. a cooldown it saw first) leaves the old terminal state in the file for good:
  // stop waiting for it after the grace period instead of polling forever.
  if (
    !ownRunOver &&
    backfillViewState.awaitingStart &&
    TERMINAL_STATES.has(status.state) &&
    Date.now() - backfillViewState.awaitingStartAt > AWAITING_START_TIMEOUT_MS
  ) {
    backfillViewState.awaitingStart = false;
    backfillViewState.awaitingStartAt = null;
  }
  if (status.run_id != null) backfillViewState.lastRunId = status.run_id;
  if (status.state === "running") backfillViewState.quickFinish = null;

  if (status.state === "running") {
    startPolling(root);
    backfillViewState.awaitingStart = false;
    backfillViewState.awaitingStartAt = null;
  } else if (
    TERMINAL_STATES.has(status.state) &&
    backfillViewState.pollTimer &&
    !backfillViewState.awaitingStart
  ) {
    clearInterval(backfillViewState.pollTimer);
    backfillViewState.pollTimer = null;
  } else if (status.state === "idle") {
    // The status file reads "idle" for a moment right after a start request too (see TERMINAL_STATES comment above)
    // - so a single idle read here isn't proof the run never started.
    // Only give up once we've waited past a generous grace period with no sign of life;
    // a start attempt genuinely stuck past that point isn't going to resolve on its own.
    if (
      !backfillViewState.awaitingStart ||
      Date.now() - backfillViewState.awaitingStartAt > AWAITING_START_TIMEOUT_MS
    ) {
      backfillViewState.awaitingStart = false;
      backfillViewState.awaitingStartAt = null;
    }
  }
  // "idle": leave any existing poll timer alone - see TERMINAL_STATES' comment.

  const justFinished =
    backfillViewState.lastSeenState === "running" && status.state !== "running";
  const shouldFetchHistory =
    !backfillViewState.historyEverFetched || justFinished;
  backfillViewState.lastSeenState = status.state;
  // The session can die after the progress bar was already up (the worker writes "running" before it signs in): say why it vanished.
  if (justFinished && status.reason === "telegram_session_ended")
    backfillViewState.quickFinish = status.state;
  // The note's own rules ran above, after the page was drawn: draw it with their result instead of waiting for a render that may never come.
  const note = document.getElementById("backfill-quick-finish");
  if (note) note.innerHTML = renderQuickFinish(status);

  // History only changes when a run starts or finishes - re-fetching it on
  // every 3-second poll tick during an active run hit the DB for no reason
  // and visibly re-rendered a table that hadn't actually changed. Guarded
  // against overlap too: if a previous call's history fetch is still in
  // flight, don't pile another one on top of an already-busy database.
  if (shouldFetchHistory && !backfillViewState.historyFetchInFlight) {
    backfillViewState.historyEverFetched = true;
    // A run that just finished adds a new row at the top of the (newest-first) history - jump back to page 1 so it's actually visible,
    // rather than staying on whatever page the user happened to be paginated to before.
    if (justFinished) backfillViewState.historyPage = 1;
    loadHistoryPage(backfillViewState.historyPage);
  }
}

function startPolling(root) {
  if (backfillViewState.pollTimer) return;
  backfillViewState.pollTimer = setInterval(
    () => renderRoot(root),
    POLL_INTERVAL_MS,
  );
}

function initBackfillView() {
  backfillViewState.initialized = true;
  const root = document.getElementById("backfill-root");
  if (root) renderRoot(root);
  startTelethonPolling();
}

// Re-render in the new language. Routed through openModal() rather than a
// plain renderRoot() when the modal is open, since renderRoot() alone only
// paints the modal's markup - it doesn't attach its button listeners
// (openModal() does that right after rendering). Calling renderRoot()
// directly here would leave a freshly-relabeled modal with dead buttons.
document.addEventListener("televault:langchange", () => {
  if (!backfillViewState.initialized) return;
  // renderRoot() re-inserts backfillViewState.historyHtml as-is (see the "Loading forever" fix above) rather than refetching on every render,
  // so without this it stayed in whatever language it was originally fetched in.
  if (backfillViewState.historyData) {
    backfillViewState.historyHtml = renderHistory(
      backfillViewState.historyData,
    );
  }
  const root = document.getElementById("backfill-root");
  if (!root) return;
  if (backfillViewState.modalOpen) openModal(root);
  else renderRoot(root);
});

export { initBackfillView };
