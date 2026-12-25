import { useEffect, useRef, useState, type ReactNode } from "react";
import { useBlob } from "../lib/hooks.ts";
import { look } from "../lib/layers.ts";

export function Empty({ title, children, action, busy }: { title: string; children?: ReactNode; action?: ReactNode; busy?: boolean }) {
  return <div className="empty" role={busy ? "status" : undefined}><p className="empty-title">{title}</p>{children && <p>{children}</p>}{action}</div>;
}
export function Failed({ what, error, retry }: { what: string; error: string; retry?: () => void }) {
  return <Empty title={`${what} could not be read.`} action={retry && <button onClick={retry}>Try again</button>}>{error}</Empty>;
}
export const Swatch = ({ layer }: { layer: string }) => { const l = look(layer); return <span className={`swatch l-${l.key}`} title={l.name}>{l.code}</span>; };
export const Id = ({ children }: { children: ReactNode }) => <span className="mono">{children}</span>;

export function BlobText({ sha, wrap = true }: { sha: string; wrap?: boolean }) {
  const b = useBlob(sha);
  if (b.error) return <p className="dim">{b.error}</p>;
  if (b.data === null) return <p className="dim">Reading…</p>;
  return <pre className={wrap ? "wrap" : ""} tabIndex={0}>{b.data || "(empty)"}</pre>;
}
export function Section({ title, count, aside, children, id }: { title: string; count?: ReactNode; aside?: ReactNode; children: ReactNode; id?: string }) {
  return (
    <section className="sec" id={id}>
      <header><h3>{title}</h3>{count !== undefined && <span className="count">{count}</span>}<span className="grow" />{aside}</header>
      {children}
    </section>
  );
}

// A button that opens a small panel under it. Closes on Escape, on a click elsewhere, and when focus leaves.
export function Menu({ label, children, mark, title }: { label: ReactNode; children: (close: () => void) => ReactNode; mark?: boolean; title?: string }) {
  const [open, set] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  const button = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    if (!open) return;
    const out = (e: MouseEvent) => { if (!box.current?.contains(e.target as Node)) set(false); };
    const esc = (e: KeyboardEvent) => { if (e.key === "Escape") { e.stopPropagation(); set(false); button.current?.focus(); } };
    addEventListener("mousedown", out);
    addEventListener("keydown", esc, true);
    return () => { removeEventListener("mousedown", out); removeEventListener("keydown", esc, true); };
  }, [open]);
  return (
    <div className="menu" ref={box} onBlur={(e) => { if (e.relatedTarget && !box.current?.contains(e.relatedTarget as Node)) set(false); }}>
      <button ref={button} aria-expanded={open} data-say={title} className={mark ? "marked" : ""} onClick={() => set(!open)}>{label} <span aria-hidden="true" className="caret">▾</span></button>
      {open && <div className="menu-panel">{children(() => set(false))}</div>}
    </div>
  );
}

export function Divider({ value, min, max, onChange }: { value: number; min: number; max: number; onChange: (v: number) => void }) {
  const clamp = (v: number) => Math.round(Math.min(max, Math.max(min, v)));
  return (
    <div
      className="divider" role="separator" aria-orientation="vertical" aria-label="Width of the left side" aria-valuenow={value} aria-valuemin={min} aria-valuemax={max} tabIndex={0}
      onKeyDown={(e) => { if (e.key === "ArrowLeft") onChange(clamp(value - 20)); if (e.key === "ArrowRight") onChange(clamp(value + 20)); }}
      onPointerDown={(e) => e.currentTarget.setPointerCapture(e.pointerId)}
      onPointerMove={(e) => { if (e.currentTarget.hasPointerCapture(e.pointerId)) onChange(clamp(e.clientX)); }}
    />
  );
}
