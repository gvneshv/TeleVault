/**
 * The "File type" dropdown of the chat view: narrows the open conversation to messages whose file is one of the ticked kinds
 * (photo, video, voice message, audio, document).
 *
 * The ticked kinds are kept by chat-view.js (`state.files`); this module only knows how to
 *   - turn a choice into the request parameters (`media=photo&media=video`, see GET /api/chats/{id}/window),
 *   - draw the control and keep it in step with the choice,
 *   - open and close its menu.
 * Pure parts (the choice, the parameters, the HTML) are separate from the DOM part so they can be tested under Node; the DOM part is checked by hand in a browser.
 *
 * Nothing is ticked = no narrowing.
 * Ticking several kinds means ANY of them (a message has one file at most, so "all of them" could never match).
 */

import { escapeHtml } from "./dom.js";

/** The kinds a message's file can have, in the order the menu lists them.
 *  Mirrors the API's `FileKind` (api/routes/chats.py) and db.queries.MEDIA_KINDS. */
export const FILE_KINDS = ["photo", "video", "voice", "audio", "document"];

/**
 * The choice after the person ticks or unticks one kind.
 * The result is always in FILE_KINDS order, so the same choice always produces the same request (and an unknown kind changes nothing).
 *
 * @param {string[]} selected the kinds ticked so far
 * @param {string} kind the one that was clicked
 * @returns {string[]}
 */
export function toggleFileKind(selected, kind) {
  if (!FILE_KINDS.includes(kind)) return selected;
  const next = new Set(selected);
  if (next.has(kind)) next.delete(kind);
  else next.add(kind);
  return FILE_KINDS.filter((k) => next.has(k));
}

/**
 * Add the choice to a window request: one `media` parameter per ticked kind.
 *
 * @param {URLSearchParams} params
 * @param {string[]} selected
 */
export function addFileKindParams(params, selected) {
  for (const kind of FILE_KINDS) {
    if (selected.includes(kind)) params.append("media", kind);
  }
}

/**
 * The ticked kinds as words for the banner ("Photos, Videos").
 *
 * @param {string[]} selected
 * @param {(key: string) => string} t the app's translator
 */
export function describeFileKinds(selected, t) {
  return FILE_KINDS.filter((k) => selected.includes(k))
    .map((k) => t(`cv.files.${k}`))
    .join(", ");
}

/**
 * The control's markup: a button that opens a menu of tick boxes.
 * The button shows how many kinds are ticked, and is highlighted while any is.
 *
 * @param {string[]} selected
 * @param {(key: string) => string} t
 */
export function renderFileFilter(selected, t) {
  const label = escapeHtml(t("cv.files.label"));
  const options = FILE_KINDS.map(
    (kind) => `<label class="cv-files__opt">
        <input type="checkbox" value="${kind}"${selected.includes(kind) ? " checked" : ""} />
        <span>${escapeHtml(t(`cv.files.${kind}`))}</span>
      </label>`,
  ).join("");
  return `<div class="cv-files" id="cv-files">
      <button type="button" class="cv-files__btn${selected.length ? " cv-files__btn--on" : ""}" id="cv-files-btn"
        aria-haspopup="true" aria-expanded="false" aria-controls="cv-files-menu">
        <span>${label}</span>
        <span class="cv-files__count" id="cv-files-count"${selected.length ? "" : " hidden"}>${selected.length || ""}</span>
      </button>
      <div class="cv-files__menu" id="cv-files-menu" role="group" aria-label="${label}" hidden>${options}</div>
    </div>`;
}

// ---------------------------------------------------------------------------
// The DOM part (checked by hand in a browser)
// ---------------------------------------------------------------------------

/** @param {boolean} open */
function setMenuOpen(open) {
  const menu = document.getElementById("cv-files-menu");
  const button = document.getElementById("cv-files-btn");
  if (!menu || !button) return;
  menu.hidden = !open;
  button.setAttribute("aria-expanded", String(open));
}

function menuIsOpen() {
  const menu = document.getElementById("cv-files-menu");
  return menu !== null && !menu.hidden;
}

let closingListenersInstalled = false;

/**
 * Close the menu on a click anywhere else and on Escape (focus returns to the button).
 * Installed once for the page: the conversation is redrawn often, and a listener added per redraw would pile up.
 */
function installClosingListeners() {
  if (closingListenersInstalled) return;
  closingListenersInstalled = true;
  document.addEventListener("click", (event) => {
    if (!menuIsOpen()) return;
    const inside = /** @type {HTMLElement} */ (event.target).closest?.(
      "#cv-files",
    );
    if (!inside) setMenuOpen(false);
  });
  document.addEventListener("keydown", (event) => {
    if (event.key !== "Escape" || !menuIsOpen()) return;
    setMenuOpen(false);
    document.getElementById("cv-files-btn")?.focus();
  });
}

/**
 * Wire the control that renderFileFilter() drew.
 *
 * @param {(kind: string) => void} onToggle called with the kind whenever a tick box changes
 */
export function initFileFilter(onToggle) {
  const root = document.getElementById("cv-files");
  if (!root) return;
  installClosingListeners();
  document.getElementById("cv-files-btn")?.addEventListener("click", () => {
    setMenuOpen(!menuIsOpen());
  });
  root.addEventListener("change", (event) => {
    const box = /** @type {HTMLInputElement} */ (event.target);
    if (box.type === "checkbox") onToggle(box.value);
  });
  // Tabbing out of the control closes it, so the menu never stays open over the conversation behind a keyboard user.
  root.addEventListener("focusout", (event) => {
    const next = /** @type {FocusEvent} */ (event).relatedTarget;
    if (next instanceof Node && !root.contains(next)) setMenuOpen(false);
  });
}

/**
 * Make the control show `selected` (after the choice changed from somewhere else, such as "Show all messages").
 *
 * @param {string[]} selected
 */
export function syncFileFilter(selected) {
  document
    .querySelectorAll("#cv-files-menu input[type=checkbox]")
    .forEach((box) => {
      const input = /** @type {HTMLInputElement} */ (box);
      input.checked = selected.includes(input.value);
    });
  const count = document.getElementById("cv-files-count");
  if (count) {
    count.textContent = selected.length ? String(selected.length) : "";
    count.hidden = selected.length === 0;
  }
  document
    .getElementById("cv-files-btn")
    ?.classList.toggle("cv-files__btn--on", selected.length > 0);
}
