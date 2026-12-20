import { useEffect, useState } from "react";
import { motion } from "motion/react";
import { toast } from "sonner";
import { api } from "./api";
import { clipLength, formatTime, nudge, parseTime } from "./time";
import type { Clip, Proposal } from "./types";

const EASE = [0.23, 1, 0.32, 1] as const;

type Props = {
  slug: string;
  clip: Clip;
  version: number;
  disabled: boolean;
  onChange: (c: Clip) => void;
  onRender: () => void;
  onTightened: (c: Clip) => void;
};

export function ClipCard({ slug, clip, version, disabled, onChange, onRender, onTightened }: Props) {
  const [src, setSrc] = useState<string | null>(null);
  const [proposal, setProposal] = useState<Proposal | null>(null);
  const [tightening, setTightening] = useState(false);
  const [startText, setStartText] = useState(clip.start);
  const [endText, setEndText] = useState(clip.end);

  useEffect(() => {
    let url: string | null = null;
    let alive = true;
    api.clipUrl(slug, clip.id).then((u) => {
      if (alive) {
        url = u;
        setSrc(u);
      } else URL.revokeObjectURL(u);
    }).catch(() => setSrc(null));
    return () => {
      alive = false;
      if (url) URL.revokeObjectURL(url);
    };
  }, [slug, clip.id, version]);

  useEffect(() => {
    setStartText(clip.start);
    setEndText(clip.end);
  }, [clip.start, clip.end]);

  const length = clipLength(startText, endText);
  const badLength = length !== null && (length < 20 || length > 60);

  function commit(field: "start" | "end", text: string) {
    const t = parseTime(text);
    if (t === null) {
      toast.error(`${field} must look like 00:01:23.45`);
      if (field === "start") setStartText(clip.start);
      else setEndText(clip.end);
      return;
    }
    const formatted = formatTime(t);
    if (formatted !== clip[field]) onChange({ ...clip, [field]: formatted });
    if (field === "start") setStartText(formatted);
    else setEndText(formatted);
  }

  function nudgeField(field: "start" | "end", delta: number) {
    const current = field === "start" ? startText : endText;
    const next = nudge(current, delta);
    commit(field, next);
  }

  async function tighten() {
    setTightening(true);
    try {
      setProposal(await api.tighten(slug, clip.id));
    } catch (e) {
      toast.error(e instanceof Error ? e.message : "Tighten failed.");
    } finally {
      setTightening(false);
    }
  }

  function accept() {
    if (!proposal) return;
    onTightened({
      ...clip,
      start: proposal.start,
      end: proposal.end,
      ai_cuts: proposal.ai_cuts,
    });
    setProposal(null);
    toast.success(`${clip.id} updated. Save, then re-render.`);
  }

  return (
    <motion.article
      className={`card clip ${clip.enabled ? "" : "off"}`}
      initial={{ opacity: 0, transform: "translateY(8px)" }}
      animate={{ opacity: 1, transform: "translateY(0px)" }}
      transition={{ duration: 0.24, ease: EASE }}
    >
      <div className="clip-media">
        {src ? <video src={src} controls preload="metadata" playsInline /> : <div className="placeholder">No preview yet</div>}
      </div>

      <div className="clip-body">
        <header className="clip-head">
          <h2>{clip.id}</h2>
          <label className="toggle">
            <input type="checkbox" checked={clip.enabled} onChange={(e) => onChange({ ...clip, enabled: e.target.checked })} />
            <span>Enabled</span>
          </label>
          <span className="muted small">score {clip.score}</span>
        </header>

        {clip.hook && <p className="hook">{clip.hook}</p>}

        <div className="times">
          <TimeField label="Start" value={startText} onChange={setStartText} onBlur={() => commit("start", startText)}
            onNudge={(d) => nudgeField("start", d)} disabled={disabled} />
          <TimeField label="End" value={endText} onChange={setEndText} onBlur={() => commit("end", endText)}
            onNudge={(d) => nudgeField("end", d)} disabled={disabled} />
        </div>
        <p className={`small ${badLength ? "warn" : "muted"}`}>
          {length === null ? "Fix the times above" : `${length.toFixed(1)} s`}
          {badLength && " (outside the 20–60 s guideline)"}
        </p>

        {clip.ai_cuts.length > 0 && (
          <div className="cuts">
            <span className="small muted">AI cuts</span>
            {clip.ai_cuts.map((c, i) => (
              <div className="cut" key={`${c.start}-${i}`}>
                <span className="mono small">{c.start} → {c.end}</span>
                <span className="small muted">{c.reason.replace("_", " ")}</span>
                <button className="btn tiny ghost" onClick={() => onChange({ ...clip, ai_cuts: clip.ai_cuts.filter((_, j) => j !== i) })}>
                  Remove
                </button>
              </div>
            ))}
          </div>
        )}

        {proposal && (
          <div className="proposal">
            <span className="small muted">AI suggestion</span>
            <p className="mono small">{clip.start} → {clip.end}  ⇒  {proposal.start} → {proposal.end}</p>
            <p className="small">{proposal.reason}</p>
            <div className="row end">
              <button className="btn ghost" onClick={() => setProposal(null)}>Dismiss</button>
              <button className="btn" onClick={accept}>Accept</button>
            </div>
          </div>
        )}

        <div className="row">
          <button className="btn ghost" onClick={tighten} disabled={disabled || tightening}>
            {tightening ? "Asking AI…" : "Tighten with AI"}
          </button>
          <button className="btn" onClick={onRender} disabled={disabled || badLength || length === null}>
            Re-render
          </button>
        </div>
      </div>
    </motion.article>
  );
}

function TimeField(props: {
  label: string;
  value: string;
  onChange: (v: string) => void;
  onBlur: () => void;
  onNudge: (delta: number) => void;
  disabled: boolean;
}) {
  return (
    <div className="time">
      <span className="small muted">{props.label}</span>
      <div className="time-input">
        <button className="btn tiny ghost" onClick={() => props.onNudge(-0.5)} disabled={props.disabled} aria-label={`${props.label} back half a second`}>−0.5</button>
        <input className="mono" value={props.value} onChange={(e) => props.onChange(e.target.value)}
          onBlur={props.onBlur} onKeyDown={(e) => e.key === "Enter" && props.onBlur()} disabled={props.disabled} />
        <button className="btn tiny ghost" onClick={() => props.onNudge(0.5)} disabled={props.disabled} aria-label={`${props.label} forward half a second`}>+0.5</button>
      </div>
    </div>
  );
}
