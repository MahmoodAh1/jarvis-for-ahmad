# Jarvis

Local-first, voice-driven AI assistant for Windows 11 — wake word → streaming speech
recognition → LLM with real OS-control tools → natural voice reply, with persistent
memory and a plugin system. Design contract: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Setup

```powershell
# 1. Install uv (once):
winget install astral-sh.uv

# 2. Install Python 3.13 + all dependencies into .venv:
uv sync

# 3. Configure API keys:
copy env.example .env    # then fill in CARTESIA_API_KEY + free GROQ/GEMINI keys

# 4. Verify the environment:
uv run jarvis --doctor
```

## Running

```powershell
uv run jarvis            # GUI (floating bubble + chat window)
uv run jarvis --no-ui    # terminal chat instead
uv run jarvis --doctor   # environment readiness check
```

## Development

```powershell
uv run pytest          # test suite
uv run ruff check .    # lint
uv run mypy assistant  # type check
```

## Milestones

| # | Milestone | State |
|---|-----------|-------|
| 1 | Scaffold: layered config, logging, crash reporting, domain models | done |
| 2 | Kernel: event bus, DI container, lifecycle | done |
| 3 | LLM provider layer (Groq/Gemini/Ollama + 4 more via adapters) | done |
| 4 | Brain v1 — working text-chat assistant | done |
| 5 | Database + memory system | done |
| 6 | Security: permissions, vault, audit | done |
| 7 | Tool framework + Windows automation | done |
| 8 | Voice: wake word, Cartesia Ink STT, Cartesia Sonic TTS | done |
| 9 | Plugin framework + bundled plugins | done |
| 10 | Web (search/weather/wiki/finance) + productivity (todos/notes/reminders/timers) | done |
| 11 | Vision: screenshots, OCR, UI-tree, PDF, LLM screen analysis | done |
| 12 | Multi-agent system: planner, coordinator, specialists | done |
| 13 | GUI: PySide6 bubble, chat, panels (dark glass) | done |
| 14 | Packaging | — |
