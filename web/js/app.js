/**
 * App shell controller.
 *
 * Scope of this file, deliberately:
 * switching the visible section when a nav link is clicked, and delegating each view's lazy initialization - nothing else.
 * Views themselves own their fetching/rendering logic.
 *
 * This is the single ES module entry point for the app (see index.html's one <script type="module" src="/js/app.js">).
 * It imports every view module, which is what actually causes their code to run at all - an unimported ES module's top-level code
 * never executes, unlike a classic <script> tag which always runs once loaded.
 * The chat view (views/chat-view.js) is the landing view: initChatView() is called once below, on DOMContentLoaded.
 * The other views export an init() called lazily below, the first time their tab is opened.
 *
 * Switching BACK to a data tab (chats, stats, and Settings for its status strip) re-fetches it quietly (each view's refresh*View(), see lib/refresh.js),
 * so what the live archiver stored in the meantime shows up without a page reload.
 * The Chats tab ALSO refreshes itself every few seconds while it is visible (chat-view.js, LIVE_REFRESH_MS), through the same function and under the same rule:
 * it redraws only when the server's answer differs, and keeps the scroll position - a list that rewrites itself while someone is reading it would be worse than none.
 * Stats (every 60 s, startAutoRefresh below) and the Settings status strip (every 30 s, in views/settings.js) refresh themselves the same way while their tab is visible.
 * (The Health tab was folded into that strip: it was four lines on an otherwise empty page.)
 * The Admin tab is the exception to both:
 * its nav button, its section, AND its module (views/admin.js, loaded via dynamic import()) only come into existence for the admin account -
 * see mountAdminTab() below.
 *
 * The nav rail can be collapsed to icons (initNavCollapse below); that choice is remembered per browser.
 *
 * Routing: only the chat view has addresses - hash routes #/chats/<id> and #/chats/<id>/m/<messageId> (lib/router.js), handled by chat-view.js itself.
 * The other tabs are still plain nav clicks without a URL.
 * The one thing this file adds is "a chat route in the address bar brings the Chats tab forward",
 * so a link or a bookmark to a chat works from wherever the app was left open.
 */

import { initChatView, refreshChatView } from "./views/chat-view.js";
import "./archiver-toggle.js";
import { initStatsView, refreshStatsView } from "./views/stats.js";
import { initBackfillView } from "./views/backfill.js";
import { initSettingsView, refreshSettingsView } from "./views/settings.js";
import { initGuideView } from "./views/guide.js";
import { installSearchClear } from "./lib/search-clear.js";
import { startAlerts } from "./lib/alerts.js";
import { t } from "./i18n.js";
import { logout, isAdmin, fetchCurrentUser } from "./lib/auth.js";
import { renderIcons, setIcon } from "./lib/icons.js";
import { parseChatRoute } from "./lib/router.js";

// Tabs that re-fetch their data on every visit after the first (the first visit is each view's own init/self-load).
const VIEW_REFRESHERS = {
  chats: refreshChatView,
  stats: refreshStatsView,
  settings: refreshSettingsView,
};

// Tabs that also re-fetch on a timer while they are the visible tab.
// Only the data tabs; the same quiet refresh as a revisit, so a view redraws only if its data changed.
// Intervals are long on purpose: these are overview pages, not live feeds (the Chats tab has its own, faster loop in chat-view.js).
const AUTO_REFRESH_MS = { stats: 60000 };

/** Start the timers above. Each tick is skipped while the page is hidden or another tab is showing, so a background tab makes no requests. */
function startAutoRefresh() {
  for (const [viewName, interval] of Object.entries(AUTO_REFRESH_MS)) {
    setInterval(() => {
      if (document.hidden) return;
      const active = document.querySelector(".app-main")?.dataset.activeView;
      if (active === viewName) VIEW_REFRESHERS[viewName]?.();
    }, interval);
  }
}

