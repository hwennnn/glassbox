import { useMemo } from "react";
import { useLab } from "./context.ts";
import { Files } from "./Files.tsx";
import { HomeFiles, Memory, useBot } from "./Home.tsx";
import { Shop } from "./Shop.tsx";
import { Work } from "./Work.tsx";
import { Empty } from "./bits.tsx";
import { plural } from "../lib/format.ts";

// What the agent keeps: its files on the disk, what the model holds of them, and its work.
export function BotPage() {
  const { snap, run, lesson } = useLab();
  const isBot = lesson?.view === "bot";
  const own = useMemo(() => (isBot ? (snap.runs[snap.session!.runs[0]?.id ?? ""] ?? null) : run), [isBot, snap.runs, snap.session, run]);
  const bot = useBot(isBot ? own : null), v = bot.data;
  if (!own) return null;
  if (!isBot) return <section className="page" aria-label="Bot"><h1>Its disk</h1><p className="lead-in">The bookkeeper has no home of its own. It keeps a ledger on a disk, and everything that counts in the journal.</p><Files run={own} /></section>;
  if (!v) return <Empty title={bot.error ? "This bot has no home yet." : "Reading its files…"} busy={!bot.error} />;
  const untold = !v.holds.some((h) => h.state !== "unknown");
  const old = v.holds.filter((h) => h.state === "stale").length, busy = v.items.filter((i) => i.status !== "done" && i.status !== "cancelled").length, waits = v.mailbox.mail.filter((m) => m.state === "queued").length;
  return (
    <section className="page flat" aria-label="Bot">
      <div className="says"><h1 className={old ? "warn" : ""}>{old ? `${v.name} still works with ${old === 1 ? "an old copy of one file" : `old copies of ${old} files`}.` : untold ? `${v.name} was not told its files yet.` : `${v.name} knows the newest version of its files.`}</h1><p>{busy ? <><b>{plural(busy, "piece")}</b> of work {busy === 1 ? "is" : "are"} open</> : "No work is open"}, {waits ? <><b>{plural(waits, "mail")}</b> {waits === 1 ? "waits" : "wait"}</> : "no mail waits"}. {v.context_gen > 1 ? `Its memory was squeezed ${plural(v.context_gen - 1, "time")}.` : "Its memory was never squeezed."} {untold ? "It gets them with your first message." : "Change a file, and see how it finds out."}</p></div>
      <HomeFiles v={v} bot={bot} />
      <Work bot={bot} />
      <Memory v={v} bot={bot} />
      <h2 className="line-over">In the shop</h2>
      <Shop />
    </section>
  );
}
