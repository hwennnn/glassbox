const two = (n: number) => String(n).padStart(2, "0");
const DAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

// Simulated time is shown as the clock on the shop's wall, so it is never moved to the viewer's time zone.
export const clockTime = (s: number) => { const d = new Date(s * 1000); return `${two(d.getUTCHours())}:${two(d.getUTCMinutes())}:${two(d.getUTCSeconds())}`; };
// The clock on your own wall, for what happened in real time.
export const wallTime = (s: number) => new Date(s * 1000).toLocaleTimeString("en-GB");
export const day = (s: number) => { const d = new Date(s * 1000); return `${DAYS[d.getUTCDay()]} ${d.getUTCDate()} ${MONTHS[d.getUTCMonth()]}`; };
export const dayTime = (s: number) => `${day(s)} ${clockTime(s)}`;

// "2 days", "3 hours": the largest unit is enough, since nobody plans by the minutes of a long sleep.
export function span(seconds: number): string {
  const s = Math.round(Math.abs(seconds));
  if (s < 60) return plural(s, "second");
  if (s < 3600) return plural(Math.round(s / 60), "minute");
  if (s < 172800 && Math.round(s / 3600) < 36) return plural(Math.round(s / 3600), "hour");
  return plural(Math.round(s / 86400), "day");
}
const LONG_DAYS = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"];
const LONG_MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];
export const hour = (s: number) => clockTime(s).slice(0, 5);
export const when = (s: number) => { const d = new Date(s * 1000); return `${LONG_DAYS[d.getUTCDay()]} ${d.getUTCDate()} ${LONG_MONTHS[d.getUTCMonth()]}, ${hour(s)}`; };
export const num = (n: number) => Math.round(n).toLocaleString("en-GB");
export const cost = (n: number) => (n === 0 ? "$0" : `$${n.toFixed(4)}`);
export const money = (n: number) => `£${n.toLocaleString("en-GB", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
export const bytes = (n: number) => (n < 1000 ? `${n} B` : n < 1e6 ? `${(n / 1000).toFixed(1)} kB` : `${(n / 1e6).toFixed(1)} MB`);
export const plural = (n: number, one: string, many = one + "s") => `${num(n)} ${n === 1 ? one : many}`;
// "4.0 s", "31 s", "6 min 4 s": short enough to stand beside a bar.
export function secs(n: number): string {
  if (n < 0.05) return "0 s";
  if (n < 10) return `${n.toFixed(1)} s`;
  if (n < 59.5) return `${Math.round(n)} s`;
  if (n < 3600) return `${Math.floor(n / 60)} min${Math.round(n % 60) ? ` ${Math.round(n % 60)} s` : ""}`;
  return span(n);
}
export const words = (id: string) => id.replaceAll("_", " ").replaceAll(".", " ");
export const show = (v: unknown): string => (typeof v === "string" ? v : JSON.stringify(v, null, 2) ?? "");
