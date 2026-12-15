/**
 * The "x" that empties a search box.
 *
 * Every search field in the app ends with the markup from `clearButtonHtml()`; this module's one document-level click handler does the rest.
 * Whether the button is visible is pure CSS (css/base.css: it shows while the field is NOT showing its placeholder, i.e. while it holds text),
 * so there is no state to keep in step: not when a view redraws the field, not when code sets `input.value = ""` itself.
 * That rule needs every search input to carry a non-empty placeholder - keep that when adding one.
 *
 * Emptying the field dispatches a real `input` event,
 * so each view's existing "text changed" handler (filter the list, re-run the query) runs exactly as if the person had deleted the text by hand.
 * Nothing view-specific lives here.
 */

import { t } from "../i18n.js";
import { escapeHtml } from "./dom.js";

/** The button, to be placed right after the `<input type="search">` inside a `position: relative` parent. */
export function clearButtonHtml() {
  const label = escapeHtml(t("common.clearSearch"));
  return `<button type="button" class="search-clear" aria-label="${label}" title="${label}">&times;</button>`;
}

let installed = false;

/** Install the shared click handler once (app.js calls it at start-up). */
export function installSearchClear() {
  if (installed) return;
  installed = true;
  document.addEventListener("click", (event) => {
    const target = /** @type {Element | null} */ (event.target);
    const button = target?.closest?.(".search-clear");
    if (!button) return;
    const input = /** @type {HTMLInputElement | null} */ (
      button.parentElement?.querySelector('input[type="search"]') ?? null
    );
    if (!input) return;
    input.value = "";
    input.dispatchEvent(new Event("input", { bubbles: true }));
    input.focus();
  });
}
