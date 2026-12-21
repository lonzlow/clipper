import { useEffect, useRef, useState, type PointerEvent } from "react";
import { bandAt, sectionsFrom, snapToWord, xToTime } from "./editState";
import { formatTime, parseTime } from "./time";
import type { Clip, View } from "./types";

type Handle = "start" | "end";

type Props = {
  clip: Clip;
  view: View | null;
  from: number;
  to: number;
  peaks: number[];
  splits: number[];
  selectedTime: number | null;
  selection: "cut" | "section" | null;
  playhead: number;
  finalLength: number | null;
  cutSeconds: number;
  warning: string | null;
  canUndo: boolean;
  canRedo: boolean;
  onSeek: (t: number) => void;
  onTrimBegin: () => void;
  onTrimMove: (handle: Handle, t: number) => void;
  onTrimEnd: (handle: Handle, t: number) => void;
  onTrimKey: (handle: Handle, delta: number) => void;
  onRemove: () => void;
  onSplit: () => void;
  onUndo: () => void;
  onRedo: () => void;
};

const KIND_LABEL: Record<string, string> = {
  silence: "Silence", filler: "Filler", ai: "AI cut", manual: "Your cut",
};
const TRACK_H = 120;

export function TimelineBar(p: Props) {
  const trackRef = useRef<HTMLDivElement>(null);
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const [width, setWidth] = useState(800);
  const drag = useRef<Handle | null>(null);
  const span = Math.max(0.001, p.to - p.from);
  const pct = (t: number) => ((t - p.from) / span) * 100;
  const clipStart = parseTime(p.clip.start) ?? 0;
  const clipEnd = parseTime(p.clip.end) ?? 0;

  useEffect(() => {
    const el = trackRef.current;
    if (!el) return;
    setWidth(el.clientWidth || 800);
    if (typeof ResizeObserver === "undefined") return;
    const ro = new ResizeObserver(() => setWidth(el.clientWidth || 800));
    ro.observe(el);
    return () => ro.disconnect();
  }, []);

  useEffect(() => {
    const c = canvasRef.current;
    const ctx = c?.getContext?.("2d");
    if (!c || !ctx) return;
    c.width = width;
    c.height = TRACK_H;
    ctx.clearRect(0, 0, width, TRACK_H);
    const n = p.peaks.length;
    if (n === 0) return;
    const bar = Math.max(1, width / n);
    p.peaks.forEach((peak, i) => {
      const t = p.from + (i / n) * span;
      ctx.fillStyle = bandAt(p.view?.cuts ?? [], t) ? "#2e2e2e" : "#8c8c8c";
      const h = Math.max(1, peak * TRACK_H * 0.9);
      ctx.fillRect((i / n) * width, (TRACK_H - h) / 2, bar, h);
    });
  }, [p.peaks, width, p.from, span, p.view]);

  function timeAt(e: PointerEvent): number {
    const r = trackRef.current?.getBoundingClientRect();
    return r ? xToTime(e.clientX - r.left, p.from, p.to, r.width) : p.from;
  }

  function onTrackDown(e: PointerEvent) {
    if (e.button !== 0) return;
    p.onSeek(timeAt(e));
  }

  function onMove(e: PointerEvent) {
    if (drag.current) p.onTrimMove(drag.current, timeAt(e));
  }

  function onUp(e: PointerEvent) {
    if (!drag.current) return;
    const h = drag.current;
    drag.current = null;
    p.onTrimEnd(h, snapToWord(timeAt(e), p.view?.words ?? [], h));
  }

  function handleDown(h: Handle, e: PointerEvent<HTMLDivElement>) {
    e.stopPropagation();
    drag.current = h;
    p.onTrimBegin();
    e.currentTarget.setPointerCapture(e.pointerId);
  }

  function handleKey(h: Handle, e: React.KeyboardEvent<HTMLDivElement>) {
    if (e.key === "ArrowLeft" || e.key === "ArrowRight") {
      e.preventDefault();
      p.onTrimKey(h, e.key === "ArrowRight" ? 0.1 : -0.1);
    }
  }

  const selectedSection = p.selection === "section" && p.selectedTime !== null
    ? sectionsFrom(p.clip, p.splits).find((s) => p.selectedTime! >= s.start && p.selectedTime! < s.end)
    : undefined;
  const cuts = p.view?.cuts ?? [];
  const finalText = p.finalLength === null ? "…" : `${p.finalLength.toFixed(1)} s`;

  return (
    <section className="timeline" aria-label="Timeline">
      <div
        className="track"
        ref={trackRef}
        onPointerDown={onTrackDown}
        onPointerMove={onMove}
        onPointerUp={onUp}
        onPointerCancel={onUp}
      >
        <canvas ref={canvasRef} className="wave" width={width} height={TRACK_H} />
        <div className="dim" style={{ left: 0, width: `${pct(clipStart)}%` }} />
        <div className="dim" style={{ left: `${pct(clipEnd)}%`, right: 0 }} />
        {cuts.map((c, i) => {
          const selected = p.selection === "cut" && p.selectedTime !== null && p.selectedTime >= c.start && p.selectedTime < c.end;
          return (
            <div
              key={`${c.start}-${i}`}
              className={`band band-${c.kind}${selected ? " selected" : ""}`}
              style={{ left: `${pct(c.start)}%`, width: `${Math.max(0.2, pct(c.end) - pct(c.start))}%` }}
              title={`${KIND_LABEL[c.kind] ?? c.kind}${c.text ? `: ${c.text}` : ""}`}
            >
              <span>{KIND_LABEL[c.kind] ?? c.kind}</span>
            </div>
          );
        })}
        {selectedSection && (
          <div
            className="section-sel"
            style={{ left: `${pct(selectedSection.start)}%`, width: `${pct(selectedSection.end) - pct(selectedSection.start)}%` }}
          />
        )}
        {p.splits.map((s) => (
          <div key={s} className="split-line" style={{ left: `${pct(s)}%` }} />
        ))}
        <div
          className="handle start"
          role="slider"
          tabIndex={0}
          aria-label="Clip start"
          aria-valuetext={formatTime(clipStart)}
          style={{ left: `${pct(clipStart)}%` }}
          onPointerDown={(e) => handleDown("start", e)}
          onKeyDown={(e) => handleKey("start", e)}
        />
        <div
          className="handle end"
          role="slider"
          tabIndex={0}
          aria-label="Clip end"
          aria-valuetext={formatTime(clipEnd)}
          style={{ left: `${pct(clipEnd)}%` }}
          onPointerDown={(e) => handleDown("end", e)}
          onKeyDown={(e) => handleKey("end", e)}
        />
        <div className="playhead" style={{ left: `${Math.min(100, Math.max(0, pct(p.playhead)))}%` }} />
      </div>

      <div className="timeline-bar">
        <span className="muted small">Final length <strong className="text">{finalText}</strong>
          {p.cutSeconds > 0 && <> · {p.cutSeconds.toFixed(1)} s cut</>}
        </span>
        {p.warning && <span className="warn small">{p.warning}</span>}
        <span className="grow" />
        <span className="divider" aria-hidden="true" />
        <button className="btn ghost tiny" onClick={p.onSplit}>Split <kbd>S</kbd></button>
        {p.selection === "cut" && <button className="btn ghost tiny" onClick={p.onRemove}>Restore cut</button>}
        {p.selection === "section" && <button className="btn ghost tiny" onClick={p.onRemove}>Delete section</button>}
        <span className="divider" aria-hidden="true" />
        <button className="btn ghost tiny" onClick={p.onUndo} disabled={!p.canUndo}>Undo</button>
        <button className="btn ghost tiny" onClick={p.onRedo} disabled={!p.canRedo}>Redo</button>
      </div>
    </section>
  );
}

