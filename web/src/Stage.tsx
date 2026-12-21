import { useEffect, useRef, useState, type RefObject } from "react";
import { api } from "./api";
import type { Clip, View } from "./types";

type Props = {
  slug: string;
  clip: Clip;
  index: number;
  count: number;
  view: View | null;
  previewSrc: string | null;
  previewBusy: boolean;
  playing: boolean;
  playhead: number;
  videoRef: RefObject<HTMLVideoElement | null>;
  onTimeUpdate: () => void;
  onPlayingChange: (playing: boolean) => void;
  onPlayPause: () => void;
  onPrev: () => void;
  onNext: () => void;
  prev: Clip;
  next: Clip;
  renderVersion: Record<string, number>;
};

/** The three visible clips of the carousel. Neighbours are turned away; the current one plays. */
export function Stage(p: Props) {
  // Which way the carousel moved, so the new clip slides in from that side.
  const last = useRef(p.index);
  const dir = useRef<"next" | "prev">("next");
  if (last.current !== p.index) {
    const d = p.index - last.current;
    dir.current = d === 1 || d === 1 - p.count ? "next" : "prev";
    last.current = p.index;
  }
  return (
    <section className="stage" aria-label="Clip preview">
      <button className="arrow" onClick={p.onPrev} aria-label="Previous clip">‹</button>
      <button className="stage-side left" onClick={p.onPrev} aria-label={`Previous clip ${p.prev.id}`}>
        <Thumb slug={p.slug} clipId={p.prev.id} version={p.renderVersion[p.prev.id] ?? 0} />
        <span className="side-label">{p.prev.id}{p.prev.enabled ? "" : " · off"}</span>
      </button>

      <div key={p.clip.id} className={`stage-current enter-${dir.current}`}>
        <div className="phone">
          {p.previewSrc ? (
            <video
              ref={p.videoRef}
              className="player"
              src={p.previewSrc}
              playsInline
              preload="auto"
              onTimeUpdate={p.onTimeUpdate}
              onPlay={() => p.onPlayingChange(true)}
              onPause={() => p.onPlayingChange(false)}
              onClick={p.onPlayPause}
            />
          ) : (
            <div className="phone-empty">{p.previewBusy ? "Preparing preview…" : "No preview yet"}</div>
          )}
          <CaptionOverlay view={p.view} t={p.playhead} />
        </div>
        <div className="stage-meta">
          <button className="btn ghost tiny" onClick={p.onPlayPause} disabled={!p.previewSrc}>
            {p.playing ? "Pause" : "Play"} <span className="faint">Space</span>
          </button>
          <span className="muted small">
            {p.clip.id} · {p.index + 1} of {p.count}{p.clip.enabled ? "" : " · off"}
          </span>
        </div>
      </div>

      <button className="stage-side right" onClick={p.onNext} aria-label={`Next clip ${p.next.id}`}>
        <Thumb slug={p.slug} clipId={p.next.id} version={p.renderVersion[p.next.id] ?? 0} />
        <span className="side-label">{p.next.id}{p.next.enabled ? "" : " · off"}</span>
      </button>
      <button className="arrow" onClick={p.onNext} aria-label="Next clip">›</button>
    </section>
  );
}

function CaptionOverlay({ view, t }: { view: View | null; t: number }) {
  if (!view) return null;
  const shown = view.words.filter((w) => !w.cut && !w.hidden && w.text.trim() !== "");
  if (shown.length === 0) return null;
  let k = shown.findIndex((w) => t >= w.start && t < w.end);
  if (k < 0) k = shown.findIndex((w) => w.start > t);
  if (k < 0) return null;
  const group = Math.floor(k / 3) * 3;
  const words = shown.slice(group, group + 3);
  return (
    <div className="caption-overlay">
      {words.map((w, i) => (
        <span key={w.start} className={group + i === k ? "cap active" : "cap"}>{w.text}{i < words.length - 1 ? " " : ""}</span>
      ))}
    </div>
  );
}

function Thumb({ slug, clipId, version }: { slug: string; clipId: string; version: number }) {
  const [src, setSrc] = useState<string | null>(null);
  useEffect(() => {
    let url: string | null = null;
    let alive = true;
    api.thumbUrl(slug, clipId).then((u) => {
      if (alive) {
        url = u;
        setSrc(u);
      } else URL.revokeObjectURL(u);
    }).catch(() => setSrc(null));
    return () => {
      alive = false;
      if (url) URL.revokeObjectURL(url);
    };
  }, [slug, clipId, version]);
  return src ? <img src={src} alt="" /> : <span className="placeholder">Not rendered</span>;
}
