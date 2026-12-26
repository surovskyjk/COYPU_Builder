#Requires -Version 5.1
<#
.SYNOPSIS
  Runs a capture scenario in the real app (real backend, real window, desktop GPU) and reports the result.
.DESCRIPTION
  Launches the windowed Godot console build with the scenario's resolution, waits for the in-app capture
  driver (client/tools/capture/capture_driver.gd) to write one PNG per shot plus manifest.json, and prints
  the output folder with one summary line per shot and for the frame-time statistics. Needs a desktop GPU
  and an interactive desktop session; it never runs on CI.
  It kills only what it started: the Godot process tree it launched, and the backend processes that tree held while the run went on
  (found by parent chain, with their creation dates). Other sessions' backends are never touched, and nothing is killed by image name.

  Isolation (T-160): unless -RealFolders is given, the app and the backend it starts run with their per-user
  folders under a fresh, short temporary root: user:// (APPDATA) and COYPU_BUILDER_HOME, the port wait at 60 s,
  as tools/run_client_tests.py does. The root is deleted when the run ends, unless -KeepRoot is given. LOCALAPPDATA
  is left alone, so uv is still found. A capture therefore never writes into the user's own folders.

  Exit codes: 0 every shot written and every frame looks like a real scene, or the scenario was skipped because
  COYPU_DATA is not set (printed as "skipped: COYPU_DATA is not set"); 1 the capture failed (see the errors it
  prints); 2 it did not finish within -TimeoutS and the process tree was killed; 3 the capture finished but a
  backend process it started was still alive (it is killed here); 4 the capture finished but Godot wrote an ERROR: line to its
  stderr (T-144 B review item 2), which the summary names; 5 the capture finished but a line of godot_stdout.log or
  godot_stderr.log holds SCRIPT ERROR (a script that failed to parse or to run, F199, T-248), and the first such line is printed.
  A scenario that names ${COYPU_DATA} gets a copy with the variable expanded from the environment, in a temporary
  folder that is deleted afterwards. A scenario that names ${COYPU_CAPTURE_SAMPLES} gets the synthetic import samples
  (tools/write_import_samples.py) written to a temporary folder, which is set as that variable for the run and deleted
  afterwards; a scenario whose project is ${COYPU_CAPTURE_SAMPLES}/history_variants.coypub also gets that project
  (tools/write_history_sample.py) in the same folder; a scenario whose project is ${COYPU_CAPTURE_SAMPLES}/exit_*.coypub
  gets the two exit tour projects (tools/write_exit_tour_samples.py) in the same folder; a scenario whose project is
  ${COYPU_CAPTURE_SAMPLES}/scenario_1.coypub gets scenario 1's built project (tools/write_scenario_1_sample.py) there, one
  whose project is ${COYPU_CAPTURE_SAMPLES}/building_rules.coypub gets that of tools/write_building_rules_sample.py, and one whose
  project is ${COYPU_CAPTURE_SAMPLES}/street_signs.coypub gets the street signs project (tools/write_street_signs_sample.py),
  and ${COYPU_CAPTURE_SAMPLES}/run_plans.coypub the same with a tram and its runs (tools/write_run_plans_sample.py).
  COYPU_CAPTURE_SCREEN, when set to a screen index (Godot numbers the screens from 0), opens the capture's window on
  that screen, so a capture can run on another monitor than the one in use.
.PARAMETER Scenario
  A scenario name (client/tools/capture/scenarios/<name>.json) or a path to a scenario file.
.PARAMETER Out
  Output folder. Default: captures\<yyyyMMdd-HHmmss>-<scenario>\ at the repository root (git-ignored).
.PARAMETER TimeoutS
  Wall-clock limit for the whole run, in seconds.
.PARAMETER RealFolders
  Use the user's own folders (APPDATA, COYPU_BUILDER_HOME as set) instead of a temporary root. Only for a capture
  that needs the user's own settings; the default isolates the run (see Isolation above).
.PARAMETER KeepRoot
  Keep the temporary root after the run and print its path, for inspection. Ignored with -RealFolders.
#>
param(
    [string]$Scenario = "kralupy_m2",
    [string]$Out = "",
    [int]$TimeoutS = 300,
    [switch]$RealFolders,
    [switch]$KeepRoot
)

