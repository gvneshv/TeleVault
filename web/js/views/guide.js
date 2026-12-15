/**
 * Guide tab: what each part of TeleVault does and how to use it, in themed sections with the owner's screenshots.
 *
 * Static content, nothing to fetch: the structure is lib/guide-content.js, the words are i18n strings, the pictures are files under /img/guide/ (English only for now).
 * Lazy-initialised by app.js on the first open, like the other tabs, and redrawn when the language changes.
 *
 * A picture that is missing must never show as a broken image: a failed load removes the figure altogether, so the guide reads fine at any stage of the screenshot work.
 * A picture can be opened larger in a pop-up (click or Enter on it; Esc, the x or a click outside closes it).
 * The admin-only section is drawn only for the admin account.
 */

import { t } from "../i18n.js";
import { escapeHtml } from "../lib/dom.js";
import { isAdmin } from "../lib/auth.js";
import {
  sectionKey,
  stepKey,
  shotUrl,
  visibleSections,
} from "../lib/guide-content.js";

const guideViewState = { initialized: false, topObserver: null };

/** "a\nb" -> two paragraphs, each escaped. */
function paragraphs(text) {
  return text
    .split("\n")
    .filter((line) => line.trim() !== "")
    .map((line) => `<p>${escapeHtml(line)}</p>`)
    .join("");
}

/** One step: a number, a title, an optional "where to click" line, the text and the picture. */
function stepHtml(sectionId, step, number) {
  const title = t(stepKey(sectionId, step.id, "t"));
  const where = step.where
    ? `<p class="guide-step__where">${escapeHtml(t(stepKey(sectionId, step.id, "w")))}</p>`
    : "";
  const figure = step.shot
    ? `<figure class="guide-step__shot"><button type="button" class="guide-step__zoom" data-guide-zoom aria-label="${escapeHtml(t("guide.zoom"))}: ${escapeHtml(title)}" title="${escapeHtml(t("guide.zoom"))}"><img src="${escapeHtml(shotUrl(step.shot))}" alt="${escapeHtml(title)}" loading="lazy" decoding="async"></button></figure>`
    : "";
  return `
    <li class="guide-step">
      <span class="guide-step__number" aria-hidden="true">${number}</span>
      <div class="guide-step__main">
        <h4 class="guide-step__title">${escapeHtml(title)}</h4>
        ${where}
        <div class="guide-step__text">${paragraphs(t(stepKey(sectionId, step.id, "b")))}</div>
        ${figure}
      </div>
    </li>`;
}

/**
 * The whole page as HTML in the current language. Exported for the tests.
 * @param {boolean} [admin] - include the admin-only sections (the admin account)
 */
export function renderGuideHtml(admin = isAdmin()) {
  const GUIDE = visibleSections(admin);
  const toc = GUIDE.map(
    (section) =>
      `<li><button type="button" class="guide-toc__link" data-guide-jump="${escapeHtml(section.id)}">${escapeHtml(t(sectionKey(section.id)))}</button></li>`,
  ).join("");
  const sections = GUIDE.map((section) => {
    const steps = section.steps
      .map((step, index) => stepHtml(section.id, step, index + 1))
      .join("");
    return `
      <section class="guide-section" id="guide-section-${escapeHtml(section.id)}">
        <h2 class="guide-section__title">${escapeHtml(t(sectionKey(section.id)))}</h2>
        <p class="guide-section__intro">${escapeHtml(t(sectionKey(section.id, ".intro")))}</p>
        <ol class="guide-steps">${steps}</ol>
      </section>`;
  }).join("");
  return `
    <p class="guide-lead">${escapeHtml(t("guide.lead"))}</p>
    <nav class="guide-toc" aria-label="${escapeHtml(t("guide.tocLabel"))}"><ul>${toc}</ul></nav>
    ${sections}
    <button type="button" class="guide-top" data-guide-top hidden aria-label="${escapeHtml(t("guide.backToTop"))}" title="${escapeHtml(t("guide.backToTop"))}">&#8593;</button>`;
}

