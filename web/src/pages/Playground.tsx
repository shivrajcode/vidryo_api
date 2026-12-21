import { Fragment, useEffect, useRef, useState, type FormEvent, type KeyboardEvent } from "react";
import { usePageTitle } from "../components/AppShell";
import { Icon } from "../components/Icon";
import { api } from "../lib/api";
import { useMe } from "../lib/auth";
import { errorMessage, initials } from "../lib/format";
import { useApi } from "../lib/useApi";
import type { AiTool, RunResult } from "../lib/types";

const SUGGESTIONS = [
  "namaste",
  "Write one encouraging sentence for Aarav Shrestha who improved in Mathematics.",
  "Give three tips for parents to help children revise for exams.",
];

const ROUTE_LABEL: Record<string, string> = { ai: "AI", rule_based: "Rule (no AI cost)", no_ai: "No AI" };

type Msg =
  | { id: number; who: "user"; text: string }
  | { id: number; who: "bot"; text: string; result?: RunResult; error?: boolean };

// AI text is never trusted as HTML: render it as text, allowing **bold** only.
function BotText({ text }: { text: string }) {
  const parts = text.split(/\*\*(.+?)\*\*/g);
  return <>{parts.map((p, i) => (i % 2 ? <strong key={i}>{p}</strong> : <Fragment key={i}>{p}</Fragment>))}</>;
}

function Meta({ r }: { r: RunResult }) {
  const cost = Number(r.cost_usd);
  return (
    <div className="msg-meta">
      <span className={`badge route-${r.route}`}>{ROUTE_LABEL[r.route] ?? r.route}</span>
      {r.model && <span className="badge">{r.model.split("/").pop()}</span>}
      <span className="badge">{r.input_tokens} in · {r.output_tokens} out</span>
      <span className="badge">{cost ? "$" + cost.toFixed(6).replace(/0+$/, "") : "free"}</span>
      <span className="badge">{r.latency_ms} ms</span>
      {r.limit_warning && <span className="badge warn">near usage limit</span>}
    </div>
  );
}

let nextId = 1;

export default function Playground() {
  usePageTitle("AI playground");
  const me = useMe();
  const tools = useApi<AiTool[]>("/api/ai/tools");
  const [tool, setTool] = useState("ai_playground");
  const [messages, setMessages] = useState<Msg[]>([]);
  const [text, setText] = useState("");
  const [sending, setSending] = useState(false);
  const bodyRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLTextAreaElement>(null);

  useEffect(() => {
    if (tools.data?.length && !tools.data.some((t) => t.key === tool)) setTool(tools.data[0].key);
  }, [tools.data, tool]);

  useEffect(() => {
    bodyRef.current?.scrollTo({ top: bodyRef.current.scrollHeight, behavior: "smooth" });
  }, [messages, sending]);

  useEffect(() => {
    const el = inputRef.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = Math.min(el.scrollHeight, 180) + "px";
    el.style.overflowY = el.scrollHeight > 180 ? "auto" : "hidden";
  }, [text]);

  const send = async (raw: string) => {
    const prompt = raw.trim();
    if (!prompt || sending) return;
    setMessages((m) => [...m, { id: nextId++, who: "user", text: prompt }]);
    setText("");
    setSending(true);
    try {
      const r = await api<RunResult>("/api/ai/run", { method: "POST", body: { tool_key: tool, prompt } });
      setMessages((m) => [...m, { id: nextId++, who: "bot", text: r.text, result: r }]);
    } catch (err) {
      setMessages((m) => [...m, { id: nextId++, who: "bot", text: errorMessage(err), error: true }]);
    } finally {
      setSending(false);
      inputRef.current?.focus();
    }
  };

  const onSubmit = (e: FormEvent) => {
    e.preventDefault();
    void send(text);
  };
  const onKeyDown = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
      e.preventDefault();
      void send(text);
    }
  };

  const noTools = tools.data && !tools.data.length;

  return (
    <div className="page page-chat">
      <section className="chat">
        <header className="chat-head">
          <div className="chat-title">
            <span className="chat-avatar bot" aria-hidden="true">AI</span>
            <div>
              <strong>Vidyro AI gateway</strong>
              <span className="muted small">Permission → rules → limits → name masking → AI → log</span>
            </div>
          </div>
          <div className="chat-controls">
            <label className="inline small muted" htmlFor="tool">Tool</label>
            <select id="tool" value={tool} onChange={(e) => setTool(e.target.value)} disabled={!tools.data?.length}>
              {(tools.data ?? []).map((t) => <option key={t.key} value={t.key}>{t.name}</option>)}
            </select>
            <button type="button" className="btn-ghost" onClick={() => { setMessages([]); inputRef.current?.focus(); }}>Clear</button>
          </div>
        </header>

        <div className="chat-body" ref={bodyRef} aria-live="polite">
          {messages.length === 0 && (
            <div className="chat-empty">
              <span className="chat-avatar bot big" aria-hidden="true">AI</span>
              <h3>Try the AI gateway</h3>
              <p className="muted">
                Each message is answered on its own and logged with its route, tokens and cost.
                Student names are masked before anything reaches the AI.
              </p>
              <div className="suggestions">
                {SUGGESTIONS.map((s) => (
                  <button key={s} type="button" className="suggestion" onClick={() => send(s)} disabled={sending || !!noTools}>{s}</button>
                ))}
              </div>
            </div>
          )}
          {(tools.error || noTools) && (
            <div className="msg bot error">
              <span className="chat-avatar bot">AI</span>
              <div className="msg-col"><div className="bubble">{tools.error ? errorMessage(tools.error) : "Your role cannot use any AI tool."}</div></div>
            </div>
          )}
          {messages.map((m) => (
            <div key={m.id} className={`msg ${m.who} ${m.who === "bot" && m.error ? "error" : ""}`}>
              {m.who === "user"
                ? <span className="chat-avatar user">{initials(me.full_name)}</span>
                : <span className="chat-avatar bot">AI</span>}
              <div className="msg-col">
                <div className="bubble">{m.who === "bot" && !m.error ? <BotText text={m.text} /> : m.text}</div>
                {m.who === "bot" && m.result && <Meta r={m.result} />}
                {m.who === "bot" && m.error && <div className="msg-meta"><span className="badge danger">not answered</span></div>}
              </div>
            </div>
          ))}
          {sending && (
            <div className="msg bot typing">
              <span className="chat-avatar bot">AI</span>
              <div className="msg-col"><div className="bubble"><span /><span /><span /></div></div>
            </div>
          )}
        </div>

        <form className="composer" onSubmit={onSubmit}>
          <textarea ref={inputRef} rows={1} maxLength={8000} value={text} autoFocus
            onChange={(e) => setText(e.target.value)} onKeyDown={onKeyDown}
            placeholder="Type a message… (Enter to send, Shift+Enter for a new line)" />
          <button type="submit" className="send-btn" aria-label="Send" disabled={sending || !text.trim() || !!noTools}>
            <Icon name="send" />
          </button>
        </form>
      </section>
    </div>
  );
}
