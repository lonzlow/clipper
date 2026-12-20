import { useEffect, useState } from "react";
import { motion } from "motion/react";
import { toast } from "sonner";
import { api, waitForRun } from "./api";
import type { JobSummary } from "./types";

const EASE = [0.23, 1, 0.32, 1] as const;

export function JobList({ onOpen }: { onOpen: (slug: string) => void }) {
  const [jobs, setJobs] = useState<JobSummary[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [url, setUrl] = useState("");
  const [creator, setCreator] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    let alive = true;
    const load = () =>
      api.jobs().then((j) => alive && (setJobs(j), setError(null))).catch((e: Error) => alive && setError(e.message));
    load();
    const timer = setInterval(load, 5000);
    return () => {
      alive = false;
      clearInterval(timer);
    };
  }, []);

  async function start(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    try {
      const { id } = await api.newJob(url.trim(), creator.trim());
      toast("Job queued. It appears below when it starts.");
      setUrl("");
      const done = await waitForRun(id);
      if (done.status === "done" && done.job) {
        toast.success("Clips are ready.");
        onOpen(done.job);
      } else if (done.status === "failed") {
        toast.error(done.error ?? "The job failed.");
      }
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Could not start the job.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="stack-lg">
      <form className="card form" onSubmit={start}>
        <div className="form-title">
          <h1>New job</h1>
          <p className="muted">A Google Drive link shared as &ldquo;Anyone with the link&rdquo;.</p>
        </div>
        <label className="field grow">
          <span>Drive link</span>
          <input value={url} onChange={(e) => setUrl(e.target.value)} placeholder="https://drive.google.com/file/d/…" required />
        </label>
        <label className="field">
          <span>Creator</span>
          <input value={creator} onChange={(e) => setCreator(e.target.value)} placeholder="juan" pattern="[a-z0-9-]+" required />
        </label>
        <button className="btn" disabled={busy}>{busy ? "Working…" : "Start"}</button>
      </form>

      <div>
        <div className="section-head">
          <h2>Jobs</h2>
          {error && <span className="error small">{error}</span>}
        </div>
        {jobs === null && !error && <p className="muted">Loading…</p>}
        {jobs && jobs.length === 0 && <p className="muted">No jobs yet.</p>}
        <ul className="job-list">
          {jobs?.map((j, i) => (
            <motion.li
              key={j.slug}
              initial={{ opacity: 0, transform: "translateY(6px)" }}
              animate={{ opacity: 1, transform: "translateY(0px)" }}
              transition={{ duration: 0.22, ease: EASE, delay: Math.min(i, 8) * 0.03 }}
            >
              <button className="job-row" onClick={() => onOpen(j.slug)}>
                <span className="job-name">{j.source}</span>
                <span className="muted small">{j.creator}</span>
                <span className="muted small">{j.clips.length} clip{j.clips.length === 1 ? "" : "s"}</span>
                <Status status={j.status} />
              </button>
            </motion.li>
          ))}
        </ul>
      </div>
    </section>
  );
}

export function Status({ status }: { status: string }) {
  return <span className={`pill ${status}`}>{status}</span>;
}
