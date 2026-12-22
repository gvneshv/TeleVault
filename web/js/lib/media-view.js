/**
 * Files of archived messages, shown in the chat view (step 5 of media archiving).
 *
 * Why the files are fetched by script instead of `<img src="/api/media/file/12">`:
 * the API wants the bearer token, which lives in memory only (lib/auth.js) and which the browser cannot attach to an <img>/<video> request.
 * So the file is requested with apiFetch(), turned into a blob and shown from a `blob:` URL.
 *
 * What is loaded when:
 *   - photos: automatically, once they scroll near the screen (IntersectionObserver) - a photo is small and the owner expects to see it;
 *     clicking one opens it large (a lightbox) with a Save button, and a Save button sits under it too;
 *   - video, voice, audio: only after a click ("Play ..."), then a player and a Save button.
 *     A chat can hold hundreds of them, and a video is large;
 *   - documents: a box with the file's name and size and "Save", "Open" (only for PDF and plain text) and a "?" saying what opens and why the rest does not.
 *     Nothing is fetched until a button is pressed.
 *
 * Saving is always ONE file, under the sender's own name (message.media_name).
 * A file without one (photos, voice messages) is saved as `televault-<chat>-<type>-<DDMMYY_HHMMSS>.<ext>` (generatedBaseName), so a folder of them says what each is.
 *
 * Safety: the server only labels a file as image/video/audio/PDF/plain text when its own bytes say so (utils/media_files.sniff_media_type);
 * everything else, HTML and SVG included, arrives as application/octet-stream.
 * The blob keeps that type, so anything else is only ever SAVED, never opened inside the app's origin; a "?" next to the button says why.
 *
 * The chat view redraws message lists by replacing innerHTML all the time, so nothing is wired to individual elements:
 * a MutationObserver finds new `.cv-media` boxes, a delegated click handler serves the buttons,
 * and fetched files are remembered (small LRU) so a redraw does not download them again.
 */
import { t } from "../i18n.js";
import { escapeHtml } from "./dom.js";
import { apiFetch } from "./auth.js";

/** Kinds the archive records; anything else gets no media box. */
const KINDS = ["photo", "video", "voice", "audio", "document"];

/** Statuses that explain why there is no file (a stored file has its own box). */
const WAITING_STATUSES = [
  "pending",
  // Only for an earlier version of an edited message whose file was replaced before it was ever downloaded (the chat view maps its "pending" to this).
  "replaced",
  "skipped",
  "too_large",
  "disk_full",
  "unavailable",
  "failed",
  "removed",
];

/** Extensions of documents the browser may open in a new tab (PDF, and plain text shown as text).
 *  Repeats utils/media_files.TEXT_EXTENSIONS plus "pdf": the button has to be decided from the name, before anything is fetched.
 *  The server stays the authority: a file whose bytes do not match is sent as a download, and then "Open" saves it instead. */
const OPENABLE_EXTENSIONS = ["pdf", "txt", "md", "csv", "log"];

function extensionOf(name) {
  const dot = typeof name === "string" ? name.lastIndexOf(".") : -1;
  return dot > 0 ? name.slice(dot + 1).toLowerCase() : "";
}

/** The words used in a generated file name (not translated: file names are for the file system, and stay the same in every language). */
const NAME_PARTS = {
  photo: "photo",
  video: "video",
  voice: "audio_message",
  audio: "audio",
  document: "file",
};

const pad2 = (n) => String(n).padStart(2, "0");

/** `televault-<chat>-<type>-<DDMMYY_HHMMSS>`, without extension (the server's name decides that), for a file that has no name of its own.
 *  The chat is reduced to letters and digits (any script) joined by "_", at most 30 characters; "chat" when nothing is left.
 *  The time is the message's, in the browser's time zone - the one the chat view shows - so the name matches what the owner sees.
 *  Not unique by itself (two photos in one second of one chat); the browser then adds " (1)" like for any download. */
