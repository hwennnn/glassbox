import { useMemo } from "react";
import type { RunDetail } from "../api/types.ts";
import { hour, when } from "../lib/format.ts";
import { Tabs } from "./bits.tsx";
import { useLab } from "./context.ts";
import { Chat } from "./Chat.tsx";
import { Files } from "./Files.tsx";
import { Home, useBot } from "./Home.tsx";
import { Shop } from "./Shop.tsx";
import { Work } from "./Work.tsx";

// The lab calls the shop's agents by their job; a person would say bookkeeper.
export const titled = (agent: string) => (agent === "pip" ? "Pip" : "Bookkeeper");
// The word beside the name: what is it doing, for somebody who looks up from other work.
export function doing(r: RunDetail["run"], bot = false, broke = false): [string, string] {
  if (r.state === "needs_you") return ["Waiting for you", "warn"];
  if (r.state === "done") return ["Done", "good"];
  if (r.state === "failed") return [broke ? "Out of money" : "Gave up", "bad"];
  if (r.state === "cancelled") return ["Stopped", ""];
  if (r.state === "parked") return bot ? ["Listening", ""] : [r.wake_at ? `Asleep until ${when(r.wake_at).split(" ")[0]} ${hour(r.wake_at)}` : "Asleep", ""];
  if (r.pause_mode !== "play") return [r.lease_gen ? "Paused" : "Not started", ""];
  return ["Working", ""];
}
// The left side is the agent itself: what it says, what it changed, what it keeps.
export function Agent() {
  const { snap, run, rows, route, go, lesson, atSim } = useLab();
  const isBot = lesson?.view === "bot";
  const own = useMemo(() => (isBot ? Object.values(snap.runs).find((r) => r.run.id === snap.session!.runs[0]?.id) ?? null : run), [isBot, snap.runs, snap.session, run]);
  const bot = useBot(isBot ? own : null);
  if (!own) return <section className="panel" aria-label="The agent" />;
  const [word, tone] = own.run.state === "done" && rows.some((r) => /^Finished, but/.test(r.text)) ? ["Done, not all right", "warn"] : doing(own.run, isBot, rows.some((r) => r.text === "Out of money"));
  const paid = snap.world?.bank.filter((r) => r.run_id && (atSim === null || r.at_sim <= atSim)).length ?? 0;
  const left = route.left ?? "chat";
  const stale = bot.data?.holds.filter((h) => h.state === "stale").length ?? 0, open = bot.data?.items.filter((i) => !["done", "cancelled"].includes(i.status)).length ?? 0;
  return (
    <section className="panel agent" aria-label="The agent">
      <div className="ph">
        <div className="who"><h1>{titled(own.run.agent)}</h1><span className={`pill ${tone}`}>{word}</span></div>
        {isBot ? <Tabs label="The agent" now={left} set={(t) => go({ left: t }, true)} tabs={[["chat", "Chat"], ["home", "Home", stale > 0 && `${stale} old`], ["work", "Work", open > 0 && `${open} open`]]} />
          : <Tabs label="The agent" now={left} set={(t) => go({ left: t }, true)} tabs={[["chat", "Chat"], ["shop", "Shop", paid > 0 && `${paid} paid`], ["files", "Files"]]} />}
      </div>
      {left === "home" && isBot ? <Home bot={bot} /> : left === "work" && isBot ? <Work bot={bot} /> : left === "shop" ? <div className="scroll"><Shop /></div> : left === "files" ? <Files run={own} /> : <Chat run={own} bot={isBot} />}
    </section>
  );
}
