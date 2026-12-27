class_name CliArgs
extends RefCounted
## Parses the user args after `--` on the command line (`tools/run_dev.ps1` passes `--attach`,
## `--backend-url` and `--project` this way). Pure and unit-testable: [method parse] takes a
## [PackedStringArray] and returns a [Dictionary]; [method from_cmdline] is the only place that reads
## the real command line.
##
## `--attach` is a switch (no value): attach to an already-running backend, found through its discovery
## record, instead of spawning one (T-126). `--backend-url` alone also means attach. There is no token
## argument: a session token never travels on a command line (ADR 0010).
##
## `--capture <scenario.json>` and `--capture-out <dir>` (T-125) switch the app into scripted screenshot mode;
## see `tools/capture/capture_driver.gd`. `--profile-idealised` (T-137 B) is a switch: the project's vertical profile
## is marked idealised when it is imported. `--project` takes a `.coypub` (T-145 B), a `.coypu` run or a `.xml`
## LandXML file; [method project_kind] says which one a path is.
##
## `--read-only` (T-343) is a switch: the `.coypub` that `--project` names opens for reading. COYPU Launcher looks for
## the quoted switch in this file to know that a build has it, so both stay as they are (docs/data-contracts/launcher.md).
##
## `--xr-mock` (T-237) is a switch: the scripted XR interface (`MockXRInterface`) is registered as the primary XR interface at startup,
## with its session running, so VR renders without a headset (the GPU proxy of T-240). VR mode itself is Godot's own `--xr-mode on`,
## an engine argument before `--`, which this parser never sees.
##
## `--vr` (T-313) is a switch: the app was started for VR. Whoever passes `--xr-mode on` passes it too, since the engine keeps its own
## argument to itself (`OS.get_cmdline_args()` does not list it), and Enter VR has to know whether VR was asked for. `--vr-resume` says that
## Enter VR restarted the app: it returns to the view it left and enters VR once the headset is ready. `--vr-left` (T-326) says the reverse:
## the VR software ended, and this normal start takes the project over from the app that was in VR, with its unsaved work and its view.
## `--vr-left-work` beside it names the recovery copy that work is in, or says why there is none (the words of `ProjectFiles.close_project`);
## without it the backend did not say.
##
## `--xr-route <route.json>` (T-240) plays a VR route (`coypu/xr_route/1`) once the project is shown, and under `--xr-mock` quits after
## writing its log: the GPU stereo proxy of `tools/run_vr_proxy.ps1`.

const _SWITCHES := {
	"--attach": "attach",
	"--profile-idealised": "profile_idealised",
	"--read-only": "read_only",
	"--xr-mock": "xr_mock",
	"--vr": "vr",
	"--vr-resume": "vr_resume",
	"--vr-left": "vr_left",
}

const _FLAGS := {
	"--backend-url": "backend_url",
	"--project": "project",
	"--capture": "capture",
	"--capture-out": "capture_out",
	"--xr-route": "xr_route",
	"--vr-left-work": "vr_left_work",
}


## Unknown flags are ignored with a [method push_warning]; a recognised flag given without a following
## value is also ignored (with a warning) rather than consuming the next flag as its value. The value of
## an unrecognised argument is never echoed (it could be a secret passed to an option that no longer
## exists), only the names of unknown flags are (the part before any `=`).
static func parse(args: PackedStringArray) -> Dictionary:
	var result := {}
	var i := 0
	while i < args.size():
		var arg := args[i]
		if _SWITCHES.has(arg):
			result[_SWITCHES[arg]] = true
			i += 1
			continue
		if not _FLAGS.has(arg):
			if arg.begins_with("--"):
				# Only the name: `--name=value` must not echo its value (it could be a secret).
				push_warning("CliArgs: unknown argument '%s'" % arg.get_slice("=", 0))
			else:
				push_warning("CliArgs: unexpected value (not shown)")
			i += 1
			continue
		if i + 1 >= args.size() or _FLAGS.has(args[i + 1]):
			push_warning("CliArgs: '%s' given without a value" % arg)
			i += 1
			continue
		result[_FLAGS[arg]] = args[i + 1]
		i += 2
	return result


## The kind of project a `--project` path names: "coypub" (a project file), "coypu" (a COYPU run) or "xml" (LandXML),
## by its extension, ignoring case; "" for anything else.
static func project_kind(path: String) -> String:
	var lower := path.to_lower()
	if lower.ends_with(".coypub"):
		return "coypub"
	if lower.ends_with(".coypu"):
		return "coypu"
	if lower.ends_with(".xml"):
		return "xml"
	return ""


static func from_cmdline() -> Dictionary:
	return parse(OS.get_cmdline_user_args())
