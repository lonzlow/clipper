import { useState } from "react";
import { toast } from "sonner";
import { api } from "./api";
import { setWordText, toggleEmphasis } from "./editState";
import type { Clip, Cut, Proposal, View, ViewWord } from "./types";

type Props = {
  slug: string;
  clip: Clip;
  view: View | null;
  tab: "captions" | "details";
  onTab: (t: "captions" | "details") => void;
  playhead: number;
  onSeek: (t: number) => void;
  editingWord: number | null;
  onOpenWord: (start: number | null) => void;
  onCloseWord: () => void;
  onLiveEdit: (mutator: (c: Clip) => Clip) => void;
  onEndEdit: () => void;
  onEdit: (mutator: (c: Clip) => Clip) => void;
  onRender: () => void;
  rendering: boolean;
};

export function SidePanel(p: Props) {
  return (
    <aside className="side" aria-label="Clip settings">
      <QuickActions {...p} />
      <div className="tabs" role="tablist">
        <button role="tab" aria-selected={p.tab === "captions"} className="tab"
          onClick={() => p.onTab("captions")}>Captions</button>
        <button role="tab" aria-selected={p.tab === "details"} className="tab"
          onClick={() => p.onTab("details")}>Details</button>
      </div>
      {p.tab === "captions" ? <CaptionsTab {...p} /> : <DetailsTab {...p} />}
    </aside>
  );
}

function QuickActions({ slug, clip, onEdit, onEndEdit, onRender, rendering }: Props) {
  const [proposal, setProposal] = useState<Proposal | null>(null);
  const [tightening, setTightening] = useState(false);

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
    const ai: Cut[] = proposal.ai_cuts.map((c) => ({ start: c.start, end: c.end, reason: c.reason }));
    onEdit((c) => ({ ...c, start: proposal.start, end: proposal.end, ai_cuts: ai }));
    setProposal(null);
    onEndEdit();
  }

  return (
    <div className="quick">
      <div className="row">
        <button className="btn tiny" onClick={onRender} disabled={rendering}>
          {rendering ? "Rendering…" : "Re-render"}
        </button>
        <button className="btn ghost tiny" onClick={tighten} disabled={tightening}>
          {tightening ? "Asking the AI…" : "Tighten with AI"}
        </button>
      </div>
      {proposal && (
        <div className="proposal">
          <span className="small">Suggested {proposal.start} → {proposal.end}, {proposal.ai_cuts.length} cut(s)</span>
          <span className="muted small">{proposal.reason}</span>
          <div className="row">
            <button className="btn tiny" onClick={accept}>Accept</button>
            <button className="btn ghost tiny" onClick={() => setProposal(null)}>Dismiss</button>
          </div>
        </div>
      )}
    </div>
  );
}

function CaptionsTab(p: Props) {
  if (!p.view) return <p className="muted small">Loading words…</p>;
  const word = p.editingWord === null ? undefined : p.view.words.find((w) => w.start === p.editingWord);
  return (
    <div className="captions">
      <p className="muted small hint">Click a word to jump to it and edit it. Struck words are cut. Faded words are hidden.</p>
      <div className="words">
        {p.view.words.map((w) => {
          const active = p.playhead >= w.start && p.playhead < w.end;
          const edited = w.text !== w.original;
          const cls = ["word", w.cut && "cut", w.hidden && "hidden", active && "active", edited && "edited",
            p.editingWord === w.start && "open"].filter(Boolean).join(" ");
          return (
            <button key={w.start} className={cls} onClick={() => {
              p.onSeek(w.start);
              p.onOpenWord(w.start);
            }}>
              {w.hidden ? w.original : w.text}
            </button>
          );
        })}
      </div>
      {word && (
        <WordBox
          key={word.start}
          word={word}
          emphasised={p.clip.emphasis.some((e) => sameTime(e, word.start))}
          onText={(text) => p.onLiveEdit((c) => setWordText(c, word.start, word.original, text))}
          onEmphasis={() => p.onLiveEdit((c) => toggleEmphasis(c, word.start))}
          onDone={() => p.onCloseWord()}
        />
      )}
    </div>
  );
}

function sameTime(text: string, t: number): boolean {
  const [h, m, s] = text.split(":");
  const secs = Number(h) * 3600 + Number(m) * 60 + Number(s);
  return Math.abs(secs - t) < 0.02;
}

function WordBox({ word, emphasised, onText, onEmphasis, onDone }: {
  word: ViewWord;
  emphasised: boolean;
  onText: (text: string) => void;
  onEmphasis: () => void;
  onDone: () => void;
}) {
  const [text, setText] = useState(word.hidden ? "" : word.text);
  const hidden = text === "";
  return (
    <div className="word-box" role="dialog" aria-label={`Edit word ${word.original}`}>
      <label className="field">
        <span>Word (heard as “{word.original}”)</span>
        <input value={text} onChange={(e) => {
          setText(e.target.value);
          onText(e.target.value);
        }} placeholder="Hidden" />
      </label>
      <div className="row">
        <button className="btn ghost tiny" onClick={onEmphasis}>{emphasised ? "Remove emphasis" : "Emphasise"}</button>
        <button className="btn ghost tiny" onClick={() => {
          const next = hidden ? word.original : "";
          setText(next);
          onText(next);
        }}>{hidden ? "Show word" : "Hide word"}</button>
        <span className="grow" />
        <button className="btn tiny" onClick={onDone}>Done</button>
      </div>
    </div>
  );
}

function DetailsTab({ clip, onEdit }: Props) {
  const score = clip.score ? `${clip.score} of 10` : "not scored";
  return (
    <div className="details">
      <label className="toggle">
        <input type="checkbox" checked={clip.enabled} onChange={(e) => {
          const enabled = e.target.checked;
          onEdit((c) => ({ ...c, enabled }));
        }} />
        Include in output
      </label>
      <div className="detail-block">
        <span className="muted small">Hook</span>
        <p className="hook">{clip.hook || "No hook."}</p>
      </div>
      <div className="detail-block">
        <span className="muted small">Why the AI picked it · {score}</span>
        <p className="small">{clip.reason || "No reason recorded."}</p>
      </div>
      <div className="detail-block">
        <span className="muted small">Titles</span>
        {clip.titles.length === 0 && <p className="small muted">No titles.</p>}
        {clip.titles.map((t) => (
          <div key={t} className="title-row">
            <span className="small">{t}</span>
            <button className="btn ghost tiny" onClick={() => {
              void navigator.clipboard?.writeText(t);
              toast("Copied.");
            }}>Copy</button>
          </div>
        ))}
      </div>
      <div className="detail-block">
      </div>
    </div>
  );
}