function generatedBaseName(message, chatLabel) {
  const chat =
    String(chatLabel ?? "")
      .toLowerCase()
      .replace(/[^\p{L}\p{N}]+/gu, "_")
      .replace(/^_+|_+$/g, "")
      .slice(0, 30)
      .replace(/_+$/, "") || "chat";
  // new Date(null) is the epoch, not an invalid date, hence the explicit check.
  const date = new Date(message.date || NaN);
  const when = Number.isNaN(date.getTime())
    ? mediaKey(message.id)
    : `${pad2(date.getDate())}${pad2(date.getMonth() + 1)}${pad2(date.getFullYear() % 100)}_${pad2(date.getHours())}${pad2(date.getMinutes())}${pad2(date.getSeconds())}`;
  return `televault-${chat}-${NAME_PARTS[message.media_kind] ?? "file"}-${when}`;
}

/** Fetched files kept as blob URLs (id -> {url, type, filename}).
 *  Oldest are dropped (and revoked) beyond this many. */
const CACHE_LIMIT = 80;
const cache = new Map();
/** Ids being fetched right now, so a redraw during a download does not start a second one. */
const inFlight = new Map();

/** "1.4 MB", "10.7 GB", "12 KB".
 *  Decimal units, like the rest of the UI and Telegram itself.
 *  One decimal at every size, dropped when it is a zero: rounding to a whole number from 10 up made a 10 GiB limit read "11 GB",
 *  which matches neither the ".env" value the owner typed nor the real 10.7 GB. */
function formatBytes(n) {
  if (typeof n !== "number" || !Number.isFinite(n) || n < 0) return "";
  const units = ["B", "KB", "MB", "GB"];
  let value = n;
  let i = 0;
  while (value >= 1000 && i < units.length - 1) {
    value /= 1000;
    i += 1;
  }
  let text = i === 0 ? Math.round(value) : Number(value.toFixed(1));
  // 999.96 KB rounds to "1000": carry it into the next unit instead of printing it.
  if (text >= 1000 && i < units.length - 1) {
    text = Number((text / 1000).toFixed(1));
    i += 1;
  }
  return `${text} ${t("media.unit." + units[i])}`;
}

/** A stored document: its name and size, and what can be done with it.
 *  Unlike the other kinds the box is never replaced by the file - the buttons act on it where it stands. */
function renderDocumentBlock(message, size, chatLabel) {
  const name = typeof message.media_name === "string" ? message.media_name : "";
  const canOpen = OPENABLE_EXTENSIONS.includes(extensionOf(name));
  const sizeText = size
    ? ` <span class="cv-media__size">${escapeHtml(size)}</span>`
    : "";
  const openButton = canOpen
    ? `<button type="button" class="cv-media__view">${escapeHtml(t("media.open"))}</button>`
    : "";
  // On every document, not only the save-only ones: the hint says which kinds open and why the rest do not.
  const why = `<button type="button" class="cv-media__why" aria-expanded="false" title="${escapeHtml(t("media.why.label"))}" aria-label="${escapeHtml(t("media.why.label"))}">?</button>`;
  return `<div class="cv-media cv-media--document" data-media-id="${mediaKey(message.id)}" data-kind="document" data-state="idle" data-name="${escapeHtml(name)}" data-base="${escapeHtml(generatedBaseName(message, chatLabel))}">
      <div class="cv-media__file"><span class="cv-media__filename">${escapeHtml(name || t("messages.media.document"))}</span>${sizeText}</div>
      <div class="cv-media__buttons">${openButton}<button type="button" class="cv-media__save">${escapeHtml(t("media.save"))}</button>${why}</div>
      <p class="cv-media__hint" hidden>${escapeHtml(t("media.why.text"))}</p>
    </div>`;
}