$ErrorActionPreference = "Stop"
# COYPU_CAPTURE_SCREEN is checked first, before anything is written or set, so a bad value changes nothing.
if ($env:COYPU_CAPTURE_SCREEN -and $env:COYPU_CAPTURE_SCREEN -notmatch '^\d+$') {
    throw "COYPU_CAPTURE_SCREEN must be a screen index, not '$($env:COYPU_CAPTURE_SCREEN)'"
}
$root = Split-Path $PSScriptRoot -Parent
$client = Join-Path $root "client"

if (Test-Path -LiteralPath $Scenario -PathType Leaf) {
    $scenarioPath = (Resolve-Path -LiteralPath $Scenario).Path
} else {
    $scenarioPath = Join-Path $client "tools\capture\scenarios\$Scenario.json"
    if (-not (Test-Path -LiteralPath $scenarioPath -PathType Leaf)) {
        throw "scenario '$Scenario' not found (looked for $scenarioPath)"
    }
}
$scenarioName = [System.IO.Path]::GetFileNameWithoutExtension($scenarioPath)
$scenarioText = [System.IO.File]::ReadAllText($scenarioPath)
# T-135 Part C: a scenario that names ${COYPU_DATA} needs the local data folder. Without it the scenario is skipped here,
# before Godot starts, so the repository never needs a real data path.
if ($scenarioText.Contains('${COYPU_DATA}') -and [string]::IsNullOrEmpty($env:COYPU_DATA)) {
    Write-Host "skipped: COYPU_DATA is not set"
    exit 0
}

$godot = Get-ChildItem (Join-Path $PSScriptRoot "godot") -Filter "Godot_v*_win64_console.exe" -ErrorAction SilentlyContinue |
    Select-Object -First 1
if (-not $godot) { throw "Godot not installed; run tools\install_godot.ps1 first" }

# The driver reports a malformed scenario itself (exit 1 with the errors), so a file this script cannot
# read just gets default resolution and no project instead of failing here.
$resolution = @(1600, 900)
$project = ""
# T-137 B: a scenario that marks the project's vertical profile as idealised passes --profile-idealised to the app.
$profileIdealised = $false
$captureLocale = ""
try {
    $parsed = [System.IO.File]::ReadAllText($scenarioPath) | ConvertFrom-Json
    if ($parsed.resolution -and @($parsed.resolution).Count -eq 2) { $resolution = @($parsed.resolution) }
    if ($parsed.project -is [string]) { $project = $parsed.project }
    if ($project -eq "none") { $project = "" }  # T-306: a scenario of the start without a project
    if ($parsed.profile_idealised -eq $true) { $profileIdealised = $true }
    if ($parsed.locale) { $captureLocale = [string]$parsed.locale }
} catch {
    Write-Host "note: could not read the scenario here ($($_.Exception.Message)); the app will report it"
}

if (-not $Out) {
    $Out = Join-Path $root ("captures\{0}-{1}" -f (Get-Date -Format "yyyyMMdd-HHmmss"), $scenarioName)
}
$Out = [System.IO.Path]::GetFullPath($(if ([System.IO.Path]::IsPathRooted($Out)) { $Out } else { Join-Path (Get-Location) $Out }))
New-Item -ItemType Directory -Force -Path $Out | Out-Null

# Every process by its parent: ProcessId -> the Win32_Process objects whose parent it is. One snapshot per call.
function Get-ProcessChildren {
    $children = @{}
    foreach ($process in @(Get-CimInstance Win32_Process -Property ProcessId, ParentProcessId, CreationDate, CommandLine, Name)) {
        $parent = [int]$process.ParentProcessId
        if (-not $children.ContainsKey($parent)) { $children[$parent] = New-Object System.Collections.ArrayList }
        [void]$children[$parent].Add($process)
    }
    return $children
}

# Walks the Godot tree this run launched, by parent chain, and records each backend process in it in $Owned (process id -> creation
# date). A backend another session starts is not under this tree, so it is never recorded and never killed. Matching is by parent
# chain and command line, never by image name alone.
function Add-RunBackends([int]$RootId, [hashtable]$Owned) {
    $children = Get-ProcessChildren
    $seen = @{ $RootId = $true }
    $queue = New-Object System.Collections.Queue
    $queue.Enqueue($RootId)
    while ($queue.Count -gt 0) {
        $id = [int]$queue.Dequeue()
        if (-not $children.ContainsKey($id)) { continue }
        foreach ($child in $children[$id]) {
            $childId = [int]$child.ProcessId
            if ($seen.ContainsKey($childId)) { continue }
            $seen[$childId] = $true
            if ($child.CommandLine -match "coypu-builder-backend") { $Owned[$childId] = $child.CreationDate.ToString("o") }
            $queue.Enqueue($childId)
        }
    }
}

