"""Demo accounts created by scripts/seed_demo.py (local development only)."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class DemoAccount:
    email: str
    label: str
    role: str
    full_name: str
    school: str | None  # school code, None for super_admin


DEMO_ACCOUNTS: tuple[DemoAccount, ...] = (
    DemoAccount("superadmin@vidyro.test", "Super Admin", "super_admin", "Platform Admin", None),
    DemoAccount("admin@vidyro.test", "School Admin", "school_admin", "Mina Gurung", "DEMO-A"),
    DemoAccount("teacher@vidyro.test", "Teacher", "teacher", "Sunita Karki", "DEMO-A"),
    DemoAccount("accountant@vidyro.test", "Accountant", "accountant", "Ramesh Adhikari", "DEMO-A"),
    DemoAccount("staff@vidyro.test", "Staff", "staff", "Kamala Tamang", "DEMO-A"),
    DemoAccount("parent@vidyro.test", "Parent", "parent", "Hari Shrestha", "DEMO-A"),
    DemoAccount("student@vidyro.test", "Student", "student", "Aarav Shrestha", "DEMO-A"),
    DemoAccount("adminb@vidyro.test", "Admin (School B)", "school_admin", "Pemba Sherpa", "DEMO-B"),
)
