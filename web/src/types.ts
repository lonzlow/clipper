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
