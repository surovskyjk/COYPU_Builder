#Requires -Version 5.1
<#
.SYNOPSIS
  The GPU stereo proxy (T-240, contract 2): plays the VR route through the scripted XR interface in the VR look and prints the
  frame-timing monitor's numbers against the budget.
.DESCRIPTION
  Starts the backend hidden (no console window; its errors go to backend_stderr.log in the output folder, and its standard
  output, which holds its discovery record and so its token, is dropped), waits for its discovery record, then starts the windowed Godot console build with --xr-mock, the route's project and
  the route (--xr-route). The app enters VR on the mock (two views at its per-eye size, 2064 x 2208), plays the route and quits;
  its log (coypu/xr_route_log/1) is copied to route_log.json in the output folder, and a table of each segment's and the whole
  route's numbers is printed against the route's thresholds and against the proxy gate (the time thresholds less -MarginMs).

  The frames are paced by the app, not by the monitor: vsync is off (Godot's --disable-vsync) and the frames are capped at -MaxFps
  (Godot's --max-fps, 90 by default), so a 60 Hz monitor does not cap the measurement at 60 frames a second. A driver that forces
  vsync on is not overridden by this; the route log records the cap and the vsync mode the app ran with.

  Run it on the target PC, never in CI. It opens one window, on the screen -Screen names (Godot numbers the screens from 0); a
  -Screen that is not a screen index is refused before anything starts.

  The PC's own load is sampled once a second beside the run (Windows' typeperf, into pc_load.csv in the output folder): the processor,
  the threads waiting for one, the free memory and the pages read from the disk. The script prints each of the route's three longest
  frames with the load of its second. Other programs that fill the processor or the memory make long frames of their own (T-296,
  F445), and a frame that ran while the PC was full is marked so. The gate does not change: such a run is repeated on a quiet PC.

  Network: like tools/capture.ps1, the backend and the app reach no host but loopback: the proxy variables name a closed loopback
  port. -AllowNetwork leaves the network open, for a first run that fills the provider cache of a project that keeps provider
  references (its terrain is fetched again when it opens).

  Folders: COYPU_BUILDER_HOME as it is set (so a provider cache is kept between runs), or a fresh temporary one, removed afterwards,
  when it is not set. The app's user:// (APPDATA) is a fresh folder under the output folder, so no user setting reaches the run.
  A route whose project names ${COYPU_DATA} needs that variable; without it the run is skipped (exit 0, "skipped").

  Exit codes: 0 the route ran and met the proxy gate; 6 the route ran and missed a number of the gate (the table says which);
  1 the run failed (see the errors it prints); 2 it did not finish within -TimeoutS and the processes it started were killed;
  4 Godot wrote an ERROR: line to its stderr; 5 a line of Godot's logs holds SCRIPT ERROR. It kills only what it started.
.PARAMETER Screen
  The screen the window opens on, by Godot's index (0, 1, ...). Required.
.PARAMETER Route
  The route file. Default: the scenario-1 route, client/addons/coypu_xr/route/vr_route_scenario1.json.
.PARAMETER Out
  Output folder. Default: captures\<yyyyMMdd-HHmmss>-vr-proxy\ at the repository root (git-ignored).
.PARAMETER MaxFps
  The frame cap, in frames per second. Default 90, the headset's rate.
.PARAMETER MarginMs
  The proxy gate's margin below the route's time thresholds (ADR 0026 section 5's 9.0 ms), for the compositor and the link's
  encoding. Default 1.0: the gate asks for 8.0 ms.
.PARAMETER Resolution
  The window's size, WxH. The eyes render at the mock's per-eye size whatever the window's size.
.PARAMETER TimeoutS
  Wall-clock limit for the whole run, in seconds.
.PARAMETER AllowNetwork
  Leave the network open for the backend and the app (a first run that fills the provider cache).
#>
param(
    [string]$Screen = "",
    [string]$Route = "",
    [string]$Out = "",
    [int]$MaxFps = 90,
    [double]$MarginMs = 1.0,
    [string]$Resolution = "1280x720",
    [int]$TimeoutS = 1800,
    [switch]$AllowNetwork
)

$ErrorActionPreference = "Stop"
# The screen is checked first, before anything is written, set or started, as COYPU_CAPTURE_SCREEN is in tools/capture.ps1.
if ($Screen -notmatch '^\d+$') {
    throw "-Screen must be a screen index (0, 1, ...), not '$Screen'"
}
if ($Resolution -notmatch '^\d+x\d+$') { throw "-Resolution must be WxH, not '$Resolution'" }
if ($MaxFps -le 0) { throw "-MaxFps must be positive" }

$root = Split-Path $PSScriptRoot -Parent
$client = Join-Path $root "client"
$backendDir = Join-Path $root "backend"
if (-not $Route) { $Route = Join-Path $client "addons\coypu_xr\route\vr_route_scenario1.json" }
if (-not (Test-Path -LiteralPath $Route -PathType Leaf)) { throw "route '$Route' not found" }
$routePath = (Resolve-Path -LiteralPath $Route).Path
$routeText = [System.IO.File]::ReadAllText($routePath)
$routeData = $routeText | ConvertFrom-Json
$project = [string]$routeData.project
if (-not $project) { throw "the route names no project" }

# The project path: each ${NAME} from the environment. An unset variable skips the run, so the repository never needs a local path.
$unset = @()
foreach ($match in [regex]::Matches($project, '\$\{([A-Za-z_][A-Za-z0-9_]*)\}')) {
    $name = $match.Groups[1].Value
    $value = [Environment]::GetEnvironmentVariable($name)
    if ([string]::IsNullOrEmpty($value)) { $unset += $name; continue }
    $project = $project.Replace('${' + $name + '}', $value.TrimEnd('\', '/'))
}
if ($unset.Count -gt 0) {
    Write-Host ("skipped: {0} is not set" -f ($unset -join ", "))
    exit 0
}
if ($project.StartsWith("res://")) { $project = Join-Path $client $project.Substring(6) }
$project = [System.IO.Path]::GetFullPath($project)
if (-not (Test-Path -LiteralPath $project -PathType Leaf)) { throw "the route's project was not found (its variable expands to a missing file)" }

$godot = Get-ChildItem (Join-Path $PSScriptRoot "godot") -Filter "Godot_v*_win64_console.exe" -ErrorAction SilentlyContinue |
    Select-Object -First 1
if (-not $godot) { throw "Godot not installed; run tools\install_godot.ps1 first" }

# The uv executable: on PATH, else the winget locations (docs/tasks/README.md, environment reminders).
function Find-Uv {
    $onPath = Get-Command uv -ErrorAction SilentlyContinue
    if ($onPath) { return $onPath.Source }
    $link = Join-Path $env:LOCALAPPDATA "Microsoft\WinGet\Links\uv.exe"
    if (Test-Path -LiteralPath $link) { return $link }
    $package = Get-ChildItem (Join-Path $env:LOCALAPPDATA "Microsoft\WinGet\Packages") -Filter "astral-sh.uv_*" -Directory -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($package -and (Test-Path -LiteralPath (Join-Path $package.FullName "uv.exe"))) { return (Join-Path $package.FullName "uv.exe") }
    throw "uv not found; put it on PATH or install it with winget (astral-sh.uv)"
}

function Quote([string]$value) { '"' + $value + '"' }

# taskkill /T /F on a process tree, silently (it complains about children that already exited).
function Stop-ProcessTree([int]$ProcessId) {
    & cmd.exe /c "taskkill /T /F /PID $ProcessId >nul 2>&1"
}

# The process ids under $RootId, by parent chain (the backend's uv and python under its cmd), with their creation dates.
function Get-TreeIds([int]$RootId) {
    $children = @{}
    foreach ($process in @(Get-CimInstance Win32_Process -Property ProcessId, ParentProcessId, CreationDate)) {
        $parent = [int]$process.ParentProcessId
        if (-not $children.ContainsKey($parent)) { $children[$parent] = New-Object System.Collections.ArrayList }
        [void]$children[$parent].Add($process)
    }
    $found = @{}
    $queue = New-Object System.Collections.Queue
    $queue.Enqueue($RootId)
    while ($queue.Count -gt 0) {
        $id = [int]$queue.Dequeue()
        if (-not $children.ContainsKey($id)) { continue }
        foreach ($child in $children[$id]) {
            $childId = [int]$child.ProcessId
            if ($found.ContainsKey($childId)) { continue }
            $found[$childId] = $child.CreationDate.ToString("o")
            $queue.Enqueue($childId)
        }
    }
    return $found
}

# The load is "full" from this share of the processor, or below this much free memory.
$fullCpu = 90
$lowMemoryMb = 1000

# The rows of a typeperf log: the time, the processor in %, the threads waiting, the free memory in MB and the pages read a second. A
# row that is not complete (the first, or one cut off when typeperf was stopped) is left out.
function Read-PcLoad([string]$Path) {
    if (-not (Test-Path -LiteralPath $Path)) { return }
    $invariant = [Globalization.CultureInfo]::InvariantCulture
    foreach ($line in [System.IO.File]::ReadAllLines($Path)) {
        $cells = @($line -split '","' | ForEach-Object { $_.Trim('"', ' ') })
        $time = [DateTime]::MinValue
        if ($cells.Count -ne 5 -or -not [DateTime]::TryParseExact($cells[0], 'MM/dd/yyyy HH:mm:ss.fff', $invariant, 'None', [ref]$time)) { continue }
        $values = @(0.0, 0.0, 0.0, 0.0)
        $whole = $true
        for ($i = 0; $i -lt 4; $i++) {
            $value = 0.0
            if ([double]::TryParse($cells[$i + 1], 'Float', $invariant, [ref]$value)) { $values[$i] = $value } else { $whole = $false }
        }
        if ($whole) { [pscustomobject]@{ Time = $time; Cpu = $values[0]; Queue = $values[1]; FreeMb = $values[2]; PagesIn = $values[3] } }
    }
}

if (-not $Out) {
    $Out = Join-Path $root ("captures\{0}-vr-proxy" -f (Get-Date -Format "yyyyMMdd-HHmmss"))
}
$Out = [System.IO.Path]::GetFullPath($(if ([System.IO.Path]::IsPathRooted($Out)) { $Out } else { Join-Path (Get-Location) $Out }))
New-Item -ItemType Directory -Force -Path $Out | Out-Null
$appData = Join-Path $Out "appdata"
New-Item -ItemType Directory -Force -Path $appData | Out-Null

$saved = @{}
foreach ($name in @("APPDATA", "COYPU_BUILDER_HOME", "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "NO_PROXY")) {
    $saved[$name] = [Environment]::GetEnvironmentVariable($name)
}
$tempHome = $null
if ([string]::IsNullOrEmpty($env:COYPU_BUILDER_HOME)) {
    $tempHome = Join-Path ([System.IO.Path]::GetTempPath()) ("coypu-vr-" + [guid]::NewGuid().ToString("N").Substring(0, 8))
    New-Item -ItemType Directory -Path $tempHome | Out-Null
    $env:COYPU_BUILDER_HOME = $tempHome
}
$runtime = Join-Path $env:COYPU_BUILDER_HOME "runtime"
if ($AllowNetwork) {
    Write-Host "network: open (-AllowNetwork)"
} else {
    $env:HTTP_PROXY = "http://127.0.0.1:9"
    $env:HTTPS_PROXY = "http://127.0.0.1:9"
    $env:ALL_PROXY = "http://127.0.0.1:9"
    $env:NO_PROXY = "localhost,127.0.0.1,::1"
    Write-Host "network: loopback only"
}

$backendErr = Join-Path $Out "backend_stderr.log"
$stdoutLog = Join-Path $Out "godot_stdout.log"
$stderrLog = Join-Path $Out "godot_stderr.log"
$loadCsv = Join-Path $Out "pc_load.csv"
$started = Get-Date
$backend = $null
$backendTree = @{}
$proc = $null
$sampler = $null
$timedOut = $false
$failure = ""
$survivors = @()
try {
    # The backend, hidden: a cmd.exe with no window runs uv; its errors go to a log file, its standard output (the discovery
    # record, with its token) to NUL.
    $uv = Find-Uv
    $info = New-Object System.Diagnostics.ProcessStartInfo
    $info.FileName = Join-Path $env:SystemRoot "System32\cmd.exe"
    $info.Arguments = '/d /c "' + (Quote $uv) + ' run --no-sync coypu-builder-backend serve > NUL 2> ' + (Quote $backendErr) + '"'
    $info.WorkingDirectory = $backendDir
    $info.UseShellExecute = $false
    $info.CreateNoWindow = $true
    $backend = [System.Diagnostics.Process]::Start($info)
    Write-Host "backend: started hidden (errors in $backendErr)"

    # Its discovery record (only its pid is read here; the token in it is never printed).
    $deadline = (Get-Date).AddSeconds(120)
    $published = $false
    while (-not $published -and (Get-Date) -lt $deadline -and -not $backend.HasExited) {
        Start-Sleep -Milliseconds 250
        $tree = Get-TreeIds $backend.Id
        foreach ($key in $tree.Keys) { $backendTree[$key] = $tree[$key] }
        foreach ($file in @(Get-ChildItem -Path $runtime -Filter "backend-*.json" -ErrorAction SilentlyContinue)) {
            try {
                $record = [System.IO.File]::ReadAllText($file.FullName) | ConvertFrom-Json
                if ($backendTree.ContainsKey([int]$record.pid)) { $published = $true }
            } catch { }
        }
    }
    if (-not $published) { throw "the backend did not publish its discovery record within 120 s (see $backendErr)" }

    $godotArgs = @("--path", (Quote $client), "--resolution", $Resolution, "--screen", $Screen, "--disable-vsync", "--max-fps", "$MaxFps",
        "--", "--attach", "--xr-mock", "--project", (Quote $project), "--xr-route", (Quote $routePath))
    # The counters' English names; a Windows that lacks them writes no rows, and the frames are then printed without the load.
    try {
        $counters = @('\Processor(_Total)\% Processor Time', '\System\Processor Queue Length', '\Memory\Available MBytes', '\Memory\Pages Input/sec')
        $sampler = Start-Process -FilePath (Join-Path $env:SystemRoot "System32\typeperf.exe") -PassThru -WindowStyle Hidden `
            -ArgumentList ((@($counters | ForEach-Object { Quote $_ }) + @("-si", "1", "-f", "CSV", "-y", "-o", (Quote $loadCsv))) -join " ")
    } catch { Write-Host "the PC's load is not sampled: $($_.Exception.Message)" }
    $env:APPDATA = $appData
    Write-Host ("app: screen {0}, {1}, vsync off, at most {2} frames a second" -f $Screen, $Resolution, $MaxFps)
    $proc = Start-Process -FilePath $godot.FullName -ArgumentList ($godotArgs -join " ") -PassThru -NoNewWindow `
        -RedirectStandardOutput $stdoutLog -RedirectStandardError $stderrLog
    $null = $proc.Handle
    $env:APPDATA = $saved["APPDATA"]
    $deadline = $started.AddSeconds($TimeoutS)
    while (-not $proc.HasExited -and (Get-Date) -lt $deadline) {
        $null = $proc.WaitForExit(1000)
    }
    $timedOut = -not $proc.HasExited
    if ($timedOut) { Write-Host "TIMEOUT after $TimeoutS s; killing the app" }
} catch {
    $failure = $_.Exception.Message
} finally {
    if ($proc -and -not $proc.HasExited) {
        Stop-ProcessTree $proc.Id
        $null = $proc.WaitForExit(10000)
    }
    if ($sampler -and -not $sampler.HasExited) {
        $sampler.Kill()
        $null = $sampler.WaitForExit(5000)
    }
    if ($backend) {
        $tree = Get-TreeIds $backend.Id
        foreach ($key in $tree.Keys) { $backendTree[$key] = $tree[$key] }
        if (-not $backend.HasExited) { Stop-ProcessTree $backend.Id }
        Start-Sleep -Milliseconds 500
        foreach ($id in @($backendTree.Keys)) {
            $alive = Get-CimInstance Win32_Process -Filter "ProcessId = $id" -ErrorAction SilentlyContinue
            if ($alive -and $alive.CreationDate.ToString("o") -eq $backendTree[$id]) {
                $survivors += $id
                Stop-ProcessTree $id
            }
        }
    }
    foreach ($name in $saved.Keys) { [Environment]::SetEnvironmentVariable($name, $saved[$name]) }
    if ($tempHome) { Remove-Item -LiteralPath $tempHome -Recurse -Force -ErrorAction SilentlyContinue }
}
if ($survivors.Count -gt 0) { Write-Host ("LEAK: {0} backend process(es) were still alive and were killed" -f $survivors.Count) }
else { Write-Host "no backend process survived the run" }

$exitCode = 0
if ($failure) {
    Write-Host "ERROR: $failure"
    $exitCode = 1
} elseif ($timedOut) {
    $exitCode = 2
} elseif ($proc.ExitCode -ne 0) {
    Write-Host ("the app exited with {0}" -f $proc.ExitCode)
    $exitCode = 1
}

# The route's log, named by the app's output.
$logPath = $null
if (Test-Path -LiteralPath $stdoutLog) {
    $line = Select-String -LiteralPath $stdoutLog -Pattern '^XrRoute: log (.+)$' | Select-Object -Last 1
    if ($line) { $logPath = $line.Matches[0].Groups[1].Value.Trim() }
    foreach ($note in @(Select-String -LiteralPath $stdoutLog -Pattern '^(XrRoute|XrSession): ')) { Write-Host ("  " + $note.Line) }
}
if (Test-Path -LiteralPath $stderrLog) {
    foreach ($note in @(Select-String -LiteralPath $stderrLog -Pattern '^XrRoute: ')) { Write-Host ("  " + $note.Line) }
}
$gateMissed = $false
if ($logPath -and (Test-Path -LiteralPath $logPath)) {
    Copy-Item -LiteralPath $logPath -Destination (Join-Path $Out "route_log.json") -Force
    $log = [System.IO.File]::ReadAllText($logPath) | ConvertFrom-Json
    $columns = @(
        @("gpu_ms", "p99", "GPU p99"), @("cpu_render_ms", "p99", "render p99"), @("cpu_main_ms", "p99", "main p99"),
        @("frame_ms", "max", "frame max"), @("draw_calls", "max", "draws max"), @("primitives", "max", "tris max"),
        @("video_mem_mb", "max", "VRAM MiB"), @("streaming_ms", "p99", "stream p99")
    )
    Write-Host ("route '{0}'  eye {1} x {2}  refresh {3} Hz  cap {4} fps  vsync {5}" -f $log.route, $log.total.eye_size[0], $log.total.eye_size[1],
        $log.total.refresh_hz, $log.frame_cap.max_fps, $log.frame_cap.vsync)
    $header = "  {0,-8} {1,7}" -f "part", "frames"
    foreach ($c in $columns) { $header += " {0,11}" -f $c[2] }
    Write-Host $header
    $parts = @($log.segments) + @($log.total)
    foreach ($part in $parts) {
        $name = if ($part.segment) { $part.segment } else { "total" }
        $row = "  {0,-8} {1,7}" -f $name, $part.frames
        foreach ($c in $columns) { $row += " {0,11:N2}" -f $part.series.($c[0]).($c[1]) }
        Write-Host $row
    }
    Write-Host ("  frames over 22.2 ms: {0}" -f $log.total.frames_over_22_2_ms)
    # The gate: each threshold of the route, the time ones (in ms, at a p99) less the margin.
    foreach ($check in $log.checks) {
        $limit = [double]$check.limit
        if ($check.name -match '^(gpu_ms|cpu_render_ms|cpu_main_ms)_p99$') { $limit -= $MarginMs }
        $met = [double]$check.value -le $limit
        if (-not $met) { $gateMissed = $true }
        Write-Host ("  gate {0,-20} {1,14:N3} <= {2,12:N3}  {3}" -f $check.name, [double]$check.value, $limit, $(if ($met) { "met" } else { "MISSED" }))
    }
    foreach ($segment in $log.segments) {
        foreach ($event in $segment.events) {
            if ($event.event -eq "teleport") {
                Write-Host ("  teleport at {0,8:N0} m  offset {1,5:N1} m  {2,8:N0} m from the base point  ground: {3}  landing error {4:N4} m" -f `
                    $event.station_m, $event.offset_m, $event.distance_from_base_m, $event.ground, $event.error_m)
            }
        }
    }
} elseif ($exitCode -eq 0) {
    Write-Host "no route log was written"
    $exitCode = 1
}

# The longest frames, each beside the PC's load in the second it ended in.
if ($logPath -and $log.longest_frames) {
    $load = @(Read-PcLoad $loadCsv)
    if ($load.Count -gt 0) {
        $fullSeconds = @($load | Where-Object { $_.Cpu -ge $fullCpu }).Count
        Write-Host ("  the PC: processor {0:N0} % on average, at least {1} % in {2} of {3} seconds; least free memory {4:N0} MB; at most {5:N0} pages read a second" -f `
            ($load | Measure-Object Cpu -Average).Average, $fullCpu, $fullSeconds, $load.Count, ($load | Measure-Object FreeMb -Minimum).Minimum,
            ($load | Measure-Object PagesIn -Maximum).Maximum)
    }
    foreach ($frame in @($log.longest_frames) | Select-Object -First 3) {
        $ended = [DateTimeOffset]::FromUnixTimeMilliseconds([long]([double]$frame.at_unix * 1000)).LocalDateTime
        # A row holds the second before it.
        $second = $load | Where-Object { $_.Time -ge $ended } | Select-Object -First 1
        $state = "the PC's load is not known"
        if ($second) {
            $state = "processor {0:N0} %, {1:N0} threads waiting, {2:N0} MB free, {3:N0} pages read" -f $second.Cpu, $second.Queue, $second.FreeMb, $second.PagesIn
            if ($second.Cpu -ge $fullCpu -or $second.FreeMb -lt $lowMemoryMb) { $state += "  THE PC WAS FULL" }
        }
        Write-Host ("  long frame {0,6:N1} ms in {1,-5} at {2,5:N1} s: {3}" -f $frame.frame_ms, $frame.segment, $frame.segment_time_s, $state)
    }
}

$engineErrors = @()
if (Test-Path -LiteralPath $stderrLog) {
    $engineErrors = @(Select-String -LiteralPath $stderrLog -Pattern '^ERROR:' | ForEach-Object { $_.Line })
}
if ($engineErrors.Count -gt 0) {
    Write-Host ("ENGINE ERRORS: {0} ERROR: line(s) in godot_stderr.log; first: {1}" -f $engineErrors.Count, $engineErrors[0])
    if ($exitCode -eq 0) { $exitCode = 4 }
}
$scriptErrors = @()
foreach ($logFile in @($stdoutLog, $stderrLog)) {
    if (Test-Path -LiteralPath $logFile) {
        $scriptErrors += @(Select-String -LiteralPath $logFile -Pattern 'SCRIPT ERROR' -SimpleMatch -CaseSensitive | ForEach-Object { $_.Line.Trim() })
    }
}
if ($scriptErrors.Count -gt 0) {
    Write-Host ("SCRIPT ERRORS: {0} SCRIPT ERROR line(s) in Godot's logs; first: {1}" -f $scriptErrors.Count, $scriptErrors[0])
    if ($exitCode -eq 0) { $exitCode = 5 }
}
if ($exitCode -eq 0 -and $gateMissed) { $exitCode = 6 }
if ($exitCode -ne 0 -and $exitCode -ne 6 -and (Test-Path -LiteralPath $stderrLog)) {
    Write-Host "--- tail of godot_stderr.log"
    Get-Content -LiteralPath $stderrLog -Tail 15 | ForEach-Object { Write-Host $_ }
}
Write-Host ("output: {0}" -f $Out)
Write-Host ("finished in {0:N1} s, exit {1}" -f ((Get-Date) - $started).TotalSeconds, $exitCode)
exit $exitCode
