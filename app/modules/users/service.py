"""Give people who signed up a school and a role.

Signing up only creates a Supabase login. Nobody can open anything until an
admin adds a profile here. School admins work inside their own school only.
The super admin only appoints school admins and never sees student, parent or
staff records.
"""

from uuid import UUID

from fastapi import HTTPException
from postgrest.exceptions import APIError
from supabase import AsyncClient

from app.core.auth import User

from .schemas import (
    AccessIn,
    AddUserIn,
    OptionsOut,
    SchoolOption,
    StaffOption,
    StudentOption,
    UserOut,
)

PAGE = 1000
# One message for "no account", "email not confirmed" and "already in a school",
# so an admin cannot use this form to find out who has an account elsewhere.
NOT_WAITING = "No new account is waiting with this email. Ask them to sign up and confirm their email first."


async def _rows(make_query) -> list[dict]:
    """Every row of a query (Supabase returns at most 1000 at a time)."""
    rows: list[dict] = []
    while True:
        data = (await make_query().range(len(rows), len(rows) + PAGE - 1).execute()).data or []
        rows += data
        if len(data) < PAGE:
            return rows


def _name(auth_user) -> str:
    name = (auth_user.user_metadata or {}).get("full_name")
    name = " ".join(name.split()) if isinstance(name, str) else ""
    return (name or (auth_user.email or "").split("@")[0])[:120]


