import { useEffect, useRef, type ReactNode } from "react";

// Panel that slides in from the right. A native dialog gives us the focus trap, Esc and focus return.
// form: start in the first field, and do not close on a stray click outside, which would lose typing.
export function Drawer({ open, title, subtitle, form, onClose, children }: {
  open: boolean;
  title: string;
  subtitle?: string;
  form?: boolean;
  onClose: () => void;
  children: ReactNode;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  const body = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const dialog = ref.current;
    if (!dialog) return;
    if (open && !dialog.open) {
      dialog.showModal();
      body.current?.scrollTo(0, 0);
      if (form) body.current?.querySelector<HTMLElement>("input, select, textarea")?.focus({ preventScroll: true });
    }
    if (!open && dialog.open) dialog.close();
  }, [open, form]);

  return (
    <dialog ref={ref} className="drawer" aria-labelledby="drawer-title" onClose={onClose}
      onMouseDown={(e) => { if (!form && e.target === e.currentTarget) onClose(); }}>
      <div className="drawer-inner">
        <header className="drawer-head">
          <div>
            <h3 id="drawer-title">{title}</h3>
            {subtitle && <p className="muted small">{subtitle}</p>}
          </div>
          <button type="button" className="btn-ghost small-btn" onClick={onClose}>Close</button>
        </header>
        <div className="drawer-body" ref={body}>{children}</div>
      </div>
    </dialog>
  );
}
