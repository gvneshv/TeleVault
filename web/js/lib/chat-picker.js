/**
 * The chat picker of Settings -> Auto-read: a search box above a scrollable list of ticks, channels first, then groups.
 *
 * It deliberately looks and behaves like the Backfill dialog's picker (same CSS classes, `.backfill-chats*`) but is its own small module:
 * Backfill's picker has an "All chats" line and private chats, which here must NOT exist
 * (auto-read is always an explicit choice, never "everything", and never a private chat),
 * and touching a working screen to share ten lines of markup was not worth the regression risk.
 *
 * The functions here are pure markup and event wiring.
 * The caller owns the selection (a Set of chat ids as STRINGS, so it compares and serialises the same everywhere) and decides what a change means (views/settings.js).
 */

import { t } from "../i18n.js";
import { escapeHtml } from "./dom.js";
import { clearButtonHtml } from "./search-clear.js";

/** The sections of the list, in reading order: [chat_type values it holds, heading string].
 *  A supergroup is a group to the reader (Backfill does the same). */
const PICKER_SECTIONS = [
  [["channel"], "backfill.chatGroupChannels"],
  [["group", "supergroup"], "backfill.chatGroupGroups"],
];

/** The same list with private chats first: Settings -> "Chats not archived" may block a private chat (auto-read never may). */
const PICKER_SECTIONS_WITH_PRIVATE = [
  [["private"], "backfill.chatGroupPrivate"],
  ...PICKER_SECTIONS,
];

/** A chat id as the selection stores it. */
const chatKey = (chatId) => String(Number(chatId));

/**
 * True when both selections hold exactly the same ids, whatever the order they were ticked in.
 * What decides whether "Save" has anything to save: ticking a chat and unticking it again is no change at all.
 *
 * @param {Set<string>} a
 * @param {Set<string>} b
 */
function sameSelection(a, b) {
  if (a.size !== b.size) return false;
  for (const id of a) if (!b.has(id)) return false;
  return true;
}

/**
 * The picker's markup.
 *
 * @param {{ chat_id: number, name: string | null, chat_type: string }[]} chats - already sorted by the server
 * @param {Set<string>} selected
 * @param {string} filter - the search text typed so far, so a redraw keeps the list narrowed
 * @param {string} idPrefix - namespaces the element ids ("autoread" -> #autoread-chat-filter)
 * @param {{ includePrivate?: boolean }} [options] - `includePrivate` adds the "Private chats" section (the blocklist's picker)
 */
function renderChatPicker(
  chats,
  selected,
  filter,
  idPrefix,
  { includePrivate = false } = {},
) {
  const needle = filter.trim().toLowerCase();
  const rowsFor = (types) =>
    chats
      .filter((chat) => types.includes(chat.chat_type))
      .map((chat) => {
        const id = chatKey(chat.chat_id);
        const name = chat.name ?? id;
        const lower = name.toLowerCase();
        const hidden = needle !== "" && !lower.includes(needle);
        return `<label data-name="${escapeHtml(lower)}" ${hidden ? "hidden" : ""}><input type="checkbox" class="${idPrefix}-chat" value="${id}" ${selected.has(id) ? "checked" : ""}><span>${escapeHtml(name)}</span></label>`;
      })
      .join("");
  const sections = (
    includePrivate ? PICKER_SECTIONS_WITH_PRIVATE : PICKER_SECTIONS
  )
    .map(([types, labelKey]) => [labelKey, rowsFor(types)])
    .filter(([, rows]) => rows)
    .map(
      ([labelKey, rows]) =>
        `<div class="backfill-chats__group" role="presentation">${escapeHtml(t(labelKey))}</div>${rows}`,
    )
    .join("");
  return `
    <div class="search-field"><input type="search" class="backfill-chats__filter" id="${idPrefix}-chat-filter" value="${escapeHtml(filter)}" placeholder="${escapeHtml(t("backfill.chatFilter"))}" autocomplete="off">${clearButtonHtml()}</div>
    <div class="backfill-chats__box">${sections}</div>`;
}

/**
 * Make the ticks and the search box work, and keep `selected` up to date.
 *
 * Hiding a row never unticks it: a chat ticked and then filtered out of sight is still chosen (the counter shows how many).
 * When `max` chats are ticked the rest are disabled, so the limit is reached by the person, never by a rejected save.
 *
 * @param {ParentNode} scope
 * @param {Set<string>} selected - mutated in place
 * @param {{ idPrefix: string, max: number, onChange: () => void, onFilter: (text: string) => void }} options
 */
function wireChatPicker(
  scope,
  selected,
  { idPrefix, max, onChange, onFilter },
) {
  const boxes = /** @type {HTMLInputElement[]} */ ([
    ...scope.querySelectorAll(`.${idPrefix}-chat`),
  ]);
  const applyLimit = () =>
    boxes.forEach((box) => {
      box.disabled = !box.checked && selected.size >= max;
    });
  boxes.forEach((box) =>
    box.addEventListener("change", () => {
      if (box.checked) selected.add(box.value);
      else selected.delete(box.value);
      applyLimit();
      onChange();
    }),
  );
  scope
    .querySelector(`#${idPrefix}-chat-filter`)
    ?.addEventListener("input", (e) => {
      const text = /** @type {HTMLInputElement} */ (e.target).value;
      const needle = text.trim().toLowerCase();
      scope
        .querySelectorAll(".backfill-chats__box label[data-name]")
        .forEach((row) => {
          row.hidden = needle !== "" && !row.dataset.name?.includes(needle);
        });
      onFilter(text);
    });
  applyLimit();
}

export { chatKey, renderChatPicker, sameSelection, wireChatPicker };
