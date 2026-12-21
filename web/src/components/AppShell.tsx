import { createContext, Suspense, useContext, useEffect, useState, type ReactNode } from "react";
import { Link, Navigate, NavLink, Outlet, useLocation, useNavigate } from "react-router";
import { useAuth } from "../lib/auth";
import { initials, roleLabel } from "../lib/format";
import { canOpen, COMING_SOON, NAV } from "../lib/nav";
import type { Role } from "../lib/types";
import { Icon } from "./Icon";
import { preloadPage } from "../pages/lazy";
import { PageLoader } from "./ui";
import { useSchoolContext } from "../lib/schoolContext";

const TitleContext = createContext<(t: string) => void>(() => {});

// Pages call this to set the title in the app bar and the browser tab.
export function usePageTitle(title: string) {
  const set = useContext(TitleContext);
  useEffect(() => {
    set(title);
    document.title = `${title} · Vidyro`;
  }, [title, set]);
}

// Signed-in layout: the sidebar and app bar stay mounted while pages change below them.
export function AppShell() {
  const { status, me, signOut } = useAuth();
const {
  schools,
  selectedSchoolId,
  loading: schoolsLoading,
  error: schoolsError,
  selectSchool,
} = useSchoolContext();
  const location = useLocation();
  const navigate = useNavigate();
  const [title, setTitle] = useState("");
  const [navOpen, setNavOpen] = useState(false);

  useEffect(() => setNavOpen(false), [location.pathname]);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && setNavOpen(false);
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  if (status === "signed-out") {
    return <Navigate to={`/login?next=${encodeURIComponent(location.pathname + location.search)}`} replace />;
  }

  const onSignOut = async () => {
    await signOut();
    navigate("/login", { replace: true });
  };

  return (
    <TitleContext.Provider value={setTitle}>
      <div className={`shell ${navOpen ? "nav-open" : ""}`}>
        <a className="skip-link" href="#page">Skip to content</a>
        <aside className="sidebar" id="sidebar">
          <Link className="brand" to="/app">
            <span className="brand-mark">V</span>
            <span className="brand-text">
              <span>Vidyro</span>
              <small>School AI</small>
            </span>
          </Link>
          <nav className="nav" aria-label="Main">
            {me
              ? NAV.filter((n) => canOpen(n, me.role)).map((n) => (
                  <NavLink
                    key={n.id}
                    to={n.to}
                    end={n.to === "/app"}
                    className="nav-link"
                    onMouseEnter={() => preloadPage(n.id)}
                    onFocus={() => preloadPage(n.id)}
                  >
                    <Icon name={n.icon} />
                    <span>{n.label}</span>
                  </NavLink>
                ))
              : [0, 1, 2].map((i) => <span key={i} className="nav-link nav-skeleton" />)}
          </nav>
          <div className="nav-section">Coming soon</div>
          <nav className="nav" aria-label="Coming soon">
            {COMING_SOON.map((m) => (
              <span key={m.label} className="nav-link disabled" title={`Being built by ${m.owner}`}>
                <Icon name={m.icon} />
                <span>{m.label}</span>
                <em className="soon">Soon</em>
              </span>
            ))}
          </nav>
          <div className="sidebar-footer">
            {me ? (
              <>
                <div className="avatar" aria-hidden="true">{initials(me.full_name)}</div>
                <div className="who">
                  <strong title={me.full_name}>{me.full_name}</strong>
                  <span>{roleLabel(me.role)}</span>
                </div>
                <button className="icon-btn sidebar-logout" onClick={onSignOut} title="Sign out" aria-label="Sign out">
                  <Icon name="logout" />
                </button>
              </>
            ) : (
              <>
                <div className="avatar nav-skeleton" />
                <div className="who"><span className="nav-skeleton line" /></div>
              </>
            )}
          </div>
        </aside>
        <div className="scrim" onClick={() => setNavOpen(false)} />
        <div className="shell-main">
          <header className="appbar">
            <button
              className="icon-btn menu-btn"
              onClick={() => setNavOpen(true)}
              aria-label="Open menu"
              aria-controls="sidebar"
              aria-expanded={navOpen}
            >
              <Icon name="menu" />
            </button>
            <div className="appbar-title">
              <h1>{title || " "}</h1>
              <span className="muted small">{me ? me.school_name || "All schools · platform" : " "}</span>
            </div>
            <div className="appbar-user">
{me?.role === "super_admin" && (
  <div className="school-context-control">
    <label className="sr-only" htmlFor="global-school-selector">
      Select school
    </label>
    <select
      id="global-school-selector"
      value={selectedSchoolId ?? ""}
      onChange={(e) => selectSchool(e.target.value || null)}
      disabled={schoolsLoading || Boolean(schoolsError)}
      aria-label="Global school context"
    >
      <option value="">
        {schoolsLoading ? "Loading schools…" : "No school selected"}
      </option>
      {schools.map((school) => (
        <option key={school.id} value={school.id}>
          {school.name} ({school.code})
        </option>
      ))}
    </select>
    {schoolsError && (
      <span className="small" title={schoolsError}>Schools unavailable</span>
    )}
  </div>
)}
              {me ? (
                <span className={`role-pill role-${me.role}`}>{roleLabel(me.role)}</span>
              ) : (
                <span className="nav-skeleton pill" />
              )}
            </div>
          </header>
          <main id="page" className="page-wrap" tabIndex={-1}>
            {me ? (
              <Suspense fallback={<PageLoader />}>
                <div key={location.pathname} className="page-enter">
                  <Outlet />
                </div>
              </Suspense>
            ) : (
              <PageLoader />
            )}
          </main>
        </div>
      </div>
    </TitleContext.Provider>
  );
}

// Sends users without one of these roles back to the dashboard.
export function RequireRole({ roles, children }: { roles: Role[] | "*"; children: ReactNode }) {
  const { me } = useAuth();
  if (me && !canOpen({ roles }, me.role)) return <Navigate to="/app" replace />;
  return <>{children}</>;
}