// Where the collapsed/expanded choice is remembered.
// Only a per-browser convenience: storage can be missing or throw (private windows, blocked site data),
// so every access is wrapped and the rail simply starts expanded when it cannot be read.
const NAV_COLLAPSED_KEY = "televault:nav-collapsed";

function readNavCollapsed() {
  try {
    return localStorage.getItem(NAV_COLLAPSED_KEY) === "1";
  } catch {
    return false;
  }
}

function writeNavCollapsed(collapsed) {
  try {
    localStorage.setItem(NAV_COLLAPSED_KEY, collapsed ? "1" : "0");
  } catch {
    // Not remembered; the rail still works for this visit.
  }
}

/**
 * Wire the rail's collapse/expand button.
 *
 * State lives in one place, data-nav="collapsed" on .app-shell (the CSS reads it); the button's icon,
 * its aria-expanded and its label/tooltip are all derived from it by applyNavState(),
 * which also re-runs on a language change so the words follow the app language.
 * The button names the ACTION ("Collapse the sidebar" while expanded), the usual convention for a toggle whose icon changes with its state;
 * aria-expanded carries the state itself.
 */
function initNavCollapse() {
  const shell = document.querySelector(".app-shell");
  const button = document.getElementById("nav-collapse-toggle");
  if (!shell || !button) return;

  function applyNavState() {
    const collapsed = shell.dataset.nav === "collapsed";
    const label = t(collapsed ? "nav.expand" : "nav.collapse");
    button.setAttribute("aria-expanded", String(!collapsed));
    button.setAttribute("aria-label", label);
    button.setAttribute("title", label);
    const holder = button.querySelector(".nav-icon");
    if (holder) setIcon(holder, collapsed ? "expand" : "collapse");
  }

  if (readNavCollapsed()) shell.dataset.nav = "collapsed";
  applyNavState();

  button.addEventListener("click", () => {
    const collapsed = shell.dataset.nav !== "collapsed";
    if (collapsed) shell.dataset.nav = "collapsed";
    else delete shell.dataset.nav;
    writeNavCollapsed(collapsed);
    applyNavState();
  });
  document.addEventListener("televault:langchange", applyNavState);
}

/** True when this page load is a reload of the page (F5, Ctrl+R), not a first visit, a link or a bookmark. */
function wasReloaded() {
  try {
    return performance.getEntriesByType("navigation")[0]?.type === "reload";
  } catch {
    return false;
  }
}

// The tabs worth coming back to after a reload.
// "admin" is left out here: its tab is added after the account is known, so it cannot be shown yet.
// It is restored separately, once that tab exists (see restoreAdminTab()).
const RESTORABLE_VIEWS = ["chats", "stats", "backfill", "settings", "guide"];
const VIEW_KEY = "televault:view";

/** Remember the open tab for this browser tab only (sessionStorage), so a reload can come back to it.
 *  Storage may be blocked: then nothing is remembered. */
function rememberView(viewName) {
  try {
    sessionStorage.setItem(VIEW_KEY, viewName);
  } catch {
    /* no storage: a reload simply lands on Chats */
  }
}

/** True when the admin tab was the one open before a reload (the tab itself is put back by restoreAdminTab()). */
function adminWasOpen() {
  try {
    return sessionStorage.getItem(VIEW_KEY) === "admin";
  } catch {
    return false;
  }
}

function recallView() {
  try {
    const name = sessionStorage.getItem(VIEW_KEY);
    return RESTORABLE_VIEWS.includes(name) ? name : null;
  } catch {
    return null;
  }
}

