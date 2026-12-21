import { describe, expect, it } from "vitest";
import {
  bandAt, carouselIndex, deleteSection, emptyHistory, lengthWarning, nextKept, pushHistory, redo, restoreParts,
  sectionsFrom, setWordText, snapToWord, toggleEmphasis, trimEnd, trimStart, timeToX, undo, xToTime,
} from "./editState";
import type { Clip, View, ViewCut, ViewWord } from "./types";

const base: Clip = {
  id: "c01", enabled: true, start: "00:00:10.00", end: "00:00:40.00", layout: null, content: null,
  hook: "", reason: "", titles: [], score: 0, keep: [], extra_cuts: [], word_fixes: {}, ai_cuts: [], emphasis: [],
};

describe("deleteSection and restoreParts", () => {
  it("deleteSection adds a manual cut and clamps to the clip", () => {
    expect(deleteSection(base, 5, 15).extra_cuts).toEqual([["00:00:10.00", "00:00:15.00"]]);
  });
  it("deleteSection does nothing for an empty section", () => {
    expect(deleteSection(base, 12, 12.01)).toBe(base);
  });
  it("restoreParts undoes keep, ai and manual parts", () => {
    const withCuts: Clip = {
      ...base,
      ai_cuts: [{ start: "00:00:20.00", end: "00:00:21.00", reason: "repeat" }],
      extra_cuts: [["00:00:30.00", "00:00:31.00"]],
    };
    const parts = [
      { kind: "silence", start: 15, end: 16, text: "", ref: { type: "keep" as const, value: 15 } },
      { kind: "ai", start: 20, end: 21, text: "repeat", ref: { type: "ai" as const, start: 20, end: 21 } },
      { kind: "manual", start: 30, end: 31, text: "", ref: { type: "manual" as const, start: 30, end: 31 } },
    ];
    const out = restoreParts(withCuts, parts);
    expect(out.keep).toEqual(["00:00:15.00"]);
    expect(out.ai_cuts).toEqual([]);
    expect(out.extra_cuts).toEqual([]);
  });
});

describe("word edits and emphasis", () => {
  it("setWordText stores a fix, and removes it when the text goes back to the original", () => {
    const fixed = setWordText(base, 12.4, "gonna", "going to");
    expect(fixed.word_fixes).toEqual({ "00:00:12.40": "going to" });
    expect(setWordText(fixed, 12.4, "gonna", "gonna").word_fixes).toEqual({});
  });
  it("hiding a word stores an empty fix", () => {
    expect(setWordText(base, 12.4, "um", "").word_fixes).toEqual({ "00:00:12.40": "" });
  });
  it("toggleEmphasis adds and removes a word start", () => {
    const on = toggleEmphasis(base, 13.2);
    expect(on.emphasis).toEqual(["00:00:13.20"]);
    expect(toggleEmphasis(on, 13.2).emphasis).toEqual([]);
  });
});

describe("trimming and snapping", () => {
  it("trimStart stays inside the preview window and at least 1 s before the end", () => {
    expect(trimStart(base, 2, 5).start).toBe("00:00:05.00");
    expect(trimStart(base, 39.9, 5).start).toBe("00:00:39.00");
  });
  it("trimEnd stays after the start and inside the preview window", () => {
    expect(trimEnd(base, 99, 45).end).toBe("00:00:45.00");
    expect(trimEnd(base, 1, 45).end).toBe("00:00:11.00");
  });
  it("snapToWord moves to a near word edge and leaves far times alone", () => {
    const words: ViewWord[] = [{ start: 12.0, end: 12.4, text: "a", original: "a", cut: false, hidden: false }];
    expect(snapToWord(12.2, words, "start")).toBe(12.0);
    expect(snapToWord(12.4, words, "end")).toBe(12.4);
    expect(snapToWord(20, words, "start")).toBe(20);
  });
});

describe("sections, bands and playback", () => {
  it("sectionsFrom splits the clip at valid split points only", () => {
    const s = sectionsFrom(base, [20, 5, 20.01, 40]);
    expect(s).toEqual([{ start: 10, end: 20 }, { start: 20, end: 40 }]);
  });
  it("bandAt and nextKept skip a cut band", () => {
    const cuts: ViewCut[] = [{ start: 14, end: 16, kind: "silence", text: "", parts: [] }];
    expect(bandAt(cuts, 15)?.kind).toBe("silence");
    expect(bandAt(cuts, 16)).toBeNull();
    expect(nextKept(cuts, 14.5, 40)).toBe(16);
    expect(nextKept(cuts, 20, 40)).toBe(20);
  });
  it("timeToX and xToTime are inverses", () => {
    const x = timeToX(25, 10, 40, 300);
    expect(x).toBe(150);
    expect(xToTime(x, 10, 40, 300)).toBe(25);
  });
});

describe("history and carousel", () => {
  it("undo and redo move one step through the clip states", () => {
    const a = base;
    const b = deleteSection(a, 12, 14);
    const h = pushHistory(emptyHistory, a);
    const back = undo(h, b);
    expect(back?.clip).toBe(a);
    const forward = redo(back!.h, back!.clip);
    expect(forward?.clip).toBe(b);
    expect(undo(emptyHistory, a)).toBeNull();
  });
  it("carouselIndex wraps in both directions", () => {
    expect(carouselIndex(0, -1, 3)).toBe(2);
    expect(carouselIndex(2, 1, 3)).toBe(0);
    expect(carouselIndex(1, 1, 3)).toBe(2);
  });
  it("lengthWarning flags clips outside 20 to 60 seconds", () => {
    const v = (n: number) => ({ final_length: n } as View);
    expect(lengthWarning(v(12))).toContain("shorter");
    expect(lengthWarning(v(61))).toContain("longer");
    expect(lengthWarning(v(30))).toBeNull();
    expect(lengthWarning(null)).toBeNull();
  });
});
