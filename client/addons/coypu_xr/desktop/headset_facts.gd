class_name XrHeadsetFacts
extends Node
## What this computer says about its VR software (T-324, contract 3): the only class of the helper that reads the system. It reads and
## changes nothing: the registry and the manifests of the OpenXR runtimes, the running programs of the table in [XrHeadsetNames], the
## network, the USB ports, the memory and the power. The tests put another object in its place, with [method read] and [signal done].
##
## On Windows one hidden PowerShell writes the slow facts as JSON to a file, and this node looks for it once a frame, so nothing blocks the
## interface. A part that fails, or a reading that takes longer than [constant LIMIT_S], leaves its facts "not known".
##
## The facts, a Dictionary (see [method unknown] for the form): what nobody could read is `unknown`, -1 or `known: false`.

signal done(facts: Dictionary)

const LIMIT_S := 20.0
const DIR := "user://headset"
const OK_STATE := "ok"
const MISSING := "missing"      # the manifest is not there
const BROKEN := "broken"        # it is no runtime manifest
const NO_LIBRARY := "library"   # it names a library that is not there
const UNKNOWN := "unknown"

## Each part is tried by itself. No double quotes: the script travels as one argument. `{…}` is filled by [method script_for].
const SCRIPT := """
$ErrorActionPreference = 'Stop'
$f = @{}
function Try-Part($part) { try { & $part } catch { } }
Try-Part {
  $k = [Microsoft.Win32.RegistryKey]::OpenBaseKey('LocalMachine', 'Registry64').OpenSubKey('SOFTWARE\\Khronos\\OpenXR\\1')
  $f.active = ''
  $f.available = @()
  if ($k) {
    $f.active = [string]$k.GetValue('ActiveRuntime', '')
    $a = $k.OpenSubKey('AvailableRuntimes')
    if ($a) { $f.available = @($a.GetValueNames() | Where-Object { $a.GetValue($_) -eq 0 }) }
  }
}
Try-Part {
  $wanted = @({programs})
  $f.programs = @(Get-Process | Where-Object { $wanted -contains $_.ProcessName } | ForEach-Object { $_.ProcessName } | Sort-Object -Unique)
}
Try-Part {
  Add-Type -AssemblyName System.Windows.Forms
  $f.power = [string][System.Windows.Forms.SystemInformation]::PowerStatus.PowerLineStatus
}
Try-Part {
  $up = @([System.Net.NetworkInformation.NetworkInterface]::GetAllNetworkInterfaces() | Where-Object {
    $_.OperationalStatus -eq 'Up' -and @($_.GetIPProperties().GatewayAddresses).Count -gt 0 })
  $f.network = @($up | ForEach-Object { [string]$_.NetworkInterfaceType })
  $m = [Activator]::CreateInstance([Type]::GetTypeFromCLSID([guid]'DCB00C01-570F-4A9B-8D69-199FDBA5723B'))
  $f.categories = @($m.GetNetworks(1) | Where-Object { $_.IsConnectedToInternet } | ForEach-Object { [int]$_.GetCategory() })
}
Try-Part {
  $wanted = @({firewall})
  $let = @{}
  $shut = @{}
  $rules = [Microsoft.Win32.RegistryKey]::OpenBaseKey('LocalMachine', 'Registry64').OpenSubKey('SYSTEM\\CurrentControlSet\\Services\\SharedAccess\\Parameters\\FirewallPolicy\\FirewallRules')
  foreach ($n in $rules.GetValueNames()) {
    $r = [string]$rules.GetValue($n)
    if ($r.Contains('|Active=TRUE|') -and $r.Contains('|Dir=In|') -and $r -match '\\|App=[^|]*\\\\([^|\\\\]+)\\|') {
      $p = $Matches[1].ToLowerInvariant()
      if ($wanted -contains $p -and (-not $r.Contains('|Profile=') -or $r.Contains('|Profile=Public|'))) {
        if ($r.Contains('|Action=Allow|')) { $let[$p] = 1 } else { $shut[$p] = 1 }
      }
    }
  }
  $f.public_allowed = @($let.Keys | Where-Object { -not $shut[$_] })
}
Try-Part {
  $n = Join-Path $env:SystemRoot 'System32\\nvidia-smi.exe'
  if (Test-Path $n) {
    $f.gpus = @(& $n --query-gpu=name,memory.total,memory.free --format=csv,noheader,nounits | ForEach-Object { [string]$_ })
  }
}
Try-Part {
  $r = @(pnputil.exe /enum-devices /connected)
  if ($LASTEXITCODE -eq 0) { $f.usb = @($r | Select-String -SimpleMatch '{usb}').Count }
}
$t = '{out}'
[IO.File]::WriteAllText($t + '.part', (ConvertTo-Json $f -Compress -Depth 4))
[IO.File]::Move($t + '.part', $t)
"""

