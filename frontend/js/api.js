// Shared helpers for every page.
// Login uses Supabase Auth in the browser (publishable key only).
// Every data request goes to FastAPI with the user's access token.

let _sb = null;

async function getSupabase() {
  if (_sb) return _sb;
  const res = await fetch("/api/config");
  const cfg = await res.json();
  _sb = window.supabase.createClient(cfg.supabase_url, cfg.supabase_publishable_key);
  return _sb;
}

async function getAccessToken() {
  const sb = await getSupabase();
  const { data } = await sb.auth.getSession();
  return data.session ? data.session.access_token : null;
}

// Call a FastAPI endpoint, e.g. api("/api/me") or api("/api/ai/", { method: "POST", body: {...} })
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
  const data = await res.json().catch(() => null);
  if (!res.ok) throw new Error((data && data.detail) || `Request failed (${res.status})`);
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
