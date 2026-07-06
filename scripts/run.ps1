# One-command launcher: start the Jarvis backend, then open the desktop window.
#   powershell -ExecutionPolicy Bypass -File scripts\run.ps1
#   (or right-click the file in Explorer -> "Run with PowerShell")

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

Write-Host "Starting the Jarvis backend..." -ForegroundColor Cyan
# Launch the backend in its own window so you can see its logs and close it later.
Start-Process powershell -ArgumentList "-NoExit", "-Command", "cd '$root'; uv run jarvis"

# Wait for the backend to come up (HTTP health check).
Write-Host "Waiting for the backend to be ready..." -ForegroundColor Yellow
$ready = $false
for ($i = 0; $i -lt 60; $i++) {
    try {
        $r = Invoke-WebRequest -Uri "http://127.0.0.1:8765/api/health" -TimeoutSec 2 -UseBasicParsing
        if ($r.StatusCode -eq 200) { $ready = $true; break }
    } catch { Start-Sleep -Milliseconds 800 }
}

if (-not $ready) {
    Write-Host "Backend did not start in time. Check the backend window for errors." -ForegroundColor Red
    exit 1
}
Write-Host "Backend is up." -ForegroundColor Green

# Open the desktop window: prefer the built exe, else fall back to dev mode.
$exe = Join-Path $root "desktop\src-tauri\target\debug\jarvis.exe"
$exeRelease = Join-Path $root "desktop\src-tauri\target\release\jarvis.exe"
if (Test-Path $exeRelease) {
    Write-Host "Opening Jarvis..." -ForegroundColor Cyan
    Start-Process $exeRelease
} elseif (Test-Path $exe) {
    Write-Host "Opening Jarvis..." -ForegroundColor Cyan
    Start-Process $exe
} else {
    Write-Host "No built app found — launching the dev window (npm run tauri dev)..." -ForegroundColor Yellow
    Set-Location (Join-Path $root "desktop")
    npm run tauri dev
}

Write-Host "Jarvis is running. Talk to it in the window, or say 'Hey Jarvis'." -ForegroundColor Green
