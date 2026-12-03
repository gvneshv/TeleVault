/**
 * The "Show dismissed" window of Settings -> Files: every file that was dismissed (could not be saved - too large, storage full, failed),
 * with its chat, type, size and reason, and one button per file to skip it for good.
 *
 * What the owner can do here, and what it means (the same text is in the window):
 *  - Do nothing with a file: it stays dismissed, and "Try again" puts it back in the download queue like any refused file.
 *    This is the point of the window - after freeing disk space or raising a limit, only the files NOT skipped are retried.
 *  - "Skip for good": "Try again" never queues that file.
 *    There is no undo button; the way back is deleting the chat's data and backfilling it again.
 *
 * Built with DOM APIs and textContent only (chat names and file names are other people's text).
 * Reuses .modal-overlay / .modal (base.css).
 * Escape, the Close button and a click on the backdrop close it; `onChange` runs once on close when something was skipped, so Settings can refresh its numbers.
 */

import { t } from "../i18n.js";
import { apiFetch } from "./auth.js";
import { describeError } from "./errors.js";
import { formatBytes } from "./media-view.js";
import { showConfirm } from "./dialog.js";

/** A message with the number filled in; `{n}` is the only placeholder used here. */
const fill = (text, values) =>
  text.replace(/\{(\w+)\}/g, (_, key) => String(values[key] ?? ""));

/** One list row, as a <li>.
 *  `onSkip(row)` is called by its button. */
function buildRow(item, onSkip) {
  const li = document.createElement("li");
  li.className = "dismissed-row";
  if (item.given_up) li.classList.add("dismissed-row--given-up");

  const main = document.createElement("div");
  main.className = "dismissed-row__main";
  const chat = document.createElement("strong");
  chat.textContent = item.chat_name || `#${item.chat_id}`;
  const detail = document.createElement("span");
  detail.className = "dismissed-row__detail";
  const parts = [
    t(`settings.filesKind.${item.kind}`),
    item.size_bytes != null ? formatBytes(item.size_bytes) : null,
    item.media_name,
  ];
  detail.textContent = parts.filter(Boolean).join(" · ");
  const why = document.createElement("span");
  why.className = "dismissed-row__why";
  why.textContent = t(`media.status.${item.status}`);
  main.append(chat, detail, why);
  li.append(main);

  const side = document.createElement("div");
  side.className = "dismissed-row__side";
  if (item.given_up) {
    side.textContent = t("settings.dismissedSkipped");
  } else {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "modal__btn";
    button.textContent = t("settings.dismissedSkip");
    button.addEventListener("click", () => onSkip(item, li, side));
    side.append(button);
  }
  li.append(side);
  return li;
}

/**
 * Open the window.
 * @param {{ onChange?: () => void }} [options]
 * @returns {Promise<void>} resolves when the window is closed.
 */
function showDismissedDialog({ onChange } = {}) {
  return new Promise((resolve) => {
    const previouslyFocused = document.activeElement;
    let changed = false;

    const overlay = document.createElement("div");
    overlay.className = "modal-overlay";
    const dialog = document.createElement("div");
    dialog.className = "modal modal--wide";
    dialog.setAttribute("role", "dialog");
    dialog.setAttribute("aria-modal", "true");

    const title = document.createElement("h2");
    title.textContent = t("settings.dismissedTitle");
    const intro = document.createElement("p");
    intro.className = "modal__message";
    intro.textContent = t("settings.dismissedIntro");
    const status = document.createElement("p");
    status.className = "settings-help";
    status.setAttribute("role", "status");
    const list = document.createElement("ul");
    list.className = "dismissed-list";
    const actions = document.createElement("div");
    actions.className = "settings-actions";
    const close = document.createElement("button");
    close.type = "button";
    close.className = "modal__btn modal__btn--primary";
    close.textContent = t("dialog.close");
    actions.append(close);
    dialog.append(title, intro, status, list, actions);
    overlay.append(dialog);

    function finish() {
      document.removeEventListener("keydown", onKey, true);
      overlay.remove();
      if (previouslyFocused instanceof HTMLElement) previouslyFocused.focus();
      if (changed) onChange?.();
      resolve();
    }
    function onKey(event) {
      if (event.key !== "Escape") return;
      // The confirm dialog on top handles its own Escape; this one must not close underneath it.
      if (document.querySelectorAll(".modal-overlay").length > 1) return;
      event.preventDefault();
      finish();
    }
    close.addEventListener("click", finish);
    overlay.addEventListener("mousedown", (event) => {
      if (event.target === overlay) finish();
    });
    document.addEventListener("keydown", onKey, true);

    async function skip(item, li, side) {
      const ok = await showConfirm(t("settings.dismissedConfirm"), {
        confirmLabel: t("settings.dismissedSkip"),
        danger: true,
      });
      if (!ok) return;
      status.textContent = "";
      try {
        const res = await apiFetch("/api/media/give-up", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ message_ids: [item.message_id] }),
        });
        if (!res.ok) {
          const body = await res.json().catch(() => ({}));
          status.textContent = describeError(body.detail);
          return;
        }
        changed = true;
        item.given_up = true;
        li.classList.add("dismissed-row--given-up");
        side.textContent = t("settings.dismissedSkipped");
      } catch {
        status.textContent = t("common.error");
      }
    }

    async function load() {
      status.textContent = t("common.loading");
      try {
        const res = await apiFetch("/api/media/dismissed");
        if (!res.ok) {
          const body = await res.json().catch(() => ({}));
          status.textContent = describeError(body.detail);
          return;
        }
        const body = await res.json();
        status.textContent =
          body.total > body.items.length
            ? fill(t("settings.dismissedShowing"), {
                shown: body.items.length,
                total: body.total,
              })
            : body.items.length === 0
              ? t("settings.dismissedNone")
              : "";
        list.replaceChildren(...body.items.map((item) => buildRow(item, skip)));
      } catch {
        status.textContent = t("common.error");
      }
    }

    document.body.append(overlay);
    close.focus();
    load();
  });
}

export { showDismissedDialog };
