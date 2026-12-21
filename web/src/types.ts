export type Cut = { start: string; end: string; reason: string };

export type Clip = {
  id: string;
  enabled: boolean;
  start: string;
  end: string;
  layout: string | null;
  content: string | null;
  hook: string;
  reason: string;
  titles: string[];
  score: number;
  keep: string[];
  extra_cuts: [string, string][];
  word_fixes: Record<string, string>;
  ai_cuts: Cut[];
  emphasis: string[];
};

export type Timeline = {
  schema_version: number;
  source: string;
  creator: string;
  default_layout: string;
  clips: Clip[];
};

export type JobSummary = {
  slug: string;
  source: string;
  creator: string;
  status: "queued" | "running" | "done" | "failed" | "incomplete";
  error: string | null;
  clips: string[];
};

export type JobDetail = JobSummary & { log: string[] };

export type RunStatus = { status: "queued" | "running" | "done" | "failed"; error: string | null; job: string | null };

export type Proposal = {
  id: string;
  start: string;
  end: string;
  ai_cuts: Cut[];
  reason: string;
};

export type Ref =
  | { type: "keep"; value: number }
  | { type: "ai"; start: number; end: number }
  | { type: "manual"; start: number; end: number };

export type ViewPart = { kind: string; start: number; end: number; ref: Ref; text: string };
export type ViewCut = { start: number; end: number; kind: string; text: string; parts: ViewPart[] };
export type ViewWord = { start: number; end: number; text: string; original: string; cut: boolean; hidden: boolean };
export type View = { id: string; start: number; end: number; words: ViewWord[]; cuts: ViewCut[]; final_length: number };
export type Preview = { clip_start: number; clip_end: number; start: number; end: number; peaks: number[] };
export type Video = {
  job: string;
  clip: string;
  source: string;
  title: string;
  length: number;
  size: number;
  rendered_at: number;
  stale: boolean | null;
};

export type Setup = { local: boolean; ffmpeg: boolean; groq: boolean; gemini: boolean };
export type Creator = { slug: string; name: string };
