// Shared helpers for every page.
// Login uses Supabase Auth in the browser (publishable key only).
// Every data request goes to FastAPI with the user's access token.

let _sb = null;
let _cfg = null;

async function getConfig() {
  if (!_cfg) _cfg = await (await fetch("/api/config")).json();
  return _cfg;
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
async function api(path, { method = "GET", body } = {}) {
  const token = await getAccessToken();
  const res = await fetch(path, {
    method,
    headers: {
      "Content-Type": "application/json",
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
    },
    body: body ? JSON.stringify(body) : undefined,
  });
  if (res.status === 401) {
    window.location.href = "/index.html";
    throw new Error("Please sign in again");
  }
  const data = await res.json().catch(() => null);
  if (!res.ok) {
    const detail = data && data.detail;
    const msg = Array.isArray(detail) ? detail.map((d) => d.msg).join("; ") : detail;
    throw new Error(msg || `Request failed (${res.status})`);
  }
  return data;
}

async function requireLogin() {
  if (!(await getAccessToken())) window.location.href = "/index.html";
}

async function logout() {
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
