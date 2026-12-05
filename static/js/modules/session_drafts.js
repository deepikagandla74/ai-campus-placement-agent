/**
 * Session Draft Preservation Module (static/js/modules/session_drafts.js)
 * =======================================================================
 * Saves unsaved content of long text fields (e.g. job descriptions, interview
 * answers, reflection notes) to sessionStorage while typing, offers a restore
 * prompt after session expiry / re-login, and clears drafts on successful submit.
 *
 * Security rule (#1239): NEVER stores passwords, tokens, CSRF fields, OTPs,
 * hidden inputs, or file inputs in browser storage.
 */

export const DRAFT_STORAGE_PREFIX = "campus_session_draft:";
export const PENDING_SUBMIT_KEY = "campus_session_draft_pending";

const SENSITIVE_FIELD_RE = /(?:password|passwd|passcode|pwd|token|csrf|secret|otp|totp|pin|api[_-]?key|auth[_-]?code|credit|cvv|ssn)/i;
const SENSITIVE_TYPES = new Set(["password", "hidden", "file"]);
const AUTH_PATHS = ["/login", "/logout", "/register", "/forgot-password", "/reset-password"];

let configuredAutosaveMs = 400;
const trackedElements = new WeakSet();
const debounceTimers = new WeakMap();

export function normalizePagePath(pathname) {
  const raw = String(pathname || "/").split("?")[0].split("#")[0].trim();
  if (!raw || raw === "/") return "/";
  return raw.endsWith("/") ? raw.slice(0, -1) : raw;
}

export function isAuthRoute(pathname) {
  const p = normalizePagePath(pathname);
  return AUTH_PATHS.some((prefix) => p === prefix || p.startsWith(`${prefix}/`));
}

export function isSensitiveField(el) {
  if (!el) return true;
  if (el.dataset && (el.dataset.sensitive === "true" || el.dataset.noDraft === "true")) {
    return true;
  }
  if (el.closest && el.closest('[data-no-draft="true"]')) {
    return true;
  }
  const type = String(el.type || el.getAttribute?.("type") || "").trim().toLowerCase();
  if (SENSITIVE_TYPES.has(type)) {
    return true;
  }
  const candidates = [
    el.name,
    el.id,
    el.getAttribute ? el.getAttribute("autocomplete") : "",
  ];
  return candidates.some((val) => val && SENSITIVE_FIELD_RE.test(String(val)));
}

export function getFieldIdentifier(el) {
  if (!el) return "";
  return String(el.id || el.name || el.getAttribute?.("data-draft-key") || "").trim();
}

export function buildDraftKey(pathname, fieldIdentifier) {
  const path = normalizePagePath(pathname);
  const id = String(fieldIdentifier || "").trim();
  if (!id) return "";
  return `${DRAFT_STORAGE_PREFIX}${path}:${id}`;
}

function getStorage() {
  try {
    return typeof sessionStorage !== "undefined" ? sessionStorage : null;
  } catch {
    return null;
  }
}

export function clearAllSessionDrafts() {
  const store = getStorage();
  if (!store) return;
  try {
    const keys = [];
    for (let i = 0; i < store.length; i += 1) {
      const k = store.key(i);
      if (k && (k.startsWith(DRAFT_STORAGE_PREFIX) || k === PENDING_SUBMIT_KEY)) {
        keys.push(k);
      }
    }
    keys.forEach((k) => store.removeItem(k));
  } catch (err) {
    console.warn("Unable to clear sessionStorage drafts:", err);
  }
}

