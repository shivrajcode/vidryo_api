// App shell for every signed-in page: sidebar navigation (filtered by role),
// top bar with school and user. The sidebar is always visible. Usage in a page:
//
//   <main id="page">…page content…</main>
//   <script src="/js/api.js"></script>
//   <script src="/js/layout.js"></script>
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
  { id: "finance-hr", label: "Finance & HR", href: "/pages/finance-hr.html", icon: "wallet",
    roles: ["super_admin", "school_admin", "accountant"] },
];

// Modules other interns are building; shown as "coming soon".
const COMING_SOON = [
  { label: "Assistant & notices", icon: "chat", owner: "Samir" },
  { label: "Operations", icon: "bus", owner: "Anuj" },
  { label: "Monitoring", icon: "pulse", owner: "Raj Krishna" },
];

function canOpen(item, role) {
  return item.roles === "*" || item.roles.includes(role);
}

function initials(name) {
  return (name || "?").split(/\s+/).filter(Boolean).slice(0, 2).map((p) => p[0].toUpperCase()).join("");
}

// Builds the shell around <main id="page">, returns the signed-in user (/api/me).
async function initPage(activeId, title) {
  await requireLogin();
  const me = await api("/api/me");

  const active = NAV.find((n) => n.id === activeId);
  if (active && !canOpen(active, me.role)) {
    window.location.href = "/dashboard.html";
    return me;
  }

  const page = document.getElementById("page");
  const shell = document.createElement("div");
  shell.className = "shell";
  shell.innerHTML = `
    <aside class="sidebar" id="sidebar">
      <a class="brand" href="/dashboard.html"><span class="brand-mark">V</span><span>Vidyro</span></a>
      <nav class="nav">
        ${NAV.filter((n) => canOpen(n, me.role)).map((n) => `
          <a href="${n.href}" class="nav-link ${n.id === activeId ? "active" : ""}">
            ${icon(n.icon)}<span>${esc(n.label)}</span></a>`).join("")}
      </nav>
      <div class="nav-section">Coming soon</div>
      <nav class="nav">
        ${COMING_SOON.map((m) => `
          <span class="nav-link disabled" title="Being built by ${esc(m.owner)}">
            ${icon(m.icon)}<span>${esc(m.label)}</span></span>`).join("")}
      </nav>
      <div class="sidebar-footer">
        <div class="avatar">${esc(initials(me.full_name))}</div>
        <div class="who">
          <strong>${esc(me.full_name)}</strong>
          <span>${esc(ROLE_LABELS[me.role] || me.role)}</span>
        </div>
      </div>
    </aside>
    <div class="shell-main">
      <header class="appbar">
        <div class="appbar-title">
          <h1>${esc(title || (active && active.label) || "Vidyro")}</h1>
          <span class="muted small">${esc(me.school_name || "All schools · platform")}</span>
        </div>
        <div class="appbar-user">
          <span class="role-pill role-${esc(me.role)}">${esc(ROLE_LABELS[me.role] || me.role)}</span>
          <button class="icon-btn" id="logout-btn" title="Sign out" aria-label="Sign out">${icon("logout")}</button>
        </div>
      </header>
    </div>`;
  page.parentNode.insertBefore(shell, page);
  page.classList.add("page");
  shell.querySelector(".shell-main").appendChild(page);

  shell.querySelector("#logout-btn").addEventListener("click", logout);

  document.body.classList.add("app");
  return me;
}
