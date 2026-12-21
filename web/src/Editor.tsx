import { useEffect, useRef, useState } from "react";
import { toast } from "sonner";
import { api, waitForRun } from "./api";
import { Status } from "./JobList";
import { SidePanel } from "./SidePanel";
import { Stage } from "./Stage";
import { TimelineBar } from "./Timeline";
import {
  bandAt, carouselIndex, deleteSection, emptyHistory, type History, lengthWarning, nextKept, pushHistory,
  redo, restoreParts, sectionsFrom, trimEnd, trimStart, undo,
} from "./editState";
import { parseTime } from "./time";
import type { Clip, JobDetail, Preview, Timeline, View } from "./types";

type Handle = "start" | "end";

function replaceClip(tl: Timeline, next: Clip): Timeline {
  return { ...tl, clips: tl.clips.map((c) => (c.id === next.id ? next : c)) };
}

export function Editor({ slug, onBack }: { slug: string; onBack: () => void }) {
  const [job, setJob] = useState<JobDetail | null>(null);
  const [saved, setSaved] = useState<Timeline | null>(null);
  const [draft, setDraft] = useState<Timeline | null>(null);
  const [index, setIndex] = useState(0);
  const [histories, setHistories] = useState<Record<string, History>>({});
  const [splits, setSplits] = useState<Record<string, number[]>>({});
  const [view, setView] = useState<View | null>(null);
  const [preview, setPreview] = useState<Preview | null>(null);
  const [previewSrc, setPreviewSrc] = useState<string | null>(null);
  const [previewBusy, setPreviewBusy] = useState(false);
  const [renderVersion, setRenderVersion] = useState<Record<string, number>>({});
  const [selectedTime, setSelectedTime] = useState<number | null>(null);
  const [playhead, setPlayhead] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [saving, setSaving] = useState(false);
  const [rendering, setRendering] = useState(false);
  const [editingWord, setEditingWord] = useState<number | null>(null);
  const [tab, setTab] = useState<"captions" | "details">("captions");
  const [error, setError] = useState<string | null>(null);

  const videoRef = useRef<HTMLVideoElement>(null);
  const draftRef = useRef<Timeline | null>(null);
  const editBase = useRef<Clip | null>(null);
  const srcRef = useRef<string | null>(null);

  const clip = draft && draft.clips[index] ? draft.clips[index] : null;
  draftRef.current = draft;
  const clipRef = useRef<Clip | null>(null);
  clipRef.current = clip;
  const savedClip = saved?.clips.find((c) => c.id === clip?.id) ?? null;
  const dirty = draft !== null && saved !== null && JSON.stringify(draft) !== JSON.stringify(saved);
  const running = job?.status === "queued" || job?.status === "running";
  const history = clip ? histories[clip.id] ?? emptyHistory : emptyHistory;
  const clipStart = clip ? parseTime(clip.start) ?? 0 : 0;
  const clipEnd = clip ? parseTime(clip.end) ?? 0 : 0;
  const previewStart = preview ? preview.start : Math.max(0, clipStart - 15);
  const previewEnd = preview ? preview.end : clipEnd + 15;
  const selection: "cut" | "section" | null = (() => {
    if (!clip || !view || selectedTime === null) return null;
    if (bandAt(view.cuts, selectedTime)) return "cut";
    return sectionsFrom(clip, splits[clip.id] ?? []).some((s) => selectedTime >= s.start && selectedTime < s.end)
      ? "section" : null;
  })();

  // ---- data ----
  useEffect(() => {
    let alive = true;
    const refresh = () =>
      api.job(slug).then((j) => alive && setJob(j)).catch((e: Error) => alive && setError(e.message));
    refresh();
    const timer = setInterval(refresh, 3000);
    return () => {
      alive = false;
      clearInterval(timer);
    };
  }, [slug]);

  const jobStatus = job?.status;
  const wasRunning = useRef(false);
  useEffect(() => {
    if (!jobStatus) return;
    const isRunning = jobStatus === "queued" || jobStatus === "running";
    const finished = wasRunning.current && !isRunning;
    wasRunning.current = isRunning;
    if (isRunning) return;
    if (draftRef.current === null || (finished && draftRef.current && !dirtyNow())) {
      api.timeline(slug).then((tl) => {
        setSaved(tl);
        setDraft(tl);
      }).catch(() => undefined);
    }
    // dirtyNow reads the latest state without re-running the effect
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [jobStatus, slug]);

  function dirtyNow(): boolean {
    return draftRef.current !== null && saved !== null && JSON.stringify(draftRef.current) !== JSON.stringify(saved);
  }

  // The view (words, cut bands, final length) follows the clip; 150 ms debounce while dragging.
  const clipKey = clip ? JSON.stringify(clip) : "";
  useEffect(() => {
    if (!clip) return;
    let alive = true;
    const t = setTimeout(() => {
      api.view(slug, clip).then((v) => alive && setView(v)).catch((e: Error) => alive && toast.error(e.message));
    }, 150);
    return () => {
      alive = false;
      clearTimeout(t);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [slug, clipKey]);

  // Preview copy: made from the saved clip. Rebuilt when the saved range changes.
  const cid = clip?.id;
  const sStart = savedClip?.start;
  const sEnd = savedClip?.end;
  useEffect(() => {
    if (!cid || !sStart || !sEnd || running) return;
    let alive = true;
    setPreview(null);
    (async () => {
      setPreviewBusy(true);
      let meta = await api.previewMeta(slug, cid);
      const want = [parseTime(sStart) ?? 0, parseTime(sEnd) ?? 0];
      const fresh = meta !== null && Math.abs(meta.clip_start - want[0]) < 0.01 && Math.abs(meta.clip_end - want[1]) < 0.01;
      if (!fresh) {
        const { id } = await api.preparePreview(slug, cid);
        const done = await waitForRun(id);
        if (!alive) return;
        if (done.status !== "done") throw new Error(done.error ?? "Preview failed.");
        meta = await api.previewMeta(slug, cid);
      }
      if (!alive) return;
      const src = meta ? await api.previewUrl(slug, cid) : null;
      if (!alive) {
        if (src) URL.revokeObjectURL(src);
        return;
      }
      if (srcRef.current) URL.revokeObjectURL(srcRef.current);
      srcRef.current = src;
      setPreview(meta);
      setPreviewSrc(src);
      setPreviewBusy(false);
    })().catch((e: Error) => {
      if (alive) {
        setPreviewBusy(false);
        toast.error(e.message);
      }
    });
    return () => {
      alive = false;
    };
  }, [slug, cid, sStart, sEnd, running]);

  useEffect(() => () => {
    if (srcRef.current) URL.revokeObjectURL(srcRef.current);
  }, []);

  // Warn before leaving with unsaved edits.
  useEffect(() => {
    if (!dirty) return;
    const warn = (e: BeforeUnloadEvent) => {
      e.preventDefault();
    };
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [dirty]);

  // ---- edits ----
  function liveEdit(mutator: (c: Clip) => Clip) {
    if (!clipRef.current) return;
    if (!editBase.current) editBase.current = clipRef.current;
    setDraft((d) => {
      if (!d) return d;
      const current = d.clips.find((c) => c.id === clipRef.current?.id);
      return current ? replaceClip(d, mutator(current)) : d;
    });
  }

  function endEdit() {
    const before = editBase.current;
    editBase.current = null;
    const now = clipRef.current;
    if (!before || !now || JSON.stringify(before) === JSON.stringify(now)) return;
    setHistories((h) => ({ ...h, [now.id]: pushHistory(h[now.id] ?? emptyHistory, before) }));
  }

  function edit(mutator: (c: Clip) => Clip) {
    const before = clipRef.current;
    if (!before) return;
    const next = mutator(before);
    if (JSON.stringify(next) === JSON.stringify(before)) return;
    setHistories((h) => ({ ...h, [before.id]: pushHistory(h[before.id] ?? emptyHistory, before) }));
    setDraft((d) => (d ? replaceClip(d, next) : d));
  }

  function doUndo() {
    if (!clip) return;
    const r = undo(history, clip);
    if (!r) return;
    setHistories((h) => ({ ...h, [clip.id]: r.h }));
    setDraft((d) => (d ? replaceClip(d, r.clip) : d));
  }

  function doRedo() {
    if (!clip) return;
    const r = redo(history, clip);
    if (!r) return;
    setHistories((h) => ({ ...h, [clip.id]: r.h }));
    setDraft((d) => (d ? replaceClip(d, r.clip) : d));
  }

  function removeAt(t: number) {
    if (!clip || !view) return;
    const band = bandAt(view.cuts, t);
    if (band) {
      edit((c) => restoreParts(c, band.parts));
      setSelectedTime(null);
      return;
    }
    const section = sectionsFrom(clip, splits[clip.id] ?? []).find((s) => t >= s.start && t < s.end);
    if (section) {
      const whole = section.start <= clipStart + 0.01 && section.end >= clipEnd - 0.01;
      if (whole) {
        toast("Split the clip first to delete part of it.");
        return;
      }
      edit((c) => deleteSection(c, section.start, section.end));
      setSelectedTime(null);
    }
  }

  function split() {
    if (!clip || playhead <= clipStart + 0.1 || playhead >= clipEnd - 0.1) return;
    const t = playhead;
    setSplits((s) => ({ ...s, [clip.id]: [...(s[clip.id] ?? []), t] }));
  }

  function trimHandle(handle: Handle, t: number) {
    liveEdit((c) => (handle === "start" ? trimStart(c, t, previewStart) : trimEnd(c, t, previewEnd)));
  }

  function nudge(handle: Handle, delta: number) {
    if (!clip) return;
    const base = handle === "start" ? clipStart : clipEnd;
    edit((c) => (handle === "start" ? trimStart(c, base + delta, previewStart) : trimEnd(c, base + delta, previewEnd)));
  }

  // ---- playback ----
  function seekTo(t: number) {
    const v = videoRef.current;
    if (!v) return;
    const target = view ? nextKept(view.cuts, t, clipEnd) : t;
    v.currentTime = Math.max(0, target - previewStart);
    setPlayhead(target);
  }

  function onTimeUpdate() {
    const v = videoRef.current;
    if (!v || !clip) return;
    const t = previewStart + v.currentTime;
    if (t >= clipEnd) {
      v.pause();
      v.currentTime = Math.max(0, clipStart - previewStart);
      setPlayhead(clipStart);
      return;
    }
    if (t < clipStart) {
      v.currentTime = Math.max(0, clipStart - previewStart);
      setPlayhead(clipStart);
      return;
    }
    if (view) {
      const band = bandAt(view.cuts, t);
      if (band) {
        v.currentTime = Math.max(0, Math.min(band.end, clipEnd) - previewStart);
        setPlayhead(Math.min(band.end, clipEnd));
        return;
      }
    }
    setPlayhead(t);
  }

  function togglePlay() {
    const v = videoRef.current;
    if (!v || !clip || !previewSrc) return;
    if (!v.paused) {
      v.pause();
      return;
    }
    if (playhead < clipStart || playhead >= clipEnd) seekTo(clipStart);
    else if (view && bandAt(view.cuts, playhead)) seekTo(playhead);
    void v.play();
  }

  function go(delta: number) {
    if (!draft) return;
    videoRef.current?.pause();
    setIndex(carouselIndex(index, delta, draft.clips.length));
    setSelectedTime(null);
    setView(null);
    setEditingWord(null);
  }

  // ---- save and render ----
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

  async function renderClip() {
    if (!clip) return;
    if (dirty && !(await save())) return;
    setRendering(true);
    try {
      const { id } = await api.render(slug, clip.id);
      toast(`Rendering ${clip.id}…`);
      const done = await waitForRun(id);
      if (done.status === "done") {
        toast.success(`${clip.id} rendered.`);
        setRenderVersion((v) => ({ ...v, [clip.id]: (v[clip.id] ?? 0) + 1 }));
      } else {
        toast.error(done.error ?? "Render failed.");
      }
    } catch (e) {
      toast.error(e instanceof Error ? e.message : "Render failed.");
    } finally {
      setRendering(false);
    }
  }

  function goBack() {
    if (dirty && !window.confirm("You have unsaved edits. Leave without saving?")) return;
    onBack();
  }

  // ---- keyboard ----
  useEffect(() => {
    function onKey(e: KeyboardEvent) {
      const el = e.target as HTMLElement | null;
      if (el && (el.tagName === "INPUT" || el.tagName === "TEXTAREA" || el.isContentEditable)) return;
      if (!clip) return;
      const mod = e.ctrlKey || e.metaKey;
      const key = e.key.toLowerCase();
      if (mod && key === "z" && !e.shiftKey) {
        e.preventDefault();
        doUndo();
      } else if (mod && (key === "y" || (key === "z" && e.shiftKey))) {
        e.preventDefault();
        doRedo();
      } else if (e.key === " ") {
        e.preventDefault();
        togglePlay();
      } else if (key === "s" && !mod) {
        e.preventDefault();
        split();
      } else if ((e.key === "Delete" || e.key === "Backspace") && selectedTime !== null) {
        e.preventDefault();
        removeAt(selectedTime);
      } else if (e.key === "PageDown") {
        e.preventDefault();
        go(1);
      } else if (e.key === "PageUp") {
        e.preventDefault();
        go(-1);
      }
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  });

  // ---- render ----
  if (error && !job) {
    return (
      <section className="stack">
        <button className="btn ghost" onClick={onBack}>Back</button>
        <p className="error">{error}</p>
      </section>
    );
  }
  if (!job || draft === null) return <p className="muted">Loading…</p>;

  if (running) {
    return (
      <section className="stack-lg">
        <div className="job-head">
          <button className="btn ghost" onClick={goBack}>Jobs</button>
          <div className="job-title"><h1>{job.source}</h1><span className="muted small">creator {job.creator}</span></div>
          <Status status={job.status} />
        </div>
        <div className="card">
          <div className="section-head"><h2>Working</h2><span className="muted small">updates every 3 s</span></div>
          <pre className="log">{job.log.slice(-8).join("\n") || "Starting…"}</pre>
        </div>
      </section>
    );
  }

  if (!clip) {
    return (
      <section className="stack">
        <button className="btn ghost" onClick={goBack}>Jobs</button>
        <p className="muted">No clips yet.</p>
      </section>
    );
  }

  const prevClip = draft.clips[carouselIndex(index, -1, draft.clips.length)];
  const nextClip = draft.clips[carouselIndex(index, 1, draft.clips.length)];
  const warning = lengthWarning(view);
  const cutSeconds = view ? view.cuts.reduce((n, c) => n + (c.end - c.start), 0) : 0;

  return (
    <section className="editor">
      <header className="editor-head">
        <button className="btn ghost" onClick={goBack}>Jobs</button>
        <div className="job-title">
          <h1>{job.source}</h1>
          <span className="muted small">creator {job.creator} · {clip.id} · {index + 1} of {draft.clips.length}</span>
        </div>
        <Status status={job.status} />
        <button className="btn ghost" onClick={save} disabled={!dirty || saving}>
          {saving ? "Saving…" : dirty ? "Save changes" : "Saved"}
        </button>
        <button className="btn" onClick={renderClip} disabled={rendering || saving}>
          {rendering ? "Rendering…" : "Render clip"}
        </button>
      </header>

      <div className="editor-body">
        <Stage
          slug={slug}
          clip={clip}
          index={index}
          count={draft.clips.length}
          view={view}
          previewSrc={previewSrc}
          previewBusy={previewBusy}
          playing={playing}
          playhead={playhead}
          videoRef={videoRef}
          onTimeUpdate={onTimeUpdate}
          onPlayingChange={setPlaying}
          onPlayPause={togglePlay}
          onPrev={() => go(-1)}
          onNext={() => go(1)}
          prev={prevClip}
          next={nextClip}
          renderVersion={renderVersion}
        />
        <SidePanel
          slug={slug}
          clip={clip}
          view={view}
          tab={tab}
          onTab={setTab}
          playhead={playhead}
          onSeek={seekTo}
          editingWord={editingWord}
          onOpenWord={(start) => {
            endEdit();
            setEditingWord(start);
          }}
          onCloseWord={() => {
            endEdit();
            setEditingWord(null);
          }}
          onLiveEdit={liveEdit}
          onEndEdit={endEdit}
          onEdit={edit}
          onRender={renderClip}
          rendering={rendering}
        />
      </div>

      <TimelineBar
        clip={clip}
        view={view}
        from={previewStart}
        to={previewEnd}
        peaks={preview?.peaks ?? []}
        splits={splits[clip.id] ?? []}
        selectedTime={selectedTime}
        selection={selection}
        playhead={playhead}
        finalLength={view?.final_length ?? null}
        cutSeconds={cutSeconds}
        warning={warning}
        canUndo={history.past.length > 0}
        canRedo={history.future.length > 0}
        onSeek={(t) => {
          seekTo(t);
          setSelectedTime(t);
        }}
        onTrimBegin={() => {
          if (!editBase.current && clipRef.current) editBase.current = clipRef.current;
        }}
        onTrimMove={trimHandle}
        onTrimEnd={(handle, t) => {
          trimHandle(handle, t);
          endEdit();
        }}
        onTrimKey={nudge}
        onRemove={() => selectedTime !== null && removeAt(selectedTime)}
        onSplit={split}
        onUndo={doUndo}
        onRedo={doRedo}
      />
    </section>
  );
}
