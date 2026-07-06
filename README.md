<div align="center">

# Jarvis

**A local-first, voice-driven AI desktop assistant for Windows.**
Say *"Hey Jarvis"*, control your PC in natural language, and get answers spoken back —
with persistent memory, a security-gated tool system, vision, and a multi-agent brain.

![CI](https://github.com/MahmoodAh1/jarvis-for-ahmad/actions/workflows/ci.yml/badge.svg)
![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)
![Python 3.13](https://img.shields.io/badge/python-3.13+-3776AB.svg?logo=python&logoColor=white)
![Tauri](https://img.shields.io/badge/Tauri-React%20%2B%20TS-24C8DB.svg?logo=tauri&logoColor=white)
![Tests](https://img.shields.io/badge/tests-222%20passing-brightgreen.svg)

<img src="docs/assets/screenshot.png" alt="Jarvis desktop app" width="820" />

</div>

---

## What it is

Jarvis is a real personal AI operating-system assistant, not a chatbot wrapper. A
**Python backend** (async, event-driven, plugin-based) does the thinking, controls
Windows, remembers you, and talks; a **Tauri + React desktop app** is the premium face.
The two talk over HTTP + WebSocket on `127.0.0.1`.

It's **local-first**: the wake word, voice-activity detection, embeddings, and OCR all
run on-device, and the default LLM configuration uses free API tiers. Only the Cartesia
voice is a paid service.

## Features

- 🎙️ **Voice** — always-on wake word (*"Hey Jarvis"*), streaming Cartesia STT/TTS, VAD
  endpointing, and barge-in. Say the wake word anytime; it speaks back.
- 💬 **Streaming chat** — markdown + syntax-highlighted code, drag-and-drop files, image
  previews, and a Raycast-style command palette (`Ctrl K`).
- 🖥️ **Windows automation** — 30+ tools: open/close apps, files (delete → Recycle Bin),
  windows, keyboard/mouse, clipboard, volume/brightness, shell, processes, power,
  notifications.
- 🧠 **Persistent memory** — SQLite + ChromaDB + local embeddings; extraction, scored
  retrieval, decay, and consolidation. It remembers you across sessions.
- 🔒 **Security first** — every tool call passes a permission gate (SAFE→HIGH), HIGH
  actions confirm, protected paths and command blocklists are enforced, secrets live in
  the Windows credential vault, and everything is audit-logged.
- 👁️ **Vision** — screenshots, OCR, the Windows UI-automation tree (exact click targets),
  PDF reading, and vision-LLM screen analysis.
- 🧩 **Plugins** — drop-in folders that register tools; discovered, sandboxed by
  permission scopes, and isolated on failure.
- 🤝 **Multi-agent** — a planner → coordinator → specialist (research / coding /
  execution) team that the brain delegates genuinely multi-step goals to.
- 🔌 **Provider-independent LLM** — one config line switches between OpenAI, Groq,
  OpenRouter, Ollama, LM Studio, Anthropic, and Gemini, with role-based routing and
  fallbacks.

## Architecture

```mermaid
flowchart TD
    UI["Desktop UI · Tauri + React"] <-->|WebSocket + REST| SRV["FastAPI server"]
    REPL["Terminal (--no-ui)"] --> BRAIN
    VOICE["Voice · wake word · VAD · STT/TTS"] --> BRAIN
    SRV --> BRAIN["Brain · orchestrator"]
    BRAIN --> LLM["LLM router · 7 providers"]
    BRAIN --> MEM["Memory · SQLite + Chroma"]
    BRAIN --> TOOLS["Tool registry"]
    BRAIN --> AGENTS["Multi-agent team"]
    TOOLS --> SEC["Security gate · audit"]
    SEC --> AUTO["Windows automation"]
    SEC --> WEB["Web · search/weather/finance"]
    SEC --> VIS["Vision · OCR/UI-tree/PDF"]
    SEC --> PROD["Productivity · todos/reminders"]
    PLUG["Plugins"] --> TOOLS
    BUS(["Event bus"]) -.-> BRAIN & VOICE & SRV & AGENTS
```

Everything is layered with dependencies pointing downward; subsystems communicate through
an async event bus. Full design in [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Tech stack

**Backend:** Python 3.13 · async/asyncio · pydantic · FastAPI + uvicorn · SQLAlchemy +
SQLite · ChromaDB · fastembed · openWakeWord · Silero VAD · Cartesia · faster-whisper ·
RapidOCR · PyMuPDF · APScheduler · pywin32 · Loguru · uv · ruff · pytest (222 tests)

**Desktop:** Tauri 2 · React 18 · TypeScript · Tailwind CSS · Framer Motion · Vite

## Quick start

```powershell
# One-command install (installs uv, Python 3.13, deps, and the desktop UI):
powershell -ExecutionPolicy Bypass -File scripts\install.ps1

# Add API keys (free tiers, no card): Cartesia + Groq + Gemini
copy env.example .env    # then fill it in — or: uv run jarvis --set-secret GROQ_API_KEY
uv run jarvis --doctor   # verify

# Set up the daily-use desktop icon + login auto-start:
powershell -ExecutionPolicy Bypass -File scripts\install-permanent.ps1
```

Then just click the **Jarvis** desktop icon. To run it manually instead:

```powershell
uv run jarvis            # backend (HTTP + WebSocket on 127.0.0.1:8765)
cd desktop; npm run dev  # UI in a browser  (or: npm run tauri dev for the native window)
uv run jarvis --no-ui    # headless terminal chat
```

## Docs

- [Architecture](docs/ARCHITECTURE.md) — the full system design
- [Configuration](docs/CONFIG.md) — settings, profiles, switching LLM providers
- [Security](docs/SECURITY.md) — the permission model and audit log
- [Writing plugins](docs/PLUGINS.md) — extend Jarvis in a two-file folder

## Project layout

```
assistant/    core (kernel/bus) · llm · brain · memory · security · tools · automation
              web · vision · agents · plugins · services · server · ui · voice · config
desktop/      Tauri + React desktop app (src/ frontend, src-tauri/ Rust shell)
plugins/      bundled plugins (calculator, unit_convert, system_info)
config/        layered YAML settings
docs/          architecture + guides
scripts/       install / run / permanent-setup PowerShell scripts
tests/         unit + integration (222 tests)
```

## License

MIT © 2026 Mahmood Ahmad — see [LICENSE](LICENSE).