document.addEventListener("DOMContentLoaded", () => {
  installSearchClear();
  startAlerts();
  renderIcons();
  initNavCollapse();
  startAutoRefresh();
  const navList = document.querySelector(".app-nav__list");
  const visitedViews = new Set();

  /**
   * @param {string} viewName
   * @param {{ remember?: boolean }} [options] remember: false for the automatic default at start-up, so it cannot overwrite
   *   the tab remembered from before the reload before that has been read (it did: every reload landed on Chats).
   */
  function showView(viewName, { remember = true } = {}) {
    const isRevisit = visitedViews.has(viewName);
    visitedViews.add(viewName);

    // Queried on every call (not once up front) because the Admin tab's elements are added/removed after load.
    const links = document.querySelectorAll(".app-nav__link[data-view]");
    const views = document.querySelectorAll(".app-view");
    views.forEach((view) => {
      view.hidden = view.dataset.view !== viewName;
    });
    links.forEach((link) => {
      if (link.dataset.view === viewName) {
        link.setAttribute("aria-current", "page");
      } else {
        link.removeAttribute("aria-current");
      }
    });

    if (remember) rememberView(viewName);

    // The chat view pads and scrolls its own panes, so the pane around it drops its padding and footer (CSS reads this attribute).
    const main = document.querySelector(".app-main");
    if (main) main.dataset.activeView = viewName;

    // Views other than the landing "chats" tab don't self-initialize on DOMContentLoaded (no point fetching data for a hidden tab).
    // Each exports an init() that's safe to call more than once - the view itself guards against re-initializing.
    if (viewName === "stats") initStatsView();
    if (viewName === "backfill") initBackfillView();
    // After the init calls above, and only on a revisit: on a first open init() has just started the first fetch and a second one would be wasted.
    // Clicking the tab you are already on counts as a revisit too, which doubles as a cheap manual refresh.
    if (isRevisit) VIEW_REFRESHERS[viewName]?.();
    if (viewName === "settings") initSettingsView();
    if (viewName === "guide") initGuideView();
    if (viewName === "admin") {
      // Dynamic import: a non-admin's browser never even requests this file through the app.
      import("./views/admin.js")
        .then((m) => m.initAdminView())
        .catch((err) => console.error("Failed to load admin view:", err));
    }
  }

  // Delegated, so it also covers nav buttons added later (the Admin tab).
  navList.addEventListener("click", (event) => {
    const link = event.target.closest(".app-nav__link[data-view]");
    if (link) showView(link.dataset.view);
  });

  /**
   * Create the Admin nav button + view section, only for the admin account.
   *
   * What this buys: a non-admin's DOM/Elements panel contains no Admin tab, no form, nothing to poke at.
   * What it does NOT buy, honestly: the admin.js file and its strings are still ordinary static files anyone can request by URL,
   * and nothing here is an access check (isAdmin() reads an unverified token claim - see lib/auth.js).
   * That's fine because the code isn't a secret: every /api/admin/* route re-verifies the admin on every request (api.dependencies.require_admin),
   * and knowing an endpoint exists doesn't help guess a password or token.
   */
  function mountAdminTab() {
    if (document.getElementById("admin-nav-link")) return;
    const main = document.querySelector(".app-main");
    if (!main) return;

    const item = document.createElement("li");
    const button = document.createElement("button");
    button.id = "admin-nav-link";
    button.className = "app-nav__link";
    button.dataset.view = "admin";
    button.setAttribute("data-i18n-title", "nav.admin");
    button.title = t("nav.admin");
    const icon = document.createElement("span");
    icon.className = "nav-icon";
    icon.dataset.icon = "admin";
    const label = document.createElement("span");
    label.className = "nav-label";
    label.setAttribute("data-i18n", "nav.admin");
    label.textContent = t("nav.admin");
    button.append(icon, label);
    renderIcons(button);
    item.append(button);
    navList.append(item);

    const section = document.createElement("section");
    section.className = "app-view";
    section.dataset.view = "admin";
    section.hidden = true;
    const heading = document.createElement("h1");
    heading.setAttribute("data-i18n", "nav.admin");
    heading.textContent = t("nav.admin");
    const root = document.createElement("div");
    root.id = "admin-root";
    section.append(heading, root);
    // Before the footer (the footer is the last child of <main>, pinned to the bottom by CSS) - appending after it put the footer ABOVE the admin content.
    main.insertBefore(section, main.querySelector(".site-footer"));
  }

  function unmountAdminTab() {
    const button = document.getElementById("admin-nav-link");
    if (!button) return;
    const wasOpen = button.getAttribute("aria-current") === "page";
    button.closest("li")?.remove();
    document.querySelector('.app-view[data-view="admin"]')?.remove();
    if (wasOpen) showView("chats");
  }

  // Default view on load.
  // A RELOAD (F5) starts from a clean address:
  // the "#/chats/<id>/m/<id>" a click left behind would otherwise throw the person back into that chat on every refresh, whichever tab they were on.
  // A pasted link or a bookmark is a normal navigation and keeps its route.
  // The tab that was open is put back instead (remembered per browser tab, see rememberView()).
  const reloaded = wasReloaded();
  if (reloaded && location.hash)
    history.replaceState(null, "", location.pathname + location.search);
  // The chat view is started first so a chat route already in the address bar is opened right away.
  initChatView();
  showView("chats", { remember: false });
  const remembered = reloaded ? recallView() : null;
  if (remembered && remembered !== "chats") showView(remembered);
  // The admin tab does not exist yet (it is added once the account is known), so a reload on it is finished later, once.
  let adminRestorePending = reloaded && adminWasOpen();

  // A chat route (a pasted link, the Back button) while another tab is open brings the Chats tab forward.
  // Guarded so a click inside the chat view itself - which also changes the hash - is not treated as a tab switch (and so does not trigger a refresh).
  window.addEventListener("hashchange", () => {
    const chatsSection = document.querySelector('.app-view[data-view="chats"]');
    if (parseChatRoute(location.hash) && chatsSection?.hidden)
      showView("chats");
  });

  // Logout button lives in the nav rail (see #logout-button in index.html),
  // not inside a .app-view section - reachable regardless of which tab is open, same reasoning as #archiver-toggle above it.
  const logoutButton = document.getElementById("logout-button");
  if (logoutButton) {
    logoutButton.addEventListener("click", async () => {
      logoutButton.disabled = true;
      await logout(); // clears the session and redirects to /login.html itself - see lib/auth.js
    });
  }

  // "admin" badge next to the wordmark, and the Admin nav tab itself
  // (see lib/auth.js's isAdmin() for why this is UI-only, never an access check - api.dependencies.require_admin is the real gate).
  // Driven by the "televault:authchange" event (also lib/auth.js) rather than checked once here,
  // since accessToken isn't populated yet at DOMContentLoaded time - refresh-on-load resolves asynchronously
  // (chats.js/archiver-toggle.js each kick it off independently;
  // see this file's own module docstring on why there's no shared init).
  const adminBadge = document.getElementById("admin-badge");
  // Current username, shown under the wordmark - deliberately plain text, not a link or button
  // (the person asked for a quiet reminder of who they're logged in as while testing multiple accounts, not another control).
  // Needs its own fetchCurrentUser() call (GET /auth/me) rather than a JWT claim like is_admin above:
  // the access token never carried a username claim and adding one would mean re-issuing every token shape -
  // one extra request on login is simpler and has no security implications either way.
  const usernameEl = document.getElementById("current-username");
  document.addEventListener("televault:authchange", async (event) => {
    const admin = isAdmin();
    if (adminBadge) adminBadge.hidden = !admin;
    if (admin) {
      mountAdminTab();
      if (adminRestorePending) showView("admin");
    } else {
      unmountAdminTab();
    }
    // Only a settled answer ends the wait: an early "logged out" event, before the refresh at load resolves, must not cancel it.
    if (admin || event.detail.state === "in") adminRestorePending = false;

    if (usernameEl) {
      if (event.detail.state === "in") {
        const me = await fetchCurrentUser();
        usernameEl.textContent = me ? me.username : "";
      } else {
        usernameEl.textContent = "";
      }
    }
  });
});
