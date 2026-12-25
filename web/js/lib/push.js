/**
 * Web Push in the browser: switching "a message was deleted" notifications on or off for THIS device.
 *
 * What happens (new concept, short): the browser asks the person for permission, then subscribes at its vendor's push service
 * (Google / Mozilla / Apple) using the server's public key, and hands us the resulting address and keys.
 * The server (api/routes/push.py) stores them and pushes through the vendor;
 * the service worker (sw.js) shows the notification even when no TeleVault tab is open.
 *
 * What a browser needs: a secure page (https, or http://localhost), a service worker, the Push API and the Notification API.
 * An iPhone additionally needs the app added to the Home Screen (iOS 16.4 or later) - in an ordinary Safari tab the Push API is absent.
 * `pushSupport()` names which of these is missing so Settings can say what to do instead of showing a dead button.
 *
 * Everything that talks to the browser is at the bottom; the decisions are pure functions so Node can test them (tests/unit/test_push_js.py).
 */

import { apiFetch } from "./auth.js";

/** Why this page cannot do push, or "ok".
 *  Pure: takes a plain description of the environment (see readEnvironment). */
export function pushSupport(env) {
  if (!env.isSecureContext) return "insecure";
  if (!env.hasServiceWorker) return env.isIOS ? "ios_install" : "unsupported";
  if (!env.hasPushManager || !env.hasNotification) {
    // On an iPhone/iPad the Push API only exists for an app added to the Home Screen.
    return env.isIOS && !env.isStandalone ? "ios_install" : "unsupported";
  }
  return "ok";
}

/**
 * What Settings should show: one of
 *   "unsupported" | "insecure" | "ios_install"  (see pushSupport; nothing can be switched on here)
 *   "blocked"   the person (or their browser) refused notifications for this site; only the browser's own settings can undo that
 *   "on"        this device is subscribed
 *   "off"       it can be switched on
 */
export function pushStatus(support, permission, subscribed) {
  if (support !== "ok") return support;
  if (permission === "denied") return "blocked";
  return subscribed && permission === "granted" ? "on" : "off";
}

/** The server's public key arrives as URL-safe base64; pushManager.subscribe() wants the raw bytes. */
export function urlBase64ToBytes(text) {
  const padded = text + "=".repeat((4 - (text.length % 4)) % 4);
  const raw = atob(padded.replace(/-/g, "+").replace(/_/g, "/"));
  return Uint8Array.from(raw, (c) => c.charCodeAt(0));
}

function readEnvironment() {
  const ua = navigator.userAgent || "";
  return {
    isSecureContext: window.isSecureContext === true,
    hasServiceWorker: "serviceWorker" in navigator,
    hasPushManager: "PushManager" in window,
    hasNotification: "Notification" in window,
    // iPadOS 13+ reports itself as a Mac with a touch screen.
    isIOS:
      /iPhone|iPad|iPod/.test(ua) ||
      (/Macintosh/.test(ua) && navigator.maxTouchPoints > 1),
    isStandalone:
      window.matchMedia?.("(display-mode: standalone)").matches === true ||
      navigator.standalone === true,
  };
}

async function currentSubscription() {
  const registration = await navigator.serviceWorker.ready;
  return registration.pushManager.getSubscription();
}

/** The state for Settings: {status, permission}.
 *  Never throws. */
export async function readPushState() {
  const support = pushSupport(readEnvironment());
  if (support !== "ok") return { status: support, permission: "default" };
  try {
    const subscription = await currentSubscription();
    return {
      status: pushStatus(
        support,
        Notification.permission,
        subscription !== null,
      ),
      permission: Notification.permission,
    };
  } catch {
    return { status: "unsupported", permission: "default" };
  }
}

/** Thrown for a refusal the card can explain; `detail` is the server's error body when there was one. */
export class PushError extends Error {
  constructor(code, detail = null) {
    super(code);
    this.code = code; // "permission_denied" | "server" | "key"
    this.detail = detail;
  }
}

async function readDetail(res) {
  const body = await res.json().catch(() => ({}));
  return body.detail ?? null;
}

async function sendToServer(subscription, lang) {
  const json = subscription.toJSON();
  return apiFetch("/api/push/subscriptions", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      endpoint: json.endpoint,
      keys: { p256dh: json.keys.p256dh, auth: json.keys.auth },
      lang,
    }),
  });
}

/**
 * Switch notifications on for this device.
 * MUST be called straight from a click: browsers only show the permission prompt for a user gesture, so the permission request is the first thing awaited.
 */
export async function enablePush(lang) {
  const permission = await Notification.requestPermission();
  if (permission !== "granted") throw new PushError("permission_denied");

  const keyRes = await apiFetch("/api/push/key");
  if (!keyRes.ok) throw new PushError("key", await readDetail(keyRes));
  const { public_key: publicKey } = await keyRes.json();

  const registration = await navigator.serviceWorker.ready;
  let subscription = await registration.pushManager.getSubscription();
  if (subscription === null) {
    subscription = await registration.pushManager.subscribe({
      userVisibleOnly: true,
      applicationServerKey: urlBase64ToBytes(publicKey),
    });
  }
  const res = await sendToServer(subscription, lang);
  if (!res.ok) {
    // Do not leave the browser subscribed to something the server does not know about: the card would say "on" and nothing would ever arrive.
    await subscription.unsubscribe().catch(() => {});
    throw new PushError("server", await readDetail(res));
  }
}

/** Switch notifications off for this device: forget it on the server first, then in the browser.
 *  Never throws. */
export async function disablePush() {
  try {
    const subscription = await currentSubscription();
    if (subscription === null) return;
    // The address goes in the body, never in the URL: URLs end up in access logs.
    await apiFetch("/api/push/unsubscribe", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ endpoint: subscription.endpoint }),
    });
    await subscription.unsubscribe();
  } catch {
    /* the browser or the network refused: the card reads the real state again afterwards */
  }
}

/**
 * Re-send this device's subscription to the server (idempotent).
 * Called when Settings opens: it heals a device the server dropped (its push service once said "gone") and carries a changed app language over.
 * Silent on purpose - it is housekeeping, not something to report.
 */
export async function resyncPush(lang) {
  try {
    if (
      pushSupport(readEnvironment()) !== "ok" ||
      Notification.permission !== "granted"
    )
      return;
    const subscription = await currentSubscription();
    if (subscription !== null) await sendToServer(subscription, lang);
  } catch {
    /* nothing to do */
  }
}

/** Ask the server to push a test notification to this device.
 *  Returns true when the push service accepted it. */
export async function sendTestPush() {
  const subscription = await currentSubscription();
  if (subscription === null) throw new PushError("server", null);
  const res = await apiFetch("/api/push/test", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ endpoint: subscription.endpoint }),
  });
  if (!res.ok) throw new PushError("server", await readDetail(res));
  return (await res.json()).sent === true;
}
