/**
 * Keep a scroll container where it was put while its content is still growing.
 *
 * Why this exists: opening a chat scrolls to the newest message (or to an anchor) at once, but the photos in it are fetched afterwards
 * (lib/media-view.js loads them when they come near the screen) and a photo has no known height until it has loaded.
 * Each one that arrives pushes everything below it further down, so the view ends up part-way up the history, parked at a photo -
 * which looked like "the chat opens at some random picture".
 * The fix is not to guess heights but to put the view back every time the content changes size, until the owner takes over.
 *
 * The hold ends by itself when:
 *   - the owner interacts (wheel, touch, a key, a click or a scrollbar drag inside the container) - from then on the scroll position is theirs;
 *   - `maxMs` has passed (slow files must not keep pulling the view back for ever);
 *   - the returned `release()` is called (another conversation was opened, older messages were loaded, ...).
 */

/** How long, at most, the view is held.
 *  Longer than a normal photo takes, short enough that a stalled download cannot fight the reader. */
export const HOLD_MAX_MS = 15000;

const TAKE_OVER_EVENTS = ["wheel", "touchstart", "keydown", "pointerdown"];

/**
 * @param {HTMLElement} scroller the scrolling element
 * @param {() => void} apply puts the view where it belongs (scroll to the bottom, or to an anchor)
 * @param {{ maxMs?: number }} [options]
 * @returns {() => void} release(): stop holding (safe to call more than once)
 */
export function holdScroll(scroller, apply, { maxMs = HOLD_MAX_MS } = {}) {
  let active = true;
  let observer = null;
  let timer = null;

  function release() {
    if (!active) return;
    active = false;
    observer?.disconnect();
    clearTimeout(timer);
    for (const name of TAKE_OVER_EVENTS)
      scroller.removeEventListener(name, release, true);
    scroller.removeEventListener("load", reapply, true);
  }

  function reapply() {
    if (active) apply();
  }

  for (const name of TAKE_OVER_EVENTS)
    scroller.addEventListener(name, release, { capture: true, passive: true });
  // An <img> that finished loading: `load` does not bubble, so it is caught on the way down.
  scroller.addEventListener("load", reapply, true);
  // Anything else that changes the height (a player appearing, a note replacing a button).
  if (typeof ResizeObserver === "function") {
    observer = new ResizeObserver(reapply);
    for (const child of Array.from(scroller.children)) observer.observe(child);
  }
  timer = setTimeout(release, maxMs);
  return release;
}
