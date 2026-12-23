"""Create 20 synthetic Kirtipur parent accounts and link 40 students.

Dry run:
    python -m scripts.seed_kirtipur_parents

Apply:
    python -m scripts.seed_kirtipur_parents --apply \
        --confirm-project-ref idsdarwlbohmaiyxlwwg

Credentials are stored privately in private/kirtipur_parent_credentials.csv.
Existing Auth passwords and existing profiles are never overwritten.
"""

from __future__ import annotations

import argparse
import asyncio
import csv
import os
import secrets
import sys
from pathlib import Path
from urllib.parse import urlparse

from supabase import AsyncClient

from app.core.config import get_settings
from app.core.supabase import init_supabase

SCHOOL_ID = "e4fb6c27-ca63-42c3-b099-b638b90c5bac"
SCHOOL_CODE = "KIRTIPUR001"
PROJECT_REF = "idsdarwlbohmaiyxlwwg.supabase.co"
BATCH = "kirtipur-parent-pilot-20261221"
PARENT_COUNT = 20
CHILDREN_PER_PARENT = 2

ROOT = Path(__file__).resolve().parents[1]
CREDENTIALS_FILE = ROOT / "private" / "kirtipur_parent_credentials.csv"

PARENTS = [
    "Sushila Adhikari", "Ramesh Shrestha",
    "Mina Karki", "Bikash Tamang",
    "Sabina Gurung", "Prakash Thapa",
    "Nirmala Rai", "Deepak Maharjan",
    "Anita Poudel", "Kamal Bhandari",
    "Sarita Khadka", "Manoj Lama",
    "Gita Sharma", "Rajesh Magar",
    "Sunita Basnet", "Dinesh Joshi",
    "Pratima Gautam", "Hari KC",
    "Laxmi Regmi", "Sanjay Dahal",
]


def make_email(number: int) -> str:
    return f"kirtipur.parent{number:03d}@vidyro.test"


def create_credentials() -> list[dict]:
    """Generate credentials and deterministic account/student assignments."""
    rows = []
    for index, name in enumerate(PARENTS, start=1):
        first_student = (index - 1) * CHILDREN_PER_PARENT
        rows.append({
            "email": make_email(index),
            "full_name": name,
            "password": secrets.token_urlsafe(24),
            "student_ids": "",
            "student_codes": "",
        })
    return rows


def save_credentials(rows: list[dict]) -> None:
    """Create the credentials file once, with owner-only permissions."""
    CREDENTIALS_FILE.parent.mkdir(parents=True, exist_ok=True)
    os.chmod(CREDENTIALS_FILE.parent, 0o700)

    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
    fd = os.open(CREDENTIALS_FILE, flags, 0o600)

    with os.fdopen(fd, "w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(
            file,
            fieldnames=[
                "email", "full_name", "password",
                "student_ids", "student_codes",
            ],
        )
        writer.writeheader()
        writer.writerows(rows)

    os.chmod(CREDENTIALS_FILE, 0o600)


def load_credentials() -> list[dict]:
    with CREDENTIALS_FILE.open(newline="", encoding="utf-8") as file:
        rows = list(csv.DictReader(file))

    if len(rows) != PARENT_COUNT:
        raise RuntimeError(
            f"Credentials file must contain exactly {PARENT_COUNT} accounts."
        )

    seen_emails = set()

    for row in rows:
        email = (row.get("email") or "").strip().lower()
        password = row.get("password") or ""
        full_name = (row.get("full_name") or "").strip()
        student_ids = [
            value.strip()
            for value in (row.get("student_ids") or "").split(";")
            if value.strip()
        ]

        if not email or not password or not full_name:
            raise RuntimeError(
                "Credentials file contains an incomplete account."
            )

        if email in seen_emails:
            raise RuntimeError(
                f"Duplicate email in credentials file: {email}"
            )

        seen_emails.add(email)

        if len(student_ids) != CHILDREN_PER_PARENT:
            raise RuntimeError(
                f"Invalid student assignment for {email}."
            )

        row["email"] = email
        row["full_name"] = full_name
        row["student_ids"] = ";".join(student_ids)

    return rows

async def get_school(sb: AsyncClient) -> dict:
    result = await (
        sb.table("schools")
        .select("id, name, code")
        .eq("id", SCHOOL_ID)
        .execute()
    )
    rows = result.data or []

    if len(rows) != 1 or rows[0].get("code") != SCHOOL_CODE:
        raise RuntimeError("Kirtipur School verification failed.")

    return rows[0]


async def get_students(sb: AsyncClient) -> list[dict]:
    result = await (
        sb.table("students")
        .select("id, student_code, full_name")
        .eq("school_id", SCHOOL_ID)
        .eq("is_active", True)
        .order("student_code")
        .limit(500)
        .execute()
    )
    return result.data or []