## Test seam: the reading program and its arguments, `(out: String) -> PackedStringArray`, the program first.
var command := Callable()

var _pid := 0
var _ended := false  # the process is known to have ended: its number is not asked about again, since Linux forgets an ended child
var _out := ""
var _started_ms := 0


func _init() -> void:
	name = "XrHeadsetFacts"


## The engine turns `_process` on when a node is ready; it is wanted only while the system is read.
func _ready() -> void:
	set_process(is_reading())


func is_reading() -> bool:
	return _pid > 0


## Starts reading. [signal done] comes later, always: with what was read, or with what is not known.
func read() -> void:
	if is_reading():
		return
	DirAccess.make_dir_recursive_absolute(ProjectSettings.globalize_path(DIR))
	_out = ProjectSettings.globalize_path(DIR).path_join("facts_%d.json" % OS.get_process_id())
	DirAccess.remove_absolute(_out)
	var program := PackedStringArray()
	if command.is_valid():
		program = command.call(_out)
	elif OS.get_name() == "Windows":
		program = PackedStringArray(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script_for(_out)])
	if not program.is_empty():
		_ended = false
		_pid = OS.create_process(program[0], program.slice(1))
	_started_ms = Time.get_ticks_msec()
	if _pid > 0:
		set_process(true)
	else:
		_pid = 0
		_finish.call_deferred({})


## Ends a reading that is on its way. Nothing is told.
func stop() -> void:
	set_process(false)
	if _pid > 0:
		if not _ended and OS.is_process_running(_pid):
			OS.kill(_pid)
		_pid = 0
		DirAccess.remove_absolute(_out)


func _process(_delta: float) -> void:
	var there := FileAccess.file_exists(_out)
	if not there:
		_ended = not OS.is_process_running(_pid)
		if not _ended and Time.get_ticks_msec() - _started_ms < int(LIMIT_S * 1000.0):
			return
	var raw: Variant = parse_json(FileAccess.get_file_as_string(_out)) if FileAccess.file_exists(_out) else {}
	stop()
	_finish(raw if raw is Dictionary else {})


func _finish(raw: Dictionary) -> void:
	done.emit(facts_of(raw, OS.get_name(), OS.get_environment("XR_RUNTIME_JSON"), RenderingServer.get_video_adapter_name(), OS.get_memory_info()))


func _exit_tree() -> void:
	stop()


static func script_for(out: String) -> String:
	var quoted := PackedStringArray()
	for program in XrHeadsetNames.programs():
		quoted.append("'%s'" % program)
	var reached := PackedStringArray()
	for program in XrHeadsetNames.firewall_programs():
		reached.append("'%s'" % program)
	return SCRIPT.replace("{programs}", ",".join(quoted)).replace("{firewall}", ",".join(reached)).replace("{usb}", String(XrHeadsetNames.HEADSETS[0]["usb"])) \
			.replace("{out}", out.replace("'", "''"))


## Facts about which nothing is known.
static func unknown() -> Dictionary:
	return {
		"platform": "", "runtimes_known": false, "active": "", "from_variable": false, "runtimes": [],
		"programs_known": false, "programs": [], "network": UNKNOWN, "network_public": UNKNOWN,
		"public_allowed": [], "usb": -1,
		"gpu": "", "gpu_total_mb": -1, "gpu_free_mb": -1, "memory_total_mb": -1, "memory_free_mb": -1, "power": UNKNOWN,
	}


