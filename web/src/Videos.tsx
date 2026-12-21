import { useEffect, useState } from "react";
import { toast } from "sonner";
import { api } from "./api";
import type { Video } from "./types";

function fmtLength(seconds: number): string {
  const s = Math.round(seconds);
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
}

function fmtSize(bytes: number): string {
  return `${(bytes / 1_000_000).toFixed(1)} MB`;
}

export function Videos({ onGoJobs }: { onGoJobs: () => void }) {
  const [videos, setVideos] = useState<Video[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [playing, setPlaying] = useState<{ src: string; title: string } | null>(null);

  useEffect(() => {
    api.videos().then(setVideos).catch((e: Error) => setError(e.message));
  }, []);

  useEffect(() => {
    const src = playing?.src;
    return () => {
      if (src) URL.revokeObjectURL(src);
    };
  }, [playing]);

  async function play(v: Video) {
    try {
      const src = await api.clipUrl(v.job, v.clip);
      setPlaying({ src, title: v.title });
    } catch (e) {
      toast.error(e instanceof Error ? e.message : "Could not load the video.");
    }
  }

  if (error) return <p className="error">{error}</p>;
  if (!videos) return <p className="muted">Loading…</p>;

  return (
    <section className="stack-lg">
      <div className="job-head">
        <div className="job-title">
          <h1>Videos</h1>
          <span className="muted small">Finished clips from all jobs, newest first.</span>
        </div>
      </div>

      {playing && (
        <div className="card player-card">
          <div className="section-head">
            <h2>{playing.title}</h2>
            <button className="btn ghost tiny" onClick={() => setPlaying(null)}>Close</button>
          </div>
          <video className="player" src={playing.src} controls autoPlay />
        </div>
      )}

      {videos.length === 0 && (
        <div className="card empty">
          <p>Finished clips appear here.</p>
          <button className="btn ghost" onClick={onGoJobs}>Go to Jobs</button>
        </div>
      )}

      <div className="video-grid">
        {videos.map((v) => (
          <VideoCard key={`${v.job}/${v.clip}`} v={v} onPlay={() => play(v)} />
        ))}
      </div>
    </section>
  );
}

function VideoCard({ v, onPlay }: { v: Video; onPlay: () => void }) {
  const [thumb, setThumb] = useState<string | null>(null);

  useEffect(() => {
    let url: string | null = null;
    let alive = true;
    api.thumbUrl(v.job, v.clip).then((u) => {
      if (alive) {
        url = u;
        setThumb(u);
      } else URL.revokeObjectURL(u);
    }).catch(() => undefined);
    return () => {
      alive = false;
      if (url) URL.revokeObjectURL(url);
    };
  }, [v.job, v.clip]);

  async function openOn(target: "player" | "folder") {
    try {
      await api.openClip(v.job, v.clip, target);
      toast.success(target === "player" ? "Opened in your video player." : "Opened the folder.");
    } catch (e) {
      toast.error(e instanceof Error ? e.message : "Could not open the file.");
    }
  }

  async function download() {
    try {
      const blob = await api.downloadClip(v.job, v.clip);
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `${v.job}-${v.clip}.mp4`;
      a.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (e) {
      toast.error(e instanceof Error ? e.message : "Download failed.");
    }
  }

  return (
    <article className="card video-card">
      <button className="video-thumb" onClick={onPlay} aria-label={`Play ${v.title}`}>
        {thumb ? <img src={thumb} alt="" /> : <span className="placeholder">No preview</span>}
      </button>
      <div className="video-body">
        <h2 className="video-title">{v.title}</h2>
        <span className="muted small">{v.source} · {v.clip} · {fmtLength(v.length)} · {fmtSize(v.size)}</span>
        {v.stale === true && <span className="pill">Edited since render</span>}
        <div className="card-actions">
          <button className="btn" onClick={() => openOn("player")}>Open video</button>
          <div className="link-row">
            <button className="link" onClick={() => openOn("folder")}>Show in folder</button>
            <button className="link" onClick={download}>Download</button>
          </div>
        </div>
      </div>
    </article>
  );
}