/** The box a message's file goes in, or "" when the message has no file or the archive does not know its state (then the plain kind label is shown). */
function renderMediaBlock(message, chatLabel = "") {
  const kind = message.media_kind;
  const status = message.media_status;
  if (!KINDS.includes(kind) || !status) return "";
  const kindLabel = escapeHtml(t(`messages.media.${kind}`));
  const size = formatBytes(message.media_size);

  if (status === "stored" && kind === "document")
    return renderDocumentBlock(message, size, chatLabel);
  if (status === "stored") {
    const action =
      kind === "photo" ? "show" : kind === "document" ? "download" : "play";
    const label = escapeHtml(t(`media.${action}.${kind}`));
    const sizeText = size
      ? ` <span class="cv-media__size">${escapeHtml(size)}</span>`
      : "";
    return `<div class="cv-media cv-media--${kind}" data-media-id="${mediaKey(message.id)}" data-kind="${kind}" data-state="idle" data-base="${escapeHtml(generatedBaseName(message, chatLabel))}">
      <button type="button" class="cv-media__open">${label}${sizeText}</button>
    </div>`;
  }
  if (!WAITING_STATUSES.includes(status)) return "";
  const why = escapeHtml(t(`media.status.${status}`));
  const sizeText =
    size && status !== "unavailable" ? ` (${escapeHtml(size)})` : "";
  return `<div class="cv-media cv-media--note" data-state="note"><span class="cv-media__kind">${kindLabel}</span> - ${why}${sizeText}</div>`;
}

/** The cache key and `data-media-id` of a file: the message id (a number) for the current file, or "h<id>" for a file kept for an earlier version of an edited message.
 *  Anything else is reduced to digits, so a value can never carry markup or reach a URL as something else. */
function mediaKey(id) {
  const text = String(id);
  return /^h?\d+$/.test(text) ? text : "0";
}

/** Where a file is fetched from, by its mediaKey. */
function fileUrl(key) {
  return key.startsWith("h")
    ? `/api/media/history/${key.slice(1)}/file`
    : `/api/media/file/${key}`;
}

function remember(id, entry) {
  cache.set(id, entry);
  while (cache.size > CACHE_LIMIT) {
    const oldest = cache.keys().next().value;
    URL.revokeObjectURL(cache.get(oldest).url);
    cache.delete(oldest);
  }
}

/** The name the server offered: `filename*` (UTF-8, percent-encoded) when present, else the plain ASCII `filename`, else `televault-<id>`. */
function filenameFromDisposition(disposition, id) {
  const text = disposition || "";
  const encoded = /filename\*=UTF-8''([^;]+)/i.exec(text)?.[1];
  if (encoded) {
    try {
      return decodeURIComponent(encoded);
    } catch {
      /* fall through to the plain name */
    }
  }
  return /filename="?([^";]+)"?/.exec(text)?.[1] || `televault-${id}`;
}

/** Download one file into the cache.
 *  Resolves to the entry, or null on any failure. */
function fetchFile(id) {
  if (cache.has(id)) return Promise.resolve(cache.get(id));
  if (inFlight.has(id)) return inFlight.get(id);
  const job = (async () => {
    try {
      const res = await apiFetch(fileUrl(id));
      if (!res.ok) return null;
      const blob = await res.blob();
      const entry = {
        url: URL.createObjectURL(blob),
        blob,
        type: blob.type || "application/octet-stream",
        filename: filenameFromDisposition(
          res.headers.get("Content-Disposition"),
          id,
        ),
      };
      remember(id, entry);
      return entry;
    } catch {
      return null;
    } finally {
      inFlight.delete(id);
    }
  })();
  inFlight.set(id, job);
  return job;
}

/** Put the fetched file into its box: a picture (click to enlarge), or a player with a Save button.
 *  Anything else (not expected for these kinds) is offered as Save only. */
function showEntry(box, entry) {
  const kind = box.dataset.kind;
  const url = escapeHtml(entry.url);
  const major = entry.type.split("/")[0];
  const saveButton = `<button type="button" class="cv-media__save cv-media__save--small">${escapeHtml(t("media.save"))}</button>`;
  let inner;
  if (major === "image") {
    // A button around the picture: reachable by keyboard, and clicking it opens the large view (Save is there).
    inner = `<button type="button" class="cv-media__zoom" title="${escapeHtml(t("media.zoom"))}" aria-label="${escapeHtml(t("media.zoom"))}"><img class="cv-media__img" src="${url}" alt="${escapeHtml(t("messages.media." + kind))}" loading="lazy"></button>
      <button type="button" class="cv-media__save cv-media__save--wide">${escapeHtml(t("media.save"))}</button>`;
  } else if (major === "video") {
    inner = `<video class="cv-media__video" src="${url}" controls preload="metadata" playsinline></video>${saveButton}`;
  } else if (major === "audio") {
    inner = `<audio class="cv-media__audio" src="${url}" controls preload="metadata"></audio>${saveButton}`;
  } else {
    inner = saveButton;
  }
  box.dataset.state = "ready";
  box.innerHTML = inner;
}

