/**
 * Guide tab: what each part of TeleVault does and how to use it, in themed sections with the owner's screenshots.
 *
 * Static content, nothing to fetch: the structure is lib/guide-content.js, the words are i18n strings, the pictures are files under /img/guide/<language>/.
 * Lazy-initialised by app.js on the first open, like the other tabs, and redrawn when the language changes (the pictures change with it).
 *
 * A picture that is missing must never show as a broken image: the first failure retries the English picture (the owner may make English first),
 * the second removes the picture altogether, so the guide reads fine at any stage of the screenshot work.
 */

import { t, getCurrentLang } from "../i18n.js";
import { escapeHtml } from "../lib/dom.js";
import { GUIDE, sectionKey, stepKey, shotUrl } from "../lib/guide-content.js";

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
function stepHtml(sectionId, step, number, lang) {
  const title = t(stepKey(sectionId, step.id, "t"));
  const where = step.where
    ? `<p class="guide-step__where">${escapeHtml(t(stepKey(sectionId, step.id, "w")))}</p>`
    : "";
  const figure = step.shot
    ? `<figure class="guide-step__shot"><img src="${escapeHtml(shotUrl(lang, step.shot))}" data-shot="${escapeHtml(step.shot)}" alt="${escapeHtml(title)}" loading="lazy" decoding="async"></figure>`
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

/** The whole page as HTML for one language.
 *  Exported for the tests. */
export function renderGuideHtml(lang = getCurrentLang()) {
  const toc = GUIDE.map(
    (section) =>
      `<li><button type="button" class="guide-toc__link" data-guide-jump="${escapeHtml(section.id)}">${escapeHtml(t(sectionKey(section.id)))}</button></li>`,
  ).join("");
  const sections = GUIDE.map((section) => {
    const steps = section.steps
      .map((step, index) => stepHtml(section.id, step, index + 1, lang))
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

/** Wire the contents buttons and the picture fallbacks inside `root`. */
function attach(root, lang) {
  root.querySelectorAll("[data-guide-jump]").forEach((button) => {
    button.addEventListener("click", () => {
      const target = root.querySelector(
        `#guide-section-${button.dataset.guideJump}`,
      );
      target?.scrollIntoView({ behavior: "smooth", block: "start" });
    });
  });
  wireBackToTop(root);
  root.querySelectorAll(".guide-step__shot img").forEach((img) => {
    let triedEnglish = lang === "en";
    img.addEventListener("error", () => {
      if (!triedEnglish) {
        triedEnglish = true;
        img.src = shotUrl("en", img.dataset.shot ?? "");
        return;
      }
      img.closest(".guide-step__shot")?.remove();
    });
  });
}

function render() {
  const root = document.getElementById("guide-root");
  if (!root) return;
  const lang = getCurrentLang();
  root.innerHTML = renderGuideHtml(lang);
  attach(root, lang);
}

export function initGuideView() {
  if (guideViewState.initialized) return;
  guideViewState.initialized = true;
  render();
}

document.addEventListener("televault:langchange", () => {
  if (guideViewState.initialized) render();
});
