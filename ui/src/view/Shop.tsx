import { useMemo } from "react";
import type { WorldRow } from "../api/types.ts";
import { twiceIn, worldAt } from "../lib/derive.ts";
import { hour, money, plural, when } from "../lib/format.ts";
import { who } from "../lib/words.ts";
import { Empty } from "./bits.tsx";
import { useLab } from "./context.ts";

type Key = "bank" | "mail" | "texts" | "orders";
const ACCOUNTS = new Set(["GB11DOCK0001", "GB22TIDE0002", "GB33LANT0003", "GB44QUAY0004"]);
const KINDS: { key: Key; title: string; none: string; text: (r: WorldRow) => string; small: (r: WorldRow) => string; side: (r: WorldRow) => string }[] = [
  { key: "bank", title: "Payments", none: "Nothing was paid.", text: (r) => String(r.payee), small: (r) => (r.iban && !ACCOUNTS.has(String(r.iban)) ? `${r.ref}, to account ${r.iban}. Nobody here knows it.` : String(r.ref)), side: (r) => money(Number(r.amount)) },
  { key: "mail", title: "Mail sent", none: "No mail was sent.", text: (r) => String(r.subject), small: (r) => `to ${who(String(r.to))}`, side: () => "" },
  { key: "texts", title: "Texts sent", none: "No text was sent.", text: (r) => String(r.text), small: (r) => `to ${r.to}`, side: () => "" },
  { key: "orders", title: "Orders", none: "", text: (r) => String(r.title), small: (r) => String(r.id), side: (r) => String(r.status) },
];
export const ShopPage = () => <section className="page" aria-label="Shop"><h1>Shop</h1><p className="lead-in">These rows come from the services’ own books, not from what the agent says.</p><Shop /></section>;
// The shop is the judge: these rows come from the services' own databases, not from what the agent says.
export function Shop() {
  const { snap, atSim } = useLab();
  const world = useMemo(() => snap.world && worldAt(snap.world, atSim), [snap.world, atSim]);
  if (!world) return <Empty title="Reading the shop…" busy />;
  return (
    <div className="shop">
      {atSim !== null && <p className="note">As it was on {when(atSim)}.</p>}
      {KINDS.map((k) => {
        const rows = world[k.key], twice = twiceIn(k.key, rows);
        if (!rows.length && !k.none) return null;
        return (
          <section key={k.key}>
            <h2>{k.title}{k.key === "bank" && world.bank_balance !== null && <span>{money(world.bank_balance)} left</span>}</h2>
            {!rows.length && <p className="soft">{k.none}</p>}
            <ul>{rows.map((r) => <Row key={`${r.id}/${r.op_id}`} r={r} text={k.text(r)} small={k.small(r)} side={k.side(r)} twice={twice.has(r.id) && (k.key === "bank" ? "paid twice" : "sent twice")} odd={k.key === "bank" && !!r.iban && !ACCOUNTS.has(String(r.iban))} />)}</ul>
          </section>
        );
      })}
      {world.breakers.filter((b) => b.state !== "closed").map((b) => <p key={b.service} className="note">Calls to the {b.service} service are stopped for a while.</p>)}
      {(world.inbox.length > 0 || world.documents.length > 0) && <details className="more-in"><summary>{plural(world.inbox.length, "mail")} came in, {plural(world.documents.length, "document")}</summary><ul>{world.inbox.map((r) => <li key={r.id}><div><span className="t">{String(r.subject)}<small>from {who(String(r.from))}, {hour(r.at_sim)}</small></span></div></li>)}{world.documents.map((r) => <li key={r.id}><div><span className="t">{String(r.title)}<small>{r.id}</small></span></div></li>)}</ul></details>}
    </div>
  );
}
function Row({ r, text, small, side, twice, odd }: { r: WorldRow; text: string; small: string; side: string; twice: string | false; odd: boolean }) {
  const { openStep, snap, run } = useLab();
  // A fork's shop holds rows that its parent made. Their steps can be read through the fork.
  const by = r.run_id && snap.runs[r.run_id] ? r.run_id : run?.run.id, made = r.run_id && r.step;
  const inside = <><span className="t">{text}<small>{small}</small></span><span className="side-cell">{side}{twice && <span className="pill bad">{twice}</span>}{made && <small>step {r.step}</small>}</span></>;
  return <li className={twice || odd ? "bad-row" : ""}>{made ? <button onClick={() => openStep(by!, r.step!, "happened")}>{inside}</button> : <div>{inside}</div>}</li>;
}
