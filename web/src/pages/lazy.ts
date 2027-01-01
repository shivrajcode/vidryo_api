import { lazy } from "react";

// Each app page is its own chunk. Hovering a sidebar link starts loading it.
const loaders = {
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

export const Dashboard = lazy(loaders.dashboard);
export const Assistant = lazy(loaders.assistant);
export const Notifications = lazy(loaders.notifications);
export const ReportCards = lazy(loaders["report-cards"]);
export const Playground = lazy(loaders.playground);
export const CostMeter = lazy(loaders["cost-meter"]);
export const FinanceHr = lazy(loaders["finance-hr"]);
export const ReportCardsPrint = lazy(loaders.print);
