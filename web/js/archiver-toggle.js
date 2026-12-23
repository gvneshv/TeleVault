/**
 * Persistent archiver run/stop control, lives in the nav bar (see #archiver-toggle in index.html) so it's reachable from every view,
 * not scoped to a single tab like the other view modules.
 *
 * Talks to GET/POST /api/telethon/{status,start,stop} (see api/routes/telethon.py).
 * Polls status every POLL_INTERVAL_MS so the button reflects reality even when the archiver was started/stopped some other way
 * (another device, cron, systemd, a manual `python main.py`, or a crash) - not just after this button's own clicks.
 *
 * Self-initializes on DOMContentLoaded, like theme.js - this file is imported for that side effect by app.js, it has no exported init() to call lazily.
 */

import { t } from "./i18n.js";
import { describeError } from "./lib/errors.js";
import { archiveFixLink } from "./lib/archive-error.js";
import { apiFetch } from "./lib/auth.js";
import { showAlert, showConfirm } from "./lib/dialog.js";

// The status endpoint only reads a small heartbeat file, so a short interval is cheap.
// It is what makes a start/stop done on ANOTHER device show up here.
// Timers are throttled or frozen in background tabs and on locked phones, so a visibility/focus listener (below) catches up the moment the page is looked at again.
const POLL_INTERVAL_MS = 5000;

// main.py takes a moment to actually connect to Telegram (or disconnect) after the start/stop request returns
// - a single status check immediately afterward often still shows the OLD state, which made the button look like it hadn't done anything.
// Poll more tightly for a short window right after a click instead of waiting for the next slow periodic tick.
const SETTLE_POLL_INTERVAL_MS = 1000;
const SETTLE_POLL_MAX_ATTEMPTS = 15;

const state = {
  // "unknown" until the first status fetch resolves - avoids flashing a wrong running/stopped label for a moment on page load.
  status: "unknown",
  busy: false,
  // Telegram has rejected the saved session (GET /api/telethon/status): why a start that was accepted never reaches "running".
  sessionEnded: false,
};

/**
 * The archiver's last known state: "running" | "stopped" | "unknown" (before the first answer).
 * For views that only need to say whether files can be saved right now (the chat header's "unsaved media" line);
 * they follow changes through the `televault:archiverchange` event below.
 * @returns {"running"|"stopped"|"unknown"}
 */
export function getArchiverStatus() {
  return state.status;
}

/** @param {HTMLElement} button */
function render(button) {
  const label = button.querySelector(".archiver-toggle__label");

  if (state.busy) {
    label.textContent =
      state.status === "running"
        ? t("archiver.stopping")
        : t("archiver.starting");
    button.disabled = true;
    button.dataset.state = "busy";
    return;
  }

  button.disabled = state.status === "unknown";
  button.dataset.state = state.status;

  if (state.status === "running") {
    label.textContent = `${t("archiver.running")} · ${t("archiver.stopAction")}`;
  } else if (state.status === "stopped") {
    label.textContent = `${t("archiver.stopped")} · ${t("archiver.startAction")}`;
  } else {
    label.textContent = "";
  }
  // Dot color comes from the [data-state] CSS rule, driven by button.dataset.state.

  // The same words as a tooltip: in the collapsed rail the label is visually hidden, and a sighted user would otherwise get a bare icon.
  button.title = label.textContent ?? "";
}

/** @param {HTMLElement} button */
async function refreshStatus(button) {
  try {
    const res = await apiFetch("/api/telethon/status");
    const data = await res.json();
    const next = data.running ? "running" : "stopped";
    const changed = next !== state.status;
    state.status = next;
    state.sessionEnded = !!data.session_ended;
    // Other views (Settings -> Files says whether files can be saved right now) follow the archiver without a poll of their own.
    if (changed)
      document.dispatchEvent(
        new CustomEvent("televault:archiverchange", {
          detail: { running: data.running },
        }),
      );
  } catch {
    // Leave state.status as whatever it last was rather than flipping to "unknown" on a single flaky request - a transient fetch failure
    // shouldn't make a running archiver look unreachable.
  }
  render(button);
}

/**
 * Poll status repeatedly until it reflects the expected post-action state
 * (or we give up after SETTLE_POLL_MAX_ATTEMPTS)
 * - keeps the button in its "busy" state the whole time so the user sees continuous feedback instead of one premature check.
 * @param {HTMLElement} button
 * @param {"running"|"stopped"} expected
 */
async function settlePoll(button, expected) {
  for (let attempt = 0; attempt < SETTLE_POLL_MAX_ATTEMPTS; attempt++) {
    await new Promise((resolve) =>
      setTimeout(resolve, SETTLE_POLL_INTERVAL_MS),
    );
    await refreshStatus(button); // updates state.status, still renders busy since state.busy is still true
    if (state.status === expected) break;
    // The worker found out that the session is dead and has exited: waiting longer cannot change anything.
    if (expected === "running" && state.sessionEnded) break;
  }
  state.busy = false;
  render(button);
  if (
    expected === "running" &&
    state.status !== "running" &&
    state.sessionEnded
  ) {
    await showAlert(t("error.telegramSessionEnded"));
  }
}

/** @param {HTMLElement} button */
async function handleClick(button) {
  if (state.busy || state.status === "unknown") return;

  if (
    state.status === "running" &&
    !(await showConfirm(t("archiver.confirmStop"), { danger: true }))
  ) {
    return;
  }

  const wasRunning = state.status === "running";
  state.busy = true;
  render(button);

  const endpoint = wasRunning ? "stop" : "start";
  let ok = true;
  try {
    const res = await apiFetch(`/api/telethon/${endpoint}`, { method: "POST" });
    if (!res.ok) {
      ok = false;
      const body = await res.json().catch(() => ({}));
      // "Your archive database hasn't been created yet" gets a "Create archive database" link; every other error is plain text (archiveFixLink returns null).
      await showAlert(describeError(body.detail), {
        link: archiveFixLink(body.detail),
      });
    }
  } catch {
    ok = false;
    await showAlert(t("common.error"));
  }

  if (ok) {
    await settlePoll(button, wasRunning ? "stopped" : "running");
  } else {
    state.busy = false;
    await refreshStatus(button);
  }
}

document.addEventListener("DOMContentLoaded", () => {
  const button = document.getElementById("archiver-toggle");
  if (!button) return;

  render(button);
  refreshStatus(button);
  // Skipped while hidden (nobody is looking) and while this button's own click is settling (settlePoll() is already polling, faster).
  setInterval(() => {
    if (!document.hidden && !state.busy) refreshStatus(button);
  }, POLL_INTERVAL_MS);
  document.addEventListener("visibilitychange", () => {
    if (!document.hidden && !state.busy) refreshStatus(button);
  });
  button.addEventListener("click", () => handleClick(button));
});

document.addEventListener("televault:langchange", () => {
  const button = document.getElementById("archiver-toggle");
  if (button) render(button);
});
