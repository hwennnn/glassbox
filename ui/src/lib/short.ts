// Three lessons that show the idea: it survives, it remembers, it stays in line.
export const SHORT: [number, string][] = [[2, "Kill it halfway. The next worker goes on."], [5, "Fill its memory. See what may be lost."], [9, "Send it a trap. See what stops it."]];

// Whoever began on the short way stays on it: after its last lesson there is none, and after all others the usual next one.
export type Way = { short: boolean; next: number | null };
export function wayOn(lesson: number, onShort: boolean): Way {
  const at = SHORT.findIndex(([n]) => n === lesson);
  return onShort && at >= 0 ? { short: true, next: SHORT[at + 1]?.[0] ?? null } : { short: false, next: null };
}
const KEY = "way:short";
export const takeShort = (on: boolean) => (on ? sessionStorage.setItem(KEY, "yes") : sessionStorage.removeItem(KEY));
export const isShort = () => sessionStorage.getItem(KEY) === "yes";
