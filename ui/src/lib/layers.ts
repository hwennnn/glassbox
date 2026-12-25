// Every layer has a colour and a two-letter code: colour never carries the meaning alone.
export type LayerLook = { key: string; code: string; name: string };
const LOOKS: [RegExp, LayerLook][] = [
  [/tool.?schema|^tools?$/, { key: "tools", code: "TS", name: "Tool schemas" }],
  [/rule|role|system|policy/, { key: "rules", code: "RR", name: "Role and rules" }],
  [/home/, { key: "home", code: "HN", name: "Home notes" }],
  [/compact|history|summary/, { key: "history", code: "CH", name: "Compacted history" }],
  [/recent|turn/, { key: "recent", code: "RT", name: "Recent turns" }],
];
const TAIL: LayerLook = { key: "tail", code: "TL", name: "Tail" };
export function look(layer: string): LayerLook {
  const l = layer.toLowerCase();
  if (/tail/.test(l)) return TAIL;
  return LOOKS.find(([re]) => re.test(l))?.[1] ?? TAIL; // plan, pinned facts, memory, evidence, budget and task all live in the tail
}
export const CACHE = {
  read: { word: "cached", say: "read from the cache, about a tenth of the price" },
  write: { word: "written", say: "sent in full and written to the cache, a little above the price" },
  none: { word: "uncached", say: "sent in full, at the full price" },
} as const;