/** The name a box's file is saved under: the sender's own, else the generated base plus the extension the server chose (`televault-<id>.<ext>`). */
function saveName(box, entry) {
  if (box.dataset.name) return box.dataset.name;
  const extension = extensionOf(entry.filename);
  return box.dataset.base
    ? `${box.dataset.base}${extension ? `.${extension}` : ""}`
    : entry.filename;
}

/** Hand a fetched file to the browser's download under `name` (see saveName). */
function triggerDownload(entry, name) {
  // Saved as application/octet-stream whatever the file is:
  // with a typed blob a browser may pick the extension from the type instead of the name (a .md as text/plain -> .txt).
  // Defensive - not reproduced in headless Chrome on Linux, where the name was kept either way.
  const saveUrl = URL.createObjectURL(
    new Blob([entry.blob], { type: "application/octet-stream" }),
  );
  const link = document.createElement("a");
  link.href = saveUrl;
  link.download = name || entry.filename;
  link.hidden = true;
  document.body.append(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(saveUrl), 60_000);
}

/** Show an error line in a box that stays on the page (documents, players); the next click removes it. */
function showBoxError(box) {
  box.querySelector(".cv-media__status--error")?.remove();
  box.insertAdjacentHTML(
    "beforeend",
    `<span class="cv-media__status cv-media__status--error" role="alert">${escapeHtml(t("media.loadFailed"))}</span>`,
  );
}

/** Fetch the box's file (cached after the first time) while its buttons are disabled, so a double click does not start two downloads.
 *  Resolves to the entry, or null after showing the error. */
async function fetchForBox(box) {
  if (box.dataset.busy === "1") return null;
  const buttons = box.querySelectorAll("button");
  box.dataset.busy = "1";
  buttons.forEach((b) => (b.disabled = true));
  box.querySelector(".cv-media__status--error")?.remove();
  const entry = await fetchFile(box.dataset.mediaId);
  delete box.dataset.busy;
  buttons.forEach((b) => (b.disabled = false));
  if (!entry && box.isConnected) showBoxError(box);
  return entry;
}

/** The "Save" buttons: this one file, under its own name. */
async function saveFromBox(box) {
  const entry = await fetchForBox(box);
  if (entry) triggerDownload(entry, saveName(box, entry));
}

/** The "Open" button of a PDF or text document: the file in a new tab.
 *  If the server did not label it as one of those (the bytes did not match its name) it is saved instead, never shown in the app's origin. */
async function openFromBox(box) {
  const entry = await fetchForBox(box);
  if (!entry) return;
  if (entry.type === "application/pdf" || entry.type.startsWith("text/plain")) {
    const link = document.createElement("a");
    link.href = entry.url;
    link.target = "_blank";
    link.rel = "noopener";
    link.hidden = true;
    document.body.append(link);
    link.click();
    link.remove();
  } else {
    triggerDownload(entry, saveName(box, entry));
  }
}

