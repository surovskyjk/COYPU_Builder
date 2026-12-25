#Requires -Version 5.1
<#
.SYNOPSIS
  Starts the backend service and the Godot client for development.
.PARAMETER Editor
  Open the Godot editor instead of running the main scene.
.PARAMETER NoBackend
  Do not spawn the backend (e.g. it is already running under a debugger).
.PARAMETER VR
  Start the client in VR mode (Godot's --xr-mode on), so OpenXR starts and "Enter VR" can show the 3D view in
  the headset. The headset's OpenXR runtime must be running first.
.PARAMETER Screen
  The index of the screen the client's window opens on (Godot's --screen), counted from 0. Anything but a
  whole number is refused before anything starts.
.PARAMETER DryRun
  Print what would start, the backend's command, its log file and Godot's arguments, and start nothing.
.DESCRIPTION
  The backend creates its own session token and publishes it, with its port, in a discovery record that
  only the current user can read (docs/protocol/attach.md). The client is started with --attach and finds
  that record itself; no token is ever passed on a command line.

  The backend runs without a window (T-256). Its log, what it writes to stderr, goes to a file in the app's
  log folder (COYPU_BUILDER_HOME\logs when that is set, else COYPU Builder\logs under LOCALAPPDATA), whose
  path the console prints. Its stdout, which carries the session token when it is not a console, goes
  nowhere. The backend stops when the client exits, and also when this script's PowerShell is gone.
#>
param(
    [int]$Port = 8765,
    [switch]$Editor,
    [switch]$NoBackend,
    [switch]$VR,
    [string]$Screen = "",
    [switch]$DryRun
)

$ErrorActionPreference = "Stop"
if ($Screen -ne "" -and $Screen -notmatch '^[0-9]+$') {
    [Console]::Error.WriteLine("run_dev: -Screen takes the index of a screen, a whole number from 0, not '$Screen'; nothing was started")
    exit 2
}
$root = Split-Path $PSScriptRoot -Parent
# The backend writes its record under COYPU_BUILDER_HOME\runtime and its logs under COYPU_BUILDER_HOME\logs when that
# is set (T-160), else under LOCALAPPDATA.
$coypuHome = $env:COYPU_BUILDER_HOME
if ($coypuHome) {
    $runtime = Join-Path $coypuHome "runtime"
    $logs = Join-Path $coypuHome "logs"
} else {
    $runtime = Join-Path $env:LOCALAPPDATA "COYPU Builder\runtime"
    $logs = Join-Path $env:LOCALAPPDATA "COYPU Builder\logs"
}
$backendLog = Join-Path $logs ("run_dev-backend-{0}.log" -f (Get-Date -Format "yyyyMMdd-HHmmss"))

$godotArgs = @("--path", ('"{0}"' -f (Join-Path $root "client")))
if ($Screen -ne "") {
    # --screen is an engine argument, like --xr-mode: it goes before "--", where the user arguments start.
    $godotArgs += @("--screen", $Screen)
}
if ($Editor) {
    $godotArgs += "--editor"
} else {
    if ($VR) {
        $godotArgs += @("--xr-mode", "on")
    }
    $godotArgs += @("--", "--attach", "--backend-url", "ws://127.0.0.1:$Port")
    if ($VR) {
        # The engine keeps --xr-mode to itself, so the app is told too: Enter VR then says what is missing.
        $godotArgs += "--vr"
    }
}
$backendArgs = "run coypu-builder-backend serve --port $Port --exit-with-parent $PID"
if ($DryRun) {
    if (-not $NoBackend) {
        Write-Host "backend: uv $backendArgs (no window)"
        Write-Host "backend log: $backendLog"
    }
    Write-Host ("godot: " + ($godotArgs -join " "))
    exit 0
}

$uv = (Get-Command uv -ErrorAction SilentlyContinue).Source
if (-not $uv) {
    $uv = Join-Path $env:LOCALAPPDATA "Microsoft\WinGet\Links\uv.exe"
}
if (-not (Test-Path $uv)) {
    # winget's Links shim isn't always present; fall back to the versioned Packages install directory.
    $packaged = Get-ChildItem (Join-Path $env:LOCALAPPDATA "Microsoft\WinGet\Packages") `
        -Filter "uv.exe" -Recurse -Depth 1 -ErrorAction SilentlyContinue |
        Where-Object { $_.Directory.Name -like "astral-sh.uv_*" } |
        Select-Object -First 1
    if ($packaged) { $uv = $packaged.FullName }
}
if (-not (Test-Path $uv)) { throw "uv not found; install with: winget install --id astral-sh.uv -e" }

$godot = Get-ChildItem (Join-Path $PSScriptRoot "godot") -Filter "Godot_v*_win64.exe" -ErrorAction SilentlyContinue |
    Select-Object -First 1
if (-not $godot) { throw "Godot not installed; run tools\install_godot.ps1 first" }

$backendPid = $null
$backendRecord = $null
if (-not $NoBackend) {
    New-Item -ItemType Directory -Force -Path $logs | Out-Null
    Write-Host "Starting backend on ws://127.0.0.1:$Port, without a window"
    Write-Host "Backend log: $backendLog"
    # cmd redirects the backend's streams: stderr, its log, to the file, and stdout, which names the token, nowhere.
    $command = '/d /c ""{0}" {1} 1>NUL 2>"{2}""' -f $uv, $backendArgs, $backendLog
    Start-Process -FilePath "cmd.exe" -ArgumentList $command -WorkingDirectory (Join-Path $root "backend") `
        -WindowStyle Hidden | Out-Null

    # Wait until the backend has published its discovery record (the record is read here only to compare
    # its port and pid; the token in it is never printed).
    $deadline = (Get-Date).AddSeconds(60)
    while (-not $backendPid -and (Get-Date) -lt $deadline) {
        Start-Sleep -Milliseconds 250
        foreach ($file in @(Get-ChildItem -Path $runtime -Filter "backend-*.json" -ErrorAction SilentlyContinue)) {
            try {
                $record = [System.IO.File]::ReadAllText($file.FullName) | ConvertFrom-Json
                if ($record.port -eq $Port -and (Get-Process -Id $record.pid -ErrorAction SilentlyContinue)) {
                    $backendPid = [int]$record.pid
                    $backendRecord = $file.FullName
                }
            } catch { }
        }
    }
    if (-not $backendPid) {
        throw "the backend did not publish a discovery record on port $Port within 60 s; see $backendLog"
    }
}

try {
    # Godot is a windowed program, so the script waits for it explicitly.
    $client = Start-Process -FilePath $godot.FullName -ArgumentList ($godotArgs -join " ") -PassThru
    $client.WaitForExit()
} finally {
    if ($backendPid) {
        # The client is gone: the backend this script started stops too, and its discovery record goes with it.
        Stop-Process -Id $backendPid -ErrorAction SilentlyContinue
        if ($backendRecord) { Remove-Item -LiteralPath $backendRecord -ErrorAction SilentlyContinue }
        Write-Host "Backend stopped; its log is $backendLog"
    }
}
