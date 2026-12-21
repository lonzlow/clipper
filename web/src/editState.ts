// Pure edit rules for the clip editor. Clip times are the timeline's "HH:MM:SS.ss" strings;
// everything else here is seconds. No React, no network: every rule is tested in editState.test.ts.
import { formatTime, parseTime } from "./time";
import type { Clip, Ref, View, ViewCut, ViewPart, ViewWord } from "./types";

export const MIN_LENGTH = 1;

const sec = (s: string) => parseTime(s) ?? 0;
const near = (a: number, b: number, tol = 0.02) => Math.abs(a - b) <= tol;
const clamp = (x: number, lo: number, hi: number) => Math.min(hi, Math.max(lo, x));

/** Adds a manual cut over [from, to], limited to the clip. Returns the clip unchanged if nothing is left. */
export function deleteSection(clip: Clip, from: number, to: number): Clip {
  const a = Math.max(sec(clip.start), from);
  const b = Math.min(sec(clip.end), to);
  if (b - a < 0.05) return clip;
  return { ...clip, extra_cuts: [...clip.extra_cuts, [formatTime(a), formatTime(b)]] };
}

/** Undoes each automatic or manual cut part. Silence and filler cuts are undone by "keep"; AI and manual cuts are removed. */
export function restoreParts(clip: Clip, parts: ViewPart[]): Clip {
  let next = clip;
  for (const p of parts) {
    const r: Ref = p.ref;
    if (r.type === "keep") {
      if (!next.keep.some((k) => near(sec(k), r.value))) {
        next = { ...next, keep: [...next.keep, formatTime(r.value)] };
      }
    } else if (r.type === "ai") {
      next = {
        ...next,
        ai_cuts: next.ai_cuts.filter((c) => !(near(sec(c.start), r.start) && near(sec(c.end), r.end))),
      };
    } else {
      next = {
        ...next,
        extra_cuts: next.extra_cuts.filter(([a, b]) => !(near(sec(a), r.start) && near(sec(b), r.end))),
      };
    }
  }
  return next;
}

/** Sets a word's text. Setting it back to the original removes the fix. "" hides the word. */
export function setWordText(clip: Clip, wordStart: number, original: string, text: string): Clip {
  const fixes = { ...clip.word_fixes };
  const key = Object.keys(fixes).find((k) => near(sec(k), wordStart, 0.01)) ?? formatTime(wordStart);
  if (text === original) delete fixes[key];
  else fixes[key] = text;
  return { ...clip, word_fixes: fixes };
}

export function toggleEmphasis(clip: Clip, wordStart: number): Clip {
  const has = clip.emphasis.some((e) => near(sec(e), wordStart));
  return {
    ...clip,
    emphasis: has
      ? clip.emphasis.filter((e) => !near(sec(e), wordStart))
      : [...clip.emphasis, formatTime(wordStart)],
  };
}

/** New clip start, kept inside the preview window and at least MIN_LENGTH before the end. */
export function trimStart(clip: Clip, t: number, windowStart: number): Clip {
  const v = clamp(t, windowStart, sec(clip.end) - MIN_LENGTH);
  return { ...clip, start: formatTime(v) };
}

/** New clip end, kept inside the preview window and at least MIN_LENGTH after the start. */
export function trimEnd(clip: Clip, t: number, windowEnd: number): Clip {
  const v = clamp(t, sec(clip.start) + MIN_LENGTH, windowEnd);
  return { ...clip, end: formatTime(v) };
}

/** Moves a handle to the nearest word edge within `radius` seconds, or leaves it alone. */
export function snapToWord(t: number, words: ViewWord[], edge: "start" | "end", radius = 0.3): number {
  let best = t;
  let bestDistance = radius;
  for (const w of words) {
    const x = edge === "start" ? w.start : w.end;
    const d = Math.abs(x - t);
    if (d <= bestDistance) {
      best = x;
      bestDistance = d;
    }
  }
  return best;
}

/** Sections between the clip's start, the page's splits and its end. Splits are not saved. */
export function sectionsFrom(clip: Clip, splits: number[]): { start: number; end: number }[] {
  const a = sec(clip.start);
  const b = sec(clip.end);
  const bounds = [a];
  for (const s of [...splits].sort((x, y) => x - y)) {
    if (s - bounds[bounds.length - 1] >= 0.1 && b - s >= 0.1) bounds.push(s);
  }
  bounds.push(b);
  return bounds.slice(0, -1).map((s, i) => ({ start: s, end: bounds[i + 1] }));
}

export function bandAt(cuts: ViewCut[], t: number): ViewCut | null {
  return cuts.find((c) => t >= c.start && t < c.end) ?? null;
}

/** Where playback should continue from t: past the cut band if t is inside one. */
export function nextKept(cuts: ViewCut[], t: number, clipEnd: number): number {
  const band = bandAt(cuts, t);
  return band ? Math.min(band.end, clipEnd) : t;
}

export function timeToX(t: number, from: number, to: number, width: number): number {
  return to > from ? ((t - from) / (to - from)) * width : 0;
}

export function xToTime(x: number, from: number, to: number, width: number): number {
  return width > 0 ? from + (x / width) * (to - from) : from;
}

export type History = { past: Clip[]; future: Clip[] };
export const emptyHistory: History = { past: [], future: [] };

export function pushHistory(h: History, before: Clip): History {
  return { past: [...h.past.slice(-99), before], future: [] };
}

export function undo(h: History, current: Clip): { h: History; clip: Clip } | null {
  if (h.past.length === 0) return null;
  const prev = h.past[h.past.length - 1];
  return { h: { past: h.past.slice(0, -1), future: [current, ...h.future] }, clip: prev };
}

export function redo(h: History, current: Clip): { h: History; clip: Clip } | null {
  if (h.future.length === 0) return null;
  const [next, ...rest] = h.future;
  return { h: { past: [...h.past, current], future: rest }, clip: next };
}

export function carouselIndex(i: number, delta: number, count: number): number {
  return ((i + delta) % count + count) % count;
}

/** The view's final length, used for the length warning (20 to 60 s). */
export function lengthWarning(view: View | null): string | null {
  if (!view) return null;
  const n = view.final_length;
  if (n < 20) return `${n.toFixed(1)} s is shorter than the 20 s guideline`;
  if (n > 60) return `${n.toFixed(1)} s is longer than the 60 s guideline`;
  return null;
}