export function saveFieldDraft(el, pathname) {
  const store = getStorage();
  if (!store || !el || isSensitiveField(el)) return false;

  const fieldId = getFieldIdentifier(el);
  if (!fieldId) return false;

  const path = normalizePagePath(pathname || (typeof window !== "undefined" ? window.location.pathname : "/"));
  if (isAuthRoute(path)) return false;

  const key = buildDraftKey(path, fieldId);
  const value = String(el.value || "");
  if (!value.trim()) {
    store.removeItem(key);
    return false;
  }

  const labelEl = el.id ? document.querySelector(`label[for="${el.id}"]`) : null;
  const payload = {
    key,
    path,
    fieldId: el.id || "",
    fieldName: el.name || "",
    label: (labelEl?.textContent || el.getAttribute?.("aria-label") || el.placeholder || fieldId).trim().slice(0, 80),
    value,
    updatedAt: Date.now(),
  };

  try {
    store.setItem(key, JSON.stringify(payload));
    return true;
  } catch (err) {
    console.warn("Unable to persist session draft:", err);
    return false;
  }
}

export function readFieldDraft(el, pathname) {
  const store = getStorage();
  if (!store || !el || isSensitiveField(el)) return null;

  const fieldId = getFieldIdentifier(el);
  const path = normalizePagePath(pathname || (typeof window !== "undefined" ? window.location.pathname : "/"));
  const key = buildDraftKey(path, fieldId);
  if (!key) return null;

  try {
    const raw = store.getItem(key);
    if (!raw) return null;
    const parsed = JSON.parse(raw);
    if (!parsed || typeof parsed.value !== "string" || !parsed.value.trim()) {
      return null;
    }
    return parsed;
  } catch {
    return null;
  }
}

export function clearFieldDraft(el, pathname) {
  const store = getStorage();
  if (!store || !el) return;
  const fieldId = getFieldIdentifier(el);
  const path = normalizePagePath(pathname || (typeof window !== "undefined" ? window.location.pathname : "/"));
  const key = buildDraftKey(path, fieldId);
  if (key) {
    store.removeItem(key);
  }
}

export function clearFormDrafts(formEl, pathname) {
  if (!formEl) return;
  const fields = formEl.querySelectorAll("textarea, [data-session-draft='true']");
  fields.forEach((el) => clearFieldDraft(el, pathname));
  const store = getStorage();
  if (store) {
    store.removeItem(PENDING_SUBMIT_KEY);
  }
}

export function clearPathDrafts(pathname) {
  const store = getStorage();
  if (!store) return;
  const path = normalizePagePath(pathname || (typeof window !== "undefined" ? window.location.pathname : "/"));
  const prefix = `${DRAFT_STORAGE_PREFIX}${path}:`;
  const toRemove = [];
  for (let i = 0; i < store.length; i += 1) {
    const k = store.key(i);
    if (k && k.startsWith(prefix)) {
      toRemove.push(k);
    }
  }
  toRemove.forEach((k) => store.removeItem(k));
}

export function getSavedDraftsCount() {
  const store = getStorage();
  if (!store) return 0;
  let count = 0;
  for (let i = 0; i < store.length; i += 1) {
    const k = store.key(i);
    if (k && k.startsWith(DRAFT_STORAGE_PREFIX)) {
      count += 1;
    }
  }
  return count;
}

export function flushAllDrafts(pathname) {
  if (typeof document === "undefined") return;
  const path = normalizePagePath(pathname || (typeof window !== "undefined" ? window.location.pathname : "/"));
  if (isAuthRoute(path)) return;
  const fields = document.querySelectorAll("textarea, [data-session-draft='true']");
  fields.forEach((el) => {
    if (!isSensitiveField(el)) {
      saveFieldDraft(el, path);
    }
  });
}

export function markFormPendingSubmit(formEl, pathname) {
  const store = getStorage();
  if (!store || !formEl) return;
  const path = normalizePagePath(pathname || (typeof window !== "undefined" ? window.location.pathname : "/"));
  const fields = formEl.querySelectorAll("textarea, [data-session-draft='true']");
  const keys = [];
  fields.forEach((el) => {
    if (!isSensitiveField(el) && saveFieldDraft(el, path)) {
      const key = buildDraftKey(path, getFieldIdentifier(el));
      if (key) keys.push(key);
    }
  });
  if (keys.length > 0) {
    store.setItem(
      PENDING_SUBMIT_KEY,
      JSON.stringify({
        sourcePath: path,
        action: formEl.getAttribute("action") || path,
        keys,
        redirectedToLogin: false,
        submittedAt: Date.now(),
      })
    );
  }
}

