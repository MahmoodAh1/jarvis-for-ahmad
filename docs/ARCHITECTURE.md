# Jarvis — System Architecture

**Status:** v1.1 — approved 2026-07-03.

**Binding constraints (2026-07-03):** the only *paid* API available is **Cartesia** — LLM roles therefore default to **free-tier cloud** (Groq for chat/fast, Gemini for vision) with local Ollama as an optional offline fallback; web search defaults to keyless DuckDuckGo. **Target hardware:** i7-8550U (4 cores, no discrete GPU), 16 GB RAM — local compute is reserved for lightweight models only (wake word, VAD, embeddings, OCR); STT defaults to Cartesia Ink-Whisper streaming rather than CPU Whisper.

A local-first, voice-driven AI operating-system assistant for Windows 11. Python 3.13+, async throughout, event-driven, plugin-based.

---

## 0. Scope decisions & pushbacks

Before the design, four places where I deviate from the literal spec because the literal spec would produce worse software. Each is reversible if you disagree.

1. **Three LLM adapters, not seven.** OpenAI, Groq, OpenRouter, Ollama, and LM Studio all speak the OpenAI wire protocol. One `OpenAICompatAdapter` parameterized by `base_url` covers all five; Anthropic and Gemini get native adapters (they have real protocol differences — prompt caching, content-block formats). Seven hand-rolled adapters is five copies of the same bugs. Config still exposes all seven as named providers — switching is still one YAML line.

2. **uv instead of Poetry.** By 2026 uv is the de-facto standard: 10–100× faster resolution, manages the Python version itself, lockfile included, and it reads standard PEP 621 `pyproject.toml` — so nothing is Poetry- or uv-specific in the repo. If you insist on Poetry the pyproject works there too; I recommend uv.