# The backends this run recorded that are still alive. A process id another process has since taken does not count: the creation date
# must match.
function Get-RunSurvivors([hashtable]$Owned) {
    foreach ($id in @($Owned.Keys)) {
        $process = Get-CimInstance Win32_Process -Filter "ProcessId = $id" -ErrorAction SilentlyContinue
        if ($process -and $process.CreationDate.ToString("o") -eq $Owned[$id]) { $process }
    }
}

function Quote([string]$value) { '"' + $value + '"' }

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

# Short commit of the checkout at $Path (plus "-dirty" when the tree has changes), or "unknown" when there is
# no git, no checkout or no commit. Windows PowerShell 5.1 turns a native command's stderr into a terminating
# error under $ErrorActionPreference = "Stop" once it is redirected, so relax it locally and catch.
function Get-GitCommit([string]$Path) {
    $saved = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    try {
        $commit = (& git -C $Path rev-parse --short HEAD 2>$null)
        if ($LASTEXITCODE -ne 0 -or -not $commit) { return "unknown" }
        if (& git -C $Path status --porcelain 2>$null) { return "$commit-dirty" }
        return "$commit"
    } catch {
        return "unknown"
    } finally {
        $ErrorActionPreference = $saved
    }
}

# taskkill /T /F on a process tree, silently (it complains about children that already exited).
function Stop-ProcessTree([int]$ProcessId) {
    & cmd.exe /c "taskkill /T /F /PID $ProcessId >nul 2>&1"
}

$env:COYPU_CAPTURE_COMMIT = Get-GitCommit $root
$gitCommit = $env:COYPU_CAPTURE_COMMIT

# The backend processes this run's Godot tree has held, by process id -> creation date (see Add-RunBackends).
$owned = @{}

