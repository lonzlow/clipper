import type { JobDetail, JobSummary, Proposal, RunStatus, Timeline } from "./types";

const BASE_KEY = "clipper.apiBase";
const TOKEN_KEY = "clipper.token";

export type Settings = { base: string; token: string };

export function loadSettings(): Settings {
  return {
    base: localStorage.getItem(BASE_KEY) ?? "",
    token: localStorage.getItem(TOKEN_KEY) ?? "",
  };
}

export function saveSettings(s: Settings): void {
  localStorage.setItem(BASE_KEY, s.base.trim().replace(/\/+$/, ""));
  localStorage.setItem(TOKEN_KEY, s.token.trim());
}

export class ApiError extends Error {
  constructor(message: string, public status: number) {
    super(message);
  }
}

async function request(path: string, init: RequestInit = {}): Promise<Response> {
  const s = loadSettings();
  if (!s.base || !s.token) throw new ApiError("Set the backend address and token first.", 0);
  const headers = new Headers(init.headers);
  headers.set("Authorization", `Bearer ${s.token}`);
  if (init.body !== undefined) headers.set("Content-Type", "application/json");
  let res: Response;
  try {
    res = await fetch(s.base + path, { ...init, headers });
  } catch {
    throw new ApiError("Can't reach the laptop. Is `clipper serve` and the tunnel running?", 0);
  }
  if (!res.ok) {
    let detail = res.statusText || `HTTP ${res.status}`;
    try {
      const body = await res.json();
      if (typeof body.detail === "string") detail = body.detail;
    } catch {
      /* not JSON */
    }
    throw new ApiError(detail, res.status);
  }
  return res;
}

async function json<T>(path: string, init?: RequestInit): Promise<T> {
  return (await request(path, init)).json() as Promise<T>;
}

export const api = {
  health: () => json<{ ok: boolean }>("/health"),
  jobs: () => json<JobSummary[]>("/jobs"),
  job: (slug: string) => json<JobDetail>(`/jobs/${slug}`),
  review: async (slug: string) => (await request(`/jobs/${slug}/review`)).text(),
  timeline: (slug: string) => json<Timeline>(`/jobs/${slug}/timeline`),
  saveTimeline: (slug: string, tl: Timeline) =>
    json<{ ok: boolean; warnings: string[] }>(`/jobs/${slug}/timeline`, { method: "PUT", body: JSON.stringify(tl) }),
  newJob: (drive_url: string, creator: string) =>
    json<{ id: string }>("/jobs", { method: "POST", body: JSON.stringify({ drive_url, creator }) }),
  run: (rid: string) => json<RunStatus>(`/runs/${rid}`),
  render: (slug: string, clipId: string) =>
    json<{ id: string }>(`/jobs/${slug}/clips/${clipId}/render`, { method: "POST" }),
  tighten: (slug: string, clipId: string) =>
    json<Proposal>(`/jobs/${slug}/clips/${clipId}/tighten`, { method: "POST" }),
  clipUrl: async (slug: string, clipId: string): Promise<string> => {
    const blob = await (await request(`/jobs/${slug}/clips/${clipId}.mp4`)).blob();
    return URL.createObjectURL(blob);
  },
};

/** Poll a render or job run until it finishes. Resolves with the final status. */
export async function waitForRun(rid: string, onTick?: (s: RunStatus) => void): Promise<RunStatus> {
  for (;;) {
    const s = await api.run(rid);
    onTick?.(s);
    if (s.status === "done" || s.status === "failed") return s;
    await new Promise((r) => setTimeout(r, 2000));
  }
}