async def get_existing_links(sb: AsyncClient) -> list[dict]:
    result = await (
        sb.table("parent_students")
        .select("parent_profile_id, student_id, school_id, relation")
        .eq("school_id", SCHOOL_ID)
        .execute()
    )
    return result.data or []


async def get_auth_users(sb: AsyncClient) -> dict[str, object]:
    users = await sb.auth.admin.list_users(per_page=1000)
    return {
        (user.email or "").lower(): user
        for user in users
        if user.email
    }


def assign_students(rows: list[dict], students: list[dict],
                    existing_links: list[dict]) -> list[dict]:
    """Assign two unique, currently unlinked students to each parent."""
    student_by_id = {student["id"]: student for student in students}

    if CREDENTIALS_FILE.exists():
        credentials = load_credentials()

        assigned_student_ids = set()

        for row in credentials:
            ids = [value for value in row["student_ids"].split(";") if value]

            if len(ids) != CHILDREN_PER_PARENT or len(set(ids)) != len(ids):
                raise RuntimeError("Saved student assignment is invalid.")

            if any(student_id in assigned_student_ids for student_id in ids):
                raise RuntimeError(
                    "A student is assigned to more than one parent."
                )

            assigned_student_ids.update(ids)
            selected = []
            for student_id in ids:
                student = student_by_id.get(student_id)
                if not student:
                    raise RuntimeError(
                        "A previously assigned student is missing or inactive."
                    )
                selected.append(student)

            row["student_codes"] = ";".join(
                student["student_code"] for student in selected
            )
        return credentials

    linked_student_ids = {link["student_id"] for link in existing_links}
    available = [
        student for student in students
        if student["id"] not in linked_student_ids
    ]

    required = PARENT_COUNT * CHILDREN_PER_PARENT
    if len(available) < required:
        raise RuntimeError(
            f"Need {required} unlinked active students; "
            f"only {len(available)} are available."
        )

    for index, row in enumerate(rows):
        selected = available[
            index * CHILDREN_PER_PARENT:
            (index + 1) * CHILDREN_PER_PARENT
        ]
        row["student_ids"] = ";".join(s["id"] for s in selected)
        row["student_codes"] = ";".join(
            s["student_code"] for s in selected
        )

    return rows