# The scenario Godot reads. With ${COYPU_DATA} in it, a copy with the folder written in (forward slashes, so the JSON
# strings stay valid) goes to a temporary folder outside the repository; it is deleted when the run ends.
$captureScenarioPath = $scenarioPath
$expandedDir = $null
if ($scenarioText.Contains('${COYPU_DATA}')) {
    $expandedDir = Join-Path ([System.IO.Path]::GetTempPath()) ("coypu-capture-" + [guid]::NewGuid().ToString("N"))
    New-Item -ItemType Directory -Path $expandedDir | Out-Null
    $captureScenarioPath = Join-Path $expandedDir "$scenarioName.json"
    $dataFolder = $env:COYPU_DATA.Replace('\', '/')
    [System.IO.File]::WriteAllText($captureScenarioPath, $scenarioText.Replace('${COYPU_DATA}', $dataFolder), (New-Object System.Text.UTF8Encoding $false))
}

# T-242: a capture reaches no host but loopback. An open reads a provider source again from its service (F58), so a run could
# otherwise fetch real data. The proxy variables name a closed loopback port and exempt only the loopback hosts (Windows
# variables ignore case, so this covers http_proxy and the rest too). They are put back in the samples block's catch and in
# the finally block below. The only exceptions are these scenarios, by file base name: terrain_kralupy and xray_kralupy
# import copernicus-glo30 and cuzk-ortho-wmts from the live services.
$NetworkScenarios = @('terrain_kralupy', 'xray_kralupy')
# Puts back the proxy variables the block below replaced; nothing when it replaced none.
function Restore-ProxyVariables([hashtable]$before) {
    if (-not $before) { return }
    foreach ($name in $before.Keys) {
        if ($before[$name]) { Set-Item -Path "Env:$name" -Value $before[$name] }
        else { Remove-Item -Path "Env:$name" -ErrorAction SilentlyContinue }
    }
}
$proxyBefore = $null
if ($NetworkScenarios -contains $scenarioName) {
    Write-Host "network: open ($scenarioName imports from live services)"
} else {
    $proxyBefore = @{ HTTP_PROXY = $env:HTTP_PROXY; HTTPS_PROXY = $env:HTTPS_PROXY; ALL_PROXY = $env:ALL_PROXY; NO_PROXY = $env:NO_PROXY }
    $env:HTTP_PROXY = "http://127.0.0.1:9"
    $env:HTTPS_PROXY = "http://127.0.0.1:9"
    $env:ALL_PROXY = "http://127.0.0.1:9"
    $env:NO_PROXY = "localhost,127.0.0.1,::1"
    Write-Host "network: loopback only"
}

# T-136 Part C2: a scenario that names ${COYPU_CAPTURE_SAMPLES} gets the synthetic import samples written into a temporary
# folder outside the repository. The variable is set for the Godot process only; the folder and the variable are removed in
# the finally block below. The folder is never printed.
$samplesDir = $null
if ($scenarioText.Contains('${COYPU_CAPTURE_SAMPLES}')) {
    $samplesDir = Join-Path ([System.IO.Path]::GetTempPath()) ("coypu-capture-samples-" + [guid]::NewGuid().ToString("N"))
    New-Item -ItemType Directory -Path $samplesDir | Out-Null
    try {
        $uv = Find-Uv
        & $uv run --no-sync --directory (Join-Path $root "backend") python -X utf8 (Join-Path $root "tools\write_import_samples.py") $samplesDir
        if ($LASTEXITCODE -ne 0) { throw "write_import_samples.py failed (exit $LASTEXITCODE)" }
        # T-182: the history and variants project, built through the backend, for a scenario that opens it.
        if ($scenarioText.Contains('${COYPU_CAPTURE_SAMPLES}/history_variants.coypub')) {
            & $uv run --no-sync --directory (Join-Path $root "backend") python -X utf8 (Join-Path $root "tools\write_history_sample.py") $samplesDir
            if ($LASTEXITCODE -ne 0) { throw "write_history_sample.py failed (exit $LASTEXITCODE)" }
        }
        # T-204: the two exit tour projects (the Kralupy station and the blank tram project) through the backend.
        if ($scenarioText.Contains('${COYPU_CAPTURE_SAMPLES}/exit_')) {
            & $uv run --no-sync --directory (Join-Path $root "backend") python -X utf8 (Join-Path $root "tools\write_exit_tour_samples.py") $samplesDir
            if ($LASTEXITCODE -ne 0) { throw "write_exit_tour_samples.py failed (exit $LASTEXITCODE)" }
        }
        # T-241 B: scenario 1's built project, assembled and built by the CLI, for the tutorial's captures.
        if ($scenarioText.Contains('${COYPU_CAPTURE_SAMPLES}/scenario_1.coypub')) {
            & $uv run --no-sync --directory (Join-Path $root "backend") python -X utf8 (Join-Path $root "tools\write_scenario_1_sample.py") $samplesDir
            if ($LASTEXITCODE -ne 0) { throw "write_scenario_1_sample.py failed (exit $LASTEXITCODE)" }
        }
        # T-285: the project of the building rules' checks, through the backend.
        if ($scenarioText.Contains('${COYPU_CAPTURE_SAMPLES}/building_rules.coypub')) {
            & $uv run --no-sync --directory (Join-Path $root "backend") python -X utf8 (Join-Path $root "tools\write_building_rules_sample.py") $samplesDir
            if ($LASTEXITCODE -ne 0) { throw "write_building_rules_sample.py failed (exit $LASTEXITCODE)" }
        }
        # T-242: scenario 2, built by the CLI against the synthetic sheet service, which the script leaves running for the app's
        # backend until the samples folder is removed. The app reads it through the test-only hook COYPU_TEST_SHEET_FEEDS. The
        # project's terrain is a provider source, which an open reads again; the network block above keeps other hosts closed.
        if ($scenarioText.Contains('${COYPU_CAPTURE_SAMPLES}/scenario_2.coypub')) {
            & $uv run --no-sync --directory (Join-Path $root "backend") python -X utf8 (Join-Path $root "tools\write_scenario_2_sample.py") $samplesDir
            if ($LASTEXITCODE -ne 0) { throw "write_scenario_2_sample.py failed (exit $LASTEXITCODE)" }
            $env:COYPU_TEST_SHEET_FEEDS = [System.IO.File]::ReadAllText((Join-Path $samplesDir "scenario_2.feeds")).Trim()
        }
        # T-287: the synthetic tram stop and street crossing with the signs of the bundled cz_street pack.
        if ($scenarioText.Contains('${COYPU_CAPTURE_SAMPLES}/street_signs.coypub')) {
            & $uv run --no-sync --directory (Join-Path $root "backend") python -X utf8 (Join-Path $root "tools\write_street_signs_sample.py") $samplesDir
            if ($LASTEXITCODE -ne 0) { throw "write_street_signs_sample.py failed (exit $LASTEXITCODE)" }
        }
        # T-290: the synthetic tram crossing and the heavy-rail turnout of the track's pictures.
        if ($scenarioText.Contains('${COYPU_CAPTURE_SAMPLES}/track_visuals.coypub')) {
            & $uv run --no-sync --directory (Join-Path $root "backend") python -X utf8 (Join-Path $root "tools\write_track_visuals_sample.py") $samplesDir
            if ($LASTEXITCODE -ne 0) { throw "write_track_visuals_sample.py failed (exit $LASTEXITCODE)" }
        }
        # T-314: a track with a made-up scan of it.
        if ($scenarioText.Contains('${COYPU_CAPTURE_SAMPLES}/station_scan.coypub')) {
            & $uv run --no-sync --directory (Join-Path $root "backend") python -X utf8 (Join-Path $root "tools\write_scan_sample.py") $samplesDir
            if ($LASTEXITCODE -ne 0) { throw "write_scan_sample.py failed (exit $LASTEXITCODE)" }
        }
        # T-319: a track beside a made-up photogrammetric mesh of a street.
        if ($scenarioText.Contains('${COYPU_CAPTURE_SAMPLES}/street_mesh.coypub')) {
            & $uv run --no-sync --directory (Join-Path $root "backend") python -X utf8 (Join-Path $root "tools\write_mesh_sample.py") $samplesDir
            if ($LASTEXITCODE -ne 0) { throw "write_mesh_sample.py failed (exit $LASTEXITCODE)" }
        }
        # T-295: the same project with a tram and a run each way.
        if ($scenarioText.Contains('${COYPU_CAPTURE_SAMPLES}/run_plans.coypub')) {
            & $uv run --no-sync --directory (Join-Path $root "backend") python -X utf8 (Join-Path $root "tools\write_run_plans_sample.py") $samplesDir
            if ($LASTEXITCODE -ne 0) { throw "write_run_plans_sample.py failed (exit $LASTEXITCODE)" }
        }
    } catch {
        Remove-Item -LiteralPath $samplesDir -Recurse -Force -ErrorAction SilentlyContinue
        Restore-ProxyVariables $proxyBefore
        throw
    }
    $env:COYPU_CAPTURE_SAMPLES = $samplesDir
}

# T-259: a scenario that imports from the CUZK cadastre providers gets the synthetic cadastre on the loopback host
# (tools/write_cadastre_sample.py), which runs until its folder is removed in the finally block below. The app reads its URL
# through the test-only hook COYPU_TEST_CADASTRE_SERVICE; the network block above keeps every other host closed.
$cadastreDir = $null
if ($scenarioText.Contains('"cuzk-cadastre-wms"') -or $scenarioText.Contains('"cuzk-parcels-wfs"')) {
    $cadastreDir = Join-Path ([System.IO.Path]::GetTempPath()) ("coypu-capture-cadastre-" + [guid]::NewGuid().ToString("N"))
    New-Item -ItemType Directory -Path $cadastreDir | Out-Null
    try {
        $uv = Find-Uv
        & $uv run --no-sync --directory (Join-Path $root "backend") python -X utf8 (Join-Path $root "tools\write_cadastre_sample.py") $cadastreDir
        if ($LASTEXITCODE -ne 0) { throw "write_cadastre_sample.py failed (exit $LASTEXITCODE)" }
        $env:COYPU_TEST_CADASTRE_SERVICE = [System.IO.File]::ReadAllText((Join-Path $cadastreDir "cadastre.url")).Trim()
    } catch {
        Remove-Item -LiteralPath $cadastreDir -Recurse -Force -ErrorAction SilentlyContinue
        if ($samplesDir) {
            Remove-Item -LiteralPath $samplesDir -Recurse -Force -ErrorAction SilentlyContinue
            Remove-Item Env:COYPU_CAPTURE_SAMPLES -ErrorAction SilentlyContinue
            Remove-Item Env:COYPU_TEST_SHEET_FEEDS -ErrorAction SilentlyContinue
        }
        Restore-ProxyVariables $proxyBefore
        throw
    }
}

$argList = @("--path", (Quote $client), "--resolution", ("{0}x{1}" -f $resolution[0], $resolution[1]))
# the window opens on the screen COYPU_CAPTURE_SCREEN names, when it is set (Godot numbers the screens from 0)
if ($env:COYPU_CAPTURE_SCREEN) { $argList += @("--screen", $env:COYPU_CAPTURE_SCREEN) }
# T-307: the shell builds its texts before the capture driver runs, so the engine starts in the scenario's language
$language = if ($captureLocale -eq "cs") { "cs" } else { "en" }
$argList += @("--language", $language)
$argList += "--"
# T-182: a project in the samples folder (`${COYPU_CAPTURE_SAMPLES}/...`) is opened from there.
if ($project -and $samplesDir) { $project = $project.Replace('${COYPU_CAPTURE_SAMPLES}', $samplesDir) }
if ($project) {
    $projectPath = if ([System.IO.Path]::IsPathRooted($project)) { $project } else { Join-Path $root $project }
    $argList += @("--project", (Quote $projectPath))
}
if ($profileIdealised) { $argList += "--profile-idealised" }
$argList += @("--capture", (Quote $captureScenarioPath), "--capture-out", (Quote $Out))

$stdoutLog = Join-Path $Out "godot_stdout.log"
$stderrLog = Join-Path $Out "godot_stderr.log"

# T-160: the run's own user:// (APPDATA) and per-user folders (COYPU_BUILDER_HOME) under a fresh, short root. The
# variables are restored in the finally block, and the root is removed there after the backend survivor check.
$isolatedRoot = $null
$savedEnv = @{}
if (-not $RealFolders) {
    $isolatedRoot = Join-Path ([System.IO.Path]::GetTempPath()) ("coypu-t-" + [guid]::NewGuid().ToString("N").Substring(0, 8))
    New-Item -ItemType Directory -Path $isolatedRoot | Out-Null
    foreach ($name in @("APPDATA", "COYPU_BUILDER_HOME", "COYPU_BUILDER_PORT_WAIT_SEC")) {
        $savedEnv[$name] = [Environment]::GetEnvironmentVariable($name)
    }
    [Environment]::SetEnvironmentVariable("APPDATA", (Join-Path $isolatedRoot "appdata"))
    [Environment]::SetEnvironmentVariable("COYPU_BUILDER_HOME", (Join-Path $isolatedRoot "home"))
    [Environment]::SetEnvironmentVariable("COYPU_BUILDER_PORT_WAIT_SEC", "60")
    Write-Host "isolated root: $isolatedRoot (user:// and COYPU_BUILDER_HOME under it)"
} else {
    Write-Host "real folders: APPDATA and COYPU_BUILDER_HOME as they are set for this session"
}

$started = Get-Date
Write-Host "capturing '$scenarioName' -> $Out"
$proc = $null
$timedOut = $false
$survivors = @()
try {
    $proc = Start-Process -FilePath $godot.FullName -ArgumentList ($argList -join " ") -PassThru -NoNewWindow `
        -RedirectStandardOutput $stdoutLog -RedirectStandardError $stderrLog
    $null = $proc.Handle   # keeps the handle open so ExitCode is readable after the process ends

    # Polls the tree while the app runs, so the backends it starts are recorded before it can exit and orphan them.
    $deadline = (Get-Date).AddSeconds($TimeoutS)
    while (-not $proc.HasExited -and (Get-Date) -lt $deadline) {
        Add-RunBackends $proc.Id $owned
        $null = $proc.WaitForExit(500)
    }
    $timedOut = -not $proc.HasExited
    if ($timedOut) { Write-Host "TIMEOUT after $TimeoutS s; killing the process tree" }
} finally {
    # Runs on a timeout, an exception and Ctrl+C alike: never leave the app or its backend behind.
    if ($proc -and -not $proc.HasExited) {
        Add-RunBackends $proc.Id $owned
        Stop-ProcessTree $proc.Id
        $null = $proc.WaitForExit(10000)
    }
    if ($expandedDir) { Remove-Item -LiteralPath $expandedDir -Recurse -Force -ErrorAction SilentlyContinue }
    if ($samplesDir) {
        Remove-Item -LiteralPath $samplesDir -Recurse -Force -ErrorAction SilentlyContinue
        Remove-Item Env:COYPU_CAPTURE_SAMPLES -ErrorAction SilentlyContinue
        Remove-Item Env:COYPU_TEST_SHEET_FEEDS -ErrorAction SilentlyContinue
    }
    if ($cadastreDir) {
        Remove-Item -LiteralPath $cadastreDir -Recurse -Force -ErrorAction SilentlyContinue
        Remove-Item Env:COYPU_TEST_CADASTRE_SERVICE -ErrorAction SilentlyContinue
    }
    Restore-ProxyVariables $proxyBefore

    # Backend processes this run's tree held that are still alive: the driver quits through Backend.shutdown(), so there must be none.
    # Give the OS a moment to reap a just-killed tree first.
    Start-Sleep -Milliseconds 500
    $survivors = @(Get-RunSurvivors $owned)
    if ($survivors.Count -gt 0) {
        Write-Host ("LEAK: {0} backend process(es) survived the capture: {1}" -f $survivors.Count, (($survivors | ForEach-Object { "$($_.Name)#$($_.ProcessId)" }) -join ", "))
        foreach ($survivor in $survivors) { Stop-ProcessTree $survivor.ProcessId }
    } else {
        Write-Host "no backend process survived the run"
    }

    foreach ($name in $savedEnv.Keys) { [Environment]::SetEnvironmentVariable($name, $savedEnv[$name]) }
    if ($isolatedRoot) {
        if ($KeepRoot) {
            Write-Host "isolated root kept: $isolatedRoot"
        } else {
            Remove-Item -LiteralPath $isolatedRoot -Recurse -Force -ErrorAction SilentlyContinue
            if (Test-Path -LiteralPath $isolatedRoot) { Write-Host "isolated root not fully removed: $isolatedRoot" }
            else { Write-Host "isolated root removed" }
        }
    }
}
if (-not $timedOut) { $proc.WaitForExit() }
$exitCode = if ($timedOut) { 2 } else { $proc.ExitCode }
if ($survivors.Count -gt 0 -and $exitCode -eq 0) { $exitCode = 3 }
$elapsed = (Get-Date) - $started
# Engine errors (T-144 B review item 2): an ERROR: line in Godot's stderr fails the capture, so a shot taken with an error is never filed as clean.
$engineErrors = @()
if (Test-Path -LiteralPath $stderrLog) {
    $engineErrors = @(Select-String -LiteralPath $stderrLog -Pattern '^ERROR:' | ForEach-Object { $_.Line })
}
if ($engineErrors.Count -gt 0) {
    Write-Host ("ENGINE ERRORS: {0} ERROR: line(s) in godot_stderr.log; first: {1}" -f $engineErrors.Count, $engineErrors[0])
    if ($exitCode -eq 0) { $exitCode = 4 }
} else {
    Write-Host "no ERROR: line in godot_stderr.log"
}

# Script errors (F199, T-248): Godot reports a script that fails to parse or to run on its own output, which the driver never sees, so
# a SCRIPT ERROR line in either log fails the scenario.
$scriptErrors = @()
foreach ($log in @($stdoutLog, $stderrLog)) {
    if (Test-Path -LiteralPath $log) {
        $scriptErrors += @(Select-String -LiteralPath $log -Pattern 'SCRIPT ERROR' -SimpleMatch -CaseSensitive | ForEach-Object {
            "{0}:{1}: {2}" -f (Split-Path $log -Leaf), $_.LineNumber, $_.Line.Trim()
        })
    }
}
if ($scriptErrors.Count -gt 0) {
    Write-Host ("SCRIPT ERRORS: {0} SCRIPT ERROR line(s) in Godot's logs; first: {1}" -f $scriptErrors.Count, $scriptErrors[0])
    if ($exitCode -eq 0) { $exitCode = 5 }
} else {
    Write-Host "no SCRIPT ERROR line in godot_stdout.log or godot_stderr.log"
}

$manifestPath = Join-Path $Out "manifest.json"
if (Test-Path -LiteralPath $manifestPath) {
    $manifest = [System.IO.File]::ReadAllText($manifestPath) | ConvertFrom-Json
    Write-Host ("scenario {0}  godot {1}  adapter {2}  commit {3}" -f $manifest.scenario, $manifest.godot, $manifest.adapter, $manifest.git_commit)
    foreach ($shot in $manifest.shots) {
        if ($null -ne $shot.luma_mean) {
            $orbit = if ($null -ne $shot.orbit_pitch) { "  pitch {0:N2} dist {1:N0} m above={2}" -f $shot.orbit_pitch, $shot.orbit_distance_m, $shot.camera_above_focus } else { "" }
            Write-Host ("  {0,-24} {1,-8} t={2,8} s  lead={3,9} m  scene {4:P2}  luma mean {5:N3} std {6:N3}{7}" -f $shot.file, $shot.camera, $shot.time_s, $shot.lead_station_m, $shot.scene_fraction, $shot.luma_mean, $shot.luma_std, $orbit)
        } elseif (Test-Path -LiteralPath (Join-Path $Out $shot.file) -PathType Leaf) {
            Write-Host ("  {0,-24} saved (no frame metrics)" -f $shot.file)
        } else {
            Write-Host ("  {0,-24} {1,-8} NOT SAVED" -f $shot.file, $shot.camera)
        }
    }
    if ($manifest.perf_baseline) {
        $base = $manifest.perf_baseline
        Write-Host ("  perf baseline (ui hidden): {0} frames  p50 {1:N2}  p95 {2:N2}  p99 {3:N2}  max {4:N2} ms" -f $base.frames, $base.p50_ms, $base.p95_ms, $base.p99_ms, $base.max_ms)
    }
    if ($manifest.perf) {
        $perf = $manifest.perf
        Write-Host ("  perf: {0} frames  p50 {1:N2}  p95 {2:N2}  p99 {3:N2}  max {4:N2} ms  >16.7 ms: {5}  >33.3 ms: {6}" -f $perf.frames, $perf.p50_ms, $perf.p95_ms, $perf.p99_ms, $perf.max_ms, $perf.over_16_7_ms, $perf.over_33_3_ms)
    }
    foreach ($shot in $manifest.shots) {
        if (-not $shot.memory) { continue }
        $m = $shot.memory
        $levels = @($m.tiles_per_level.PSObject.Properties | Sort-Object { [int]$_.Name } | ForEach-Object {
            $drape = $m.draped_per_level.PSObject.Properties[$_.Name]
            "L{0} {1}/{2}" -f $_.Name, $_.Value, $(if ($drape) { $drape.Value } else { 0 })
        })
        Write-Host ("  memory {0,-24} texture {1:N1} MiB  video {2:N1} MiB  tiles/draped {3}" -f $shot.file, ($m.texture_mem_bytes / 1MB), ($m.video_mem_bytes / 1MB), ($levels -join "  "))
    }
    # Frame times per camera: each shot that asked for frame_s has its own statistics (T-155 Part C).
    foreach ($shot in $manifest.shots) {
        if ($null -eq $shot.frame_stats) { continue }
        $f = $shot.frame_stats
        Write-Host ("  frames {0,-24} {1,-8} {2} frames  p50 {3:N2}  p95 {4:N2}  p99 {5:N2}  max {6:N2} ms  >16.7 ms: {7}" -f $shot.name, $shot.camera, $f.frames, $f.p50_ms, $f.p95_ms, $f.p99_ms, $f.max_ms, $f.over_16_7_ms)
    }
    foreach ($check in $manifest.checks) {
        $detail = if ($null -ne $check.checked) {
            "checked {0}, mismatches {1}" -f $check.checked, $check.mismatches
        } elseif ($null -eq $check.targets) {
            "details in godot_stdout.log"
        } else {
            (@($check.targets) | ForEach-Object {
                if ($_.found) { "{0} margin {1:N3}" -f $_.label, $_.margin } else { "{0} not found" -f $_.label }
            }) -join "; "
        }
        Write-Host ("  check {0,-18} {1}  shot {2}: {3}" -f $check.name, $check.status, $check.shot, $detail)
    }
    foreach ($skip in $manifest.skipped) { Write-Host "  skipped: $skip" }
    foreach ($problem in $manifest.errors) { Write-Host "  ERROR: $problem" }
} elseif (-not $timedOut) {
    Write-Host "no manifest.json was written"
    if ($exitCode -eq 0) { $exitCode = 1 }
}

if ($exitCode -ne 0 -and (Test-Path -LiteralPath $stderrLog)) {
    Write-Host "--- tail of $stderrLog"
    Get-Content -LiteralPath $stderrLog -Tail 15 | ForEach-Object { Write-Host $_ }
}

Write-Host ("output: {0}" -f $Out)
Write-Host ("finished in {0:N1} s, exit {1}" -f $elapsed.TotalSeconds, $exitCode)
exit $exitCode
