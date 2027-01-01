import { useEffect, useState } from "react";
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
export default function NoticeEditor() {
  const me = useMe();
  const [loading, setLoading] = useState(true);
  const [rows, setRows] = useState<Draft[]>([]);
  const [title, setTitle] = useState("");
  const [body, setBody] = useState("");
  const [classes, setClasses] = useState<
    { id: string; name: string; section: string; academic_year: string }[]
  >([]);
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
        if (!c.signal.aborted) setClasses(v);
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
      const data = await api<{ body: string; status?: string }>(path + action, {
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
        setMessage(method === "DELETE" ? "Draft deleted." : !action || method === "PUT" ? "Draft saved." : "Notice status updated.");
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
      <div className="family-heading">
        <small>{me.school_name}</small>
        <h2>School notices</h2>
        <p>Prepare a draft for school review.</p>
      </div>
      <section className="panel">
        <div className="panel-body">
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
                  value={classId}
                  onChange={(e) => setClassId(e.target.value)}
                >
                  <option value="">Whole school</option>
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
            {editing && <button type="button" className="chip" disabled={busy} onClick={() => selectDraft()}>Cancel edit</button>}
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
          <p role="status">{loading ? "Loading notices…" : message}</p>
          {error && <p role="alert">{error}</p>}
          {rows.map((r) => {
            const target = classes.find(c => c.id === r.class_id);
            const next =
              r.status === "draft"
                ? "submit"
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
                  {r.audience} · {target ? target.name+" / "+target.section : r.class_id ? "Selected class" : "Whole school"} · {r.status}
                  {r.expires_at && " · Expires "+new Date(r.expires_at).toLocaleString()}
                </p>
                {r.status === "draft" && <>
                  <button className="chip" disabled={busy} onClick={() => selectDraft(r)}>Edit</button>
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
                    {next}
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
