import type { IconName } from "../components/Icon";
import type { Role } from "./types";

export interface NavItem {
  id: string;
  label: string;
  superLabel?: string; // what the platform admin sees instead
  to: string;
  icon: IconName;
  roles: Role[] | "*";
}

// Pages that exist today. roles = who may open them.
export const NAV: NavItem[] = [
  { id: "dashboard", label: "Dashboard", to: "/app", icon: "home", roles: "*" },
  { id: "attendance", label: "Attendance", to: "/app/attendance", icon: "check", roles: ["teacher", "school_admin"] },
  { id: "assistant", label: "Assistant & notices", to: "/app/assistant", icon: "chat", roles: ["parent", "student", "teacher", "school_admin"] },
  { id: "notifications", label: "Notifications", to: "/app/notifications", icon: "bell", roles: ["school_admin", "teacher", "staff", "accountant", "parent", "student"] },
  { id: "report-cards", label: "Report cards", to: "/app/report-cards", icon: "doc",
    roles: ["school_admin", "teacher"] },
  { id: "playground", label: "AI playground", to: "/app/playground", icon: "spark", roles: ["super_admin"] },
  { id: "cost-meter", label: "AI cost meter", to: "/app/cost-meter", icon: "gauge",
    roles: ["super_admin", "school_admin"] },
  { id: "finance-hr", label: "Finance & HR", to: "/app/finance-hr", icon: "wallet",
    roles: ["school_admin", "accountant"] },
  { id: "monitoring", label: "Monitoring", to: "/app/monitoring", icon: "pulse", roles: ["super_admin", "school_admin"] },
  { id: "users", label: "Users", superLabel: "School admins", to: "/app/users", icon: "user", roles: ["super_admin", "school_admin"] },
];

// Modules other interns are building; shown as "coming soon".
export const COMING_SOON: { label: string; icon: IconName; owner: string }[] = [
  { label: "Operations", icon: "bus", owner: "Anuj" },
];

export const canOpen = (item: Pick<NavItem, "roles">, role: Role) =>
  item.roles === "*" || item.roles.includes(role);

export const navById = (id: string) => NAV.find((n) => n.id === id);