## The facts from what the system gave: `raw` (the reading program's answer, or empty), the variable that overrides the active runtime,
## the graphics card the app draws with, and the engine's report of the memory.
static func facts_of(raw: Dictionary, platform: String, variable: String, adapter: String, memory: Dictionary) -> Dictionary:
	var facts := unknown()
	facts["platform"] = platform
	var available := PackedStringArray()
	if platform == "Windows":
		facts["runtimes_known"] = raw.has("active")
		facts["active"] = String(raw.get("active", ""))
		available = strings(raw.get("available", []))
	else:
		facts["runtimes_known"] = true
		facts["active"] = standard_manifest([OS.get_environment("XDG_CONFIG_HOME"), OS.get_environment("HOME") + "/.config", "/etc/xdg", "/usr/local/etc", "/etc"])
	if not variable.is_empty():
		facts["active"] = variable
		facts["from_variable"] = true
		facts["runtimes_known"] = true
	if not String(facts["active"]).is_empty():
		facts["runtimes"].append(manifest(facts["active"]))
	for path in available:
		if not same_path(path, facts["active"]):
			facts["runtimes"].append(manifest(path))
	facts["programs_known"] = raw.has("programs")
	facts["programs"] = Array(strings(raw.get("programs", [])))
	if raw.has("network"):
		facts["network"] = network_of(strings(raw["network"]))
	if raw.has("categories"):
		var categories := numbers(raw["categories"])
		facts["network_public"] = UNKNOWN if categories.is_empty() else ("yes" if 0 in categories else "no")
	facts["public_allowed"] = Array(strings(raw.get("public_allowed", [])))
	facts["usb"] = int(raw.get("usb", -1))
	facts["power"] = {"Online": "mains", "Offline": "battery"}.get(String(raw.get("power", "")), UNKNOWN)
	facts["gpu"] = adapter
	for line in strings(raw.get("gpus", [])):
		var parts := line.split(",")
		if parts.size() == 3 and parts[0].strip_edges() == adapter and parts[1].strip_edges().is_valid_int() and parts[2].strip_edges().is_valid_int():
			facts["gpu_total_mb"] = parts[1].strip_edges().to_int()
			facts["gpu_free_mb"] = parts[2].strip_edges().to_int()
	if int(memory.get("physical", -1)) > 0 and int(memory.get("free", -1)) >= 0:
		facts["memory_total_mb"] = int(memory["physical"]) >> 20
		facts["memory_free_mb"] = int(memory["free"]) >> 20
	return facts


## What the manifest at `path` says: `{path, name, library, state}`, with the name the manifest gives, or the one the table knows, or "".
static func manifest(path: String) -> Dictionary:
	var out := {"path": path, "name": "", "library": "", "state": MISSING}
	if FileAccess.file_exists(path):
		var read: Variant = parse_json(FileAccess.get_file_as_string(path))
		var runtime: Variant = (read as Dictionary).get("runtime") if read is Dictionary else null
		if runtime is Dictionary and (runtime as Dictionary).get("library_path") is String:
			var library := String(runtime["library_path"]).replace("\\", "/")
			out["name"] = String(runtime.get("name", ""))
			# A path without a folder is looked for by the system's own search, which nobody can foresee.
			if library.contains("/") and not library.is_absolute_path():
				library = path.replace("\\", "/").get_base_dir().path_join(library).simplify_path()
			out["library"] = library
			out["state"] = OK_STATE if not library.contains("/") or FileAccess.file_exists(library) else NO_LIBRARY
		else:
			out["state"] = BROKEN
	if String(out["name"]).is_empty():
		out["name"] = String(XrHeadsetNames.runtime("", path).get("name", ""))
	return out


## "wired", "wireless" or "none" from the kinds of the adapters that have a gateway, as .NET names them. A wired one wins.
static func network_of(kinds: PackedStringArray) -> String:
	if kinds.is_empty():
		return "none"
	var found := UNKNOWN
	for kind in kinds:
		if kind.contains("Ethernet"):
			return "wired"
		if kind.begins_with("Wireless"):
			found = "wireless"
	return found


static func standard_manifest(folders: Array) -> String:
	for folder: String in folders:
		var path := folder + "/openxr/1/active_runtime.json"
		if folder.is_absolute_path() and FileAccess.file_exists(path):
			return path
	return ""


## JSON without the engine's error line for a text that is none.
static func parse_json(text: String) -> Variant:
	var json := JSON.new()
	return json.data if json.parse(text.trim_prefix("\ufeff")) == OK else null


static func same_path(a: String, b: String) -> bool:
	return a.replace("\\", "/").simplify_path().to_lower() == b.replace("\\", "/").simplify_path().to_lower()


## A list of texts: JSON made from a list of one may hold the text alone.
static func strings(value: Variant) -> PackedStringArray:
	var out := PackedStringArray()
	for each: Variant in (value if value is Array else [value]):
		if each != null:
			out.append(str(each))
	return out


static func numbers(value: Variant) -> Array:
	var out := []
	for each in strings(value):
		if each.is_valid_float():
			out.append(int(each.to_float()))
	return out