/**
 * The "back to top" button: shown only once the contents row has scrolled out of view, and scrolls the whole tab back to its heading.
 * An IntersectionObserver instead of a scroll listener because the scrolling element differs by screen size
 * (the content pane on a desktop, the page on a phone) and scroll events do not bubble.
 * The button is `position: sticky` (base.css), so it stays in the corner of whichever one scrolls.
 */
function wireBackToTop(root) {
  guideViewState.topObserver?.disconnect();
  guideViewState.topObserver = null;
  const button = root.querySelector("[data-guide-top]");
  const toc = root.querySelector(".guide-toc");
  if (!(button instanceof HTMLElement) || !toc) return;
  button.addEventListener("click", () => {
    (root.closest(".app-view") ?? root).scrollIntoView({
      behavior: "smooth",
      block: "start",
    });
  });
  if (typeof IntersectionObserver === "undefined") {
    button.hidden = false; // no observer (very old browser): always visible beats never visible
    return;
  }
  guideViewState.topObserver = new IntersectionObserver((entries) => {
    for (const entry of entries) button.hidden = entry.isIntersecting;
  });
  guideViewState.topObserver.observe(toc);
}

/**
 * A picture larger, in a pop-up over the page.
 * One at a time; closed by Esc, the x, or a click outside the picture, and the focus goes back to the picture that opened it.
 * Built by hand (not lib/dialog.js) because it holds an image, not a message with buttons.
 */
function openLightbox(src, alt, opener) {
  const overlay = document.createElement("div");
  overlay.className = "guide-lightbox";
  overlay.setAttribute("role", "dialog");
  overlay.setAttribute("aria-modal", "true");
  overlay.setAttribute("aria-label", alt);
  overlay.innerHTML = `
    <button type="button" class="guide-lightbox__close" aria-label="${escapeHtml(t("dialog.close"))}" title="${escapeHtml(t("dialog.close"))}">&times;</button>
    <img class="guide-lightbox__img" src="${escapeHtml(src)}" alt="${escapeHtml(alt)}">`;
  const close = () => {
    document.removeEventListener("keydown", onKey, true);
    overlay.remove();
    opener?.focus();
  };
  const onKey = (event) => {
    if (event.key !== "Escape") return;
    event.stopPropagation();
    close();
  };
  // A click anywhere but on the picture itself closes (the backdrop, the x).
  overlay.addEventListener("click", (event) => {
    if (event.target !== overlay.querySelector(".guide-lightbox__img")) close();
  });
  document.addEventListener("keydown", onKey, true);
  document.body.append(overlay);
  /** @type {HTMLElement | null} */ (
    overlay.querySelector(".guide-lightbox__close")
  )?.focus();
}

/** Wire the contents buttons, the picture pop-ups and the picture fallbacks inside `root`. */
function attach(root) {
  root.querySelectorAll("[data-guide-jump]").forEach((button) => {
    button.addEventListener("click", () => {
      const target = root.querySelector(
        `#guide-section-${button.dataset.guideJump}`,
      );
      target?.scrollIntoView({ behavior: "smooth", block: "start" });
    });
  });
  wireBackToTop(root);
  root.querySelectorAll("[data-guide-zoom]").forEach((button) => {
    button.addEventListener("click", () => {
      const img = button.querySelector("img");
      if (img)
        openLightbox(
          img.currentSrc || img.src,
          img.alt,
          /** @type {HTMLElement} */ (button),
        );
    });
  });
  root.querySelectorAll(".guide-step__shot img").forEach((img) => {
    img.addEventListener("error", () => {
      img.closest(".guide-step__shot")?.remove();
    });
  });
}

function render() {
  const root = document.getElementById("guide-root");
  if (!root) return;
  root.innerHTML = renderGuideHtml();
  attach(root);
}

export function initGuideView() {
  if (guideViewState.initialized) return;
  guideViewState.initialized = true;
  render();
}

document.addEventListener("televault:langchange", () => {
  if (guideViewState.initialized) render();
});
