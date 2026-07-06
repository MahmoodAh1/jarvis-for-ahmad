# Sets up Jarvis for daily use:
#   - Desktop icon        -> opens the app (starts the backend first if needed)
#   - Start Menu entry    -> same
#   - Login auto-start    -> backend launches hidden when you sign in
#
# Run once:  powershell -ExecutionPolicy Bypass -File scripts\install-permanent.ps1
# Undo:      add  -Remove   to delete all three.

param([switch]$Remove)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$launcher = Join-Path $root "scripts\jarvis.vbs"
$backend = Join-Path $root "scripts\backend.vbs"
$icon = Join-Path $root "desktop\src-tauri\icons\icon.ico"

$desktop = [Environment]::GetFolderPath("Desktop")
$programs = [Environment]::GetFolderPath("Programs")
$startup = [Environment]::GetFolderPath("Startup")

$links = @{
    "Desktop icon"    = Join-Path $desktop "Jarvis.lnk"
    "Start Menu"      = Join-Path $programs "Jarvis.lnk"
    "Login auto-start" = Join-Path $startup "Jarvis Backend.lnk"
}

if ($Remove) {
    foreach ($name in $links.Keys) {
        if (Test-Path $links[$name]) { Remove-Item $links[$name]; Write-Host "Removed $name" -ForegroundColor Yellow }
    }
    Write-Host "Jarvis shortcuts removed." -ForegroundColor Green
    exit 0
}

$ws = New-Object -ComObject WScript.Shell

function New-JarvisShortcut($path, $target, $desc) {
    $sc = $ws.CreateShortcut($path)
    $sc.TargetPath = "wscript.exe"
    $sc.Arguments = '"' + $target + '"'
    $sc.WorkingDirectory = $root
    $sc.IconLocation = $icon
    $sc.Description = $desc
    $sc.Save()
}

New-JarvisShortcut $links["Desktop icon"] $launcher "Open Jarvis"
New-JarvisShortcut $links["Start Menu"] $launcher "Open Jarvis"
New-JarvisShortcut $links["Login auto-start"] $backend "Jarvis backend (starts hidden at login)"

Write-Host ""
Write-Host "Jarvis is set up for daily use:" -ForegroundColor Green
Write-Host "  - Double-click the 'Jarvis' icon on your Desktop (or Start Menu) to open it."
Write-Host "  - The backend now starts automatically and hidden when you log in,"
Write-Host "    so you can say 'Hey Jarvis' anytime."
Write-Host ""
Write-Host "To undo:  powershell -ExecutionPolicy Bypass -File scripts\install-permanent.ps1 -Remove"
