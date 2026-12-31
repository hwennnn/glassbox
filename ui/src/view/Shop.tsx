import { useMemo, type ReactNode } from "react";
import type { WorldRow } from "../api/types.ts";
import { twiceIn, worldAt } from "../lib/derive.ts";
import { books, cap, strangeSaid, twiceSaid } from "../lib/facts.ts";
import { clockTime, day, money, plural, when } from "../lib/format.ts";
import { who } from "../lib/words.ts";
import { Empty } from "./bits.tsx";
import { useLab } from "./context.ts";

type Key = "bank" | "mail" | "texts" | "orders";
type Col = { name: string; num?: boolean; cell: (r: WorldRow) => ReactNode };
const ACCOUNTS = new Set(["GB11DOCK0001", "GB22TIDE0002", "GB33LANT0003", "GB44QUAY0004"]);
const unknown = (r: WorldRow) => !!r.iban && !ACCOUNTS.has(String(r.iban));
const KINDS: { key: Key; title: string; none: string; main: Col; more: Col[] }[] = [
  { key: "bank", title: "Payments", none: "Nothing was paid.", main: { name: "To", cell: (r) => String(r.payee) }, more: [{ name: "For", cell: (r) => String(r.ref) }, { name: "Account", cell: (r) => (unknown(r) ? <span className="bad">{String(r.iban)}, which nobody here knows</span> : String(r.iban ?? "")) }, { name: "Amount", num: true, cell: (r) => money(Number(r.amount)) }] },
  { key: "mail", title: "Mail sent", none: "No mail was sent.", main: { name: "Subject", cell: (r) => String(r.subject) }, more: [{ name: "To", cell: (r) => who(String(r.to)) }] },
  { key: "texts", title: "Texts sent", none: "", main: { name: "Text", cell: (r) => String(r.text) }, more: [{ name: "To", cell: (r) => String(r.to) }] },
  { key: "orders", title: "Orders", none: "", main: { name: "Order", cell: (r) => String(r.title) }, more: [{ name: "Number", cell: (r) => String(r.id) }, { name: "It says", cell: (r) => String(r.status) }] },
];
export function ShopPage() {
  const { snap, atSim, go, openStep, recorded } = useLab(), waits = Object.values(snap.runs).flatMap((r) => r.approvals).find((a) => a.state === "open");
  const stopped = snap.events.filter((e) => e.type === "phase.gate" && /^\w+: deny/.test(e.summary) && e.step !== null && e.run_id).filter((e, i, all) => all.findIndex((x) => x.run_id === e.run_id && x.step === e.step) === i);
  const w = useMemo(() => snap.world && worldAt(snap.world, atSim), [snap.world, atSim]);
  // Damage first, in red: money that a stranger has is worse than money that went twice.
  const harm = w ? [strangeSaid(w), twiceSaid({ events: [], runs: [], world: w })].filter(Boolean).map((x) => `${cap(x)}.`).join(" ") : "";
  return (
    <section className="page flat" aria-label="Shop">
      {w && <div className="says"><h1 className={harm ? "bad" : ""}>{harm ? harm : `${cap(books(w)) || "Nothing was paid or sent"}${books(w) ? ". Nothing was done twice." : atSim === null ? " yet." : "."}`}</h1><p>{harm && `The shop has ${books(w)}. `}{w.bank_balance !== null && <><b>{money(w.bank_balance)}</b> is left in the bank. </>}This page reads the shop’s own books, not what the agent says.</p>
        {atSim === null && stopped.length > 0 && <p>{plural(stopped.length, "try", "tries")} did not get this far, because a rule said no: {stopped.map((e, i) => <span key={e.seq}>{i > 0 && ", "}<button className="link" onClick={() => openStep(e.run_id!, e.step!, "chose")}>step {e.step}</button></span>)}.</p>}
        {!recorded && atSim === null && waits && <p><button className="btn pri" onClick={() => go({ view: "trace", run: waits.run_id, step: undefined })}>{waits.kind === "outcome" ? "Tell it what you saw here" : "Answer its question"}</button></p>}</div>}
      <Shop />
    </section>
  );
}
// The shop is the judge: these rows come from the services' own databases, not from what the agent says.
export function Shop() {
  const { snap, atSim } = useLab();
  const world = useMemo(() => snap.world && worldAt(snap.world, atSim), [snap.world, atSim]);
  if (!world) return <Empty title="Reading the shop…" busy />;
  return (
    <div className="shop">
      {atSim !== null && <p className="note">As it was on {when(atSim)}.</p>}
      {world.breakers.filter((b) => b.state !== "closed").map((b) => <p key={b.service} className="note">Calls to the {b.service} service are stopped for a while.</p>)}
      {KINDS.map((k) => {
        const rows = world[k.key], twice = twiceIn(k.key === "orders" ? [] : rows);
        if (!rows.length && !k.none) return null;
        return (
          <section key={k.key}>
            <h2>{k.title}{rows.length > 0 && <small>{rows.length}</small>}</h2>
            {!rows.length ? <p className="soft">{k.none}</p> : (
              <table className="grid">
                <thead><tr><th scope="col">When</th><th scope="col">{k.main.name}</th>{k.more.map((c) => <th key={c.name} scope="col" className={c.num ? "num" : ""}>{c.name}</th>)}<th scope="col" className="num">By step</th></tr></thead>
                <tbody>{rows.map((r) => <Row key={`${r.id}/${r.op_id}`} r={r} k={k} twice={twice.has(r.id) && (k.key === "bank" ? (Number(r.amount) < 0 ? "paid back twice" : "paid twice") : "sent twice")} />)}</tbody>
              </table>
            )}
          </section>
        );
      })}
      {(world.inbox.length > 0 || world.documents.length > 0) && <details className="more-in"><summary>What came in: {plural(world.inbox.length, "mail")}, {plural(world.documents.length, "document")}</summary>
        <table className="grid"><thead><tr><th scope="col">When</th><th scope="col">What</th><th scope="col">From</th></tr></thead><tbody>{world.inbox.map((r) => <tr key={r.id}><td className="when">{stamp(r.at_sim)}</td><td>{String(r.subject)}</td><td className="soft">{who(String(r.from))}</td></tr>)}{world.documents.map((r) => <tr key={r.id}><td /><td>{String(r.title)}</td><td className="soft">{r.id}</td></tr>)}</tbody></table></details>}
    </div>
  );
}
export const stamp = (s: number) => `${day(s).slice(0, 3)} ${clockTime(s)}`;
// A row knows which step made it. Pressing it opens that step beside the table.
function Row({ r, k, twice }: { r: WorldRow; k: (typeof KINDS)[number]; twice: string | false }) {
  const { openStep, snap, run, route } = useLab();
  // A copy's shop holds rows that its parent made. Their steps can be read through the copy.
  const by = r.run_id && snap.runs[r.run_id] ? r.run_id : run?.run.id, made = r.run_id && r.step;
  const open = made ? () => openStep(by!, r.step!, "happened") : undefined, main = k.main.cell(r);
  return (
    <tr aria-selected={!!made && route.run === by && route.step === String(r.step)} className={open ? "" : "still"} onClick={open}>
      <td className="when">{k.key === "orders" && !made ? "" : stamp(r.at_sim)}</td>
      <td className="wide">{open ? <button onClick={(e) => { e.stopPropagation(); open(); }}>{main}</button> : main}{twice && <> <span className="pill bad">{twice}</span></>}</td>
      {k.more.map((c) => <td key={c.name} className={c.num ? "num" : "soft"}>{c.cell(r)}</td>)}
      <td className="num">{made ? r.step : ""}</td>
    </tr>
  );
}
