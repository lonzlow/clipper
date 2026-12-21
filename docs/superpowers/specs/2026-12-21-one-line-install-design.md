# One-line Windows install: design

Status: approach A picked by Alonzo (2026-12-21). Details below are the builder's calls.

## Why

Someone who isn't a developer can't set up Clipper today. They would install uv, FFmpeg and cloudflared, edit `.env`, make a token, set the web origin, and paste a new tunnel address after each restart.

Success: paste one line, enter two free API keys on a normal page, choose a video. No other commands and no file editing.

## Approaches

| Approach | Trade-off |
|---|---|
| **A. One-line PowerShell installer plus desktop shortcut (picked)** | They open PowerShell once |
| B. Signed Windows app | More to build and update; unsigned apps trigger a Windows warning |
| C. Prompt for an AI assistant | Needs an AI that can run commands. Kept as a wrapper around A (see README) |

## How it works

1. `irm https://clipper-lake.vercel.app/install.ps1 | iex` installs uv and FFmpeg if missing, downloads Clipper to `%USERPROFILE%\Clipper`, and adds a **Clipper** desktop shortcut.
2. The shortcut runs `clipper app`. It serves the web page and the API together on `http://127.0.0.1:8420`, makes the token on first run, and opens the browser already connected.
3. If a key is missing, the page asks for it, checks it with the provider, and saves it to `.env`.
4. New job takes a video from this computer (Windows file dialog) or a Drive link.

`clipper serve` plus a tunnel and the Vercel page keep working as before.

## Safety rules

- The token reaches the page in the URL fragment, which browsers never send to a server. The page accepts it only on `127.0.0.1` or `localhost`, then removes it from the address bar.
- Saving keys, the file dialog and starting a job from a local path work only for requests made on the same computer. Requests through a tunnel get 403, even with the token.
- Keys are never sent back to the page. It only learns whether each one is set.
- Updating keeps `.env`, `jobs/`, `downloads/` and creator files. An edited `config.toml` is kept as `config.toml.old`.
- The installer refuses a non-empty folder that isn't a Clipper install, and refuses a git checkout.

## Not included

Mac and Linux, auto-update, uninstaller, offline transcription, a signed app.

## Needs Alonzo

The download must be public. Either make `lonzlow/clipper` public or publish the zip somewhere else that is.
