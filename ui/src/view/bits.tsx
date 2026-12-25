import { useEffect, useRef, useState, type ReactNode } from "react";
import { useBlob } from "../lib/hooks.ts";
import type { Icon as Name } from "../lib/words.ts";

export function Empty({ title, children, action, busy }: { title: string; children?: ReactNode; action?: ReactNode; busy?: boolean }) {
  return <div className="empty" role={busy ? "status" : undefined}><b>{title}</b>{children && <p>{children}</p>}{action}</div>;
}
export function Failed({ what, error, retry }: { what: string; error: string; retry?: () => void }) {
  return <Empty title={`${what} could not be read.`} action={retry && <button className="btn line" onClick={retry}>Try again</button>}>{error}</Empty>;
}
export const Id = ({ children }: { children: ReactNode }) => <span className="mono">{children}</span>;
export function BlobText({ sha }: { sha: string }) {
  const b = useBlob(sha);
  if (b.data === null) return <p className="soft">{b.error ?? "Reading…"}</p>;
  return <pre tabIndex={0}>{b.data || "(empty)"}</pre>;
}

// Small line drawings, one for each kind of step or event. The words beside them say the same.
const PATHS: Record<Name, string> = {
  mail: "M2 3h10v8H2zM2 4l5 4 5-4", doc: "M3 1.5h5l3 3v8H3z", pay: "", ask: "", look: "M6 2.500a3.500 3.500 0 1 0 .01 0M8.700 8.700L12 12", note: "M2.500 11.500l1-3 6-6 2 2-6 6z", text: "M2 3h10v6.500H7L4.500 12V9.500H2z",
  sleep: "M8.500 2a5 5 0 1 0 3.500 7.500A4.500 4.500 0 0 1 8.500 2z", done: "M2.500 7.500l3 3 6-7", search: "M6 2.500a3.500 3.500 0 1 0 .01 0M8.700 8.700L12 12", order: "M2 4.500l5-2.500 5 2.500v5L7 12l-5-2.500zM2 4.500l5 2.500 5-2.500M7 7v5", squeeze: "M2 2l3.500 3.500M12 2L8.500 5.500M2 12l3.500-3.500M12 12L8.500 8.500",
  x: "M3.500 3.500l7 7M10.500 3.500l-7 7", over: "M11.500 7a4.500 4.500 0 1 1-1.500-3.300M11 1.500v2.700H8.300", ice: "M5 3v8M9 3v8", stop: "M3.500 3.500h7v7h-7z", warn: "M7 2.500v6M7 11v.6", chat: "M2 3h10v6.500H7L4.500 12V9.500H2z", work: "M2 5h10v6.500H2zM5 5V3h4v2", memory: "M3 2h8v10l-4-2.500L3 12z",
  clock: "M7 2a5 5 0 1 0 .01 0M7 4.500V7l2 1.500", file: "M3 1.500h5l3 3v8H3zM5 7h4M5 9.500h4", no: "M7 2a5 5 0 1 0 .01 0M3.700 3.700l6.600 6.600", key: "M4.500 5a2.500 2.500 0 1 0 .01 0M7 7.500h5v2", money: "",
};
const LETTER: Partial<Record<Name, string>> = { pay: "£", ask: "?", money: "$" };
export const Icon = ({ name }: { name: Name }) => (LETTER[name] ? <span className="letter" aria-hidden="true">{LETTER[name]}</span> : <svg aria-hidden="true" width="14" height="14" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round"><path d={PATHS[name]} /></svg>);

export const Chevron = () => <svg width="8" height="8" fill="none" stroke="currentColor" strokeWidth="1.5" aria-hidden="true"><path d="M2.500 1l3 3-3 3" /></svg>;
// A button that opens a small panel under it. Closes on Escape, on a click elsewhere, and when focus leaves.
export function Menu({ label, name, children, className = "btn line", right, tip }: { label: ReactNode; name?: string; children: (close: () => void) => ReactNode; className?: string; right?: boolean; tip?: string }) {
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
      <button ref={button} aria-expanded={open} aria-label={name} data-tip={tip} className={className} onClick={() => set(!open)}>{label}</button>
      {open && <div className={right ? "menu-panel right-side" : "menu-panel"}>{children(() => set(false))}</div>}
    </div>
  );
}
// The line between two panes. Drag it, or move it with the arrow keys.
export function Divider({ name, at, set, sign }: { name: string; at: number; set: (v: number) => void; sign: 1 | -1 }) {
  const from = useRef<{ x: number; at: number } | null>(null);
  return <div className="divider" role="separator" aria-orientation="vertical" aria-label={name} aria-valuenow={at} tabIndex={0}
    onPointerDown={(e) => { from.current = { x: e.clientX, at }; e.currentTarget.setPointerCapture(e.pointerId); }}
    onPointerMove={(e) => { if (from.current) set(from.current.at + sign * (e.clientX - from.current.x)); }}
    onPointerUp={() => { from.current = null; }} onPointerCancel={() => { from.current = null; }}
    onKeyDown={(e) => { const d = e.key === "ArrowRight" ? 1 : e.key === "ArrowLeft" ? -1 : 0; if (d) { e.preventDefault(); set(at + sign * d * 24); } }} />;
}
export const Choice = ({ title, children, onClick, disabled }: { title: ReactNode; children?: ReactNode; onClick: () => void; disabled?: boolean }) => <button className="choice" disabled={disabled} onClick={onClick}><b>{title}</b>{children && <span>{children}</span>}</button>;
export const Switch = ({ on, set, children, tip }: { on: boolean; set: (v: boolean) => void; children: ReactNode; tip?: string }) => <button className="switch" role="switch" aria-checked={on} data-tip={tip} onClick={() => set(!on)}><i aria-hidden="true" />{children}</button>;
export function Tabs<T extends string>({ tabs, now, set, label }: { tabs: [T, string, ReactNode?][]; now: T; set: (t: T) => void; label: string }) {
  return <div className="tabs" role="tablist" aria-label={label}>{tabs.map(([id, name, more]) => <button key={id} role="tab" aria-selected={now === id} data-tip={`tab-${id}`} onClick={() => set(id)}>{name}{more && <small> {more}</small>}</button>)}</div>;
}
// Something beside the main work: a lesson page, the raw events. Escape closes it.
export function Sheet({ title, close, children, back }: { title: ReactNode; close: () => void; children: ReactNode; back?: ReactNode }) {
  const box = useRef<HTMLElement>(null);
  const shut = useRef(close);
  shut.current = close;
  useEffect(() => {
    box.current?.focus();
    const esc = (e: KeyboardEvent) => { if (e.key === "Escape") { e.stopPropagation(); shut.current(); } };
    addEventListener("keydown", esc, true);
    return () => removeEventListener("keydown", esc, true);
  }, []);
  return <aside className="sheet" ref={box} tabIndex={-1} aria-label={typeof title === "string" ? title : "Side sheet"}><header>{back}<h2>{title}</h2><span className="grow" /><button className="btn line" onClick={close}>Close</button></header>{children}</aside>;
}
