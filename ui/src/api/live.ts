// The live picture of one session. Events arrive by stream; the rest is read again when
// events say something changed. Closing this page changes nothing in the lab.
import { api, ApiError } from "./client.ts";
import type { LabEvent, RunDetail, RunRow, Session, World } from "./types.ts";

export type Snapshot = {
  session: Session | null;
  events: LabEvent[];
  runs: Record<string, RunDetail>;
  world: World | null;
  link: "connecting" | "live" | "lost" | "recorded";
  error: { message: string; gone: boolean } | null;
};
export const EMPTY: Snapshot = { session: null, events: [], runs: {}, world: null, link: "connecting", error: null };

export class LiveSession {
  id: string;
  snap: Snapshot = EMPTY;
  private listeners = new Set<() => void>();
  private source: EventSource | null = null;
  private buffer: LabEvent[] = [];
  private newest = new Map<string, number>(); // the last event of each run
  private marks = new Map<string, string>(); // what each run looked like when it was read
  private flushTimer = 0;
  private refreshTimer = 0;
  private retryTimer = 0;
  private refreshing = false;
  private again = false;
  private closed = false;

  constructor(id: string) {
    this.id = id;
  }
  open() {
    this.closed = false;
    this.connect();
    void this.refresh();
  }
  close() {
    this.closed = true;
    this.source?.close();
    clearTimeout(this.flushTimer);
    clearTimeout(this.refreshTimer);
    clearTimeout(this.retryTimer);
    this.flushTimer = this.refreshTimer = 0;
  }
  subscribe = (fn: () => void) => {
    this.listeners.add(fn);
    return () => void this.listeners.delete(fn);
  };
  get = () => this.snap;
  private set(patch: Partial<Snapshot>) {
    this.snap = { ...this.snap, ...patch };
    for (const fn of this.listeners) fn();
  }

  private connect() {
    const last = this.snap.events.at(-1)?.seq ?? 0;
    const source = new EventSource(`/api/stream?session=${encodeURIComponent(this.id)}&after=${last}`);
    this.source = source;
    source.onopen = () => {
      this.set({ link: "live" });
      this.soon(); // something may have changed while the line was down
    };
    source.onmessage = (m) => {
      this.buffer.push(JSON.parse(m.data) as LabEvent);
      this.flushTimer ||= window.setTimeout(() => this.flush(), 40);
    };
    source.onerror = () => {
      this.flush();
      this.set({ link: "lost" });
      source.close();
      clearTimeout(this.retryTimer);
      if (!this.closed) this.retryTimer = window.setTimeout(() => this.connect(), 1000);
    };
  }
  private flush() {
    clearTimeout(this.flushTimer);
    this.flushTimer = 0;
    // The stream is at least once: after a reconnect an event can come twice. Its number tells.
    let last = this.snap.events.at(-1)?.seq ?? 0;
    const fresh = this.buffer.sort((a, b) => a.seq - b.seq).filter((ev) => (ev.seq > last ? ((last = ev.seq), true) : false));
    this.buffer = [];
    if (!fresh.length) return;
    for (const e of fresh) if (e.run_id) this.newest.set(e.run_id, e.seq);
    this.set({ events: this.snap.events.concat(fresh) });
    this.soon();
  }
  private soon() {
    if (!this.closed) this.refreshTimer ||= window.setTimeout(() => void this.refresh(), 120);
  }
  // One read at a time. If more events come meanwhile, read once more at the end.
  refresh = async (): Promise<void> => {
    clearTimeout(this.refreshTimer);
    this.refreshTimer = 0;
    if (this.refreshing) {
      this.again = true;
      return;
    }
    this.refreshing = true;
    try {
      const [session, world] = await Promise.all([api.session(this.id), api.world(this.id)]);
      // A lesson can have 40 runs and most are quiet. Read again only those with news since the last read.
      const mark = (r: RunRow) => JSON.stringify(r) + (this.newest.get(r.id) ?? 0);
      const stale = session.runs.filter((r) => this.marks.get(r.id) !== mark(r)).map((r) => ({ id: r.id, mark: mark(r) }));
      const details = await Promise.all(stale.map((r) => api.run(r.id)));
      for (const r of stale) this.marks.set(r.id, r.mark);
      if (!this.closed) this.set({ session, world, runs: { ...this.snap.runs, ...Object.fromEntries(details.map((d) => [d.run.id, d])) }, error: null });
    } catch (err) {
      if (!this.closed) this.set({ error: { message: (err as Error).message, gone: err instanceof ApiError && err.status === 404 } });
    } finally {
      this.refreshing = false;
      if (this.again) {
        this.again = false;
        this.soon();
      }
    }
  };
}
