import { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";
import { api, waitForRun } from "./api";
import { ClipCard } from "./ClipCard";
import { Status } from "./JobList";
import type { Clip, JobDetail, Timeline } from "./types";

export function JobView({ slug, onBack }: { slug: string; onBack: () => void }) {
  const [job, setJob] = useState<JobDetail | null>(null);
  const [review, setReview] = useState<string | null>(null);
  const [saved, setSaved] = useState<Timeline | null>(null);
  const [draft, setDraft] = useState<Timeline | null>(null);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadTimeline = useCallback(async () => {
    const tl = await api.timeline(slug);
    setSaved(tl);
    setDraft(tl);
  }, [slug]);

  useEffect(() => {
    let alive = true;
    const refresh = () =>
      api.job(slug).then((j) => alive && setJob(j)).catch((e: Error) => alive && setError(e.message));
    refresh();
    loadTimeline().catch(() => undefined);
    api.review(slug).then((t) => alive && setReview(t)).catch(() => alive && setReview(null));
    const timer = setInterval(refresh, 3000);
    return () => {
      alive = false;
      clearInterval(timer);
    };
  }, [slug, loadTimeline]);

  const dirty = draft !== null && saved !== null && JSON.stringify(draft) !== JSON.stringify(saved);
  const running = job?.status === "queued" || job?.status === "running";

  function updateClip(next: Clip) {
    setDraft((d) => (d ? { ...d, clips: d.clips.map((c) => (c.id === next.id ? next : c)) } : d));
  }

  async function save(): Promise<boolean> {
    if (!draft) return false;
    setSaving(true);
    try {
      const res = await api.saveTimeline(slug, draft);
      setSaved(draft);
      toast.success("Saved.");
      res.warnings.forEach((w) => toast(w));
      return true;
    } catch (e) {
      toast.error(e instanceof Error ? e.message : "Could not save.");
      return false;
    } finally {
      setSaving(false);
    }
  }

  async function render(clip: Clip) {
    if (dirty && !(await save())) return;
    try {
      const { id } = await api.render(slug, clip.id);
      toast(`Rendering ${clip.id}…`);
      const done = await waitForRun(id);
      if (done.status === "done") {
        toast.success(`${clip.id} re-rendered.`);
        setVersion((v) => ({ ...v, [clip.id]: (v[clip.id] ?? 0) + 1 }));
      } else {
        toast.error(done.error ?? "Render failed.");
      }
    } catch (e) {
      toast.error(e instanceof Error ? e.message : "Render failed.");
    }
  }

  const [version, setVersion] = useState<Record<string, number>>({});

  if (error && !job) {
    return (
      <section className="stack">
        <button className="btn ghost" onClick={onBack}>Back</button>
        <p className="error">{error}</p>
      </section>
    );
  }
  if (!job || !draft) return <p className="muted">Loading…</p>;

  return (
    <section className="stack-lg">
      <div className="job-head">
        <button className="btn ghost" onClick={onBack}>Jobs</button>
        <div className="job-title">
          <h1>{job.source}</h1>
          <span className="muted small">creator {job.creator}</span>
        </div>
        <Status status={job.status} />
        <button className="btn" onClick={save} disabled={!dirty || saving}>
          {saving ? "Saving…" : dirty ? "Save changes" : "Saved"}
        </button>
      </div>

      {job.error && <p className="error">{job.error}</p>}

      {running && (
        <div className="card">
          <div className="section-head"><h2>Working</h2><span className="muted small">updates every 3 s</span></div>
          <pre className="log">{job.log.slice(-8).join("\n") || "Starting…"}</pre>
        </div>
      )}

      {draft.clips.length === 0 && !running && <p className="muted">No clips yet.</p>}
      <div className="clip-grid">
        {draft.clips.map((clip) => (
          <ClipCard
            key={clip.id}
            slug={slug}
            clip={clip}
            version={version[clip.id] ?? 0}
            disabled={running || saving}
            onChange={updateClip}
            onRender={() => render(clip)}
            onTightened={(next) => updateClip(next)}
          />
        ))}
      </div>

      {review && (
        <details className="card">
          <summary className="section-head"><h2>Review notes</h2></summary>
          <pre className="review">{review}</pre>
        </details>
      )}
    </section>
  );
}
