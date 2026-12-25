import * as adapt from "./adapt.ts";
import type { BotView, Cockpit, ControlAction, Explore, ImproveView, LabEvent, SessionRow, SqlAnswer, SqlSchema, StepDetail } from "./types.ts";

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

export async function call<T>(path: string, init?: { method: string; body?: unknown }): Promise<T> {
  let res: Response;
  try {
    res = await fetch(path, init && { method: init.method, headers: { "content-type": "application/json" }, body: JSON.stringify(init.body ?? {}) });
  } catch {
    throw new ApiError(0, "The lab server does not answer.");
  }
  const text = await res.text();
  let body: unknown;
  try {
    body = JSON.parse(text);
  } catch {
    throw new ApiError(res.status, res.ok ? "The server sent something that is not JSON." : `The server said ${res.status}.`);
  }
  if (!res.ok) {
    const b = body as { error?: unknown; why?: unknown; detail?: unknown };
    throw new ApiError(res.status, String(b.why ?? b.error ?? b.detail ?? `The server said ${res.status}.`));
  }
  return body as T;
}
const get = <T>(path: string) => call<T>(path);
const post = <T>(path: string, body?: unknown) => call<T>(path, { method: "POST", body });
const e = encodeURIComponent;

// Lesson pages and source files are text, and they do not change while the lab runs.
async function text(path: string): Promise<string> {
  const res = await fetch(path).catch(() => { throw new ApiError(0, "The lab server does not answer."); });
  const body = await res.text();
  if (!res.ok) throw new ApiError(res.status, (JSON.parse(body) as { error: string }).error);
  return body;
}

export const api = {
  source: (path: string) => text(`/api/source?path=${e(path)}`),
  sessions: () => get<SessionRow[]>("/api/sessions"),
  lab: () => get<adapt.RawLab>("/api/lessons").then(adapt.lab),
  // It starts paused, so that nothing has happened before you look.
  start: (lesson: string, variant?: number, guards?: Record<string, boolean>) => post<{ session_id: string; run_ids: string[] }>("/api/sessions", { lesson: Number(lesson), variant, guards, paused: true }),
  session: (id: string) => get<adapt.RawSession>(`/api/sessions/${e(id)}`).then(adapt.session),
  events: (id: string) => get<LabEvent[]>(`/api/events?session=${e(id)}&after=0`),
  run: (id: string) => get<adapt.RawRun>(`/api/runs/${e(id)}`).then(adapt.run),
  step: (run: string, n: number) => get<StepDetail>(`/api/runs/${e(run)}/steps/${n}`),
  cockpit: (run: string) => get<Cockpit>(`/api/runs/${e(run)}/cockpit`),
  setLimit: (run: string, limit: number, shared: boolean) => post<Cockpit["budget"]>(`/api/runs/${e(run)}/budget`, { limit, shared }),
  stateAt: (run: string, seq: number) => get<adapt.RawState>(`/api/runs/${e(run)}/state?at=${seq}`).then(adapt.state),
  control: (run: string, action: ControlAction) => post(`/api/runs/${e(run)}/control`, { action }),
  fork: (run: string, body: { step: number; drop_block?: { layer: string; title: string }; changes?: { layer: string; title: string; text?: string }[]; guards?: Record<string, boolean> }) => post<{ run_id: string; session_id: string }>(`/api/runs/${e(run)}/fork`, body),
  replay: (run: string) => post<{ ok: boolean; checkpoints: { same: number; of: number }; prompts: { same: number; of: number }; differences: string[] }>(`/api/runs/${e(run)}/replay`),
  message: (session: string, to: string, text: string) => post("/api/messages", { session, to, text }),
  advance: (session: string, by: { seconds: number } | { to: "next_wake" }) => post("/api/clock/advance", { session, ...by }),
  fault: (session: string, point: string, match: unknown, times: number) => post("/api/faults", { session, point, match, times }),
  decide: (id: string, decision: "approve" | "deny" | "landed" | "not_landed" | "answer", args_hash: string, answer?: string) => post(`/api/approvals/${e(id)}`, { decision, args_hash, answer }),
  explore: (query: string) => get<Explore>(`/api/explore?${query}`),
  sqlSchema: () => get<SqlSchema>("/api/sql/schema"),
  sql: (sql: string) => post<SqlAnswer>("/api/sql", { sql }),
  world: (session: string) => get<adapt.RawWorld>(`/api/world?session=${e(session)}`).then(adapt.world),
  volume: (run: string) => get<adapt.RawVolume>(`/api/volume/${e(run)}`).then(adapt.volume),
  file: (run: string, path: string) => get<{ text: string }>(`/api/volume/${e(run)}?path=${e(path)}`),
  volumeDo: (run: string, what: "checkpoint" | "clone" | "lose") => post<{ run_id?: string; session_id?: string }>(`/api/volume/${e(run)}/${what}`),
  bot: (session: string, agent: string) => get<BotView>(`/api/bot/${e(agent)}?session=${e(session)}`),
  botFile: (session: string, agent: string, path: string, text: string) => call(`/api/bot/${e(agent)}/files`, { method: "PUT", body: { session, path, text } }),
  botDo: (session: string, agent: string, what: "mail" | "forget" | "compact" | "tidy" | "answer" | "start_again", body: object = {}) => post(`/api/bot/${e(agent)}/${what}`, { session, ...body }),
  improve: () => get<ImproveView>("/api/improve"),
  tries: (candidate: string, of: string) => get<unknown>(`/api/improve/tries?candidate_id=${e(candidate)}&case_id=${e(of)}`),
  improveDo: (what: "scan" | "cases" | "candidates" | "gate" | "canary" | "live" | "rollback" | "work", body?: unknown) => post(`/api/improve/${what}`, body),
};

// A blob is named by the hash of its bytes, so it can be kept for ever.
const blobs = new Map<string, Promise<string>>();
export function blobText(sha: string): Promise<string> {
  let hit = blobs.get(sha);
  if (!hit) {
    hit = fetch(`/api/blobs/${e(sha)}`).then((r) => {
      if (!r.ok) throw new ApiError(r.status, "This text is no longer stored.");
      return r.text();
    });
    hit.catch(() => blobs.delete(sha));
    blobs.set(sha, hit);
  }
  return hit;
}