/** The large view of a photo: Save, Close, Esc or a click outside the picture closes it. */
function openLightbox(box) {
  const entry = cache.get(box.dataset.mediaId);
  if (!entry) return;
  const overlay = document.createElement("div");
  overlay.className = "cv-lightbox";
  overlay.setAttribute("role", "dialog");
  overlay.setAttribute("aria-modal", "true");
  const image = document.createElement("img");
  image.className = "cv-lightbox__img";
  image.src = entry.url;
  image.alt = t("messages.media.photo");
  const bar = document.createElement("div");
  bar.className = "cv-lightbox__bar";
  const save = document.createElement("button");
  save.type = "button";
  save.className = "cv-lightbox__btn";
  save.textContent = t("media.save");
  save.addEventListener("click", () =>
    triggerDownload(entry, saveName(box, entry)),
  );
  const close = document.createElement("button");
  close.type = "button";
  close.className = "cv-lightbox__btn";
  close.textContent = t("media.close");
  const shut = () => {
    document.removeEventListener("keydown", onKey);
    overlay.remove();
  };
  const onKey = (event) => {
    if (event.key === "Escape") shut();
  };
  close.addEventListener("click", shut);
  overlay.addEventListener("click", (event) => {
    if (event.target === overlay) shut();
  });
  document.addEventListener("keydown", onKey);
  bar.append(save, close);
  overlay.append(image, bar);
  document.body.append(overlay);
  close.focus();
}

async function load(box) {
  if (box.dataset.state === "loading" || box.dataset.state === "ready") return;
  const id = box.dataset.mediaId;
  const previous = box.innerHTML;
  box.dataset.state = "loading";
  box.innerHTML = `<span class="cv-media__status">${escapeHtml(t("media.loading"))}</span>`;
  const entry = await fetchFile(id);
  // The list may have been redrawn while waiting; then this box is detached and the new one picks the cached file up itself.
  if (!box.isConnected) return;
  if (!entry) {
    box.dataset.state = "idle";
    box.innerHTML = previous;
    box.insertAdjacentHTML(
      "beforeend",
      `<span class="cv-media__status cv-media__status--error" role="alert">${escapeHtml(t("media.loadFailed"))}</span>`,
    );
    return;
  }
  showEntry(box, entry);
}

let photoObserver = null;

/** Fill every idle box that has its file cached already; queue photos for lazy loading. */
function hydrate(scope) {
  scope.querySelectorAll?.('.cv-media[data-state="idle"]').forEach((box) => {
    // A document box is complete as drawn (name, size, buttons); nothing is shown in its place.
    if (box.dataset.kind === "document") return;
    const cached = cache.get(box.dataset.mediaId);
    if (cached) showEntry(box, cached);
    else if (box.dataset.kind === "photo" && photoObserver)
      photoObserver.observe(box);
  });
}

/** Start watching `root` (the chat view's pane).
 *  Call once; safe to call again for the same root. */
function initMediaView(root) {
  if (!root || root.dataset.mediaWired === "1") return;
  root.dataset.mediaWired = "1";

  if (typeof IntersectionObserver === "function") {
    photoObserver = new IntersectionObserver(
      (entries) => {
        for (const entry of entries) {
          if (!entry.isIntersecting) continue;
          photoObserver.unobserve(entry.target);
          load(entry.target);
        }
      },
      { rootMargin: "300px 0px" },
    );
  }

  root.addEventListener("click", (event) => {
    const target = event.target;
    const open = target.closest?.(".cv-media__open");
    if (open) return void load(open.closest(".cv-media"));
    const box = target.closest?.(".cv-media");
    if (!box) return;
    if (target.closest(".cv-media__save")) void saveFromBox(box);
    else if (target.closest(".cv-media__view")) void openFromBox(box);
    else if (target.closest(".cv-media__zoom")) openLightbox(box);
    else if (target.closest(".cv-media__why")) {
      const why = target.closest(".cv-media__why");
      const hint = box.querySelector(".cv-media__hint");
      if (hint) {
        hint.hidden = !hint.hidden;
        why.setAttribute("aria-expanded", String(!hint.hidden));
      }
    }
  });

  new MutationObserver((records) => {
    for (const record of records) {
      record.addedNodes.forEach((node) => {
        if (node.nodeType !== 1) return;
        if (node.matches?.(".cv-media"))
          hydrate({ querySelectorAll: () => [node] });
        else hydrate(node);
      });
    }
  }).observe(root, { childList: true, subtree: true });

  hydrate(root);
}

export { renderMediaBlock, initMediaView, formatBytes, generatedBaseName };
