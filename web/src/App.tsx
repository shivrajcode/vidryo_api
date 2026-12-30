import { lazy, Suspense } from "react";
import { BrowserRouter, Navigate, Outlet, Route, Routes } from "react-router";
import { AppShell, RequireRole } from "./components/AppShell";
import { PageLoader } from "./components/ui";
import { AuthProvider } from "./lib/auth";
import { navById } from "./lib/nav";
import Landing from "./pages/Landing";
import { CostMeter, Dashboard, Library, Operations, Playground, ReportCards, ReportCardsPrint, Transport } from "./pages/lazy";
import { SchoolContextProvider } from "./lib/schoolContext";

const Login = lazy(() => import("./pages/Login"));
const NotFound = lazy(() => import("./pages/NotFound"));

const roles = (id: string) => navById(id)!.roles;

// Auth (and supabase-js) only load for /login and /app, never for the landing page.
function WithAuth() {
  return (
    <AuthProvider>
      <SchoolContextProvider>
        <Suspense fallback={<PageLoader />}>
          <Outlet />
        </Suspense>
      </SchoolContextProvider>
    </AuthProvider>
  );
}

export default function App() {
  return (
    <BrowserRouter>
      <Suspense fallback={<PageLoader />}>
        <Routes>
          <Route index element={<Landing />} />
          <Route element={<WithAuth />}>
            <Route path="login" element={<Login />} />
            <Route path="app" element={<AppShell />}>
              <Route index element={<Dashboard />} />
              <Route path="operations" element={<Operations />} />
              <Route
                path="operations/library"
                element={
                  <RequireRole roles={roles("library")}>
                    <Library />
                  </RequireRole>
                }
              />
              <Route
                path="operations/transport"
                element={<Transport />}
              />
              <Route path="report-cards" element={<RequireRole roles={roles("report-cards")}><ReportCards /></RequireRole>} />
              <Route path="playground" element={<RequireRole roles={roles("playground")}><Playground /></RequireRole>} />
              <Route path="cost-meter" element={<RequireRole roles={roles("cost-meter")}><CostMeter /></RequireRole>} />
              <Route
                path="library"
                element={
                  <RequireRole roles={roles("library")}>
                    <Library />
                  </RequireRole>
                }
              />
            </Route>
            {/* Printable sheets: no app shell around them. */}
            <Route path="app/report-cards/print" element={<RequireRole roles={roles("report-cards")}><ReportCardsPrint /></RequireRole>} />
          </Route>

          {/* Old multi-page URLs keep working. */}
          <Route path="index.html" element={<Navigate to="/login" replace />} />
          <Route path="dashboard.html" element={<Navigate to="/app" replace />} />
          <Route path="pages/report-cards.html" element={<Navigate to="/app/report-cards" replace />} />
          <Route path="pages/ai-layer.html" element={<Navigate to="/app/playground" replace />} />
          <Route path="pages/cost-meter.html" element={<Navigate to="/app/cost-meter" replace />} />
          <Route path="*" element={<NotFound />} />
        </Routes>
      </Suspense>
    </BrowserRouter>
  );
}