async def run(apply: bool) -> None:
    settings = get_settings()

    actual_host = urlparse(settings.supabase_url).hostname
    if actual_host != PROJECT_REF:
        raise RuntimeError("Configured Supabase project does not match Kirtipur.")

    if not settings.supabase_secret_key.get_secret_value():
        raise RuntimeError("Supabase secret key is not configured.")

    sb = await init_supabase()

    school = await get_school(sb)
    students = await get_students(sb)
    links = await get_existing_links(sb)

    rows = load_credentials() if CREDENTIALS_FILE.exists() else create_credentials()
    rows = assign_students(rows, students, links)

    existing_users = await get_auth_users(sb)

    print(f"\nTarget school: {school['name']} ({school['code']})")
    print(f"Parent accounts: {len(rows)}")
    print(f"New parent–student relationships: {len(rows) * CHILDREN_PER_PARENT}")
    print("\nProposed assignments:")

    for row in rows:
        print(
            f"  {row['email']:<42} "
            f"{row['full_name']:<22} "
            f"{row['student_codes']}"
        )

    # Check all existing emails before creating anything.
    for row in rows:
        existing = existing_users.get(row["email"].lower())
        if existing:
            metadata = getattr(existing, "user_metadata", {}) or {}
            if metadata.get("vidyro_seed_batch") != BATCH:
                raise RuntimeError(
                    f"Account conflict: {row['email']} already exists "
                    "and is not marked as belonging to this seed batch."
                )
    # Check existing parent relationships before creating accounts or profiles.
    preflight_student_ids = [
        student_id
        for row in rows
        for student_id in row["student_ids"].split(";")
    ]

    preflight_links_result = await (
        sb.table("parent_students")
        .select("parent_profile_id, student_id")
        .eq("school_id", SCHOOL_ID)
        .in_("student_id", preflight_student_ids)
        .execute()
    )
    preflight_links = preflight_links_result.data or []

    expected_existing_pairs = {
        (str(existing_users[row["email"]].id), student_id)
        for row in rows
        if row["email"] in existing_users
        for student_id in row["student_ids"].split(";")
    }

    for link in preflight_links:
        pair = (link["parent_profile_id"], link["student_id"])

        if pair not in expected_existing_pairs:
            raise RuntimeError(
                "A selected student already has a different parent link. "
                "No accounts, profiles, or relationships were created."
            )
        
    if not apply:
        print("\nDRY RUN ONLY. No accounts or database records were changed.")
        print("Run again with --apply and the explicit project confirmation.")
        return

    # Never generate replacement passwords for existing Auth accounts.
    if not CREDENTIALS_FILE.exists():
        existing_batch_accounts = [
            row["email"]
            for row in rows
            if row["email"].lower() in existing_users
        ]

        if existing_batch_accounts:
            raise RuntimeError(
                "The private credentials file is missing, but some seed "
                "accounts already exist. Refusing to generate replacement "
                "passwords. Restore the original credentials file first."
            )

    # Save credentials before creating the first Auth account.
    if not CREDENTIALS_FILE.exists():
        save_credentials(rows)
        print(f"\nPrivate credentials saved: {CREDENTIALS_FILE}")

    # Create Auth users. Existing batch users are reused without password changes.
    user_ids: dict[str, str] = {}

    for row in rows:
        existing = existing_users.get(row["email"].lower())

        if existing:
            user_id = str(existing.id)
            print(f"Reusing existing batch account: {row['email']}")
        else:
            result = await sb.auth.admin.create_user({
                "email": row["email"],
                "password": row["password"],
                "email_confirm": True,
                "user_metadata": {
                    "vidyro_seed_batch": BATCH,
                    "synthetic_demo_account": True,
                },
            })
            user_id = str(result.user.id)
            print(f"Created Auth account: {row['email']}")

        user_ids[row["email"]] = user_id

    # Read existing profiles. Never overwrite them.
    profile_result = await (
        sb.table("profiles")
        .select("id, school_id, role, full_name, preferred_language")
        .in_("id", list(user_ids.values()))
        .execute()
    )
    profiles = {profile["id"]: profile for profile in (profile_result.data or [])}

    new_profiles = []

    for row in rows:
        user_id = user_ids[row["email"]]
        existing_profile = profiles.get(user_id)

        if existing_profile:
            expected = (
                SCHOOL_ID, "parent", row["full_name"], "ne"
            )
            actual = (
                existing_profile["school_id"],
                existing_profile["role"],
                existing_profile["full_name"],
                existing_profile["preferred_language"],
            )
            if actual != expected:
                raise RuntimeError(
                    f"Existing profile conflict for {row['email']}; "
                    "no profile was overwritten."
                )
        else:
            new_profiles.append({
                "id": user_id,
                "school_id": SCHOOL_ID,
                "role": "parent",
                "full_name": row["full_name"],
                "preferred_language": "ne",
            })

    if new_profiles:
        await sb.table("profiles").insert(new_profiles).execute()
        print(f"Created {len(new_profiles)} parent profiles.")

    # Verify relationship conflicts before inserting any relationships.
    student_ids = [
        student_id
        for row in rows
        for student_id in row["student_ids"].split(";")
    ]

    current_links_result = await (
        sb.table("parent_students")
        .select("parent_profile_id, student_id, school_id, relation")
        .eq("school_id", SCHOOL_ID)
        .in_("student_id", student_ids)
        .execute()
    )
    current_links = current_links_result.data or []

    expected_pairs = {
        (user_ids[row["email"]], student_id)
        for row in rows
        for student_id in row["student_ids"].split(";")
    }

    for link in current_links:
        pair = (link["parent_profile_id"], link["student_id"])
        if pair not in expected_pairs:
            raise RuntimeError(
                "A selected student already has a different parent link. "
                "No new relationships were inserted."
            )

    existing_pairs = {
        (link["parent_profile_id"], link["student_id"])
        for link in current_links
    }

    new_links = [
        {
            "parent_profile_id": user_ids[row["email"]],
            "student_id": student_id,
            "school_id": SCHOOL_ID,
            "relation": "guardian",
        }
        for row in rows
        for student_id in row["student_ids"].split(";")
        if (user_ids[row["email"]], student_id) not in existing_pairs
    ]

    if new_links:
        await sb.table("parent_students").insert(new_links).execute()

    print("\nSEED COMPLETE")
    print(f"Auth accounts in batch: {len(user_ids)}")
    print(f"New profiles created: {len(new_profiles)}")
    print(f"New relationships created: {len(new_links)}")
    print(f"Credentials file: {CREDENTIALS_FILE}")
    print("Existing account passwords were not changed.")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Create accounts and database records. Default is dry-run.",
    )
    parser.add_argument(
        "--confirm-project-ref",
        default="",
        help="Required project reference confirmation for --apply.",
    )
    args = parser.parse_args()

    if args.apply and args.confirm_project_ref != "idsdarwlbohmaiyxlwwg":
        sys.exit("Refusing to apply: incorrect or missing project confirmation.")

    try:
        asyncio.run(run(apply=args.apply))
    except Exception as exc:
        sys.exit(f"\nSEED STOPPED: {exc}")


if __name__ == "__main__":
    main()
