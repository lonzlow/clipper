import { describe, expect, it } from "vitest";
import { clipLength, formatTime, nudge, parseTime } from "./time";

describe("time helpers", () => {
  it("parses HH:MM:SS.ss and rejects bad text", () => {
    expect(parseTime("00:01:23.45")).toBeCloseTo(83.45);
    expect(parseTime("00:00:05")).toBe(5);
    expect(parseTime("1:2")).toBeNull();
    expect(parseTime("00:61:00")).toBeNull();
  });

  it("formats to centiseconds", () => {
    expect(formatTime(83.456)).toBe("00:01:23.46");
    expect(formatTime(3725.5)).toBe("01:02:05.50");
    expect(formatTime(-2)).toBe("00:00:00.00");
  });

  it("nudges by half a second and keeps invalid text as it is", () => {
    expect(nudge("00:00:10.00", 0.5)).toBe("00:00:10.50");
    expect(nudge("00:00:00.20", -0.5)).toBe("00:00:00.00");
    expect(nudge("oops", 0.5)).toBe("oops");
  });

  it("computes clip length", () => {
    expect(clipLength("00:00:10.00", "00:00:40.50")).toBeCloseTo(30.5);
    expect(clipLength("bad", "00:00:01")).toBeNull();
  });
});