export function restoreDraftIntoElement(el, draft, bannerEl) {
  if (!el || !draft) return false;
  el.value = draft.value;
  el.dispatchEvent(new Event("input", { bubbles: true }));
  el.dispatchEvent(new Event("change", { bubbles: true }));
  try {
    el.focus();
  } catch {
    // Ignore focus errors in headless environments.
  }
  if (bannerEl && bannerEl.parentNode) {
    bannerEl.remove();
  }
  return true;
}

function renderRestoreBannerForField(el, draft, path) {
  const fieldId = getFieldIdentifier(el);
  const bannerId = `sessionDraftRestoreBanner_${fieldId.replace(/[^a-zA-Z0-9_-]/g, "_")}`;
  if (document.getElementById(bannerId)) return;

  const anchor = el.closest(".input-group") || el;
  if (!anchor || !anchor.parentNode) return;

  const banner = document.createElement("div");
  banner.id = bannerId;
  banner.className = "alert alert-info border-info-subtle rounded-3 py-2 px-3 mb-2 d-flex flex-wrap align-items-center justify-content-between gap-2 small session-draft-restore-banner";
  banner.setAttribute("role", "status");
  banner.setAttribute("aria-live", "polite");

  const charCount = draft.value.length;
  const msgSpan = document.createElement("span");
  msgSpan.innerHTML = `<i class="fa-solid fa-clock-rotate-left me-1" aria-hidden="true"></i> Unsaved text found (${charCount.toLocaleString()} chars). Would you like to restore it?`;

  const actionsDiv = document.createElement("div");
  actionsDiv.className = "d-flex align-items-center gap-2";

  const restoreBtn = document.createElement("button");
  restoreBtn.type = "button";
  restoreBtn.className = "btn btn-sm btn-primary rounded-pill px-3 py-0 btn-restore-session-draft";
  restoreBtn.textContent = "Restore text";
  restoreBtn.addEventListener("click", () => {
    restoreDraftIntoElement(el, draft, banner);
  });

  const dismissBtn = document.createElement("button");
  dismissBtn.type = "button";
  dismissBtn.className = "btn btn-sm btn-outline-secondary rounded-pill px-2 py-0 btn-dismiss-session-draft";
  dismissBtn.textContent = "Discard";
  dismissBtn.addEventListener("click", () => {
    clearFieldDraft(el, path);
    banner.remove();
  });

  actionsDiv.appendChild(restoreBtn);
  actionsDiv.appendChild(dismissBtn);
  banner.appendChild(msgSpan);
  banner.appendChild(actionsDiv);
  anchor.parentNode.insertBefore(banner, anchor);
}

function reconcilePendingNavigation(currentPath) {
  const store = getStorage();
  if (!store) return;

  if (document.cookie.includes("session_drafts_cleared=1")) {
    clearAllSessionDrafts();
    document.cookie = "session_drafts_cleared=; Max-Age=0; path=/;";
    return;
  }

  if (document.cookie.includes("session_expired_preserve_drafts=1")) {
    document.cookie = "session_expired_preserve_drafts=; Max-Age=0; path=/;";
  }

  const rawPending = store.getItem(PENDING_SUBMIT_KEY);
  if (!rawPending) return;

  let pending;
  try {
    pending = JSON.parse(rawPending);
  } catch {
    store.removeItem(PENDING_SUBMIT_KEY);
    return;
  }

  if (isAuthRoute(currentPath)) {
    if (currentPath.startsWith("/login")) {
      pending.redirectedToLogin = true;
      store.setItem(PENDING_SUBMIT_KEY, JSON.stringify(pending));
    }
    return;
  }

  if (pending.sourcePath === currentPath) {
    store.removeItem(PENDING_SUBMIT_KEY);
    return;
  }

  // Reached a non-auth destination different from the form page.
  // If we weren't bounced through /login and there's no error alert, the submit succeeded.
  const hasServerErrorAlert = Boolean(document.querySelector(".alert-danger"));
  if (!pending.redirectedToLogin && !hasServerErrorAlert && Array.isArray(pending.keys)) {
    pending.keys.forEach((k) => store.removeItem(k));
  }
  store.removeItem(PENDING_SUBMIT_KEY);
}

