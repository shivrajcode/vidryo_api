import { lazy } from "react";

// Each app page is its own chunk. Hovering a sidebar link starts loading it.
const loaders = {
  login: () => import("./Login"),
  signup: () => import("./Signup"),
  "forgot-password": () => import("./ForgotPassword"),
  "reset-password": () => import("./ResetPassword"),
  users: () => import("./Users"),
  attendance: () => import("./Attendance"),
  monitoring: () => import("./Monitoring"),
  dashboard: () => import("./Dashboard"),
  assistant: () => import("./Assistant"),
  notifications: () => import("./Notifications"),
  "report-cards": () => import("./ReportCards"),
  playground: () => import("./Playground"),
  "cost-meter": () => import("./CostMeter"),
  "finance-hr": () => import("./FinanceHr"),
  print: () => import("./ReportCardsPrint"),
} as const;

export const preloadPage = (id: string) => {
  const load = loaders[id as keyof typeof loaders];
  if (load) void load();
};

export const Login = lazy(loaders.login);
export const Signup = lazy(loaders.signup);
export const ForgotPassword = lazy(loaders["forgot-password"]);
export const ResetPassword = lazy(loaders["reset-password"]);
export const Users = lazy(loaders.users);
export const Attendance = lazy(loaders.attendance);
export const Monitoring = lazy(loaders.monitoring);
export const Dashboard = lazy(loaders.dashboard);
export const Assistant = lazy(loaders.assistant);
export const Notifications = lazy(loaders.notifications);
export const ReportCards = lazy(loaders["report-cards"]);
export const Playground = lazy(loaders.playground);
export const CostMeter = lazy(loaders["cost-meter"]);
export const FinanceHr = lazy(loaders["finance-hr"]);
export const ReportCardsPrint = lazy(loaders.print);
