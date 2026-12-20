const TIME = /^(\d{1,2}):([0-5]\d):([0-5]\d)(?:\.(\d{1,2}))?$/;

/** "HH:MM:SS.ss" to seconds, or null if the text is not a valid time. */
export function parseTime(text: string): number | null {
  const m = TIME.exec(text.trim());
  if (!m) return null;
  const frac = m[4] ? Number(m[4].padEnd(2, "0")) / 100 : 0;
  return Number(m[1]) * 3600 + Number(m[2]) * 60 + Number(m[3]) + frac;
}

/** Seconds to "HH:MM:SS.ss", the format the timeline file uses. */
export function formatTime(seconds: number): string {
  const centis = Math.round(Math.max(0, seconds) * 100);
  const h = Math.floor(centis / 360000);
  const m = Math.floor((centis % 360000) / 6000);
  const s = Math.floor((centis % 6000) / 100);
  const cs = centis % 100;
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${pad(h)}:${pad(m)}:${pad(s)}.${pad(cs)}`;
}

/** Move a time by a delta in seconds. Returns the input unchanged if it is not a valid time. */
export function nudge(text: string, delta: number): string {
  const t = parseTime(text);
  return t === null ? text : formatTime(t + delta);
}

export function clipLength(start: string, end: string): number | null {
  const a = parseTime(start);
  const b = parseTime(end);
  return a === null || b === null ? null : b - a;
}
