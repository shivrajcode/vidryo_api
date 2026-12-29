import { lazy } from "react";

// Each app page is its own chunk. Hovering a sidebar link starts loading it.
const loaders = {
  dashboard: () => import("./Dashboard"),
  "report-cards": () => import("./ReportCards"),
  playground: () => import("./Playground"),
  "cost-meter": () => import("./CostMeter"),
  library: () => import("./Library"),
  operations: () => import("./Operations"),
  transport: () => import("./Transport"),
  print: () => import("./ReportCardsPrint"),
} as const;

export const Library = lazy(loaders.library);
export const Operations = lazy(loaders.operations);
export const Transport = lazy(loaders.transport);
export const preloadPage = (id: string) => {
  const load = loaders[id as keyof typeof loaders];
  if (load) void load();
};

export const Dashboard = lazy(loaders.dashboard);
export const ReportCards = lazy(loaders["report-cards"]);
export const Playground = lazy(loaders.playground);
export const CostMeter = lazy(loaders["cost-meter"]);
export const ReportCardsPrint = lazy(loaders.print);
