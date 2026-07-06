# Developer helper: run the quality gate (lint, types, tests) for the backend.
#   powershell -ExecutionPolicy Bypass -File scripts\dev.ps1 [check|test|lint|fmt|ui]

param([string]$task = "check")

$ErrorActionPreference = "Stop"
Set-Location (Split-Path -Parent $PSScriptRoot)

switch ($task) {
    "test" { uv run pytest -q }
    "lint" { uv run ruff check . }
    "fmt"  { uv run ruff format .; uv run ruff check --fix . }
    "types" { uv run mypy assistant }
    "ui"   { Set-Location desktop; npm run build }
    "check" {
        uv run ruff check .
        uv run pytest -q
        Write-Host "Backend quality gate passed." -ForegroundColor Green
    }
    default { Write-Host "Unknown task '$task'. Use: check | test | lint | fmt | types | ui" }
}
