import { useEffect, useState } from "react";
import { MotionConfig } from "motion/react";
import { Toaster } from "sonner";
import { JobList } from "./JobList";
import { JobView } from "./JobView";
import { SettingsDialog } from "./Settings";
import { loadSettings } from "./api";

export function App() {
  const [slug, setSlug] = useState<string | null>(() => new URLSearchParams(location.search).get("job"));
  const [settingsOpen, setSettingsOpen] = useState(() => {
    const s = loadSettings();
    return !s.base || !s.token;
  });

  useEffect(() => {
    const url = slug ? `?job=${encodeURIComponent(slug)}` : location.pathname;
    history.replaceState(null, "", url);
  }, [slug]);

  return (
    <MotionConfig reducedMotion="user">
      <div className="app">
        <header className="topbar">
          <button className="wordmark" onClick={() => setSlug(null)}>Clipper</button>
          <button className="btn ghost" onClick={() => setSettingsOpen(true)}>Connection</button>
        </header>
        <main className="main">
          {slug ? <JobView slug={slug} onBack={() => setSlug(null)} /> : <JobList onOpen={setSlug} />}
        </main>
        {settingsOpen && <SettingsDialog onClose={() => setSettingsOpen(false)} />}
        <Toaster theme="dark" position="bottom-right" />
      </div>
    </MotionConfig>
  );
}
