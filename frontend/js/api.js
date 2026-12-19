// Shared helpers for every page.
// Login uses Supabase Auth in the browser (publishable key only).
// Every data request goes to FastAPI with the user's access token.

let _sb = null;
let _cfg = null;

// Small client-side caches so moving between pages needs no extra round trips:
//   config (public keys) per tab, the signed-in user (/api/me) until sign-out.
const CONFIG_KEY = "vidyro.config";
const ME_KEY = "vidyro.me";
const SCHOOL_KEY = "vidyro.selectedSchool";

function getSelectedSchoolId() {
  try {
    return localStorage.getItem(SCHOOL_KEY);
  } catch {
    return null;
  }
}

function setSelectedSchoolId(schoolId) {
  try {
    localStorage.setItem(SCHOOL_KEY, schoolId);
  } catch {
    console.error("Unable to save selected school.");
  }
}
function readCache(store, key) {
  try { return JSON.parse(store.getItem(key)); } catch { return null; }
}
function writeCache(store, key, value) {
  try { store.setItem(key, JSON.stringify(value)); } catch { /* storage full or blocked */ }
}

function getCachedMe() { return readCache(localStorage, ME_KEY); }
function setCachedMe(me) { writeCache(localStorage, ME_KEY, me); }
function clearSessionCache() {
  try {
    localStorage.removeItem(ME_KEY);
    localStorage.removeItem(SCHOOL_KEY);
    sessionStorage.removeItem(CONFIG_KEY);
  } catch {
    /* ignore */
  }
}

async function getConfig() {
  if (_cfg) return _cfg;
  _cfg = readCache(sessionStorage, CONFIG_KEY);
  if (!_cfg) {
    _cfg = await (await fetch("/api/config")).json();
    writeCache(sessionStorage, CONFIG_KEY, _cfg);
  }
  return _cfg;
}

// Signed-in user, fetched from the API and remembered for the next page.
async function fetchMe() {
  const me = await api("/api/me");
  setCachedMe(me);
  return me;
}

async function getSupabase() {
  if (_sb) return _sb;
  const cfg = await getConfig();
  _sb = window.supabase.createClient(cfg.supabase_url, cfg.supabase_publishable_key);
  return _sb;
}

async function getAccessToken() {
  const sb = await getSupabase();
  const { data } = await sb.auth.getSession();
  return data.session ? data.session.access_token : null;
}

// Call a FastAPI endpoint, e.g. api("/api/me") or api("/api/ai/run", { method: "POST", body: {...} })
async function api(path, { method = "GET", body, headers: extraHeaders = {} } = {}) {
  const token = await getAccessToken();

  const me = getCachedMe();
  const selectedSchoolId = getSelectedSchoolId();

  const requestHeaders = {
    "Content-Type": "application/json",
    ...(token ? { Authorization: `Bearer ${token}` } : {}),
  };

  // Automatically attach the selected school for Super Admin.
  if (me?.role === "super_admin" && selectedSchoolId) {
    requestHeaders["X-School-ID"] = selectedSchoolId;
  }

  // Allow explicitly supplied headers to override defaults.
  Object.assign(requestHeaders, extraHeaders);

  const res = await fetch(path, {
    method,
    headers: requestHeaders,
    body: body ? JSON.stringify(body) : undefined,
  });

  if (res.status === 401) {
    clearSessionCache();
    window.location.href = "/index.html";
    throw new Error("Please sign in again");
  }

  const data = await res.json().catch(() => null);

  if (!res.ok) {
    const detail = data && data.detail;
    const msg = Array.isArray(detail)
      ? detail.map((d) => d.msg).join("; ")
      : detail;

    throw new Error(msg || `Request failed (${res.status})`);
  }

  return data;
}


async function requireLogin() {
  if (await getAccessToken()) return true;
  clearSessionCache();
  window.location.href = "/index.html";
  return false;
}

async function logout() {
  clearSessionCache();
  const sb = await getSupabase();
  await sb.auth.signOut();
  window.location.href = "/index.html";
}

// Fill the signed-in user's name/role into an element (used by page headers).
async function loadMe(targetId = "who") {
  const me = await api("/api/me");
  const el = document.getElementById(targetId);
  if (el) el.textContent = `${me.full_name} · ${me.role.replace("_", " ")}`;
  return me;
}

// Escape text before putting it into innerHTML.
function esc(value) {
  return String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
}

function showError(el, err) {
  el.textContent = err.message || String(err);
  el.hidden = false;
}
