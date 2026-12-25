import { useMemo } from "react";
import { useLab } from "./context.ts";
import { Files } from "./Files.tsx";
import { Home, useBot } from "./Home.tsx";
import { Work } from "./Work.tsx";

// What the agent keeps: its files on the disk, what the model holds of them, and its work.
export function BotPage() {
  const { snap, run, lesson } = useLab();
  const isBot = lesson?.view === "bot";
  const own = useMemo(() => (isBot ? (snap.runs[snap.session!.runs[0]?.id ?? ""] ?? null) : run), [isBot, snap.runs, snap.session, run]);
  const bot = useBot(isBot ? own : null);
  if (!own) return null;
  if (!isBot) return <section className="page" aria-label="Bot"><h1>Its disk</h1><p className="lead-in">The bookkeeper has no home of its own. It keeps a ledger on a disk, and everything that counts in the journal.</p><Files run={own} /></section>;
  return <section className="page two-cols" aria-label="Bot"><Home bot={bot} /><Work bot={bot} /></section>;
}