class UserService:
    def __init__(self, db: AsyncClient) -> None:
        self._db = db

    # ---------- reading ----------
    def school_scope(self, caller: User, requested: UUID | None) -> str | None:
        """School admins always get their own school, whatever they ask for."""
        if caller.role == "super_admin":
            return str(requested) if requested else None
        return str(caller.school_id)

    async def list_users(self, caller: User, school_id: UUID | None) -> list[UserOut]:
        scope = self.school_scope(caller, school_id)
        if caller.role == "super_admin":
            return await self._school_admins(scope)

        def query(table: str, columns: str, order: str = "id"):
            def make():
                return self._db.table(table).select(columns).eq("school_id", scope).order(order)
            return make

        profiles = await _rows(query("profiles", "id, full_name, role, school_id"))
        staff = await _rows(query("staff_members", "id, full_name, designation, profile_id"))
        students = await _rows(query("students", "id, full_name, profile_id"))
        links = await _rows(query("parent_students", "parent_profile_id, student_id", "student_id"))
        schools = await self._school_names()

        staff_of = {s["profile_id"]: s for s in staff if s["profile_id"]}
        names = {s["id"]: s["full_name"] for s in students}
        children: dict[str, list[str]] = {}
        for s in students:
            if s["profile_id"]:
                children.setdefault(s["profile_id"], []).append(s["id"])
        for link in links:
            children.setdefault(link["parent_profile_id"], []).append(link["student_id"])

        out = []
        for p in profiles:
            member = staff_of.get(p["id"])
            kids = children.get(p["id"], [])
            out.append(UserOut(
                **p,
                school_name=schools.get(p["school_id"]),
                staff_id=member["id"] if member else None,
                student_ids=kids,
                linked_to=[f"{member['full_name']} ({member['designation']})"] if member
                else sorted(names[k] for k in kids if k in names),
            ))
        return sorted(out, key=lambda u: u.full_name.lower())

    async def _school_names(self) -> dict[str, str]:
        return {s["id"]: s["name"] for s in await _rows(lambda: self._db.table("schools").select("id, name").order("id"))}

    async def _school_admins(self, scope: str | None) -> list[UserOut]:
        def query():
            q = self._db.table("profiles").select("id, full_name, role, school_id").eq("role", "school_admin")
            return (q.eq("school_id", scope) if scope else q).order("id")

        schools = await self._school_names()
        rows = [UserOut(**p, school_name=schools.get(p["school_id"]), staff_id=None, student_ids=[], linked_to=[])
                for p in await _rows(query)]
        return sorted(rows, key=lambda u: ((u.school_name or "").lower(), u.full_name.lower()))

    async def options(self, caller: User) -> OptionsOut:
        scope = str(caller.school_id)

        def query(table: str, columns: str, active: bool = True):
            def make():
                q = self._db.table(table).select(columns).eq("school_id", scope)
                return (q.eq("is_active", True) if active else q).order("id")
            return make

        staff = await _rows(query("staff_members", "id, full_name, designation, profile_id"))
        students = await _rows(query("students", "id, full_name, student_code, class_id, profile_id"))
        classes = {
            c["id"]: f"{c['name']} {c['section']}"
            for c in await _rows(query("classes", "id, name, section", active=False))
        }
        return OptionsOut(
            staff=sorted((StaffOption(**s) for s in staff), key=lambda s: s.full_name.lower()),
            students=sorted(
                (StudentOption(**s, class_label=classes.get(s["class_id"], "No class")) for s in students),
                key=lambda s: (s.class_label, s.full_name.lower()),
            ),
        )

    async def schools(self) -> list[SchoolOption]:
        rows = await _rows(lambda: self._db.table("schools").select("id, name").eq("is_active", True).order("name"))
        return [SchoolOption(**r) for r in rows]

    async def _auth_users(self) -> list:
        users, page = [], 1
        while True:
            batch = await self._db.auth.admin.list_users(page=page, per_page=PAGE)
            users += batch
            if len(batch) < PAGE:
                return users
            page += 1

    # ---------- writing ----------
    async def add(self, caller: User, body: AddUserIn) -> None:
        if caller.role == "super_admin" and (body.role != "school_admin" or body.staff_id):
            raise HTTPException(403, "You can only add school admins. The school admin adds everyone else.")
        school_id = self.school_scope(caller, body.school_id)
        if not school_id:
            raise HTTPException(422, "Choose a school first")
        school = await self._db.table("schools").select("id").eq("id", school_id).eq("is_active", True).execute()
        if not school.data:
            raise HTTPException(404, "School not found")

        email = body.email.strip().lower()
        account = next((u for u in await self._auth_users() if (u.email or "").lower() == email), None)
        if account is None or not account.email_confirmed_at:
            raise HTTPException(404, NOT_WAITING)
        profile_id = str(account.id)
        taken = await self._db.table("profiles").select("id").eq("id", profile_id).execute()
        if taken.data:
            raise HTTPException(404, NOT_WAITING)

        record_name = await self._check_links(school_id, profile_id, body)
        try:
            await self._db.table("profiles").insert({
                "id": profile_id, "school_id": school_id, "role": body.role,
                # The school's own record wins over the name typed at sign-up.
                "full_name": record_name or _name(account),
            }).execute()
        except APIError as exc:
            if exc.code == "23505":  # another admin added them a moment ago
                raise HTTPException(404, NOT_WAITING) from exc
            raise
        try:
            await self._save_links(school_id, profile_id, body)
        except Exception:
            # Never leave someone with access but no link; the admin can simply try again.
            await self._db.table("profiles").delete().eq("id", profile_id).execute()
            raise

    async def update(self, caller: User, profile_id: UUID, body: AccessIn) -> None:
        if profile_id == caller.id:
            raise HTTPException(409, "You cannot change your own access. Ask another admin.")
        if caller.role != "school_admin":
            raise HTTPException(403, "Only the school admin can change access in a school")
        school_id = str(caller.school_id)
        rows = (
            await self._db.table("profiles").select("id, role")
            .eq("id", str(profile_id)).eq("school_id", school_id).execute()
        ).data
        if not rows or rows[0]["role"] == "super_admin":
            raise HTTPException(404, "User not found")
        await self._check_links(school_id, str(profile_id), body)
        # Links first: if a step fails the old role stays, and saving again finishes the job.
        await self._save_links(school_id, str(profile_id), body)
        await (
            self._db.table("profiles").update({"role": body.role})
            .eq("id", str(profile_id)).eq("school_id", school_id).execute()
        )

    async def _check_links(self, school_id: str, profile_id: str, body: AccessIn) -> str | None:
        """Every linked record must be active, in this school and not used by another login."""
        if body.staff_id:
            table, ids = "staff_members", [str(body.staff_id)]
        elif body.student_ids:
            table, ids = "students", [str(i) for i in body.student_ids]
        else:
            return None
        rows = (
            await self._db.table(table).select("id, full_name, profile_id")
            .in_("id", ids).eq("school_id", school_id).eq("is_active", True).execute()
        ).data or []
        if len(rows) != len(ids):
            raise HTTPException(404, "That staff or student record is not in this school")
        if body.role == "parent":
            return None
        if rows[0]["profile_id"] not in (None, profile_id):
            raise HTTPException(409, f"{rows[0]['full_name']} already has a login")
        return rows[0]["full_name"]

    async def _save_links(self, school_id: str, profile_id: str, body: AccessIn) -> None:
        student_id = str(body.student_ids[0]) if body.role == "student" else None
        staff_id = str(body.staff_id) if body.staff_id else None
        await self._link("staff_members", school_id, profile_id, staff_id)
        await self._link("students", school_id, profile_id, student_id)

        wanted = {str(i) for i in body.student_ids} if body.role == "parent" else set()
        rows = (
            await self._db.table("parent_students").select("student_id")
            .eq("parent_profile_id", profile_id).eq("school_id", school_id).execute()
        ).data or []
        current = {r["student_id"] for r in rows}
        if new := wanted - current:
            await self._db.table("parent_students").insert([
                {"parent_profile_id": profile_id, "student_id": s, "school_id": school_id} for s in sorted(new)
            ]).execute()
        if old := current - wanted:
            await (
                self._db.table("parent_students").delete()
                .eq("parent_profile_id", profile_id).eq("school_id", school_id).in_("student_id", sorted(old)).execute()
            )

    async def _link(self, table: str, school_id: str, profile_id: str, record_id: str | None) -> None:
        """Point one staff/student record (or none) at this login."""
        rows = (
            await self._db.table(table).select("id").eq("profile_id", profile_id).eq("school_id", school_id).execute()
        ).data or []
        if [r["id"] for r in rows] == ([record_id] if record_id else []):
            return
        if rows:
            await (
                self._db.table(table).update({"profile_id": None})
                .eq("profile_id", profile_id).eq("school_id", school_id).execute()
            )
        if record_id:
            # Only an unused record can be claimed, even if two admins save at once.
            res = await (
                self._db.table(table).update({"profile_id": profile_id})
                .eq("id", record_id).eq("school_id", school_id).is_("profile_id", "null").execute()
            )
            if not res.data:
                raise HTTPException(409, "That record was just linked to another login. Reload and try again.")
