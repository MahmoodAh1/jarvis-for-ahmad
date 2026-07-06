# Security model

Jarvis can control your computer, so every action the LLM takes passes through a
security gate before it runs. The layers:

## Permission tiers

Every tool declares a tier; the gate enforces it on each call:

| Tier | Examples | Behavior |
|---|---|---|
| `SAFE` | search, screenshot, read weather, list windows | runs freely |
| `LOW` | open an app, read clipboard, set volume | runs freely |
| `MEDIUM` | move/copy files, type, click, run app | confirms unless `confirm_medium_tier: false` or allowlisted |
| `HIGH` | delete, shell execution, kill process, shutdown | **always** confirms |

The type system rejects a HIGH-tier tool that doesn't declare `requires_confirmation`,
so a dangerous tool can never ship without a prompt.

## Confirmations

When confirmation is required, the active surface asks:

- **Desktop UI** — a modal Approve/Deny dialog
- **Terminal** — a `(y/N)` prompt

Fail-safe by design: a timeout, a missing prompt surface, or a prompt crash all resolve
to **denied**.

## Policy

Configured in `config/*.yaml` under `security`:

- **Protected paths** — file mutations refuse to touch these subtrees (`C:\Windows`, …),
  regardless of tier
- **Blocked commands** — the shell tool refuses commands matching these patterns
- **Allowed apps** — apps that skip MEDIUM-tier confirmation

Deletion goes to the **Recycle Bin** (recoverable), never a hard unlink.

## Secrets

API keys are stored in the Windows Credential Manager (DPAPI-encrypted at rest) via
`keyring`, or in a gitignored `.env`. Keys are never written to YAML and are scrubbed
from all logs and audit records.

## Audit log

Every tool authorization, confirmation decision, and execution outcome is written to an
append-only SQLite table with timestamps and correlation IDs. Parameters are
secret-scrubbed before storage. This applies to agent actions too — the multi-agent
team's tool calls go through the same gate and audit.

## Plugins

Plugins declare permission scopes in their manifest and must be granted them (auto-granted
for bundled plugins by default; opt-in via `plugins.grants` when `auto_grant: false`).
A plugin that requests an ungranted scope refuses to start. Plugin failures are isolated —
a broken plugin never affects the core or other plugins.
