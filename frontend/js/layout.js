// App shell for every signed-in page: sidebar navigation (filtered by role) and
// top bar with school and user.
//
// The shell is drawn synchronously the moment this script runs, from the user
// cached on the previous page, so the sidebar never disappears between pages.
// initPage() then checks the login and refreshes the user in the background.
//
// Usage in a page (load order matters: api.js and layout.js right after <main>):
//
//   <main id="page">…page content…</main>
//   <script src="/js/api.js"></script>
//   <script src="/js/layout.js"></script>
//   <div id="shell-ready" hidden></div>
//   <script src="https://cdn.jsdelivr.net/npm/@supabase/supabase-js@2.120.1/dist/umd/supabase.min.js"></script>
//   <script> (async () => { const me = await initPage("report-cards", "Report-card comments"); … })(); </script>

const ROLE_LABELS = {
  super_admin: "Super Admin",
  school_admin: "School Admin",
  teacher: "Teacher",
  staff: "Staff",
  accountant: "Accountant",
  parent: "Parent",
  student: "Student",
};

const ICONS = {
  home: '<path d="M3 11.5 12 4l9 7.5V20a1 1 0 0 1-1 1h-5v-6H9v6H4a1 1 0 0 1-1-1z"/>',
  spark: '<path d="M12 3v4M12 17v4M3 12h4M17 12h4M6 6l2.5 2.5M15.5 15.5 18 18M6 18l2.5-2.5M15.5 8.5 18 6"/>',
  doc: '<path d="M7 3h7l5 5v13H7z"/><path d="M14 3v5h5M10 13h6M10 17h6"/>',
  gauge: '<path d="M4 18a8 8 0 1 1 16 0"/><path d="m12 14 4-5"/>',
  chat: '<path d="M4 5h16v11H8l-4 4z"/>',
  bus: '<rect x="5" y="4" width="14" height="13" rx="2"/><path d="M5 11h14M8 20v-3M16 20v-3"/>',
  wallet: '<rect x="3" y="6" width="18" height="13" rx="2"/><path d="M16 12h2M3 9h18"/>',
  pulse: '<path d="M3 12h4l2-5 4 10 2-5h6"/>',
  bell: '<path d="M6 16V11a6 6 0 0 1 12 0v5l2 2H4z"/><path d="M10 20h4"/>',
  menu: '<path d="M4 6h16M4 12h16M4 18h16"/>',
  close: '<path d="M6 6l12 12M18 6 6 18"/>',
  logout: '<path d="M15 4h4v16h-4M10 8l-4 4 4 4M6 12h10"/>',
};

function icon(name, cls = "icon") {
  return `<svg class="${cls}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"
    stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${ICONS[name] || ""}</svg>`;
}

// Pages that exist today. roles = who may open them.
const NAV = [
  { id: "dashboard", label: "Dashboard", href: "/dashboard.html", icon: "home", roles: "*" },
  { id: "report-cards", label: "Report cards", href: "/pages/report-cards.html", icon: "doc",
    roles: ["super_admin", "school_admin", "teacher"] },
  { id: "playground", label: "AI playground", href: "/pages/ai-layer.html", icon: "spark",
    roles: ["super_admin"] },
  { id: "cost-meter", label: "AI cost meter", href: "/pages/cost-meter.html", icon: "gauge",
    roles: ["super_admin", "school_admin"] },
];

// Modules other interns are building; shown as "coming soon".
const COMING_SOON = [
  { label: "Assistant & notices", icon: "chat", owner: "Samir" },
  { label: "Operations", icon: "bus", owner: "Anuj" },
  { label: "Finance & HR", icon: "wallet", owner: "Rojesh" },
  { label: "Monitoring", icon: "pulse", owner: "Raj Krishna" },
];

function canOpen(item, role) {
  return item.roles === "*" || item.roles.includes(role);
}

function initials(name) {
  return (name || "?").split(/\s+/).filter(Boolean).slice(0, 2).map((p) => p[0].toUpperCase()).join("");
}

// ------------------------------------------------------------------ shell

const currentNav = NAV.find((n) => n.href === location.pathname) || null;
// Page title from <title>Vidyro — X</title> until initPage() passes one.
const docTitle = document.title.split("—").pop().trim();

function navHtml(me) {
  if (!me) {
    // Not known yet (first page after sign-in): placeholders of the same size.
    return `<nav class="nav" aria-busy="true">${'<span class="nav-link nav-skeleton"></span>'.repeat(3)}</nav>`;
  }
  return `<nav class="nav" aria-label="Main">
    ${NAV.filter((n) => canOpen(n, me.role)).map((n) => {
      const active = currentNav && n.id === currentNav.id;
      return `<a href="${n.href}" class="nav-link ${active ? "active" : ""}" ${active ? 'aria-current="page"' : ""}>
        ${icon(n.icon)}<span>${esc(n.label)}</span></a>`;
    }).join("")}
  </nav>`;
}

function userHtml(me) {
  if (!me) return `<div class="avatar nav-skeleton"></div><div class="who"><span class="nav-skeleton line"></span></div>`;
  return `<div class="avatar" aria-hidden="true">${esc(initials(me.full_name))}</div>
    <div class="who">
      <strong title="${esc(me.full_name)}">${esc(me.full_name)}</strong>
      <span>${esc(ROLE_LABELS[me.role] || me.role)}</span>
    </div>
    <button class="icon-btn sidebar-logout" data-logout title="Sign out" aria-label="Sign out">${icon("logout")}</button>`;
}

function appbarMetaHtml(me) {
  if (!me) return `<span class="nav-skeleton pill"></span>`;
  return `<span class="role-pill role-${esc(me.role)}">${esc(ROLE_LABELS[me.role] || me.role)}</span>`;
}

