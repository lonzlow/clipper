import type { Clip, Creator, JobDetail, JobSummary, Preview, Proposal, RunStatus, Setup, Timeline, Video, View } from "./types";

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

/** `clipper app` opens this page with the token after the #. Accepted only on this computer, then hidden. */
export function connectFromHash(loc: Location = location): void {
  const token = new URLSearchParams(loc.hash.slice(1)).get("token");
  if (!token || !["127.0.0.1", "localhost"].includes(loc.hostname)) return;
  saveSettings({ base: loc.origin, token });
  history.replaceState(null, "", loc.pathname + loc.search);
}

/** True when this page came from the Clipper app on this computer, so there is no tunnel to set up. */
export function isLocalApp(): boolean {
  return loadSettings().base === location.origin;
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
    throw new ApiError(isLocalApp()
      ? "Clipper isn't running. Open it from the desktop shortcut."
      : "Can't reach the laptop. Is `clipper serve` and the tunnel running?", 0);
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

async function blobUrl(path: string): Promise<string> {
  return URL.createObjectURL(await (await request(path)).blob());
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
  newJob: (source: { drive_url: string } | { path: string }, creator: string) =>
    json<{ id: string }>("/jobs", { method: "POST", body: JSON.stringify({ ...source, creator }) }),
  setup: () => json<Setup>("/setup"),
  saveKeys: (keys: { groq?: string; gemini?: string }) =>
    json<{ ok: boolean }>("/setup/keys", { method: "POST", body: JSON.stringify(keys) }),
  pickVideo: () => json<{ path: string | null }>("/pick-video", { method: "POST" }),
  creators: () => json<Creator[]>("/creators"),
  run: (rid: string) => json<RunStatus>(`/runs/${rid}`),
  render: (slug: string, clipId: string) =>
    json<{ id: string }>(`/jobs/${slug}/clips/${clipId}/render`, { method: "POST" }),
  tighten: (slug: string, clipId: string) =>
    json<Proposal>(`/jobs/${slug}/clips/${clipId}/tighten`, { method: "POST" }),
  videos: () => json<Video[]>("/videos"),
  openClip: (slug: string, clipId: string, target: "player" | "folder") =>
    json<{ ok: boolean }>(`/jobs/${slug}/clips/${clipId}/open`, { method: "POST", body: JSON.stringify({ target }) }),
  thumbUrl: (slug: string, clipId: string) => blobUrl(`/jobs/${slug}/clips/${clipId}/thumb.jpg`),
  view: (slug: string, clip: Clip) =>
    json<View>(`/jobs/${slug}/clips/${clip.id}/view`, { method: "POST", body: JSON.stringify(clip) }),
  preparePreview: (slug: string, clipId: string) =>
    json<{ id: string }>(`/jobs/${slug}/clips/${clipId}/preview`, { method: "POST" }),
  previewMeta: async (slug: string, clipId: string): Promise<Preview | null> => {
    try {
      return await json<Preview>(`/jobs/${slug}/clips/${clipId}/preview.json`);
    } catch (e) {
      if (e instanceof ApiError && e.status === 404) return null;
      throw e;
    }
  },
  previewUrl: (slug: string, clipId: string) => blobUrl(`/jobs/${slug}/clips/${clipId}/preview.mp4`),
  downloadClip: async (slug: string, clipId: string): Promise<Blob> =>
    (await request(`/jobs/${slug}/clips/${clipId}.mp4`)).blob(),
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