function renderLoginPreservedNotice() {
  const count = getSavedDraftsCount();
  if (count <= 0) return;
  const host = document.getElementById("main-content") || document.querySelector("form");
  if (!host || document.getElementById("loginPreservedDraftNotice")) return;

  const cardBody = host.querySelector(".card, form")?.parentElement || host;
  const form = cardBody.querySelector("form");
  if (!form || !form.parentNode) return;

  const notice = document.createElement("div");
  notice.id = "loginPreservedDraftNotice";
  notice.className = "alert alert-info border-info-subtle rounded-3 py-2 px-3 mb-3 small";
  notice.setAttribute("role", "status");
  notice.innerHTML = `<i class="fa-solid fa-shield-halved me-1" aria-hidden="true"></i> Your unsaved text is preserved in this browser tab and will be ready to restore once you sign in.`;
  form.parentNode.insertBefore(notice, form);
}

export function initSessionDrafts(options = {}) {
  if (typeof document === "undefined" || typeof window === "undefined") return;
  if (Number.isFinite(Number(options.autosaveMs)) && Number(options.autosaveMs) >= 50) {
    configuredAutosaveMs = Number(options.autosaveMs);
  }

  const currentPath = normalizePagePath(window.location.pathname);
  reconcilePendingNavigation(currentPath);

  if (isAuthRoute(currentPath)) {
    if (currentPath.startsWith("/login")) {
      renderLoginPreservedNotice();
    }
    return;
  }

  const fields = document.querySelectorAll("textarea, [data-session-draft='true']");
  fields.forEach((el) => {
    if (isSensitiveField(el)) return;

    const draft = readFieldDraft(el, currentPath);
    if (draft && (!el.value || el.value !== draft.value)) {
      renderRestoreBannerForField(el, draft, currentPath);
    }

    if (trackedElements.has(el)) return;
    trackedElements.add(el);

    const scheduleSave = () => {
      const existing = debounceTimers.get(el);
      if (existing) clearTimeout(existing);
      debounceTimers.set(
        el,
        setTimeout(() => saveFieldDraft(el, currentPath), configuredAutosaveMs)
      );
    };

    el.addEventListener("input", scheduleSave);
    el.addEventListener("change", () => saveFieldDraft(el, currentPath));
  });

  if (!window._sessionDraftGlobalListenersBound) {
    window._sessionDraftGlobalListenersBound = true;

    document.addEventListener("submit", (e) => {
      const form = e.target;
      if (!form || form.tagName !== "FORM") return;
      const action = form.getAttribute("action") || "";
      if (action.includes("/logout")) {
        clearAllSessionDrafts();
        return;
      }
      if (!isAuthRoute(currentPath)) {
        markFormPendingSubmit(form, currentPath);
      }
    });

    document.addEventListener("click", (e) => {
      const explicitLogout = e.target.closest('a[href*="/logout"]:not([href*="expired=1"]), #btnSessionLogout, #logoutLink, .btn-logout, [data-action="logout"]');
      if (explicitLogout) {
        clearAllSessionDrafts();
      }
    });

    window.addEventListener("pagehide", () => flushAllDrafts(window.location.pathname));
    window.addEventListener("beforeunload", () => flushAllDrafts(window.location.pathname));
  }
}

if (typeof window !== "undefined") {
  window.SessionDraftManager = {
    DRAFT_STORAGE_PREFIX,
    PENDING_SUBMIT_KEY,
    isSensitiveField,
    saveFieldDraft,
    readFieldDraft,
    clearFieldDraft,
    clearFormDrafts,
    clearPathDrafts,
    clearAllSessionDrafts,
    flushAllDrafts,
    markFormPendingSubmit,
    restoreDraftIntoElement,
    getSavedDraftsCount,
    initSessionDrafts,
  };
}
