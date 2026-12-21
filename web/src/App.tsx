import { useEffect, useState } from "react";
import { MotionConfig } from "motion/react";
import { Toaster } from "sonner";
import { Editor } from "./Editor";
import { JobList } from "./JobList";
import { KeysDialog } from "./Keys";
import { SettingsDialog } from "./Settings";
import { Videos } from "./Videos";
import { api, isLocalApp, loadSettings } from "./api";
import type { Setup } from "./types";

export type Route = { view: "jobs" } | { view: "videos" } | { view: "job"; slug: string };

function routeFromUrl(): Route {
  const p = new URLSearchParams(location.search);
  const job = p.get("job");
  if (job) return { view: "job", slug: job };
  if (p.get("view") === "videos") return { view: "videos" };
  return { view: "jobs" };
}

function urlFor(r: Route): string {
  if (r.view === "job") return `?job=${encodeURIComponent(r.slug)}`;
  if (r.view === "videos") return "?view=videos";
  return location.pathname;
}

export function App() {
  const [route, setRoute] = useState<Route>(routeFromUrl);
  const [settingsOpen, setSettingsOpen] = useState(() => {
    const s = loadSettings();
    return !s.base || !s.token;
  });

  const [setup, setSetup] = useState<Setup | null>(null);
  const [keysOpen, setKeysOpen] = useState(false);
  const local = isLocalApp();

  useEffect(() => {
    if (!local) return;
    api.setup().then((s) => {
      setSetup(s);
      if (!s.groq || !s.gemini) setKeysOpen(true);
    }).catch(() => undefined); // the job list shows the connection error
  }, [local]);

  useEffect(() => {
    history.replaceState(null, "", urlFor(route));
  }, [route]);

  const current = route.view;
  const go = (r: Route) => setRoute(r);

  return (
    <MotionConfig reducedMotion="user">
      <div className="app">
        <header className="topbar">
          <div className="brand-group">
            <button className="wordmark" onClick={() => go({ view: "jobs" })}>Clipper</button>
            <a className="btn ghost" href="/">← Back to start</a>
          </div>
          <nav className="nav">
            <button className="nav-link" aria-current={current !== "videos" ? "page" : undefined}
              onClick={() => go({ view: "jobs" })}>Jobs</button>
            <button className="nav-link" aria-current={current === "videos" ? "page" : undefined}
              onClick={() => go({ view: "videos" })}>Videos</button>
          </nav>
          <button className="btn ghost" onClick={() => (local ? setKeysOpen(true) : setSettingsOpen(true))}>
            {local ? "API keys" : "Connection"}
          </button>
        </header>
        {setup && !setup.ffmpeg && (
          <p className="notice" role="alert">FFmpeg is missing, so Clipper can't make videos. Run the install line again to fix it.</p>
        )}
        <main className={route.view === "job" ? "main main-editor" : "main"}>
          {route.view === "job" && (
            <Editor slug={route.slug} onBack={() => go({ view: "jobs" })} />
          )}
          {route.view === "videos" && <Videos onGoJobs={() => go({ view: "jobs" })} />}
          {route.view === "jobs" && <JobList onOpen={(slug) => go({ view: "job", slug })} />}
        </main>
        {settingsOpen && <SettingsDialog onClose={() => setSettingsOpen(false)} />}
        {keysOpen && setup && (
          <KeysDialog setup={setup} onSaved={setSetup} onClose={() => setKeysOpen(false)} />
        )}
        <Toaster theme="dark" position="bottom-right" />
      </div>
    </MotionConfig>
  );
}
