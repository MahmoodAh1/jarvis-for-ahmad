# Configuration

Jarvis is config-driven. Settings are layered, lowest to highest precedence:

1. `config/defaults.yaml` — every key with a documented default (do not edit)
2. `config/config.yaml` — your machine-local overrides (gitignored)
3. `config/profiles/<name>.yaml` — per-profile overrides (`--profile <name>`)
4. Environment variables — `JARVIS_*`, with `__` nesting (e.g. `JARVIS_LOGGING__LEVEL=DEBUG`)

Everything is validated at startup by typed pydantic models; a bad value fails fast
with a readable error instead of breaking at feature-use time.

## Secrets

API keys never live in YAML. Provide them via:

- `.env` at the project root (copy from `env.example`), or
- the system credential vault: `uv run jarvis --set-secret GROQ_API_KEY`

`uv run jarvis --doctor` reports which keys are present and where they resolve from.

## Key sections

| Section | What it controls |
|---|---|
| `app` | name, active profile, debug |
| `paths` | data / logs / plugins directories |
| `logging` | level, console/file sinks, rotation, retention |
| `llm` | role→model routing (`chat`/`fast`/`vision`), providers, fallbacks, cost ceiling |
| `brain` | tool-loop iteration cap, tool timeout, history window |
| `memory` | embedding model, dedupe/consolidation thresholds, retrieval weights, decay half-lives |
| `security` | MEDIUM-tier confirmation, protected paths, blocked commands, allowed apps |
| `automation` | enable, shell enable, shell timeout, output cap, power-action delay |
| `vision` | enable, OCR languages, max image size sent to the vision model |
| `agents` | enable, per-agent budgets (steps/cost/timeout), planner role |
| `plugins` | enable, auto-grant, disabled list, per-plugin grants and settings |
| `web` | search backend, max results |
| `voice` | wake engine/words/sensitivity, STT/TTS engine + voice id |
| `ui` | enable (backend serves the desktop UI), theme |

## Switching LLM providers

Editing the `llm` block is the only change needed to switch providers — the adapters
already exist for OpenAI, Groq, OpenRouter, Ollama, LM Studio, Anthropic, and Gemini:

```yaml
llm:
  roles:
    chat: { provider: groq, model: llama-3.3-70b-versatile, fallbacks: [gemini/gemini-2.5-flash] }
    fast: { provider: groq, model: llama-3.1-8b-instant }
    vision: { provider: gemini, model: gemini-2.5-flash }
```

## Profiles

A profile switches the whole persona (models, voice, wake words, permissions):

```powershell
uv run jarvis --profile work
```

Create `config/profiles/work.yaml` with only the keys that differ from defaults.