3. **Agent runtime + 5 concrete agents, not 10.** "Voice Agent", "Memory Agent", "Tool Agent" in the spec are really *subsystems* (they're always on, not dispatched) — modeling them as agents adds indirection with no benefit. The design: a single **Orchestrator** (the brain) handles ~90% of requests in one tool-calling loop; a **Planner → Coordinator → specialist** flow (Research, Coding, Execution agents) activates only for genuinely multi-step work. The agent framework makes adding agent #6 a ~50-line file, so we lose nothing.

4. **RapidOCR instead of PaddleOCR.** PaddleOCR requires paddlepaddle, whose Windows + Python 3.13 wheels chronically lag and weigh ~500MB. RapidOCR runs the same PaddleOCR models on ONNX Runtime: same accuracy, pip-installable, ~40MB. EasyOCR stays as a config-selectable alternative.

Minor: `tests/`, `docs/`, `assets/`, `config/` live at repo root (Python packaging convention), not inside the `assistant/` package as sketched in the spec.

---

## 1. Architecture overview

Layered, hexagonal-ish: dependencies point strictly downward; same-layer modules talk through the event bus or injected interfaces, never by importing each other.

```
┌─────────────────────────────────────────────────────────────────┐
│  L5  PRESENTATION & EXTENSION                                   │
│      ui/ (PySide6)                plugins/* (bundled + 3rd-party)│
├─────────────────────────────────────────────────────────────────┤
│  L4  COGNITION                                                  │
│      brain/ (orchestrator)        agents/ (planner, specialists)│
├─────────────────────────────────────────────────────────────────┤
│  L3  CAPABILITIES                                               │
│      llm/   memory/   voice/   vision/   automation/   web/     │
│      services/ (scheduler, productivity)                        │
├─────────────────────────────────────────────────────────────────┤
│  L2  PLATFORM                                                   │
│      security/ (permissions, vault, audit)   database/          │
├─────────────────────────────────────────────────────────────────┤
│  L1  KERNEL                                                     │
│      core/ (event bus, DI container, lifecycle)   models/       │
├─────────────────────────────────────────────────────────────────┤
│  L0  FOUNDATION                                                 │
│      config/   utils/ (logging, crash, async helpers)           │
└─────────────────────────────────────────────────────────────────┘
```

The runtime picture: **peripherals** (voice, UI, scheduler) publish *input events* onto the bus → the **brain** consumes them, thinks (LLM + memory + tools), and publishes *output events* → peripherals render them (TTS speaks, UI draws). Tools are the only way the brain touches the OS, and every tool call passes through the **security** layer. Plugins extend the system exclusively by registering tools, event handlers, and UI panels through a stable SDK.

---

## 2. Module catalog

### `core/` — kernel
- `kernel.py` — application lifecycle: bootstrap, ordered component startup, graceful shutdown, crash containment.
- `events/` — the async event bus (design in §7).
- `container.py` — a small hand-rolled DI container: register singletons/factories against `Protocol` types, constructor injection, no framework magic. (Third-party DI frameworks add import-time metaclass tricks that hurt debuggability; 120 lines of our own is fully typed and testable.)
- `interfaces.py` — `Protocol` definitions that upper layers depend on (`EventBusP`, `MemoryP`, `ToolRegistryP`, …), so modules depend on contracts, not implementations.

### `models/` — shared domain types
Pydantic v2 models used everywhere: `ChatMessage`, `ToolCall`, `ToolResult`, `MemoryRecord`, `Event` subtypes, `PluginManifest`, config schemas. No logic, no I/O — safe for any layer to import.

### `config/` (package) + `config/` (root dir)
`pydantic-settings` loader with layered precedence: `defaults.yaml` → `config.yaml` → `profiles/<name>.yaml` → environment / `.env`. Fully validated at boot — a typo in YAML fails fast with a readable error, not at 2am when the feature is first used. Profiles switch the whole persona: models, voice, wake words, permissions.

### `llm/` — provider-independent LLM layer
- `base.py` — `LLMProvider` protocol: `stream()`, `complete()`, `count_tokens()`, `capabilities` (tools / vision / json-mode).
- `adapters/` — `anthropic_adapter.py`, `openai_compat.py` (OpenAI, Groq, OpenRouter, Ollama, LM Studio via `base_url`), `gemini_adapter.py`. Each translates our unified message/tool-call model to the provider's wire format.
- `router.py` — maps **roles → models** from config: `chat` (main conversation), `fast` (intent classification, memory extraction — a cheap model), `vision` (multimodal), plus per-role fallback chains on error/timeout.
- `structured.py` — schema-validated structured output: pydantic model in → provider-native JSON/tool mode → validate → one retry-with-error-feedback. No regex parsing anywhere.
- `usage.py` — token + cost accounting per call, persisted; enforces a configurable **daily cost ceiling** (router degrades to local Ollama when exceeded).

### `brain/` — the orchestrator
The per-turn pipeline:

```
input (transcript/text)
  → ContextBuilder   (system prompt + user profile + retrieved memories
                      + rolling conversation summary + recent turns + tool schemas)
  → LLM stream       (main chat model, native tool calling)
  → ToolExecutor loop (permission check → confirmation if required → execute → feed result back)
  → response stream   (sentence-chunked simultaneously to TTS and UI)
  → post-turn hooks   (async memory extraction, audit, usage log)
```

`escalation.py` decides when a request is genuinely multi-step (e.g. "research X, write a report, and email it") and hands it to the agent runtime instead of the single loop.

### `memory/` — see §8.

### `voice/` — see §11.

### `vision/`
- `capture.py` — screenshots (full / window / region) via `mss`.
- `ocr.py` — RapidOCR (ONNX), returns text + bounding boxes.
- `ui_inspector.py` — **Windows UI Automation tree** (via `uiautomation`): buttons, text fields, their names and clickable coordinates. This is the first-choice mechanism for "click the Save button" — it's exact and free, whereas pixel-hunting with CV is fragile. Vision-LLM analysis is the fallback for non-accessible apps and games.
- `analyzer.py` — sends screenshots to the `vision` model role for open-ended screen/chart/image understanding.
- `pdf.py` — PyMuPDF text + page-image extraction (OCR fallback for scanned PDFs).

### `automation/` — Windows control
One module per concern, each exposing **tools** with declared permission tiers: `apps.py` (launch/close, Start-menu index), `files.py` (search/move/copy/rename/delete/create), `windows_mgmt.py` (focus/minimize/maximize/arrange), `input_control.py` (keyboard/mouse), `clipboard.py`, `media.py` (volume via pycaw, brightness), `power.py` (lock/sleep/restart/shutdown), `shell.py` (CMD/PowerShell execution — output captured, timeout-bounded), `processes.py` (psutil), `notifications.py` (Windows toasts), `recording.py` (screen capture to mp4 via ffmpeg).

### `web/`
`search.py` (pluggable backend: Tavily / Brave / SearXNG for fully-local), `news.py`, `weather.py` (Open-Meteo, no key), `finance.py` (yfinance + CoinGecko), `wikipedia.py`, `browser.py` (Playwright, persistent profile), `downloads.py`, `youtube.py`.

### `agents/`
- `base.py` — `BaseAgent`: identity, system prompt, tool subset, model role, `run(task) -> AgentResult`.
- `runtime.py` — spawns agents as asyncio tasks, tracks status, enforces per-task budgets (max steps, max cost, timeout).
- `planner.py` — decomposes a goal into a task graph (structured output).
- `coordinator.py` — executes the graph: dispatches to specialists, handles dependencies and failures, reports progress events.
- Specialists: `research.py`, `coding.py`, `execution.py`. All inter-agent communication is bus events (`agent.task.*`) — auditable and visible in the UI.

### `plugins/` (framework) — see §9.

### `services/`
- `scheduler.py` — APScheduler 4: alarms, reminders, timers, pomodoro, cron-style jobs (also drives memory maintenance).
- `productivity/` — todos, notes, calendar (local SQLite-backed; Google Calendar arrives later as a plugin), clipboard history.
- `writing.py`, `translation.py` — thin LLM-backed services using the `fast`/`chat` roles.

### `security/` — see §12.

### `database/`
SQLAlchemy 2.0 async + aiosqlite, Alembic migrations, repository classes per aggregate (conversations, memories, tasks, audit, usage). One SQLite file per profile; WAL mode.

### `ui/`
PySide6 Widgets on a **shared asyncio loop via `qasync`** — the UI is just another bus subscriber, so it can be disabled (`--no-ui`) without touching anything else. Frameless translucent windows with Win11 acrylic/mica for glassmorphism, dark theme tokens in `theme/`. Windows: floating assistant bubble (always-on-top, draggable, mic state + waveform), chat window, settings, plugin manager, memory viewer, logs viewer, status dashboard. `bridge.py` converts bus events ↔ Qt signals (thread/loop-safe).

### `utils/`
`logging.py` (Loguru: Rich console sink + rotating file sink + JSONL sink), `crash.py` (global excepthook + asyncio exception handler → timestamped crash report with system info), async helpers, platform helpers.

---

## 3. How modules communicate

Four sanctioned channels — and only these:

| Channel | Used for | Example |
|---|---|---|
| **Event bus** (async pub/sub) | Cross-layer notifications, streams, anything 1-to-many | `voice.transcript.final` → brain; `brain.response.chunk` → TTS + UI |
| **DI-injected interfaces** | Request/response within or downward across layers | brain calls `MemoryP.retrieve(query)` directly — a bus round-trip here would be ceremony |
| **Tool registry** | LLM/agents → real-world actions | model emits `files.move` tool call → ToolExecutor → security → automation |
| **Qt bridge** | Bus ↔ UI thread | `bridge.py`, the only place Qt and asyncio meet |

Rules: imports point downward only; peripherals (voice, UI, plugins) never import the brain — they only speak bus events; plugins import nothing except `assistant.plugins.sdk`.

---

## 4. Dependency graph

```
            ui          plugins/*
             │              │  (sdk only)
             ▼              ▼
        ┌─────────────────────────┐
        │        brain ◄── agents │
        └───────────┬─────────────┘
      ┌──────┬──────┼──────┬───────────┬─────┐
      ▼      ▼      ▼      ▼           ▼     ▼
     llm  memory  voice  vision  automation  web/services
      │      │      │      │           │     │
      └──┬───┴──────┴──┬───┴───────────┴─────┘
         ▼             ▼
      security      database
         └─────┬───────┘
               ▼
      core (bus, DI, lifecycle) ── models
               ▼
        config ── utils(logging)
```

`models/`, `config/`, `utils/` are importable from anywhere (they import nothing above L0). Everything else obeys the arrows.

---

## 5. Folder tree

```
jarvis/
├── pyproject.toml                  # PEP 621; uv-managed; ruff+mypy config
├── uv.lock
├── requirements.txt                # exported from lock, for pip users
├── README.md
├── CLAUDE.md                       # project instructions (via /init after scaffold)
├── .env.example                    # every env var documented; .env gitignored
├── .gitignore
├── config/
│   ├── defaults.yaml               # complete defaults, heavily commented
│   ├── config.yaml                 # machine-local overrides
│   └── profiles/default.yaml
├── assistant/
│   ├── __main__.py                 # python -m assistant [--profile X --no-ui --no-voice --debug]
│   ├── core/
│   │   ├── kernel.py  container.py  interfaces.py  errors.py
│   │   └── events/ (bus.py  event.py  topics.py  middleware.py)
│   ├── models/      (messages.py  memory.py  tools.py  plugin.py  agent.py  events.py)
│   ├── config/      (settings.py  loader.py  profiles.py)
│   ├── llm/
│   │   ├── base.py  router.py  registry.py  structured.py  usage.py
│   │   └── adapters/ (anthropic_adapter.py  openai_compat.py  gemini_adapter.py)
│   ├── brain/       (orchestrator.py  context.py  tool_executor.py  escalation.py  prompts/)
│   ├── memory/
│   │   ├── manager.py  extractor.py  retrieval.py  consolidation.py  decay.py  embeddings.py
│   │   └── stores/ (episodic.py  semantic.py  profile.py  vector.py)
│   ├── voice/
│   │   ├── pipeline.py  state.py  audio_io.py  wakeword.py  vad.py  interruption.py
│   │   ├── stt/ (base.py  cartesia_ink.py  whisper_local.py)
│   │   └── tts/ (base.py  cartesia.py)
│   ├── vision/      (capture.py  ocr.py  ui_inspector.py  analyzer.py  pdf.py)
│   ├── automation/  (apps.py  files.py  windows_mgmt.py  input_control.py  clipboard.py
│   │                 media.py  power.py  shell.py  processes.py  notifications.py  recording.py)
│   ├── web/         (search.py  news.py  weather.py  finance.py  wikipedia.py
│   │                 browser.py  downloads.py  youtube.py)
│   ├── agents/      (base.py  runtime.py  registry.py  planner.py  coordinator.py
│   │                 research.py  coding.py  execution.py)
│   ├── plugins/     (manager.py  discovery.py  manifest.py  base.py  context.py  sdk.py)
│   ├── services/
│   │   ├── scheduler.py  writing.py  translation.py
│   │   └── productivity/ (todos.py  notes.py  calendar.py  clipboard_history.py  pomodoro.py)
│   ├── security/    (permissions.py  policy.py  vault.py  audit.py  confirmations.py)
│   ├── database/    (engine.py  repositories/  migrations/)
│   ├── ui/
│   │   ├── app.py  bridge.py  theme/
│   │   ├── windows/ (bubble.py  chat.py  settings.py  plugin_manager.py
│   │   │             memory_viewer.py  logs_viewer.py  dashboard.py)
│   │   └── widgets/ (visualizer.py  mic_indicator.py  glass.py)
│   └── utils/       (logging.py  crash.py  aio.py  platform.py  text.py)
├── plugins/                        # bundled plugins, each independently installable
│   ├── calculator/ (plugin.yaml  plugin.py  tests/)
│   ├── spotify/  youtube/  vscode/  terminal/  git_github/  docker/  file_manager/ ...
├── tests/
│   ├── conftest.py  unit/  integration/  plugins/
├── scripts/         (install.ps1  dev.ps1)
├── docs/            (ARCHITECTURE.md  PLUGINS.md  SECURITY.md  CONFIG.md)
└── assets/          (icons/  sounds/  wakewords/)
```

---

## 6. Startup & shutdown sequence

```
python -m assistant --profile default
 1. Parse CLI args (--profile, --debug, --no-ui, --no-voice, --safe-mode)
 2. Load + validate config (defaults → config.yaml → profile → env). Invalid → exit with readable error.
 3. Init logging (console + rotating files + crash hooks). Everything after this is logged.
 4. Build DI container; register implementations per config.
 5. Open secrets vault (Windows Credential Manager). Missing keys → warn and DEGRADE
    (e.g. no Cartesia key → voice output off, text mode still works). Never crash on a missing key.
 6. Run Alembic migrations; open SQLite (WAL) + ChromaDB (embedded, persistent).
 7. Start event bus.
 8. Init LLM registry + router (lazy client connect; no boot-time API calls).
 9. Start memory manager; load user profile memories into working memory.
10. Load security policies (permission tiers, allow/block lists).
11. Plugin manager: discover → validate manifests → check permission grants → setup/start each.
    Each plugin wrapped in try/except: a broken plugin logs + is marked failed, boot continues.
12. Register agents with the runtime.
13. Start scheduler (restores persisted alarms/reminders).
14. Start voice pipeline (unless --no-voice): audio in → wake word loop begins.
15. Start UI on the shared qasync loop (unless --no-ui): bubble appears.
16. Publish system.ready → optional greeting. Total cold boot target: < 4s to ready
    (Whisper model loads lazily on first wake word to keep boot fast).
```

**Shutdown** (tray quit / SIGINT / `system.shutdown` event): reverse order — stop accepting input → cancel in-flight agent tasks (5s grace each) → flush memory writes + audit log → stop plugins → close DBs → stop bus → exit. A watchdog hard-exits after 15s so shutdown can never hang.

---

## 7. Event bus design

In-process async pub/sub. Typed events, hierarchical topics, isolation between subscribers.

```python
class Event(BaseModel):                     # models/events.py
    id: UUID; topic: str; ts: datetime
    source: str                             # "voice.pipeline", "plugin.spotify", ...
    correlation_id: UUID | None             # threads a conversation turn end-to-end
    priority: EventPriority                 # NORMAL | HIGH (interruptions jump the queue)
# Concrete payloads are subclasses: TranscriptFinal(Event), ResponseChunk(Event), ...

class EventBus(Protocol):
    def subscribe(self, pattern: str, handler, *, queue_size=256, overflow=Overflow.BLOCK) -> Subscription: ...
    async def publish(self, event: Event) -> None: ...
    async def request(self, event: Event, *, timeout: float) -> Event: ...   # correlation-id RPC, used sparingly
```

Design decisions:

- **Per-subscriber bounded queues.** Each subscription gets its own `asyncio.Queue` drained by its own task. A slow consumer (UI rendering) can never stall a critical one (TTS interruption). Overflow policy per subscription: `BLOCK` for must-not-lose consumers, `DROP_OLDEST` for telemetry-ish ones (waveform updates).
- **Wildcard patterns**: `voice.*`, `agent.task.*`, `*` (the audit middleware and logs viewer subscribe to `*`).
- **Error containment**: a handler exception is caught, logged, published to `system.error` — and errors raised *by* `system.error` handlers are suppressed (no loops). One bad plugin handler cannot take down the bus.
- **Middleware chain** on publish: debug logging → audit tap → metrics. This is where "log agent decisions like a distributed system" lives — every event is observable in one place.
- **Priority lane**: `HIGH` events (wake-word during TTS = barge-in, `system.shutdown`) bypass queued backlog.
- Delivery is at-most-once, in-process. Durability comes from SQLite (memory, audit, scheduler state), not the bus — a bus with persistence is a message broker, and we don't need one.

Core topic namespaces: `system.*`, `voice.*` (wake/transcript/speaking), `brain.*` (thinking/response chunks/completed), `tool.*` (requested/confirmed/completed/failed), `agent.task.*`, `memory.*`, `plugin.*`, `ui.*`, `security.*` (confirmation.required/resolved).

---

## 8. Memory architecture

Four tiers, mirroring how ChatGPT-style memory actually works in production:

```
T0 Working memory   (in-process)   current turns, active task, token-budgeted context
T1 Short-term       (SQLite)       full conversation history, rolling per-conversation summaries
T2 Long-term        (SQLite+Chroma)
     episodic   — things that happened ("on 2026-07-01 user deployed client X's bot")
     semantic   — facts, people, projects, goals ("user runs an AI services company")
     procedural — learned preferences about *how* to act ("always ask before installing")
T3 Profile          (SQLite)       structured typed preferences; injected every turn, no retrieval needed
```

**Write path** (async, post-turn — never blocks the response): exchange → `extractor.py` runs the `fast` model with structured output → candidate memories `{content, type, importance 1–10, entities}` → dedupe via embedding similarity (>0.9 → merge/update existing record, bump importance) → row in SQLite (source of truth) + vector in Chroma (index).

**Read path** (context building): query = current message + active topic → Chroma top-k cosine + SQLite candidates → rerank with the generative-agents formula:

```
score = 0.5·similarity + 0.3·(importance/10) + 0.2·exp(−Δt_last_access / τ_type)
```

top-n (token-budgeted) injected into the system prompt as a "What you remember" block; retrieved records get `last_accessed` bumped (access refreshes decay).

**Maintenance** (scheduler, nightly + on-demand):
- *Summarization*: conversations > N turns get rolling summaries (the `fast` model), so T0 context stays bounded.
- *Consolidation*: clusters of related episodic memories are compressed into one semantic memory ("user consistently prefers dark themes" replaces 9 episodes).
- *Decay*: importance decays per-type half-life (episodic fastest, profile never); below threshold → archived (soft-delete, restorable via memory viewer), never hard-deleted silently.

**Embeddings: local** — `fastembed` (ONNX, `bge-small-en-v1.5`, 384-dim). ~10ms per item, zero API cost, works offline. This matters: memory ops happen on every single turn.

SQLite tables: `conversations`, `messages`, `memories` (type, content, importance, embedding_id, created/last_accessed/access_count, status), `profile_prefs`, `tasks`, `projects`, `goals`. Chroma collections: `memories`, `documents` (ingested PDFs/files), one embedded persistent client — no server process.

---

## 9. Plugin architecture

Everything user-facing is a plugin or exposes tools like one; the framework makes a plugin a folder with two files.

**Discovery** — two sources: Python entry points (group `jarvis.plugins`) for pip-installed plugins (`uv pip install jarvis-plugin-spotify` → next boot it's there → independently installable, as specced), and the local `plugins/` directory for bundled/dev plugins.

**Manifest** (`plugin.yaml`) — declarative, validated against a pydantic schema:

```yaml
name: spotify
version: 1.0.0
description: Control Spotify playback
author: you
requires_core: ">=0.1"
permissions: [network, media.control]     # must be granted before the plugin runs
settings_schema: {client_id: str, ...}    # rendered automatically in Settings UI
```

**Lifecycle** — `BasePlugin`: `async setup(ctx)` → `async start()` → `async stop()`. The `PluginContext` is the *only* capability surface a plugin gets: a scoped bus (topics auto-prefixed `plugin.<name>.*`), its validated config section, a namespaced logger, tool registration, and permission-checked service facades. Plugins never import `assistant.*` internals — only `assistant.plugins.sdk`, the frozen public API.

**Tools are the payoff**: a plugin registers `Tool(name, description, params: pydantic model, handler, permission_tier, requires_confirmation)` and it is *automatically* exposed to the LLM's function calling, to all agents, and listed in the plugin manager UI. Adding a capability to Jarvis = writing one handler.

**Enforcement, not honor system**: the service facades check the plugin's granted permission scopes on every privileged call. An ungranted call raises `PermissionDenied`, is audit-logged, and can trigger a user grant prompt. Failed/misbehaving plugins are isolated: exceptions in plugin handlers never propagate past the bus or the tool executor.

---

## 10. LLM provider layer (summary)

Unified pydantic message/tool model; adapters translate. **Role-based routing** is the key config surface:

```yaml
llm:
  roles:                                       # free-tier defaults — $0
    chat:   {provider: groq,   model: llama-3.3-70b-versatile, fallbacks: [gemini/gemini-2.5-flash]}
    fast:   {provider: groq,   model: llama-3.1-8b-instant}    # intent, memory extraction, summaries
    vision: {provider: gemini, model: gemini-2.5-flash}
  cost_ceiling_per_day_usd: 1.00
  providers:                                   # all seven available; keys via env
    groq:       {kind: openai_compat, base_url: "https://api.groq.com/openai/v1", api_key_env: GROQ_API_KEY}
    gemini:     {kind: gemini, api_key_env: GEMINI_API_KEY}
    ollama:     {kind: openai_compat, base_url: "http://localhost:11434/v1"}
    lmstudio:   {kind: openai_compat, base_url: "http://localhost:1234/v1"}
    openai:     {kind: openai_compat, base_url: "https://api.openai.com/v1", api_key_env: OPENAI_API_KEY}
    openrouter: {kind: openai_compat, base_url: "https://openrouter.ai/api/v1", api_key_env: OPENROUTER_API_KEY}
    anthropic:  {kind: anthropic, api_key_env: ANTHROPIC_API_KEY}
```

Switching providers = editing this block. Nothing else changes. Groq's free tier is rate-limited but extremely fast (ideal for voice); Gemini's free tier covers vision. If a paid Anthropic/OpenAI key is ever added, the adapters already exist — the Anthropic one applies prompt caching to the stable system prompt.

---

## 11. Voice pipeline

```
mic (sounddevice, 16 kHz mono)
 ├─► wake word: openWakeWord ("hey jarvis" pretrained; "computer" community model;
 │   "assistant" custom-trained) — always on, ~1% CPU, fully local
 └─► on wake: Silero VAD (ONNX) gates capture ─► Cartesia Ink-Whisper (WebSocket streaming
     STT — default; faster-whisper is the offline/local fallback) ─► partial transcripts on
     bus (live UI captions) ─► endpoint = 700 ms VAD silence ─► voice.transcript.final ─► brain
brain response chunks ─► sentence splitter ─► Cartesia Sonic (WebSocket streaming,
     emotion + speed controls from config) ─► sounddevice output
```

- **State machine**: `IDLE → LISTENING → THINKING → SPEAKING`, explicit transitions on the bus so the UI bubble always reflects true state.
- **Barge-in**: while SPEAKING, wake word (or sustained VAD speech, configurable) → HIGH-priority interrupt event → playback flushed, LLM stream cancelled, back to LISTENING in <150 ms.
- **Latency budget** (end of user speech → first audio out): endpoint 700 ms wait + Ink-Whisper final ~100 ms (streaming, transcript ready almost at endpoint) + Groq TTFT ~200–400 ms + Cartesia TTFB ~150 ms ≈ **1.2–1.5 s** — better than the original estimate, because both STT and LLM choices are latency-optimized. The local faster-whisper fallback adds ~1–2 s on this CPU; it's for offline use, not the default path.
- Noise robustness: Silero VAD is itself strongly noise-robust; an optional `noisereduce` pre-filter stays config-gated off by default (it adds latency for marginal gain on decent mics).

Wake-word engine alternative: **Picovoice Porcupine** has *built-in* "jarvis" and "computer" keywords and better accuracy, but needs an account/AccessKey and its license is per-user. openWakeWord is the default for local-first purity; Porcupine is a one-line config swap. Flagged as an open decision below.

---

## 12. Security model

- **Permission tiers** on every tool: `SAFE` (read-only: search, screenshot) → `LOW` (open app, clipboard read) → `MEDIUM` (file write/move, keyboard/mouse automation, shell read) → `HIGH` (delete, shell write, power actions). HIGH always requires explicit confirmation (voice "yes, delete it" or GUI dialog); MEDIUM confirms unless allowlisted. File deletion is confirmation-required per spec, and delete goes to Recycle Bin (`send2trash`), not unlink.
- **Allow/block lists** in config: apps, path globs (protected dirs like `C:\Windows`), shell command patterns, domains.
- **Vault**: API keys in Windows Credential Manager via `keyring` (DPAPI-encrypted at rest, satisfying "encrypted API keys" without inventing crypto). `.env` for dev convenience; a boot-time warning if secrets are found in plaintext config. Keys are never logged (Loguru filter scrubs known secret patterns).
- **Audit log**: append-only SQLite table — every tool execution, permission decision, confirmation, and agent action with timestamps and correlation IDs. Viewable in the logs UI, exportable as JSONL.

---

## 13. Recommended stack (2026)

| Domain | Choice | Why / alternative |
|---|---|---|
| Packaging | **uv** + PEP 621 pyproject, hatchling | Standard by 2026; Poetry-compatible pyproject |
| Config | pydantic v2 + pydantic-settings + PyYAML | Validated, layered, typed |
| Logging | Loguru + Rich | Per spec; rotating files + pretty console |
| DB | SQLAlchemy 2.0 async + aiosqlite + Alembic | Typed repos, real migrations |
| Vector DB | ChromaDB (embedded) | Per spec; no server process |
| Embeddings | fastembed (ONNX, bge-small) | Local, free, ~10 ms |
| LLM SDKs | anthropic, openai (covers 5 providers), google-genai | See §0.1 |
| STT | Cartesia Ink-Whisper (default) / faster-whisper offline fallback | Uses the key you already have; no-GPU CPU can't stream Whisper fast enough |
| Wake word | openWakeWord (alt: pvporcupine) | See §11 |
| VAD | silero-vad (ONNX) | Best open VAD |
| Audio I/O | sounddevice | PortAudio; PyAudio is abandonware |
| TTS | cartesia (official SDK, WS streaming) | Per spec |
| GUI | PySide6 + qasync | Per spec; qasync merges Qt & asyncio loops |
| OS automation | pywin32, pyautogui, uiautomation, psutil, pycaw, screen-brightness-control, windows-toasts, mss, send2trash, pyperclip | Battle-tested Windows set |
| Browser | Playwright (async) | Per spec |
| OCR | rapidocr-onnxruntime (alt: easyocr) | See §0.4 |
| PDF | PyMuPDF | Fastest, most robust |
| HTTP | httpx | Async-native |
| Web data | ddgs (DuckDuckGo, keyless — default), Open-Meteo, yfinance, CoinGecko, wikipedia REST, yt-dlp | Search backend pluggable; Tavily/Brave/SearXNG config-selectable if keys/Docker appear later |
| Scheduling | APScheduler 4.x | Async-native, persistent jobs |
| Secrets | keyring (Windows Credential Manager) + python-dotenv | DPAPI-backed |
| Testing | pytest, pytest-asyncio, pytest-qt, respx | respx mocks httpx; adapters tested against recorded fixtures |
| Quality | ruff (lint+format), mypy --strict, pre-commit | Non-negotiable for "company could continue this" |

---

## 14. Build order (one module per response, each milestone runnable)

1. **Scaffold** — pyproject, config system, logging/crash, models, `.env.example`, git init
2. **Kernel** — event bus + DI container + lifecycle (with unit tests; the most-tested code in the repo)
3. **LLM layer** — adapters, router, structured output, usage tracking
4. **Brain v1** — text REPL chat, end-to-end ✅ *first working assistant*
5. **Database + memory** — Jarvis remembers you across sessions
6. **Security** — permissions, vault, audit, confirmations
7. **Tool framework + automation** — controls Windows via text commands
8. **Voice** — wake word → STT → Cartesia TTS with barge-in ✅ *the "Jarvis" moment*
9. **Plugin framework** + first bundled plugins (calculator, file manager, terminal)
10. **Web + productivity** services and plugins
11. **Vision** — OCR, UI inspector, screen analysis
12. **Agents** — planner/coordinator/specialists
13. **GUI** — bubble, chat, settings, viewers, dashboard
14. **Packaging & hardening** — install.ps1, docs, integration test pass, /init CLAUDE.md refresh

Voice lands at step 8, not step 2, deliberately: voice is the hardest subsystem to debug, and debugging it on top of a proven brain/tool core beats debugging everything simultaneously.

---

## 15. Cost & latency profile

- **Latency**: voice round-trip 1.5–2.0 s (budget in §11); text chat TTFT < 1 s; memory retrieval < 30 ms (local embeddings + SQLite); boot < 4 s.
- **Cost drivers** (with the free-tier defaults): LLM $0 (Groq + Gemini free tiers; rate limits are the constraint, not dollars — the router falls back between them). The **only paid usage is Cartesia**: TTS ~$0.02–0.05/min of speech + Ink-Whisper STT (~$0.10–0.15/hr of listening — and it only listens after a wake word, so real cost is minutes/day). Embeddings, wake word, VAD, OCR: $0 local. Daily cost ceiling still enforced as a guardrail.

---

## 16. Decisions — resolved 2026-07-03

1. **uv over Poetry** — approved.
2. **3 adapters covering 7 providers** — approved.
3. **Wake word** — openWakeWord (fully local), Porcupine behind the same interface as a config swap.
4. **Search backend** — DuckDuckGo (`ddgs`, keyless) as default; Tavily/SearXNG remain config options. (Tavily was dropped as default because no API key is available.)
5. **Build order** (§14) — approved, voice at step 8.
6. **LLM brain** — free-tier cloud: Groq (chat/fast) + Gemini (vision), $0; optional Ollama offline fallback. Chosen over fully-local because the target machine has no GPU.
7. **STT** — Cartesia Ink-Whisper streaming by default; faster-whisper as offline fallback.
