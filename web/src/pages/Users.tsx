import { useMemo, useState, type FormEvent } from "react";
import { usePageTitle } from "../components/AppShell";
import { Drawer } from "../components/Drawer";
import { EmptyState, ErrorBanner, Notice, Skeleton } from "../components/ui";
import { api } from "../lib/api";
import { useMe } from "../lib/auth";
import { ROLE_LABELS, roleLabel } from "../lib/format";
import type { Role } from "../lib/types";
import { useApi } from "../lib/useApi";
import "../styles/users.css";

interface UserRow {
  id: string;
  full_name: string;
  role: Role;
  school_id: string | null;
  school_name: string | null;
  staff_id: string | null;
  student_ids: string[];
  linked_to: string[];
}
interface Options {
  staff: { id: string; full_name: string; designation: string; profile_id: string | null }[];
  students: { id: string; full_name: string; student_code: string; class_label: string; profile_id: string | null }[];
}
interface School { id: string; name: string }

const ROLES: Role[] = ["teacher", "parent", "student", "staff", "accountant", "school_admin"];
const MAX_SHOWN = 30;

// Role plus the school record behind it. Used for both adding and changing a person.
// The platform admin passes schools and can only appoint a school admin.
function AccessForm({ user, schoolId, schools, onDone, onCancel }: {
  user?: UserRow;
  schoolId: string;
  schools?: School[];
  onDone: (message: string) => void;
  onCancel: () => void;
}) {
  const [email, setEmail] = useState("");
  const [school, setSchool] = useState(schoolId);
  const [role, setRole] = useState<Role>(user?.role ?? (schools ? "school_admin" : "teacher"));
  const [staffId, setStaffId] = useState(user?.staff_id ?? "");
  const [studentIds, setStudentIds] = useState<string[]>(user?.student_ids ?? []);
  const [find, setFind] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const options = useApi<Options>(schools ? null : "/api/users/options");

  const isFamily = role === "parent" || role === "student";
  const students = useMemo(() => {
    const q = find.trim().toLowerCase();
    return (options.data?.students ?? []).filter((s) =>
      (role === "parent" || !s.profile_id || s.profile_id === user?.id) &&
      (studentIds.includes(s.id) || `${s.full_name} ${s.student_code} ${s.class_label}`.toLowerCase().includes(q)));
  }, [options.data, find, role, studentIds, user?.id]);
  const staff = (options.data?.staff ?? []).filter((s) => !s.profile_id || s.profile_id === user?.id);

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    if (isFamily && !studentIds.length) {
      setError(new Error(role === "parent" ? "Choose at least one child." : "Choose the student this login belongs to."));
      return;
    }
    setBusy(true);
    setError(null);
    const access = { role, staff_id: isFamily ? null : staffId || null, student_ids: isFamily ? studentIds : [] };
    try {
      if (user) await api(`/api/users/${user.id}`, { method: "PATCH", body: access });
      else await api("/api/users", { method: "POST", body: { ...access, email: email.trim(), school_id: school || null } });
      onDone(user ? `Saved access for ${user.full_name}.` : `${email.trim()} can now sign in as ${roleLabel(role)}.`);
    } catch (err) {
      setError(err);
      setBusy(false);
    }
  };

  return (
    <form className="user-form" onSubmit={submit}>
      <div className="form-grid">
        {!user && (
          <label htmlFor="user-email">Email they signed up with
            <input id="user-email" type="email" required value={email} onChange={(e) => setEmail(e.target.value)} />
          </label>
        )}
        {schools && (
          <label htmlFor="user-school">School
            <select id="user-school" required value={school}
              onChange={(e) => setSchool(e.target.value)}>
              <option value="">Choose a school</option>
              {schools.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
            </select>
          </label>
        )}
        {!schools && <label htmlFor="user-role">Role
          <select id="user-role" value={role} onChange={(e) => { setRole(e.target.value as Role); setStudentIds([]); }}>
            {ROLES.map((r) => <option key={r} value={r}>{ROLE_LABELS[r]}</option>)}
          </select>
        </label>}
        {!isFamily && !schools && (
          <label htmlFor="user-staff">Staff record
            <select id="user-staff" value={staffId} onChange={(e) => setStaffId(e.target.value)} disabled={!options.data}>
              <option value="">Not linked</option>
              {staff.map((s) => <option key={s.id} value={s.id}>{s.full_name} · {s.designation}</option>)}
            </select>
          </label>
        )}
      </div>
      {role === "teacher" && !staffId && <p className="muted small">Link a staff record so this teacher can see their classes.</p>}

      {isFamily && options.data && (
        <fieldset className="pick">
          <legend>{role === "parent" ? "Children" : "Student"}</legend>
          <input type="search" aria-label="Find a student" placeholder="Find by name, code or class"
            value={find} onChange={(e) => setFind(e.target.value)} />
          <div className="pick-list">
            {students.slice(0, MAX_SHOWN).map((s) => (
              <label key={s.id} className="pick-row">
                <input type={role === "parent" ? "checkbox" : "radio"} name="user-student" checked={studentIds.includes(s.id)}
                  onChange={(e) => setStudentIds((ids) => role === "student" ? [s.id]
                    : e.target.checked ? [...ids, s.id] : ids.filter((id) => id !== s.id))} />
                <span>{s.full_name}</span>
                <span className="muted small">{s.class_label} · {s.student_code}</span>
              </label>
            ))}
            {!students.length && <p className="muted small">No student matches.</p>}
          </div>
          {students.length > MAX_SHOWN && <p className="muted small">Showing {MAX_SHOWN} of {students.length}. Type to narrow it down.</p>}
        </fieldset>
      )}
      <ErrorBanner error={options.error} onRetry={options.reload} />
      <ErrorBanner error={error} />
      <div className="actions">
        <button type="submit" disabled={busy || (!schools && !options.data)}>{busy ? "Saving…" : user ? "Save access" : schools ? "Add school admin" : "Add person"}</button>
        <button type="button" className="btn-ghost" onClick={onCancel}>Cancel</button>
      </div>
    </form>
  );
}

