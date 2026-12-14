import { Ellipsis } from "lucide-react";
import { useEffect, useId, useRef, useState, type ReactNode } from "react";
import "./moreActions.css";

export function MoreActions({ label, children }: { label: string; children: ReactNode }) {
  const id = useId();
  const root = useRef<HTMLDivElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const [open, setOpen] = useState(false);
  useEffect(() => {
    if (!open) return;
    function outside(e: Event) {
      if (!root.current?.contains(e.target as Node)) setOpen(false);
    }
    document.addEventListener("pointerdown", outside);
    document.addEventListener("focusin", outside);
    return () => {
      document.removeEventListener("pointerdown", outside);
      document.removeEventListener("focusin", outside);
    };
  }, [open]);
  function close() {
    setOpen(false);
    trigger.current?.focus();
  }
  return <div className="more-actions" ref={root} onKeyDown={e => {
    if (open && e.key === "Escape") { e.stopPropagation(); close(); }
  }}>
    <button type="button" className="more-trigger" title={label} aria-label={label} ref={trigger}
      aria-expanded={open} aria-controls={open ? id : undefined} onClick={() => setOpen(!open)}>
      <Ellipsis aria-hidden="true" size={19}/>
    </button>
    {open && <div className="more-panel" id={id} role="group" aria-label={label}
      onClick={e => { if ((e.target as Element).closest("button")) close(); }}>{children}</div>}
  </div>;
}