let shell = null;

function mountShell() {
  const page = document.getElementById("page");
  if (!page || shell) return;
  const me = getCachedMe();

  shell = document.createElement("div");
  shell.className = "shell";
  shell.innerHTML = `
    <a class="skip-link" href="#page">Skip to content</a>
    <aside class="sidebar" id="sidebar">
      <a class="brand" href="/dashboard.html">
        <span class="brand-mark">V</span>
        <span class="brand-text"><span>Vidyro</span><small>School AI</small></span>
      </a>
      <div id="nav-main">${navHtml(me)}</div>
      <div class="nav-section">Coming soon</div>
      <nav class="nav" aria-label="Coming soon">
        ${COMING_SOON.map((m) => `
          <span class="nav-link disabled" title="Being built by ${esc(m.owner)}">
            ${icon(m.icon)}<span>${esc(m.label)}</span><em class="soon">Soon</em></span>`).join("")}
      </nav>
      <div class="sidebar-footer" id="sidebar-user">${userHtml(me)}</div>
    </aside>
    <div class="scrim" data-close-nav></div>
    <div class="shell-main">
      <header class="appbar">
        <button class="icon-btn menu-btn" data-open-nav aria-label="Open menu" aria-controls="sidebar" aria-expanded="false">${icon("menu")}</button>
        <div class="appbar-title">
          <h1 id="appbar-title">${esc((currentNav && currentNav.label) || docTitle || "Vidyro")}</h1>
          <span class="muted small" id="appbar-school">${me ? esc(me.school_name || "All schools · platform") : "&nbsp;"}</span>
        </div>
        <div class="appbar-user" id="appbar-user">${appbarMetaHtml(me)}</div>
      </header>
    </div>`;
  page.parentNode.insertBefore(shell, page);
  page.classList.add("page");
  page.tabIndex = -1;
  shell.querySelector(".shell-main").appendChild(page);
  document.body.classList.add("app");

  shell.addEventListener("click", (e) => {
    if (e.target.closest("[data-logout]")) logout();
    else if (e.target.closest("[data-open-nav]")) setNavOpen(true);
    else if (e.target.closest("[data-close-nav]")) setNavOpen(false);
  });
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") setNavOpen(false); });
}

function renderUser(me) {
  if (!shell) return;
  document.getElementById("nav-main").innerHTML = navHtml(me);
  document.getElementById("sidebar-user").innerHTML = userHtml(me);
  document.getElementById("appbar-user").innerHTML = appbarMetaHtml(me);
  document.getElementById("appbar-school").textContent = me.school_name || "All schools · platform";
}

// Mobile: the sidebar slides in over the page.
function setNavOpen(open) {
  document.body.classList.toggle("nav-open", open);
  const btn = shell && shell.querySelector(".menu-btn");
  if (btn) btn.setAttribute("aria-expanded", String(open));
}

// ------------------------------------------------------------------ navigation polish

// Thin progress bar while the next page loads (only if it takes a moment).
function setupNavProgress() {
  const bar = document.createElement("div");
  bar.className = "nav-progress";
  document.body.appendChild(bar);
  let timer = null;
  document.addEventListener("click", (e) => {
    const a = e.target.closest("a[href]");
    if (!a || e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
    if (a.target && a.target !== "_self") return;
    const url = new URL(a.href, location.href);
    if (url.origin !== location.origin || (url.pathname === location.pathname && url.hash)) return;
    setNavOpen(false);
    clearTimeout(timer);
    timer = setTimeout(() => bar.classList.add("active"), 120);
  });
  // Coming back via the back button (bfcache): reset.
  window.addEventListener("pageshow", () => { clearTimeout(timer); bar.classList.remove("active"); });
}

// Fetch pages before they are clicked: prefetch on hover, prerender on press.
function setupSpeculation() {
  if (!(HTMLScriptElement.supports && HTMLScriptElement.supports("speculationrules"))) return;
  const s = document.createElement("script");
  s.type = "speculationrules";
  const pages = { or: [{ href_matches: "/dashboard.html" }, { href_matches: "/pages/*.html" }] };
  // The print page marks comments as printed when it opens: never load it early.
  const notPrint = { not: { href_matches: "/pages/report-cards-print.html*" } };
  s.textContent = JSON.stringify({
    prefetch: [{ where: { and: [pages, notPrint] }, eagerness: "moderate" }],
    prerender: [{ where: { and: [pages, notPrint] }, eagerness: "conservative" }],
  });
  document.head.appendChild(s);
}

// ------------------------------------------------------------------ page entry point

// Checks the login, sets the title, returns the signed-in user (/api/me).
// With a cached user it returns at once and refreshes it in the background.
async function initPage(activeId, title) {
  if (title) document.getElementById("appbar-title").textContent = title;
  if (!(await requireLogin())) return new Promise(() => {}); // redirecting

  const active = NAV.find((n) => n.id === activeId);
  const guard = (me) => {
    if (active && !canOpen(active, me.role)) {
      window.location.replace("/dashboard.html");
      return false;
    }
    return true;
  };

  const cached = getCachedMe();
  if (cached) {
    fetchMe().then((fresh) => {
      if (JSON.stringify(fresh) !== JSON.stringify(cached)) {
        renderUser(fresh);
        guard(fresh);
      }
    }).catch(() => { /* api() already redirects on 401 */ });
    if (!guard(cached)) return new Promise(() => {});
    return cached;
  }

  const me = await fetchMe();
  renderUser(me);
  if (!guard(me)) return new Promise(() => {});
  return me;
}

mountShell();
setupNavProgress();
setupSpeculation();
