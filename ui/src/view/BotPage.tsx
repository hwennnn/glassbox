import { useMemo } from "react";
import { useLab } from "./context.ts";
import { Files } from "./Files.tsx";
import { HomeFiles, Memory, useBot } from "./Home.tsx";
import { Shop } from "./Shop.tsx";
import { Work } from "./Work.tsx";
import { Empty } from "./bits.tsx";
import { num, plural } from "../lib/format.ts";

// What the agent keeps: its files on the disk, what the model holds of them, and its work.
export function BotPage() {
  const { snap, run, lesson } = useLab();
  const isBot = lesson?.view === "bot";
  const own = useMemo(() => (isBot ? (snap.runs[snap.session!.runs[0]?.id ?? ""] ?? null) : run), [isBot, snap.runs, snap.session, run]);
  const bot = useBot(isBot ? own : null), v = bot.data;
  if (!own) return null;
  if (!isBot) return <section className="page" aria-label="Bot"><h1>Its disk</h1><p className="lead-in">The bookkeeper has no home of its own. It keeps a ledger on a disk, and everything that counts in the journal.</p><Files run={own} /></section>;
  if (!v) return <Empty title={bot.error ? "This bot has no home yet." : "Reading its files…"} busy={!bot.error} />;
  const old = v.holds.filter((h) => h.state === "stale").length, busy = v.items.filter((i) => i.status !== "done" && i.status !== "cancelled").length, waits = v.mailbox.mail.filter((m) => m.state === "queued").length;
  return (
    <section className="page flat" aria-label="Bot">
      <div className="strip-bar"><p className="totals"><span><b>{v.name}</b></span><span className={old ? "t-old" : ""}>{old ? <><b>{num(old)}</b> {old === 1 ? "copy is" : "copies are"} old</> : "The model holds the newest files"}</span><span><b>{busy}</b> open {busy === 1 ? "item" : "items"}</span><span><b>{waits}</b> {waits === 1 ? "mail waits" : "mails wait"}</span></p><span className="grow" /><small>{v.context_gen > 1 ? `${plural(v.context_gen - 1, "time")} squeezed` : "Never squeezed"}</small></div>
      <HomeFiles v={v} bot={bot} />
      <Work bot={bot} />
      <Memory v={v} bot={bot} />
      <h2 className="line-over">In the shop</h2>
      <Shop />
    </section>
  );
}