export default function Users() {
  const me = useMe();
  const isSuper = me.role === "super_admin";
  usePageTitle(isSuper ? "School admins" : "Users");
  const [school, setSchool] = useState("");
  const [role, setRole] = useState("");
  const [find, setFind] = useState("");
  // key gives every opening a fresh form; the old one stays while the drawer slides out.
  const [form, setForm] = useState<{ user?: UserRow; key: number } | null>(null);
  const [adding, setAdding] = useState(false);
  const [message, setMessage] = useState("");

  const users = useApi<UserRow[]>(`/api/users${school ? `?school_id=${school}` : ""}`);
  const schools = useApi<School[]>(isSuper ? "/api/users/schools" : null);

  const open = (user?: UserRow) => {
    setMessage("");
    setForm((old) => ({ user, key: (old?.key ?? 0) + 1 }));
    setAdding(true);
  };
  const done = (text: string) => {
    setAdding(false);
    setMessage(text);
    void users.reload();
  };

  const q = find.trim().toLowerCase();
  const shown = (users.data ?? []).filter((u) =>
    (!role || u.role === role) && (!q || `${u.full_name} ${u.linked_to.join(" ")}`.toLowerCase().includes(q)));

  return (
    <div className="page">
      <section className="hero">
        <div>
          <h2>{isSuper ? "School admins" : "Users"}</h2>
          <p className="muted">{isSuper ? "Who runs each school. They add their own teachers, students and parents." : `Who can sign in at ${me.school_name}.`}</p>
        </div>
        <button disabled={isSuper && !schools.data} onClick={() => open()}>{isSuper ? "Add a school admin" : "Add a person"}</button>
      </section>

      <Notice>{message}</Notice>
      <Drawer form open={adding} onClose={() => setAdding(false)}
        title={form?.user ? `Change access for ${form.user.full_name}` : isSuper ? "Add a school admin" : "Add a person"}
        subtitle={form?.user ? undefined : "They must create an account and confirm their email first."}>
        {form && (
          <AccessForm key={form.key} user={form.user}
            schoolId={isSuper ? school : ""} schools={isSuper ? schools.data : undefined}
            onDone={done} onCancel={() => setAdding(false)} />
        )}
      </Drawer>
      <ErrorBanner error={schools.error} />

      <section className="panel">
        <div className="user-filters">
          <input type="search" aria-label="Find a person" placeholder="Find a person" value={find} onChange={(e) => setFind(e.target.value)} />
          {!isSuper && <select aria-label="Role" value={role} onChange={(e) => setRole(e.target.value)}>
            <option value="">All roles</option>
            {ROLES.map((r) => <option key={r} value={r}>{ROLE_LABELS[r]}</option>)}
          </select>}
          {isSuper && (
            <select aria-label="School" value={school} onChange={(e) => setSchool(e.target.value)}>
              <option value="">All schools</option>
              {schools.data?.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
            </select>
          )}
        </div>
        {users.error ? <div className="panel-body"><ErrorBanner error={users.error} onRetry={users.reload} /></div>
          : !users.data ? <div className="panel-body"><Skeleton className="line" /><Skeleton className="line" /><Skeleton className="line" /></div>
          : !shown.length ? <EmptyState title="No one found">Change the filters, or add a person.</EmptyState>
          : (
            <div className="table-wrap">
              <table className="users-table">
                <thead><tr><th>Name</th>{isSuper ? <th>School</th> : <><th>Role</th><th>Linked to</th><th><span className="sr-only">Action</span></th></>}</tr></thead>
                <tbody>
                  {shown.map((u) => (
                    <tr key={u.id}>
                      <td><strong>{u.full_name}</strong></td>
                      {isSuper ? <td>{u.school_name}</td> : <>
                      <td><span className={`role-pill role-${u.role}`}>{roleLabel(u.role)}</span></td>
                      <td>{u.linked_to.join(", ") || <span className="muted">Not linked</span>}</td>
                      <td className="users-action">
                        {u.id === me.id ? <span className="muted small">You</span>
                          : u.role !== "super_admin" && (
                            <button className="btn-ghost small-btn" onClick={() => open(u)} aria-label={`Change access for ${u.full_name}`}>Change</button>
                          )}
                      </td>
                      </>}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
      </section>
    </div>
  );
}
