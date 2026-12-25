import type { Approval, BotView, ControlAction, ImproveView, Lesson, RunDetail, RunStateAt, Session, StepDetail, Volume, World } from "./types.ts";

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

async function call<T>(path: string, init?: { method: string; body?: unknown }): Promise<T> {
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

export const api = {
  lessons: () => get<Lesson[]>("/api/lessons"),
  start: (lesson: string, guards?: Record<string, boolean>) => post<{ session_id: string; run_ids: string[] }>("/api/sessions", { lesson, guards }),
  session: (id: string) => get<Session>(`/api/sessions/${e(id)}`),
  run: (id: string) => get<RunDetail>(`/api/runs/${e(id)}`),
  step: (run: string, n: number) => get<StepDetail>(`/api/runs/${e(run)}/steps/${n}`),
  stateAt: (run: string, seq: number) => get<RunStateAt>(`/api/runs/${e(run)}/state?at=${seq}`),
  control: (run: string, action: ControlAction) => post(`/api/runs/${e(run)}/control`, { action }),
  fork: (run: string, body: { step: number; drop_block?: string; guards?: Record<string, boolean> }) => post<{ run_id: string }>(`/api/runs/${e(run)}/fork`, body),
  replay: (run: string) => post<{ ok: boolean; say: string }>(`/api/runs/${e(run)}/replay`),
  message: (session: string, to: string, text: string) => post("/api/messages", { session, to, text }),
  advance: (session: string, by: { seconds: number } | { to: "next_wake" }) => post("/api/clock/advance", { session, ...by }),
  fault: (session: string, point: string, match: unknown, times: number) => post("/api/faults", { session, point, match, times }),
  approvals: (session: string) => get<Approval[]>(`/api/approvals?session=${e(session)}`),
  decide: (id: string, decision: "approve" | "deny", args_hash: string) => post(`/api/approvals/${e(id)}`, { decision, args_hash }),
  world: (session: string) => get<World>(`/api/world?session=${e(session)}`),
  volume: (run: string, path?: string) => get<Volume>(`/api/volume/${e(run)}${path ? `?path=${e(path)}` : ""}`),
  volumeDo: (run: string, what: "checkpoint" | "clone" | "sleep") => post(`/api/volume/${e(run)}/${what}`),
  bot: (session: string, agent: string) => get<BotView>(`/api/bot/${e(agent)}?session=${e(session)}`),
  botFile: (session: string, agent: string, path: string, text: string) => call(`/api/bot/${e(agent)}/files`, { method: "PUT", body: { session, path, text } }),
  botDo: (session: string, agent: string, what: "mail" | "forget" | "compact" | "tidy" | "answer", body: object = {}) => post(`/api/bot/${e(agent)}/${what}`, { session, ...body }),
  improve: () => get<ImproveView>("/api/improve"),
  improveDo: (what: "scan" | "cases" | "candidates" | "gate" | "canary" | "live" | "rollback", body?: unknown) => post(`/api/improve/${what}`, body),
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
