import type { Role } from "./types";

export const ROLE_LABELS: Record<Role, string> = {
  super_admin: "Super Admin",
  school_admin: "School Admin",
  teacher: "Teacher",
  staff: "Staff",
  accountant: "Accountant",
  parent: "Parent",
  student: "Student",
};

export const roleLabel = (role: string) => ROLE_LABELS[role as Role] ?? role;

export const fmtInt = (n: unknown) => Number(n || 0).toLocaleString();

export const fmtUsd = (n: unknown) => {
  const v = Number(n || 0);
  return "$" + v.toFixed(v && v < 1 ? 4 : 2);
};

export function initials(name: string | null | undefined) {
  return (name || "?")
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((p) => p[0].toUpperCase())
    .join("");
}

export function timeAgo(iso: string) {
  const s = Math.max(0, (Date.now() - new Date(iso).getTime()) / 1000);
  if (s < 60) return "just now";
  if (s < 3600) return `${Math.floor(s / 60)}m ago`;
  if (s < 86400) return `${Math.floor(s / 3600)}h ago`;
  return `${Math.floor(s / 86400)}d ago`;
}

export const humanize = (s: string | null | undefined) => (s ?? "").replaceAll("_", " ");

export const errorMessage = (err: unknown) => (err instanceof Error ? err.message : String(err));
