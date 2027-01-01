import { useEffect, useState } from "react";
import { usePageTitle } from "../components/AppShell";
import { Drawer } from "../components/Drawer";
import { api } from "../lib/api";
import { useMe } from "../lib/auth";

type Draft = {
  id: string;
  title: string;
  body: string;
  status: string;
  audience: string;
  language: string;
  class_id: string | null;
  expires_at: string | null;
};
const STATUS: Record<string, string> = {
  draft: "Draft, not sent yet",
  review: "Waiting for school admin approval",
  approved: "Approved, not published yet",
  published: "Published",
  rejected: "Rejected",
};
const BUTTON: Record<string, string> = { submit: "Send for approval", approve: "Approve", publish: "Publish" };
function doneMessage(action: string, notified?: number | null) {
  if (action.endsWith("/submit")) return "Sent for approval. Students and parents will see it after a school admin publishes it.";
  if (action.endsWith("/approve")) return "Approved. Press Publish to send it.";
  if (action.endsWith("/reject")) return "Notice rejected.";
  return notified == null
    ? "Published in the notice center, but the inbox notifications could not be sent."
    : `Published. ${notified} ${notified === 1 ? "person" : "people"} notified.`;
}
export default function NoticeEditor() {
  usePageTitle("Assistant & notices");
  const me = useMe();
  const [loading, setLoading] = useState(true);
  const [rows, setRows] = useState<Draft[]>([]);
  const [title, setTitle] = useState("");
  const [body, setBody] = useState("");
  const [classes, setClasses] = useState<
    { id: string; name: string; section: string; academic_year: string }[]
  >([]);
  const [classesLoaded, setClassesLoaded] = useState(false);
  const [classId, setClassId] = useState("");
  const [expiry, setExpiry] = useState("");
  const [audience, setAudience] = useState("all");
  const [editing, setEditing] = useState<string | null>(null);
  const [language, setLanguage] = useState("auto");
  function selectDraft(draft?: Draft) {
    setEditing(draft?.id ?? null);
    setTitle(draft?.title ?? "");
    setBody(draft?.body ?? "");
    setClassId(draft?.class_id ?? "");
    setAudience(draft?.audience ?? "all");
    setLanguage(draft?.language ?? "auto");
    const date = draft?.expires_at ? new Date(draft.expires_at) : null;
    setExpiry(date ? new Date(date.getTime() - date.getTimezoneOffset() * 60000).toISOString().slice(0, 16) : "");
  }
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [writing, setWriting] = useState(false);
  function write(draft?: Draft) {
    // A half-written new notice is kept if the drawer was closed by mistake.
    if (draft || editing) selectDraft(draft);
    setMessage("");
    setError("");
    setWriting(true);
  }
  const path = "/api/assistant/notices";
  async function load() {
    setRows(await api<Draft[]>(path));
  }
  useEffect(() => {
    load().catch((e) => setError(e.message)).finally(() => setLoading(false));
  }, []);
  useEffect(() => {
    const c = new AbortController();
    api<typeof classes>(path + "/classes", { signal: c.signal })
      .then((v) => {
        if (!c.signal.aborted) {
          setClasses(v);
          setClassesLoaded(true);
        }
      })
      .catch((e) => {
        if (!c.signal.aborted) setError(e.message);
      });
    return () => c.abort();
  }, []);
  async function act(action: string, method = "POST") {
    setBusy(true);
    setError("");
    setMessage("");
    try {
      const data = await api<{ body: string; status?: string; notified?: number | null }>(path + action, {
        method,
        body: action === "/wording" || !action || method === "PUT" ? {
          language,
          title,
          body,
          audience,
          class_id: classId || undefined,
          expires_at: expiry ? new Date(expiry).toISOString() : undefined,
        } : undefined,
      });
      if (action === "/wording") {
        setBody(data.body);
        setMessage(data.status ?? "Review your draft.");
      } else {
        if (!action || method === "PUT" || (editing && action.startsWith("/" + editing))) selectDraft();
        if (!action || method === "PUT") setWriting(false);
        setMessage(method === "DELETE" ? "Draft deleted." : !action || method === "PUT" ? "Draft saved. Press Send for approval when it is ready." : doneMessage(action, data.notified));
        await load();
      }
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <div className="page family family-editor">
      <div className="family-heading notice-heading">
        <div>
          <small>{me.school_name}</small>
          <h2>School notices</h2>
          <p>{me.role === "school_admin" ? "Approve and publish notices from teachers, or write your own." : "Write a notice and send it for approval. Students and parents get it once a school admin publishes it."}</p>
        </div>
        <button className="btn" onClick={() => write()}>Write a notice</button>
      </div>
      <Drawer form open={writing} onClose={() => setWriting(false)} title={editing ? "Edit notice" : "Write a notice"}
        subtitle={me.role === "teacher" ? "A school admin approves it before students and parents see it." : undefined}>
        <form
          onSubmit={(e) => {
            e.preventDefault();
            void act(editing ? "/" + editing : "", editing ? "PUT" : "POST");
          }}
        >
          <p>
            <label>
              Title{" "}
              <input
                required
                maxLength={200}
                value={title}
                onChange={(e) => setTitle(e.target.value)}
              />
            </label>
          </p>
          <p><label>Language{" "}
            <select value={language} onChange={(e) => setLanguage(e.target.value)}>
              <option value="auto">Detect from message</option>
              <option value="en">English</option><option value="ne">नेपाली</option>
              <option value="roman">Roman Nepali</option>
            </select>
          </label></p>
          <p>
            <label>
              Audience{" "}
              <select
                value={audience}
                onChange={(e) => setAudience(e.target.value)}
              >
                {["all", "parents", "students"].map((a) => (
                  <option key={a}>{a}</option>
                ))}
              </select>
            </label>
          </p>
          <p>
            <label>
              Class{" "}
              <select
                required={me.role === "teacher"}
                value={classId}
                onChange={(e) => setClassId(e.target.value)}
              >
                <option value="">{me.role === "teacher" ? "Choose a class" : "Whole school"}</option>
                {classes.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.name} · {c.section} · {c.academic_year}
                  </option>
                ))}
              </select>
            </label>
          </p>
          <p>
            <label>
              Expires (optional, local time){" "}
              <input
                type="datetime-local"
                value={expiry}
                onChange={(e) => setExpiry(e.target.value)}
              />
            </label>
          </p>
          <p>
            <label>
              Message{" "}
              <textarea
                required
                maxLength={3000}
                value={body}
                onChange={(e) => setBody(e.target.value)}
              />
            </label>
          </p>
          {classesLoaded && me.role === "teacher" && !classes.length &&
            <p>You are not the class teacher of any class yet, so you cannot send notices. Ask your school admin to assign one.</p>}
          {body && (
            <details>
              <summary>Preview notice</summary>
              <h3>{title}</h3>
              <p>{body}</p>
              <small>Audience · {audience}</small>
            </details>
          )}
          <button className="btn" disabled={busy}>
            {busy ? "Working…" : editing ? "Save changes" : "Save draft"}
          </button>{" "}
          <button
            type="button"
            className="btn btn-secondary"
            disabled={busy || !title || !body}
            onClick={() => void act("/wording")}
          >
            Suggest wording
          </button>
        </form>
        <p role="status">{writing && message}</p>
        {writing && error && <p role="alert">{error}</p>}
      </Drawer>
      <section className="panel">
        <div className="panel-body">
          <p role="status">{loading ? "Loading notices…" : !writing && message}</p>
          {!writing && error && <p role="alert">{error}</p>}
          {!loading && !rows.length && !error && <p>No notices yet. Press Write a notice to start.</p>}
          {rows.map((r) => {
            const target = classes.find(c => c.id === r.class_id);
            const next =
              r.status === "draft"
                ? me.role === "teacher" && !r.class_id ? undefined : "submit"
                : me.role === "school_admin"
                  ? (
                      { review: "approve", approved: "publish" } as Record<
                        string,
                        string
                      >
                    )[r.status]
                  : undefined;
            return (
              <article key={r.id}>
                <h3>{r.title}</h3>
                <p>{r.body}</p>
                <p>
                  {r.audience} · {target ? target.name+" / "+target.section : r.class_id ? "Selected class" : r.status === "draft" && me.role === "teacher" ? "Press Edit to choose a class" : "Whole school"} · <strong>{STATUS[r.status] ?? r.status}</strong>
                  {r.expires_at && " · Expires "+new Date(r.expires_at).toLocaleString()}
                </p>
                {r.status === "draft" && <>
                  <button className="chip" disabled={busy} onClick={() => write(r)}>Edit</button>
                  <button className="chip" disabled={busy} onClick={() => {
                    if (window.confirm("Delete this draft?")) void act("/" + r.id, "DELETE");
                  }}>Delete</button>
                </>}
                {me.role === "school_admin" && r.status === "review" &&
                  <button className="chip" disabled={busy} onClick={() => {
                    if (window.confirm("Reject this notice?")) void act("/" + r.id + "/reject");
                  }}>Reject</button>}
                {next && (
                  <button
                    className="btn"
                    disabled={busy}
                    onClick={() => void act("/" + r.id + "/" + next)}
                  >
                    {BUTTON[next]}
                  </button>
                )}
              </article>
            );
          })}
        </div>
      </section>
    </div>
  );
}
