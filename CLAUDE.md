# Jarvis — project guide for Claude Code

Local-first, voice-driven AI desktop assistant for Windows 11. Python 3.13 backend
(async, event-driven, plugin-based) + a Tauri/React desktop UI. Full design in
[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Commands

```powershell
uv sync                     # install/refresh the Python env (Python 3.13 via uv)
uv run jarvis               # run the backend (HTTP + WebSocket on 127.0.0.1:8765)
uv run jarvis --no-ui       # headless terminal chat
uv run jarvis --doctor      # environment readiness check
uv run pytest -q            # test suite (~219 tests)
uv run ruff check .         # lint (also: ruff format .)
uv run mypy assistant       # type check

cd desktop && npm run dev   # desktop UI in a browser (needs backend running)
cd desktop && npm run build # type-check + build the frontend
cd desktop && npm run tauri dev   # native window (needs Rust toolchain)
```

`scripts/dev.ps1 check` runs the backend quality gate (lint + tests).

## Architecture (layers, dependencies point down)

- **`core/`** — kernel: event bus (per-subscriber bounded queues, priority lane,
  wildcards, error containment), DI container, lifecycle (ordered start, reverse stop,
  rollback, watchdog).
- **`models/`** — shared pydantic domain types (messages, events, tools, memory, plugin).
- **`config/`** — layered YAML + env settings, validated at boot.
- **`llm/`** — provider-independent layer: 3 adapters covering 7 providers, role router
  (`chat`/`fast`/`vision`) with fallbacks, structured output, usage/cost tracking.
- **`brain/`** — the orchestrator: per-turn context → streaming LLM → tool loop → reply;
  serialized by a turn lock so voice and UI can't interleave.
- **`memory/`** — SQLite + ChromaDB + local embeddings; extraction, scored retrieval,
  decay, consolidation.
- **`security/`** — permission gate on every tool, confirmations, policy, keyring vault,
  audit log.
- **`tools/` + `automation/`** — the tool registry and Windows automation tools.
- **`web/`, `vision/`, `services/`** — web capabilities, screen/OCR/UI-tree/PDF, and
  productivity (todos/notes/reminders/timers via APScheduler).
- **`agents/`** — planner → coordinator → specialist team, reached via the
  `task.delegate` tool.
- **`plugins/`** — the plugin framework (discovery, manifest, lifecycle, scoped context).
- **`server/`** — FastAPI + WebSocket surface for the desktop UI (an ApiServer kernel
  component). `ui/repl.py` is the terminal surface.

`assistant/__main__.py` is the composition root: `_build_assembly()` wires every
component, then the surface (API server by default, terminal with `--no-ui`) runs it.

## Conventions

- Type hints everywhere; `ruff` + `mypy --strict` must pass. Follow the surrounding style.
- Every new capability is a **tool** (`ToolSpec` + async handler) registered into the
  `ToolRegistry`; it's then automatically available to the LLM, agents, and UI.
- OS-touching tools declare a permission **tier**; HIGH tiers must set
  `requires_confirmation`. Blocking calls run in threads (`run_blocking`).
- Components that construct before the loop runs must defer bus subscriptions / loop
  access to `start()` (see MicrophoneSource, ClientHub) — a recurring gotcha.
- Tests are network-free by default (fakes/stubs); live behavior is verified separately.
- Conventional Commits; one milestone per commit. Config in YAML, secrets in the vault/.env.

## The `desktop/` UI

React + TypeScript + Tailwind + Framer Motion in a Tauri shell. Talks to the backend over
`ws://127.0.0.1:8765/ws` (chat stream + events) and `http://127.0.0.1:8765/api/*` (state).
Design: "Liquid Glass" — deep indigo/violet, gold accent, Inter, glassmorphism.
