/**
 * Which time an edited message shows, and what hovering it explains.
 *
 * A message shows the time of the version on screen: its sending time while untouched, the time of its LAST edit once edited
 * (the archive keeps that in `messages.edited_at`, Telegram's own edit time when it supplied one).
 * The edit history panel cannot answer this by itself: after a single edit it lists only the original, so the current version's time was shown nowhere.
 * The hover title gives both dates, so nothing is lost by showing the later one.
 *
 * Pure (the formatters come in as arguments) so a Node test can run it without a browser.
 */

/**
 * @param {{ date: string | null, edited_at?: string | null }} message
 * @param {boolean} isEdited - the message counts as edited (flag or history rows)
 * @param {{ formatTime: (iso: string | null) => string, formatDateTime: (iso: string | null) => string, dayKey: (iso: string | null) => string, titleFor: (original: string, edited: string) => string }} fmt
 * @returns {{ iso: string | null, text: string, title: string | null, edited: boolean }}
 *   `text` is the time alone when the edit happened on the day the message was sent, otherwise date and time (so "14:02" cannot be misread).
 */
export function messageTimeInfo(message, isEdited, fmt) {
  const editedAt = isEdited && message.edited_at ? message.edited_at : null;
  if (!editedAt) {
    return {
      iso: message.date,
      text: fmt.formatTime(message.date),
      title: null,
      edited: false,
    };
  }
  const sameDay = fmt.dayKey(editedAt) === fmt.dayKey(message.date);
  return {
    iso: editedAt,
    text: sameDay ? fmt.formatTime(editedAt) : fmt.formatDateTime(editedAt),
    title: fmt.titleFor(
      fmt.formatDateTime(message.date),
      fmt.formatDateTime(editedAt),
    ),
    edited: true,
  };
}
