import type { RunDetail } from "../api/types.ts";
import { hour, when } from "../lib/format.ts";
import { useLab } from "./context.ts";
import { Chat } from "./Chat.tsx";

// The lab calls the shop's agents by their job; a person would say bookkeeper.
export const titled = (agent: string) => (agent.startsWith("pip") ? "Pip" : "Bookkeeper");
// The word beside the name: what is it doing, for somebody who looks up from other work.
export function doing({ run: r, worker }: Pick<RunDetail, "run" | "worker">, stopped: boolean, bot = false, broke = false): [string, string] {
  if (r.state === "needs_you") return ["Waiting for you", "warn"];
  if (r.state === "done") return ["Done", "good"];
  if (r.outcome === "taken_back") return ["Not done, all taken back", ""];
  if (r.state === "failed") return [broke ? "Out of money" : "Gave up", "bad"];
  if (r.state === "cancelled") return ["Stopped", ""];
  if (stopped) return ["Stopped", "bad"];
  if (r.state === "parked") return bot ? ["Listening", ""] : [r.wake_at ? `Asleep until ${when(r.wake_at).split(" ")[0]} ${hour(r.wake_at)}` : "Asleep", ""];
  if (r.state === "running" && worker?.state === "frozen") return ["Worker frozen", "bad"];
  if (r.state === "running" && worker?.state === "gone") return ["Waiting for a new worker", "warn"];
  if (r.pause_mode !== "play") return [r.lease_gen ? "Paused" : "Not started", ""];
  return ["Working", ""];
}
// Beside the trace: what was said, and what it asks of you.
export function Agent() {
  const { snap, run, lesson } = useLab();
  const isBot = lesson?.view === "bot";
  const own = isBot ? (snap.runs[snap.session!.runs[0]?.id ?? ""] ?? null) : run;
  return <section className="agent" aria-label="The agent">{own && <Chat run={own} bot={isBot} />}</section>;
}
