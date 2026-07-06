# Jarvis Desktop

A premium AI-assistant desktop UI — **React + TypeScript + Tailwind + Framer Motion**
inside a **Tauri** shell, talking to the Python backend over HTTP + WebSocket
(`127.0.0.1:8765`).

Design language: Liquid Glass (deep indigo/violet, gold accent, Inter), inspired by
ChatGPT/Claude Desktop, Cursor, Raycast, Apple Intelligence, Arc, and Win11 Fluent.

## Features

- Animated voice **orb** with a reactive waveform (idle / listening / thinking / speaking)
- Raycast-style **command palette** (`Ctrl/Cmd + K`) — navigate or ask
- Streaming **chat** with markdown + syntax-highlighted code
- **Drag-and-drop** files and inline **image previews**
- **Memory browser**, **plugin manager**, **settings** views
- Glassmorphism / acrylic blur, GPU-accelerated transitions, dark-first
- In-app **confirmation dialogs** for HIGH-risk actions (mirrors the security gate)

## Develop

```bash
npm install
npm run dev          # web UI at http://localhost:1420 (needs the backend running)
npm run build        # type-check + production build to dist/
```

## Native desktop window (Tauri)

The native window needs the **Rust toolchain** plus the **MSVC C++ build tools**
(WebView2 ships with Windows 11):

```powershell
winget install Rustlang.Rustup
rustup default stable
# Install "Desktop development with C++" via Visual Studio Build Tools if not present.
npm run tauri dev    # dev window
npm run tauri build  # packaged installer
```

Until Rust is installed, `npm run dev` runs the exact same UI in a browser against the
backend — no functionality is lost, only the native frameless window.

## Backend contract

- `GET /api/{health,usage,tools,memory,plugins,settings}` — read-only state
- `POST /api/upload` — file uploads (drag-and-drop)
- `WS /ws` — chat streaming (`chat` → `chat.start`/`chat.delta`/`chat.done`), plus
  forwarded `voice.state`, `tool`, `agent.*` events and `confirm.request` prompts

The backend host can be overridden with `VITE_JARVIS_HOST` (default `127.0.0.1:8765`).
