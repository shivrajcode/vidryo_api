import { lazy, Suspense } from "react";
import { BrowserRouter, Navigate, Outlet, Route, Routes } from "react-router";
import { AppShell, RequireRole } from "./components/AppShell";
import { PageLoader } from "./components/ui";
import { AuthProvider } from "./lib/auth";
import { navById } from "./lib/nav";
import Landing from "./pages/Landing";
import { Assistant, Attendance, CostMeter, Dashboard, FinanceHr, ForgotPassword, Login, Monitoring, Notifications, Playground, ReportCards, ReportCardsPrint, ResetPassword, Signup, Users } from "./pages/lazy";

const NotFound = lazy(() => import("./pages/NotFound"));

const roles = (id: string) => navById(id)!.roles;

// Auth (and supabase-js) only load for /login, /signup and /app, never for the landing page.
function WithAuth() {
  return (
    <AuthProvider>
      <Suspense fallback={<PageLoader />}>
        <Outlet />
      </Suspense>
    </AuthProvider>
  );
}

export default function App() {
  return (
    <BrowserRouter>
      <Suspense fallback={<PageLoader />}>
        <Routes>
          <Route index element={<Landing />} />
          {/* Outside WithAuth: a reset link must not sign people in or out by itself. */}
          <Route path="forgot-password" element={<ForgotPassword />} />
          <Route path="reset-password" element={<ResetPassword />} />
          <Route element={<WithAuth />}>
            <Route path="login" element={<Login />} />
            <Route path="signup" element={<Signup />} />
            <Route path="app" element={<AppShell />}>
              <Route index element={<Dashboard />} />
              <Route path="assistant" element={<RequireRole roles={roles("assistant")}><Assistant /></RequireRole>} />
              <Route path="notifications" element={<RequireRole roles={roles("notifications")}><Notifications /></RequireRole>} />
              <Route path="report-cards" element={<RequireRole roles={roles("report-cards")}><ReportCards /></RequireRole>} />
              <Route path="playground" element={<RequireRole roles={roles("playground")}><Playground /></RequireRole>} />
              <Route path="cost-meter" element={<RequireRole roles={roles("cost-meter")}><CostMeter /></RequireRole>} />
              <Route path="attendance" element={<RequireRole roles={roles("attendance")}><Attendance /></RequireRole>} />
              <Route path="monitoring" element={<RequireRole roles={roles("monitoring")}><Monitoring /></RequireRole>} />
              <Route path="users" element={<RequireRole roles={roles("users")}><Users /></RequireRole>} />
              <Route path="finance-hr" element={<RequireRole roles={roles("finance-hr")}><FinanceHr /></RequireRole>} />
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
          <Route path="pages/finance-hr.html" element={<Navigate to="/app/finance-hr" replace />} />
          <Route path="*" element={<NotFound />} />
        </Routes>
      </Suspense>
    </BrowserRouter>
  );
}
