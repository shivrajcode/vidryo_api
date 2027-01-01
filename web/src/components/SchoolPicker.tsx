import { useEffect, useState, type KeyboardEvent } from "react";
import { findSchools } from "../lib/api";
import type { SchoolChoice } from "../lib/types";

// Type part of a school's name and choose it from the matches.
export function SchoolPicker({ id, value, onChange }: {
  id: string;
  value: SchoolChoice | null;
  onChange: (school: SchoolChoice | null) => void;
}) {
  const [text, setText] = useState("");
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(0);
  const [found, setFound] = useState<{ q: string; rows: SchoolChoice[]; failed?: boolean } | null>(null);
  const q = text.trim();
  const searching = !value && q.length >= 2;

  useEffect(() => {
    if (!searching) return;
    const c = new AbortController();
    const timer = setTimeout(() => {
      findSchools(q, c.signal)
        .then((rows) => { setFound({ q, rows }); setActive(0); })
        .catch(() => { if (!c.signal.aborted) setFound({ q, rows: [], failed: true }); });
    }, 200);
    return () => { clearTimeout(timer); c.abort(); };
  }, [q, searching]);

  const ready = found?.q === q;
  const rows = searching && ready ? found.rows : [];
  const choose = (school: SchoolChoice) => {
    onChange(school);
    setText(school.name);
    setOpen(false);
  };

  const onKeyDown = (e: KeyboardEvent) => {
    if (e.key === "Escape") setOpen(false);
    if (!rows.length) return;
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      setOpen(true);
      if (open) setActive((i) => (i + (e.key === "ArrowDown" ? 1 : rows.length - 1)) % rows.length);
    }
    if (e.key === "Enter" && open) {
      e.preventDefault();
      choose(rows[active]);
    }
  };

  const showList = open && searching;
  return (
    <div className="field">
      <label htmlFor={id}>School</label>
      <div className="field-box">
        <input id={id} type="text" role="combobox" aria-autocomplete="list" aria-expanded={showList && rows.length > 0}
          aria-controls={`${id}-list`} aria-activedescendant={showList && rows[active] ? `${id}-${active}` : undefined}
          required autoComplete="off" spellCheck={false} placeholder="Search your school by name"
          value={value ? value.name : text} onKeyDown={onKeyDown} onFocus={() => setOpen(true)} onBlur={() => setOpen(false)}
          onChange={(e) => { setText(e.target.value); setOpen(true); if (value) onChange(null); }} />
        {showList && (
          // mousedown would blur the input and close the list before the click lands
          <div className="school-list" onMouseDown={(e) => e.preventDefault()}>
            <ul id={`${id}-list`} role="listbox" aria-label="Schools">
              {rows.map((s, i) => (
                <li key={s.id} id={`${id}-${i}`} role="option" aria-selected={i === active}
                  onMouseEnter={() => setActive(i)} onClick={() => choose(s)}>
                  <span>{s.name}</span>
                  <small>{[s.code, s.address].filter(Boolean).join(" · ")}</small>
                </li>
              ))}
            </ul>
            {!rows.length && (
              <p role="status">{!ready ? "Searching…" : found.failed ? "Could not search right now. Try again." : "No school found. Check the spelling."}</p>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
