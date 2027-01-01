import { useEffect, useState } from "react";
import { Icon } from "../components/Icon";
import { api } from "../lib/api";
import { useMe } from "../lib/auth";
import "../styles/family.css";

type Notice = {
  id: string;
  type: string;
  title: string;
  body: string;
  created_at: string;
  read_at: string | null;
};
function Inbox() {
  const me = useMe();
  const [rows, setRows] = useState<Notice[]>([]);
  const [status, setStatus] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(true);
  const [filter, setFilter] = useState("all");
  const [unread, setUnread] = useState(false);
  const [more, setMore] = useState(false);
  const [version, refresh] = useState(0);
  useEffect(() => {
    const c = new AbortController();
    setBusy(true);
    setError("");
    api<Notice[]>("/api/notifications", { signal: c.signal })
      .then((data) => {
        if (!c.signal.aborted) {
          setRows(data);
          setMore(data.length === 100);
        }
      })
      .catch((e) => {
        if (!c.signal.aborted) setError(e.message);
      })
      .finally(() => {
        if (!c.signal.aborted) setBusy(false);
      });
    return () => c.abort();
  }, [version]);
  async function act(path: string) {
    setBusy(true);
    setError("");
    try {
      const result = await api<{ created?: number }>(
        "/api/notifications/" + path,
        { method: "POST" },
      );
      setStatus(
        result.created !== undefined
          ? result.created + " school alerts generated."
          : "Read status updated.",
      );
      refresh((n) => n + 1);
    } catch (e) {
      setError((e as Error).message);
      setBusy(false);
    }
  }
  async function older() {
    setBusy(true);
    setError("");
    try {
      const data = await api<Notice[]>(
        "/api/notifications?offset=" + rows.length,
      );
      setRows((prev) => [
        ...new Map([...prev, ...data].map((n) => [n.id, n])).values(),
      ]);
      setMore(data.length === 100);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  const visible = rows.filter(
    (n) => (!unread || !n.read_at) && (filter === "all" || n.type === filter),
  );
  return (
    <main className="page family">
      <div className="family-heading">
        <small>{me.school_name}</small>
        <h2>Notification inbox</h2>
        <p>
          {rows.filter((n) => !n.read_at).length} unread in the latest{" "}
          {rows.length} notifications
        </p>
      </div>
      <section className="family-inbox">
        <div className="family-tools">
          <select
            aria-label="Read status"
            value={unread ? "unread" : "all"}
            onChange={(e) => setUnread(e.target.value === "unread")}
          >
            <option value="all">All notifications</option>
            <option value="unread">Unread</option>
          </select>
          <select
            aria-label="Notification type"
            value={filter}
            onChange={(e) => setFilter(e.target.value)}
          >
            <option value="all">All types</option>
            {[...new Set(rows.map((n) => n.type))].sort().map((t) => (
              <option key={t} value={t}>
                {t.replaceAll("_", " ")}
              </option>
            ))}
          </select>
          <button
            className="chip"
            disabled={busy || !rows.some((n) => !n.read_at)}
            onClick={() => void act("read-all")}
          >
            Mark all as read
          </button>
          {me.role === "school_admin" && (
            <button
              className="chip"
              disabled={busy}
              onClick={() => void act("generate")}
            >
              Run school alert rules
            </button>
          )}
        </div>
        <p role="status">{busy ? "Updating inbox…" : status}</p>
        {error && (
          <p role="alert">
            {error}{" "}
            <button className="chip" onClick={() => refresh((n) => n + 1)}>
              Retry
            </button>
          </p>
        )}
        {!busy && !error && !visible.length && (
          <p>No notifications match this view.</p>
        )}
        {visible.map((n) => (
          <article key={n.id} data-unread={!n.read_at}>
            <small>
              {n.type.replaceAll("_", " ")} ·{" "}
              {new Date(n.created_at).toLocaleString()}
            </small>
            <h3>
              <Icon
                name={
                  n.type === "fee_due"
                    ? "wallet"
                    : n.type.startsWith("attendance")
                      ? "pulse"
                      : "bell"
                }
              />
              {n.title}
            </h3>
            <p>{n.body}</p>
            {!n.read_at && (
              <button
                className="chip"
                disabled={busy}
                onClick={() => void act(n.id + "/read")}
              >
                Mark as read
              </button>
            )}
          </article>
        ))}
        {more && (
          <button className="chip" disabled={busy} onClick={() => void older()}>
            Load older notifications
          </button>
        )}
      </section>
    </main>
  );
}
export default function Notifications() {
  const me = useMe();
  return <Inbox key={[me.school_id, me.role, me.id].join("/")} />;
}
