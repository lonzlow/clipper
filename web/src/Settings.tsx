import { useState } from "react";
import { api, loadSettings, saveSettings } from "./api";

export function SettingsDialog({ onClose }: { onClose: () => void }) {
  const current = loadSettings();
  const [base, setBase] = useState(current.base);
  const [token, setToken] = useState(current.token);
  const [status, setStatus] = useState<string>("");

  async function test() {
    saveSettings({ base, token });
    setStatus("Checking…");
    try {
      await api.health();
      setStatus("Connected.");
    } catch (e) {
      setStatus(e instanceof Error ? e.message : "Could not connect.");
    }
  }

  return (
    <div className="scrim" role="dialog" aria-modal="true" aria-label="Connection">
      <div className="sheet">
        <h2>Connection</h2>
        <p className="muted">
          Paste the tunnel address that <code>clipper serve</code> prints, and your token from <code>.env</code>.
          Both stay in this browser only.
        </p>
        <label className="field">
          <span>Backend address</span>
          <input value={base} onChange={(e) => setBase(e.target.value)} placeholder="https://xyz.trycloudflare.com" />
        </label>
        <label className="field">
          <span>Token</span>
          <input type="password" value={token} onChange={(e) => setToken(e.target.value)} />
        </label>
        <div className="row end">
          <span className="muted small" role="status">{status}</span>
          <button className="btn ghost" onClick={test}>Test</button>
          <button
            className="btn"
            onClick={() => {
              saveSettings({ base, token });
              onClose();
            }}
          >
            Save
          </button>
        </div>
      </div>
    </div>
  );
}
