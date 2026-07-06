# Jarvis one-command installer for Windows.
#   Run from the project root:  powershell -ExecutionPolicy Bypass -File scripts\install.ps1
#
# Installs uv (if missing), provisions Python 3.13 + all dependencies, and
# prepares a .env for your API keys.

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

Write-Host "== Jarvis installer ==" -ForegroundColor Cyan

function Have($cmd) { $null -ne (Get-Command $cmd -ErrorAction SilentlyContinue) }

# 1. uv --------------------------------------------------------------------
if (-not (Have "uv")) {
    Write-Host "Installing uv (Python package manager)..." -ForegroundColor Yellow
    if (Have "winget") {
        winget install --id astral-sh.uv -e --accept-source-agreements --accept-package-agreements
    } else {
        irm https://astral.sh/uv/install.ps1 | iex
    }
    Write-Host "uv installed. If 'uv' is not found below, open a NEW terminal and re-run." -ForegroundColor Yellow
}
uv --version

# 2. Dependencies ----------------------------------------------------------
Write-Host "Installing Python 3.13 and all dependencies (this can take a few minutes)..." -ForegroundColor Yellow
uv sync

# 3. Environment file ------------------------------------------------------
if (-not (Test-Path ".env")) {
    Copy-Item "env.example" ".env"
    Write-Host "Created .env from env.example." -ForegroundColor Green
}

# 4. Next steps ------------------------------------------------------------
Write-Host ""
Write-Host "== Almost done ==" -ForegroundColor Cyan
Write-Host "1. Put your keys in .env (or use the vault):"
Write-Host "     CARTESIA_API_KEY  (voice - required for speech)"
Write-Host "     GROQ_API_KEY      (free - the main brain)     https://console.groq.com"
Write-Host "     GEMINI_API_KEY    (free - vision)             https://aistudio.google.com"
Write-Host "   Or store any key securely:  uv run jarvis --set-secret GROQ_API_KEY"
Write-Host "2. Pick a voice id at https://play.cartesia.ai and set voice.tts.voice_id in config\config.yaml"
Write-Host "3. Verify:   uv run jarvis --doctor"
Write-Host "4. Run:      uv run jarvis        (add --no-ui for terminal mode)"
Write-Host ""
Write-Host "Done." -ForegroundColor Green
