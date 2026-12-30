import type { IconName } from "../components/Icon";
import type { Role } from "./types";

export interface NavItem {
  id: string;
  label: string;
  to: string;
  icon: IconName;
  roles: Role[] | "*";
}

// Pages that exist today. roles = who may open them.
export const NAV: NavItem[] = [
  { id: "dashboard", label: "Dashboard", to: "/app", icon: "home", roles: "*" },
  {
  id: "operations",
  label: "Operations",
  to: "/app/operations",
  icon: "bus",
  roles: [
    "super_admin",
    "school_admin",
    "teacher",
    "staff",
    "parent",
    "student",
  ],
},

  {
    id: "library",
    label: "Library",
    to: "/app/library",
    icon: "doc",
    roles: [
      "super_admin",
      "school_admin",
      "staff",
      "parent",
      "student",
    ],
  },

  {
    id: "report-cards",
    label: "Report cards",
    to: "/app/report-cards",
    icon: "doc",
    roles: ["super_admin", "school_admin", "teacher"],
  },
  {
    id: "playground",
    label: "AI playground",
    to: "/app/playground",
    icon: "spark",
    roles: ["super_admin"],
  },
  {
    id: "cost-meter",
    label: "AI cost meter",
    to: "/app/cost-meter",
    icon: "gauge",
    roles: ["super_admin", "school_admin"],
  },
];

// Modules other interns are building; shown as "coming soon".
export const COMING_SOON: { label: string; icon: IconName; owner: string }[] = [
  { label: "Assistant & notices", icon: "chat", owner: "Samir" },
  { label: "Finance & HR", icon: "wallet", owner: "Rojesh" },
  { label: "Monitoring", icon: "pulse", owner: "Raj Krishna" },
];

export const canOpen = (item: Pick<NavItem, "roles">, role: Role) =>
  item.roles === "*" || item.roles.includes(role);

export const navById = (id: string) => NAV.find((n) => n.id === id);
