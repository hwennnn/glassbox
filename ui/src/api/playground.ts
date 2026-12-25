import { call } from "./client.ts";

export type Answer = { model: string; text: string; calls: { name: string; args: Record<string, unknown> | null }[]; rules: { id: string; text: string }[]; tokens: { prompt: number; cached: number; output: number }; cost: number };
export type Changes = { off: number[]; edits: Record<string, string>; back: number[] };
export type Try = Changes & { id: number; at_real: number; mode: "sim" | "live"; answer: Answer };
export type Piece = { no: number; layer: string; title: string; tokens: number; text: string };
export type Gone = { no: number; layer: string; title: string; tokens: number; reason: string; text: string | null };
export type PlaygroundPage = { run_id: string; step: number; room: number; blocks: Piece[]; dropped: Gone[]; then: Answer; tries: Try[]; live: string | null };

export type NothingThere = { run_id: string; step: number; nothing: string }; // no answer to stand beside

export const playground = {
  read: (run: string, step: number) => call<PlaygroundPage | NothingThere>(`/api/playground/${encodeURIComponent(run)}/${step}`),
  ask: (run: string, step: number, changes: Changes, mode: "sim" | "live") => call<Try>("/api/playground", { method: "POST", body: { run_id: run, step, mode, ...changes } }),
};
