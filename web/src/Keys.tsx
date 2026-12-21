import { useState } from "react";
import { toast } from "sonner";
import { api } from "./api";
import type { Setup } from "./types";

type Props = { setup: Setup; onSaved: (s: Setup) => void; onClose: () => void };

/** First-run screen. Keys go to the .env file on this computer and are never sent back to the page. */
export function KeysDialog({ setup, onSaved, onClose }: Props) {
  const [groq, setGroq] = useState("");
  const [gemini, setGemini] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const firstRun = !setup.groq || !setup.gemini;

  async function save(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      await api.saveKeys({ groq, gemini });
      toast.success("Keys saved on this computer.");
      onSaved(await api.setup());
      onClose();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not save the keys.");
      api.setup().then(onSaved).catch(() => undefined); // the first key may have been saved
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="scrim" role="dialog" aria-modal="true" aria-labelledby="keys-title">
      <form className="sheet" onSubmit={save}>
        <h2 id="keys-title">{firstRun ? "Add your two free keys" : "API keys"}</h2>
        <p className="muted">
          Clipper uses Groq to write down what is said and Gemini to pick the best moments. Each key is free.
          They are saved on this computer only.
        </p>
        <KeyField name="Groq" url="https://console.groq.com/keys" saved={setup.groq} value={groq} onChange={setGroq} autoFocus />
        <KeyField name="Gemini" url="https://aistudio.google.com/apikey" saved={setup.gemini} value={gemini} onChange={setGemini} />
        {error && <p className="error small" role="alert">{error}</p>}
        <div className="row end">
          <button type="button" className="btn ghost" onClick={onClose}>{firstRun ? "Later" : "Cancel"}</button>
          <button className="btn" disabled={busy || (!groq.trim() && !gemini.trim())}>
            {busy ? "Checking…" : "Check and save"}
          </button>
        </div>
      </form>
    </div>
  );
}

function KeyField({ name, url, saved, value, onChange, autoFocus }: {
  name: string; url: string; saved: boolean; value: string; onChange: (v: string) => void; autoFocus?: boolean;
}) {
  const id = `key-${name.toLowerCase()}`;
  return (
    <div className="field">
      <div className="key-label">
        <label htmlFor={id}>{name} key</label>
        <a className="link" href={url} target="_blank" rel="noreferrer">Get a {name} key</a>
      </div>
      <input id={id} type="password" autoComplete="off" autoFocus={autoFocus} value={value} required={!saved}
        onChange={(e) => onChange(e.target.value)} placeholder={saved ? "Saved. Paste a new key to replace it" : "Paste the key here"} />
    </div>
  );
}
