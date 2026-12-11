/**
 * The Guide tab's table of contents: which sections exist, which steps each holds, and which screenshot belongs to a step.
 *
 * Only IDS live here.
 * Every word the reader sees is an i18n string (i18n/en.js and uk.js), so the guide is translated like the rest of the app,
 * and a test (tests/unit/test_guide_js.py) fails if a section or a step is missing a title or a body in either language.
 *
 * Keys, for section `s` and step `p`:
 *   guide.s.<s>        the section's title            guide.s.<s>.intro   one line under it
 *   guide.<s>.<p>.t    the step's title               guide.<s>.<p>.b     its text; "\n" starts a new paragraph
 *   guide.<s>.<p>.w    OPTIONAL "where to click" line - present only for steps that list `where: true`
 *
 * Screenshots: a step with a `shot` shows /img/guide/<language>/<shot>.png.
 * The pictures are made by the owner, once per language (the app's own labels are part of the picture), and are NOT in the service worker's shell list:
 * a missing picture, or one not made yet, simply does not show (see views/guide.js).
 * docs: the list of pictures with what to open and what to circle is kept in the project as "TeleVault Guide tab: screenshot shot list".
 */

/** @typedef {{ id: string, shot?: string, where?: boolean }} GuideStep */
/** @typedef {{ id: string, steps: GuideStep[] }} GuideSection */

/** @type {GuideSection[]} */
export const GUIDE = [
  {
    id: "start",
    steps: [
      { id: "register", shot: "start-register" },
      { id: "link", shot: "start-link", where: true },
      { id: "archive", shot: "start-archive" },
      { id: "block", shot: "start-block", where: true },
      { id: "run", shot: "start-run", where: true },
    ],
  },
  {
    id: "reading",
    steps: [
      { id: "chats", shot: "reading-chats", where: true },
      { id: "modes", shot: "reading-modes" },
      { id: "deleted", shot: "reading-deleted" },
      { id: "search", shot: "reading-search" },
      { id: "edits", shot: "reading-edits" },
      { id: "files", shot: "reading-files" },
    ],
  },
  {
    id: "choose",
    steps: [
      { id: "blocklist", shot: "choose-blocklist", where: true },
      { id: "ignore", shot: "choose-ignore", where: true },
      { id: "files", shot: "choose-files", where: true },
    ],
  },
  {
    id: "backfill",
    steps: [
      { id: "what", shot: "backfill-form", where: true },
      { id: "limits", shot: "backfill-history" },
    ],
  },
  {
    id: "autoread",
    steps: [
      { id: "what", shot: "autoread-warning", where: true },
      { id: "choose", shot: "autoread-picker" },
    ],
  },
  {
    id: "storage",
    steps: [
      { id: "usage", shot: "storage-usage", where: true },
      { id: "cleanup", shot: "storage-cleanup", where: true },
      { id: "delete", shot: "storage-delete", where: true },
    ],
  },
  {
    id: "account",
    steps: [
      { id: "status", shot: "account-status", where: true },
      { id: "devices", shot: "account-devices", where: true },
      { id: "look", shot: "account-look" },
      { id: "admin", shot: "account-admin", where: true },
    ],
  },
  {
    id: "trouble",
    steps: [
      { id: "stopped", shot: "trouble-stopped" },
      { id: "ended", shot: "trouble-ended" },
      { id: "nofile", shot: "trouble-files" },
      { id: "nochats" },
      { id: "dberror" },
    ],
  },
];

/** The i18n key for a section's title (part "") or its intro line (part ".intro"). */
export function sectionKey(sectionId, part = "") {
  return `guide.s.${sectionId}${part}`;
}

/** The i18n key for one part of a step: "t" (title), "b" (body) or "w" (where to click). */
export function stepKey(sectionId, stepId, part) {
  return `guide.${sectionId}.${stepId}.${part}`;
}

/** Where a step's picture lives for a language. */
export function shotUrl(lang, shot) {
  return `/img/guide/${lang}/${shot}.png`;
}

/** Every i18n key the guide needs, for the translation test and nothing else. */
export function allGuideKeys() {
  const keys = [];
  for (const section of GUIDE) {
    keys.push(sectionKey(section.id), sectionKey(section.id, ".intro"));
    for (const step of section.steps) {
      keys.push(
        stepKey(section.id, step.id, "t"),
        stepKey(section.id, step.id, "b"),
      );
      if (step.where) keys.push(stepKey(section.id, step.id, "w"));
    }
  }
  return keys;
}
