class_name Scenario
extends RefCounted
## Capture scenario (T-125): pure parser and validator for the JSON file `tools/capture.ps1` hands to
## [CaptureDriver]. No scene tree and no backend, so it is unit-testable (`test_capture_scenario.gd`).
##
## [method parse] never throws and never returns null: a bad file yields a [Scenario] whose [method errors]
## lists every problem found, in human-readable form, so one run reports all of them. Checks that need the
## loaded run (a `time_s` beyond its duration) are [method check_against_run], called by the driver once
## the run is known.

const CAMERAS: Array[String] = ["orbit", "wayside", "cab", "front"]
## T-140: a shot (or the perf block) can show the UI shell. `ui` is "hidden" (the default: the bare 3D render, as
## T-125 captured it) or "visible"; `preset` and `panel_opacity` pose the visible shell; `dialog` opens one.
const UI_MODES: Array[String] = ["hidden", "visible"]
const PRESETS: Array[String] = ["engineering", "sandbox"]
const DIALOGS: Array[String] = [
	"envelope_export", "settings", "data_sources", "import", "recent_menu", "unsaved_changes", "replaced_on_save", "replaced_on_focus", "opening", "remove_source",
	"view_mode_menu", "variants", "compare", "stages", "setting_out",
]
## T-137 B: the bottom slot's tabs a shot can select (`bottom_tab`), as [method UiShell.select_bottom_tab] names them (T-182: History).
const BOTTOM_TABS: Array[String] = ["timeline", "profile", "history"]
## T-162: the focus regions a shot can focus (`focus`), as [method UiShell.focus_regions] names them. The bottom region is the timeline bar's.
const FOCUS_REGIONS: Array[String] = ["view", "layers", "inspector", "bottom"]
## T-136 Part C2: the steps of an `import_dialog` block, and the keys each part of it takes.
const IMPORT_STEPS: Array[String] = ["online", "report", "settings", "result"]
const _IMPORT_DIALOG_KEYS: Array[String] = ["step", "files", "settings", "crs_query", "provider"]
const _IMPORT_SETTINGS_KEYS: Array[String] = ["horizontal_crs", "clip", "insertion_point", "insertion_rotation_deg"]
const DEFAULT_UI := "hidden"
const DEFAULT_PRESET := "engineering"

## T-135 Part C: an import path may name an environment variable as `${NAME}`. The scenario is skipped when a variable
## it names is unset, so a scenario that needs local data never fails on a machine without it.
const VARIABLE_PATTERN := "\\$\\{([A-Za-z_][A-Za-z0-9_]*)\\}"
## Phrases of a provider error that say the service or the network could not be reached (T-135 Part C), matched only
## with the code `E_BAD_PARAMS`, which is how the handlers report a provider failure. Where they come from:
## `io/gis/cuzk_atom.py` ("giving up after"), `io/providers/copernicus.py` ("giving up after", "ConnectionError",
## "Timeout"), `io/providers/cuzk_terrain.py` (the `requests` exceptions, "ConnectionError", "Timeout"),
## `io/imagery/cuzk_wmts.py` ("cannot connect", "timed out", "connection lost", "HTTP 5xx" after the retries, and
## "cannot be reached" from the breaker). Any other provider error, or any other code, is an error.
const UNREACHABLE_PHRASES: Array[String] = [
	"giving up after", "cannot connect", "timed out", "connection lost", "cannot be reached", "ConnectionError", "Timeout",
	"HTTP 5",
]

const DEFAULT_RESOLUTION := Vector2i(1600, 900)
const DEFAULT_READY_TIMEOUT_S := 90.0
const DEFAULT_SETTLE_FRAMES := 30
const DEFAULT_PERF_RATE := 1.0

## Frame checks, applied to the 3D render alone (the driver hides the status overlay while capturing).
## The environment's clear colour has luma of about 0.098, so a luma bound cannot tell an empty scene from a
## real one; [constant SCENE_FRACTION_MIN] does. The limits come from the Kralupy default scenario, whose
## thin-line corridor views are the sparsest legitimate frames (overlay-free, measured over its five shots:
## scene_fraction 0.0032 to 0.2883, luma_std 0.0148 to 0.0704, luma_mean 0.099 to 0.139). Each limit sits at
## 1/6 to 1/3 of the sparsest shot, while an empty frame (scene_fraction 0), a black frame (luma_mean 0) or a
## flat fill (luma_std ~0) cannot pass.
## A pixel is "scene" when some channel differs from the background by more than [constant BACKGROUND_TOLERANCE]
## (0..1; the clear colour renders to within 1/255 of the environment's `background_color`).
const BACKGROUND_TOLERANCE := 0.02
const SCENE_FRACTION_MIN := 0.0005
const LUMA_STD_MIN := 0.005
const LUMA_MEAN_MIN := 0.05
const LUMA_MEAN_MAX := 0.95

const LOCALES: Array[String] = ["pseudo", "cs", "de"]
## The `project` of a scenario that starts the application with none open (T-306); `tools/capture.ps1` then passes no project.
const NO_PROJECT := "none"
## The context kinds a shot's `pick_context` may name (T-226).
const PICK_CONTEXT_KINDS: Array[String] = ["buildings", "vegetation", "water", "models"]
const _TOP_KEYS: Array[String] = ["project", "resolution", "ready_timeout_s", "imports", "shots", "perf", "profile_idealised", "locale", "round_trip", "alignment_drag", "design_start", "profile_vpi_drag", "plan_view", "parallel_track", "checks", "cross_section_gauge", "library_placement", "structures", "systems", "assembly_editor", "junction_place", "double_track_section", "measure", "mast", "output", "review_topics", "quantities", "ifc_export", "sheets", "structures_authoring", "packs", "czech_pack", "radial_menu", "place_labels", "dxf_attach", "track_detail", "materials", "signs_signals", "cables", "drainage", "level_crossing", "equipment", "exports", "library_docks", "run_plans", "timetable", "first_hour", "first_look", "point_clouds", "vr_first_use", "headset_helper", "references", "surroundings", "reality_meshes", "measure_rules", "section_tables", "tour", "navigation", "states"]
## T-242: the panels a shot's `panel` opens: the issue list after a run of the checks, or the quantities panel on its Quantities or
## Estimate tab, grouped by stage.
const TUTORIAL_PANELS: Array[String] = ["checks", "findings", "quantities", "estimate"]
## The keys of a `round_trip` block (T-145 B).
const _ROUND_TRIP_KEYS: Array[String] = ["reopen_before"]
const _SHOT_KEYS: Array[String] = [
	"name", "first_look", "camera", "time_s", "focus_station_m", "settle_frames", "orbit_zoom_notches", "orbit_drag_px",
	"ui", "preset", "colours", "look_menu", "settings_page", "panel_opacity", "dialog", "dialog_offset_px", "overlay_text", "source_boundaries",
	"scene_fraction_max", "import_dialog", "bottom_tab", "focus", "between_stops", "pointer", "select_source", "hidden_sources",
	"select_alignment", "select_row", "inspector_details", "view_mode", "msaa", "terrain_opacity", "diagnostics_quantity", "diagnostics_scale",
	"context_checks", "frame_s", "tint_poses", "orbit_view", "ribbon_tab", "runs", "run_picker", "command_text", "look", "overlays", "sun_utc", "mast_at_focus", "mast_offset_e_m",
	"mast_present", "pick_context", "wait_settled",
	# T-245: the context-shadow check.
	"context_shadow",
	# T-276: another set of the vehicle catalogue on the run, with the camera beside it.
	"vehicle",
	# T-254: the Output panel open on one of its tabs.
	"output_tab",
	# T-255: the compute dialog.
	"compute_dialog",
	# T-242: the tutorial of chapter 32.
	"focus_design", "sheet", "panel",
	# T-285: the check whose first issue the `checks` panel selects.
	"panel_issue",
	# T-293: the check whose rule the report beside the issue list selects.
	"panel_report",
	# T-258: a sheet shot's close-up.
	"sheet_zoom",
	# T-263: structures placed before a sheet shot's sheet is shown.
	"sheet_structures",
]
## The keys of a shot's `pointer` block (T-141): one of them, which places the pointer on the timeline bar or the Profile tab.
const _POINTER_KEYS: Array[String] = ["scrub_s", "stop_index", "profile_fraction"]
## `baseline: true` makes the driver record the same run once with the UI hidden first (manifest `perf_baseline`),
## so the cost of the visible shell is a difference within one run.
## `first: true` runs the perf block before the shots (T-135 Part B), so it can stream terrain the shots would load.
const _PERF_KEYS: Array[String] = [
	"camera", "time_s", "rate", "duration_s", "ui", "preset", "panel_opacity", "bottom_tab", "baseline", "first", "view_mode",
	"terrain_opacity", "diagnostics_quantity", "diagnostics_scale", "look", "overlays", "sun_utc",
]

## Basename of the scenario file; set by the caller (the text itself carries no name).
var scenario_name := ""
var project := ""
var resolution := DEFAULT_RESOLUTION
var ready_timeout_s := DEFAULT_READY_TIMEOUT_S
## Normalised shot dictionaries: `name`, `camera`, `settle_frames`, `ui`, `preset` always present; `time_s`,
## `focus_station_m`, `orbit_zoom_notches` (int), `orbit_drag_px` ([Vector2]), `panel_opacity`, `dialog` and
## `import_dialog` (T-136 Part C2) only when the file gave them.
var shots: Array[Dictionary] = []
## Empty when the file has no `perf` block; otherwise `camera`, `time_s`, `rate`, `duration_s`, `ui`, `preset`,
## `baseline` and, when given, `panel_opacity`.
var perf: Dictionary = {}
## T-135 Part B: the `import.run` parameter objects the driver issues after the project loads and before the scene
## is ready (each is inspected first). Paths are relative to the repository. Empty when the file has none.
var imports: Array[Dictionary] = []
## T-137 B: the project's vertical profile is idealised (`--profile-idealised`), which `capture.ps1` passes for a scenario that
## sets it. Read by the capture only; the Profile tab shows the note it marks.
var profile_idealised := false
## T-306: the shots draw the engineering look as a user sees it, with its gradient and its ground grid; without it, or where a shot's own
## `first_look` says otherwise, on the plain background the measures and the picture comparisons are made against.
var first_look := false
## T-184 B: the `locale` key (`"pseudo"`) takes the capture with pseudolocalisation on: the translation catalogue of
## `CaptureLocale` is installed and the locale set before the scene is built, so the keyed backend sentences show through
## their keys. Empty for the default English.
var locale := ""
## T-145 B: the `round_trip` block. When present the driver saves the project to a temporary `.coypub` after the imports,
## and reopens it (New, then Open) just before the shot named `reopen_before`. Empty when the file has none.
var round_trip: Dictionary = {}

## T-174 round 2: the alignment drag (see [method _read_alignment_drag]); empty when the file has none.
var alignment_drag: Dictionary = {}
## T-175: the VPI drag in the Profile panel (see [method _read_profile_vpi_drag]); empty when the file has none.
var profile_vpi_drag: Dictionary = {}
## T-175: the plan view's shots (see [method _read_plan_view]); empty when the file has none.
var plan_view: Dictionary = {}
## T-190: the checks' shots (see [method _read_checks]); empty when the file has none.
var checks: Dictionary = {}
## T-203 Part B: the `cross_section_gauge` block (see [method _read_cross_section_gauge]); empty when the file has none.
var cross_section_gauge: Dictionary = {}

## T-299: the first hour (see [method _read_first_hour]); empty when the file has none.
var first_hour: Dictionary = {}
## T-176: the design starts (see [method _read_design_start]); empty when the file has none.
var design_start: Dictionary = {}

## T-178: the parallel track (see [method _read_parallel_track]); empty when the file has none.
var parallel_track: Dictionary = {}

## T-193: the library and placement pictures (see [method _read_library_placement]); empty when the file has none.
var library_placement: Dictionary = {}
## T-194: the assembly editor's pictures (see [method _read_assembly_editor]); empty when the file has none.
var assembly_editor: Dictionary = {}

## T-195: a structure placed with the Structure tool (see [method _read_structures]); empty when the file has none.
var structures: Dictionary = {}

## T-198: the systems by rule pictures (see [method _read_systems]); empty when the file has none.
var systems: Dictionary = {}
## T-261: the catalogue pack's pictures (see [method _read_packs]); empty when the scenario has none.
var packs: Dictionary = {}
## T-279: the track's types close up (see [method _read_track_detail]); empty when the scenario has none.
var track_detail: Dictionary = {}


## T-278: the Materials page, the import preview and textured surfaces (see [method _read_materials]); empty when the scenario has none.
var materials: Dictionary = {}
## T-266: the bundled Czech pack's pictures (see [method _read_czech_pack]); empty when the scenario has none.
var czech_pack: Dictionary = {}
## T-281: the pictures of the signs and the signals (see [method _read_signs_signals]); empty when the scenario has none.
var signs_signals: Dictionary = {}


## T-282: the cables' pictures (see [CablesCapture]); empty when the scenario has none.
var cables: Dictionary = {}
## T-330: the drainage's pictures (see [DrainageCapture]); empty when the scenario has none.
var drainage: Dictionary = {}
## T-314: the pictures of a scan (see [PointCloudsCapture]); empty when the scenario has none.
var point_clouds: Dictionary = {}
## T-318: the pictures of the ground, the trees, the buildings and the water (see [SurroundingsCapture]); empty when the scenario has none.
var surroundings: Dictionary = {}
## T-319: the pictures of a photogrammetric mesh (see [RealityMeshesCapture]); empty when the scenario has none.
var reality_meshes: Dictionary = {}
## T-291: the pictures of the exports' issues (see [ExportsCapture]); empty when the scenario has none.
var exports: Dictionary = {}


## T-280: the level crossing pictures (see [method _read_level_crossing]); empty when the file has none.
var level_crossing: Dictionary = {}


## T-286: scenes furnished with library equipment (see [method _read_equipment]); empty when the scenario has none.
var equipment: Dictionary = {}
## T-188: the junction pictures (see [method _read_junction_place]); empty when the file has none.
var junction_place: Dictionary = {}
## T-180: the double-track corridor pictures (see [method _read_double_track_section]); empty when the file has none.
var double_track_section: Dictionary = {}
## T-202: the measure tool's pictures (see [method _read_measure]); empty when the file has none.
var measure: Dictionary = {}
## T-274: the radial menu's pictures (see [method _read_radial_menu]); empty when the file has none.
var radial_menu: Dictionary = {}


## T-275: the pictures of the names in the 3D view (see [PlaceLabelsCapture]); empty when the file has none.
var place_labels: Dictionary = {}
## T-328: the pictures of the map and the live figures (see [NavigationCapture]); empty when the file has none.
var navigation: Dictionary = {}
## T-322: the pictures of the measuring rules and of a corridor's volumes (see [MeasureRulesCapture]); empty when the file has none.
var measure_rules: Dictionary = {}
## T-289: the pictures of the library's titles and the docks (see [LibraryDocksCapture]); empty when the file has none.
var library_docks: Dictionary = {}
## T-295: the pictures of several trains at once (see [RunPlansCapture]); empty when the file has none.
var run_plans: Dictionary = {}
## T-321: the pictures of the section editor along the track (see [SectionTablesCapture]); empty when the file has none.
var section_tables: Dictionary = {}
## T-311: the pictures of the timetables as tables (see [TimetableCapture]); empty when the file has none.
var timetable: Dictionary = {}
## T-323: the pictures of the tutorial's steps (see [TourCapture]); empty when the file has none.
var tour: Dictionary = {}
var vr_first_use: Dictionary = {}
## T-324: the window *Connect a headset* over made-up facts: `{way}`, "cable" or "wireless".
var headset_helper: Dictionary = {}
## T-312: the pictures of the references (see [ReferencesCapture]); empty when the file has none.
var references: Dictionary = {}
## T-230: the review topics' pictures (see [method _read_review_topics]); empty when the file has none.
var review_topics: Dictionary = {}
## T-354: the pictures of the states empty, out of date and failed (see [method _read_states]); empty when the file has none.
var states: Dictionary = {}
## T-214 A: the quantities' pictures (see [method _read_quantities]); empty when the file has none.
var quantities: Dictionary = {}
## T-227: the IFC export's pictures (see [method _read_ifc_export]); empty when the file has none.
var ifc_export: Dictionary = {}
## T-221 A: the Sheets page's pictures (see [method _read_sheets]); empty when the file has none.
var sheets: Dictionary = {}
## T-283: the pictures of an attached drawing (see [method _read_dxf_attach]); empty when the file has none.
var dxf_attach: Dictionary = {}
## T-257: structures placed with their parameters on a built project (see [method _read_structures_authoring]); empty when none.
var structures_authoring: Dictionary = {}

## T-235 A: the real-time output block (see [method _read_output]); empty when the file has none.
var output: Dictionary = {}

## Whether the scene gets one vertical mast at the project base point (T-234): the Kralupy fixture has none, so a shadow is measured on it.
var mast := false

var _errors := PackedStringArray()


static func parse(text: String) -> Scenario:
	var scenario := Scenario.new()
	var json := JSON.new()
	if json.parse(text) != OK:
		scenario._errors.append("not valid JSON: %s (line %d)" % [json.get_error_message(), json.get_error_line()])
		return scenario
	if not (json.data is Dictionary):
		scenario._errors.append("the top level must be a JSON object")
		return scenario
	scenario._read(json.data as Dictionary)
	return scenario


func is_valid() -> bool:
	return _errors.is_empty()


func errors() -> PackedStringArray:
	return _errors


## T-135 Part C: the variable names the import paths (`path` and each of `paths`) use, each once, in order of first use.
func path_variables() -> PackedStringArray:
	var names := PackedStringArray()
	var pattern := RegEx.create_from_string(VARIABLE_PATTERN)
	for text in _all_path_texts():
		for found in pattern.search_all(text):
			if not names.has(found.get_string(1)):
				names.append(found.get_string(1))
	return names


## Every path text that may name a variable: the import paths, and the files of the shots' import dialogs (T-136 Part C2).
func _all_path_texts() -> PackedStringArray:
	var texts := PackedStringArray()
	for entry in imports:
		texts.append_array(_path_texts(entry))
	for shot in shots:
		if shot.has("import_dialog"):
			for file: Variant in shot["import_dialog"]["files"]:
				texts.append(String(file))
	return texts


## The names of [method path_variables] whose value in `values` (name -> text) is missing or empty.
func unset_variables(values: Dictionary) -> PackedStringArray:
	var unset := PackedStringArray()
	for name in path_variables():
		if String(values.get(name, "")).is_empty():
			unset.append(name)
	return unset


## Replaces each `${NAME}` in the import paths by `values[NAME]`. A name without a value is left as it is.
func expand_import_paths(values: Dictionary) -> void:
	for entry in imports:
		if entry.get("path") is String:
			entry["path"] = expand_variables(entry["path"], values)
		if entry.get("paths") is Array:
			var expanded: Array = []
			for path: Variant in entry["paths"]:
				expanded.append(expand_variables(String(path), values))
			entry["paths"] = expanded
	for shot in shots:
		if shot.has("import_dialog"):
			var block: Dictionary = shot["import_dialog"]
			var files: Array = []
			for file: Variant in block["files"]:
				files.append(expand_variables(String(file), values))
			block["files"] = files


static func expand_variables(text: String, values: Dictionary) -> String:
	var result := text
	for found in RegEx.create_from_string(VARIABLE_PATTERN).search_all(text):
		var value := String(values.get(found.get_string(1), ""))
		if not value.is_empty():
			result = result.replace(found.get_string(0), value)
	return result


## True when a provider error with this code and message says the service or the network could not be reached (see
## [constant UNREACHABLE_PHRASES]), so the scenario skips that import rather than failing. Any code but `E_BAD_PARAMS`
## is an error: `E_DISCONNECTED` is the backend dying, not a provider failure.
static func is_unreachable(message: String, code: String) -> bool:
	if code != "E_BAD_PARAMS":
		return false
	for phrase in UNREACHABLE_PHRASES:
		if message.contains(phrase):
			return true
	return false


func _path_texts(entry: Dictionary) -> PackedStringArray:
	var texts := PackedStringArray()
	if entry.get("path") is String:
		texts.append(entry["path"])
	if entry.get("paths") is Array:
		for path: Variant in entry["paths"]:
			texts.append(String(path))
	return texts


## T-145 B: whether the file asks for a save and reopen of the project, and before which shot.
func has_round_trip() -> bool:
	return not round_trip.is_empty()


func round_trip_reopens_before(shot_name: String) -> bool:
	return has_round_trip() and String(round_trip["reopen_before"]) == shot_name


func has_perf() -> bool:
	return not perf.is_empty()


func has_alignment_drag() -> bool:
	return not alignment_drag.is_empty()


## T-299: whether the run walks the first hour after its shots.
func has_first_hour() -> bool:
	return not first_hour.is_empty()


func has_design_start() -> bool:
	return not design_start.is_empty()


func has_profile_vpi_drag() -> bool:
	return not profile_vpi_drag.is_empty()


func has_plan_view() -> bool:
	return not plan_view.is_empty()


func has_parallel_track() -> bool:
	return not parallel_track.is_empty()


func has_checks() -> bool:
	return not checks.is_empty()


func has_cross_section_gauge() -> bool:
	return not cross_section_gauge.is_empty()


func has_library_placement() -> bool:
	return not library_placement.is_empty()


func has_structures() -> bool:
	return not structures.is_empty()


func has_systems() -> bool:
	return not systems.is_empty()


func has_packs() -> bool:
	return not packs.is_empty()


func has_track_detail() -> bool:
	return not track_detail.is_empty()


func has_materials() -> bool:
	return not materials.is_empty()


func has_signs_signals() -> bool:
	return not signs_signals.is_empty()


func has_czech_pack() -> bool:
	return not czech_pack.is_empty()


func has_equipment() -> bool:
	return not equipment.is_empty()


func has_assembly_editor() -> bool:
	return not assembly_editor.is_empty()


func has_level_crossing() -> bool:
	return not level_crossing.is_empty()


func has_junction_place() -> bool:
	return not junction_place.is_empty()


func has_double_track_section() -> bool:
	return not double_track_section.is_empty()


func has_measure() -> bool:
	return not measure.is_empty()


func has_radial_menu() -> bool:
	return not radial_menu.is_empty()


func has_output() -> bool:
	return not output.is_empty()


func has_review_topics() -> bool:
	return not review_topics.is_empty()


func has_states() -> bool:
	return not states.is_empty()


func has_quantities() -> bool:
	return not quantities.is_empty()


func has_ifc_export() -> bool:
	return not ifc_export.is_empty()


func has_dxf_attach() -> bool:
	return not dxf_attach.is_empty()


func has_sheets() -> bool:
	return not sheets.is_empty()


func has_structures_authoring() -> bool:
	return not structures_authoring.is_empty()


## Checks that depend on what the project turned out to contain. Returns the new errors (also appended to
## [method errors]): any `time_s`, `between_stops` or timeline pointer, or the cab camera, without a run, and any `time_s` beyond the
## run's duration. The driver stops before the first shot when there is one, so no shot touches a missing playback.
func check_against_run(has_run: bool, duration_s: float) -> PackedStringArray:
	var found := PackedStringArray()
	for shot in shots:
		var label := "shot '%s'" % shot["name"]
		found.append_array(_run_problems(label, shot, has_run, duration_s))
	if has_perf():
		found.append_array(_run_problems("perf", perf, has_run, duration_s))
		if not has_run:
			found.append("perf needs a run to play")
		else:
			var end_s: float = perf["time_s"] + perf["duration_s"] * perf["rate"]
			if end_s > duration_s:
				found.append(
					"perf: playing %.1f s at rate %s from %.1f s reaches %.1f s, beyond the run's duration %.3f"
					% [perf["duration_s"], str(perf["rate"]), perf["time_s"], end_s, duration_s]
				)
	_errors.append_array(found)
	return found


## Empty when the image statistics look like a real scene, otherwise why they do not. `mean` and `std` are
## of the luma in 0..1; `scene_fraction` is the share of pixels that differ from the background.
static func frame_problem(mean: float, std: float, scene_fraction: float) -> String:
	if is_nan(mean) or is_nan(std) or is_nan(scene_fraction):
		return "frame statistics are NaN"
	if scene_fraction < SCENE_FRACTION_MIN:
		return "empty scene (scene_fraction %.5f < %.4f)" % [scene_fraction, SCENE_FRACTION_MIN]
	if mean < LUMA_MEAN_MIN:
		return "nearly black (luma_mean %.4f < %.2f)" % [mean, LUMA_MEAN_MIN]
	if mean > LUMA_MEAN_MAX:
		return "overexposed (luma_mean %.4f > %.2f)" % [mean, LUMA_MEAN_MAX]
	if std <= LUMA_STD_MIN:
		return "flat frame (luma_std %.4f <= %.3f)" % [std, LUMA_STD_MIN]
	return ""


## Empty when a shot's `scene_fraction` is within its `scene_fraction_max` key, otherwise how much it exceeds it. A shot
## with the terrain culled fills little of the frame; one that shows the whole terrain fills more.
static func scene_fraction_problem(fraction: float, maximum: float) -> String:
	if fraction > maximum:
		return "scene fills more of the frame than scene_fraction_max allows (scene_fraction %.4f > %.4f)" % [fraction, maximum]
	return ""


func _run_problems(label: String, entry: Dictionary, has_run: bool, duration_s: float) -> PackedStringArray:
	var found := PackedStringArray()
	if entry.has("time_s"):
		var t: float = entry["time_s"]
		if not has_run:
			found.append("%s: time_s needs a run, but the project has none" % label)
		elif t > duration_s:
			found.append("%s: time_s %.3f is beyond the run's duration %.3f" % [label, t, duration_s])
	if entry.get("camera", "") in ["cab", "front"] and not has_run:
		found.append("%s: the %s camera needs a run, but the project has none" % [label, entry["camera"]])
	# The stops and the scrub row exist only with a run; a pointer on the Profile tab does not need one (a click there sets the cursor).
	if entry.has("between_stops") and not has_run:
		found.append("%s: between_stops needs a run, but the project has none" % label)
	if entry.has("pointer") and not has_run and not (entry["pointer"] as Dictionary).has("profile_fraction"):
		found.append("%s: a pointer on the timeline needs a run, but the project has none" % label)
	return found


func _read(root: Dictionary) -> void:
	_reject_unknown_keys("scenario", root, _TOP_KEYS)

	if not root.has("project"):
		_errors.append("project is required")
	elif not (root["project"] is String) or (root["project"] as String).strip_edges().is_empty():
		_errors.append("project must be a non-empty string")
	else:
		project = root["project"]

	if root.has("resolution"):
		_read_resolution(root["resolution"])

	if root.has("locale"):
		if root["locale"] is String and LOCALES.has(root["locale"]):
			locale = root["locale"]
		else:
			_errors.append("locale must be one of %s, got %s" % [", ".join(LOCALES), JSON.stringify(root["locale"])])

	if root.has("mast"):
		if root["mast"] is bool:
			mast = root["mast"]
		else:
			_errors.append("mast must be true or false, got %s" % JSON.stringify(root["mast"]))
	if root.has("first_look"):
		if root["first_look"] is bool:
			first_look = root["first_look"]
		else:
			_errors.append("first_look must be true or false, got %s" % JSON.stringify(root["first_look"]))

	if root.has("profile_idealised"):
		if root["profile_idealised"] is bool:
			profile_idealised = root["profile_idealised"]
		else:
			_errors.append("profile_idealised must be true or false, got %s" % JSON.stringify(root["profile_idealised"]))

	if root.has("ready_timeout_s"):
		var timeout: Variant = _number("ready_timeout_s", root["ready_timeout_s"])
		if timeout != null:
			if timeout <= 0.0:
				_errors.append("ready_timeout_s must be positive, got %s" % str(root["ready_timeout_s"]))
			else:
				ready_timeout_s = timeout

	if not root.has("shots"):
		_errors.append("shots is required")
	elif not (root["shots"] is Array):
		_errors.append("shots must be an array")
	elif (root["shots"] as Array).is_empty() and not root.has("first_hour"):
		_errors.append("shots must list at least one shot")
	else:
		_read_shots(root["shots"] as Array)

	if root.has("imports"):
		_read_imports(root["imports"])

	if root.has("perf"):
		if root["perf"] is Dictionary:
			_read_perf(root["perf"] as Dictionary)
		else:
			_errors.append("perf must be an object")

	if root.has("alignment_drag"):
		if root["alignment_drag"] is Dictionary:
			_read_alignment_drag(root["alignment_drag"] as Dictionary)
		else:
			_errors.append("alignment_drag must be an object")

	if root.has("first_hour"):
		if root["first_hour"] is Dictionary:
			_read_first_hour(root["first_hour"] as Dictionary)
		else:
			_errors.append("first_hour must be an object")
	if root.has("design_start"):
		if root["design_start"] is Dictionary:
			_read_design_start(root["design_start"] as Dictionary)
		else:
			_errors.append("design_start must be an object")
	if root.has("parallel_track"):
		if root["parallel_track"] is Dictionary:
			_read_parallel_track(root["parallel_track"] as Dictionary)
		else:
			_errors.append("parallel_track must be an object")
	if root.has("structures"):
		if root["structures"] is Dictionary:
			_read_structures(root["structures"] as Dictionary)
		else:
			_errors.append("structures must be an object")

	for block_name: String in ["profile_vpi_drag", "plan_view"]:
		if not root.has(block_name):
			continue
		if not (root[block_name] is Dictionary):
			_errors.append("%s must be an object" % block_name)
		elif block_name == "profile_vpi_drag":
			_read_profile_vpi_drag(root[block_name] as Dictionary)
		else:
			_read_plan_view(root[block_name] as Dictionary)

	if root.has("checks"):
		if root["checks"] is Dictionary:
			_read_checks(root["checks"] as Dictionary)
		else:
			_errors.append("checks must be an object")

	if root.has("cross_section_gauge"):
		if root["cross_section_gauge"] is Dictionary:
			_read_cross_section_gauge(root["cross_section_gauge"] as Dictionary)
		else:
			_errors.append("cross_section_gauge must be an object")

	if root.has("library_placement"):
		if root["library_placement"] is Dictionary:
			_read_library_placement(root["library_placement"] as Dictionary)
		else:
			_errors.append("library_placement must be an object")

	if root.has("systems"):
		if root["systems"] is Dictionary:
			_read_systems(root["systems"] as Dictionary)
		else:
			_errors.append("systems must be an object")

	if root.has("packs"):
		if root["packs"] is Dictionary:
			_read_packs(root["packs"] as Dictionary)
		else:
			_errors.append("packs must be an object")

	if root.has("track_detail"):
		if root["track_detail"] is Dictionary:
			_read_track_detail(root["track_detail"] as Dictionary)
		else:
			_errors.append("track_detail must be an object")
	if root.has("exports"):
		if root["exports"] is Dictionary:
			_read_exports(root["exports"] as Dictionary)
		else:
			_errors.append("exports must be an object")
	if root.get("surroundings") is Dictionary:  # T-318
		surroundings = SurroundingsCapture.read(root["surroundings"], func(text: String) -> void: _errors.append(text))
	if root.get("drainage") is Dictionary:  # T-330
		drainage = DrainageCapture.read(root["drainage"], func(text: String) -> void: _errors.append(text))
	if root.has("cables"):
		if root["cables"] is Dictionary:
			_read_cables(root["cables"] as Dictionary)
		else:
			_errors.append("cables must be an object")
	if root.has("point_clouds"):
		if root["point_clouds"] is Dictionary:
			_read_point_clouds(root["point_clouds"] as Dictionary)
		else:
			_errors.append("point_clouds must be an object")
	if root.has("reality_meshes"):
		if root["reality_meshes"] is Dictionary:
			_read_reality_meshes(root["reality_meshes"] as Dictionary)
		else:
			_errors.append("reality_meshes must be an object")
	if root.has("czech_pack"):
		if root["czech_pack"] is Dictionary:
			_read_czech_pack(root["czech_pack"] as Dictionary)
		else:
			_errors.append("czech_pack must be an object")

	if root.has("materials"):
		if root["materials"] is Dictionary:
			_read_materials(root["materials"] as Dictionary)
		else:
			_errors.append("materials must be an object")

	if root.has("signs_signals"):
		if root["signs_signals"] is Dictionary:
			_read_signs_signals(root["signs_signals"] as Dictionary)
		else:
			_errors.append("signs_signals must be an object")

	if root.has("equipment"):
		if root["equipment"] is Dictionary:
			_read_equipment(root["equipment"] as Dictionary)
		else:
			_errors.append("equipment must be an object")

	if root.has("assembly_editor"):
		if root["assembly_editor"] is Dictionary:
			_read_assembly_editor(root["assembly_editor"] as Dictionary)
		else:
			_errors.append("assembly_editor must be an object")

	if root.has("level_crossing"):
		if root["level_crossing"] is Dictionary:
			_read_level_crossing(root["level_crossing"] as Dictionary)
		else:
			_errors.append("level_crossing must be an object")
	if root.has("junction_place"):
		if root["junction_place"] is Dictionary:
			_read_junction_place(root["junction_place"] as Dictionary)
		else:
			_errors.append("junction_place must be an object")

	if root.has("double_track_section"):
		if root["double_track_section"] is Dictionary:
			_read_double_track_section(root["double_track_section"] as Dictionary)
		else:
			_errors.append("double_track_section must be an object")

	if root.has("radial_menu"):
		if root["radial_menu"] is Dictionary:
			_read_radial_menu(root["radial_menu"] as Dictionary)
		else:
			_errors.append("radial_menu must be an object")
	if root.has("measure"):
		if root["measure"] is Dictionary:
			_read_measure(root["measure"] as Dictionary)
		else:
			_errors.append("measure must be an object")

	if root.has("measure_rules"):
		if root["measure_rules"] is Dictionary:
			_reject_unknown_keys("measure_rules", root["measure_rules"] as Dictionary, ["distance_m"])
			measure_rules = {"distance_m": float((root["measure_rules"] as Dictionary).get("distance_m", 60.0))}
		else:
			_errors.append("measure_rules must be an object")
	if root.has("navigation"):
		if root["navigation"] is Dictionary:
			_read_navigation(root["navigation"] as Dictionary)
		else:
			_errors.append("navigation must be an object")
	if root.has("place_labels"):
		if root["place_labels"] is Dictionary:
			_read_place_labels(root["place_labels"] as Dictionary)
		else:
			_errors.append("place_labels must be an object")
	if root.has("library_docks"):
		if root["library_docks"] is Dictionary:
			_read_library_docks(root["library_docks"] as Dictionary)
		else:
			_errors.append("library_docks must be an object")

	if root.has("run_plans"):
		if root["run_plans"] is Dictionary:
			_read_run_plans(root["run_plans"] as Dictionary)
		else:
			_errors.append("run_plans must be an object")
	if root.has("headset_helper"):
		if root["headset_helper"] is Dictionary and root["headset_helper"].get("way") in ["cable", "wireless"]:
			headset_helper = {"way": root["headset_helper"]["way"]}
			_reject_unknown_keys("headset_helper", root["headset_helper"], ["way"] as Array[String])
		else:
			_errors.append("headset_helper must be an object with way, \"cable\" or \"wireless\"")
	if root.has("vr_first_use"):
		if root["vr_first_use"] is Dictionary:
			_read_vr_first_use(root["vr_first_use"] as Dictionary)
		else:
			_errors.append("vr_first_use must be an object")

	if root.has("section_tables"):
		if root["section_tables"] is Dictionary:
			_read_section_tables(root["section_tables"] as Dictionary)
		else:
			_errors.append("section_tables must be an object")
	if root.has("tour"):
		if root["tour"] is Dictionary:
			_read_tour(root["tour"] as Dictionary)
		else:
			_errors.append("tour must be an object")
	if root.has("timetable"):
		if root["timetable"] is Dictionary:
			_read_timetable(root["timetable"] as Dictionary)
		else:
			_errors.append("timetable must be an object")

	if root.has("references"):
		if root["references"] is Dictionary and (root["references"] as Dictionary).get("suffix") is String:
			_reject_unknown_keys("references", root["references"], ["suffix"] as Array[String])
			references = root["references"]
		else:
			_errors.append("references must be an object with a suffix for the names of its pictures")

	if root.has("output"):
		if root["output"] is Dictionary:
			_read_output(root["output"] as Dictionary)
		else:
			_errors.append("output must be an object")

	if root.has("review_topics"):
		if root["review_topics"] is Dictionary:
			_read_review_topics(root["review_topics"] as Dictionary)
		else:
			_errors.append("review_topics must be an object")

	# T-354
	if root.has("states"):
		if root["states"] is Dictionary:
			_read_states(root["states"] as Dictionary)
		else:
			_errors.append("states must be an object")

	# T-214 A
	if root.has("quantities"):
		if root["quantities"] is Dictionary:
			_read_quantities(root["quantities"] as Dictionary)
		else:
			_errors.append("quantities must be an object")

	# T-227
	if root.has("ifc_export"):
		if root["ifc_export"] is Dictionary:
			_read_ifc_export(root["ifc_export"] as Dictionary)
		else:
			_errors.append("ifc_export must be an object")

	# T-221 A
	if root.has("structures_authoring"):
		if root["structures_authoring"] is Dictionary:
			_read_structures_authoring(root["structures_authoring"] as Dictionary)
		else:
			_errors.append("structures_authoring must be an object")
	if root.has("sheets"):
		if root["sheets"] is Dictionary:
			_read_sheets(root["sheets"] as Dictionary)
		else:
			_errors.append("sheets must be an object")
	if root.has("dxf_attach"):
		_read_dxf_attach(root["dxf_attach"])

	if root.has("round_trip"):
		_read_round_trip(root["round_trip"])


## The view mode of a block (a shot or the perf block, T-144 A, B): a view mode from [ViewState] (X-ray included), or none.
func _read_view_mode(label: String, raw: Dictionary, target: Dictionary) -> void:
	if not raw.has("view_mode"):
		return
	if raw["view_mode"] is String and ViewState.MODES.has(StringName(raw["view_mode"])):
		target["view_mode"] = raw["view_mode"]
	else:
		_errors.append("%s: view_mode must be a view mode (realistic, wireframe, xray or diagnostics), got %s"
			% [label, JSON.stringify(raw["view_mode"])])


## The Diagnostics quantity and scale of a shot (T-144 C): curvature, cant or gradient, and ramp or limits, as the Mode menu sets them.
func _read_diagnostics(label: String, raw: Dictionary, target: Dictionary) -> void:
	if raw.has("diagnostics_quantity"):
		if raw["diagnostics_quantity"] is String and ViewState.QUANTITIES.has(StringName(raw["diagnostics_quantity"])):
			target["diagnostics_quantity"] = raw["diagnostics_quantity"]
		else:
			_errors.append("%s: diagnostics_quantity must be curvature, cant or gradient, got %s"
				% [label, JSON.stringify(raw["diagnostics_quantity"])])
	if raw.has("diagnostics_scale"):
		if raw["diagnostics_scale"] is String and ViewState.SCALES.has(StringName(raw["diagnostics_scale"])):
			target["diagnostics_scale"] = raw["diagnostics_scale"]
		else:
			_errors.append("%s: diagnostics_scale must be ramp or limits, got %s" % [label, JSON.stringify(raw["diagnostics_scale"])])


## The look of a block (T-234): engineering or presentation, `overlays` true or false (the editing overlays in the
## presentation look), and `sun_utc`, an ISO 8601 time in UTC that the project's sun is set to before the block.
func _read_look(label: String, raw: Dictionary, target: Dictionary) -> void:
	if raw.has("look"):
		if raw["look"] is String and ViewState.LOOKS.has(StringName(raw["look"])):
			target["look"] = raw["look"]
		else:
			_errors.append("%s: look must be engineering or presentation, got %s" % [label, JSON.stringify(raw["look"])])
	if raw.has("overlays"):
		if raw["overlays"] is bool:
			target["overlays"] = raw["overlays"]
		else:
			_errors.append("%s: overlays must be true or false, got %s" % [label, JSON.stringify(raw["overlays"])])
	if raw.has("mast_offset_e_m"):
		if raw["mast_offset_e_m"] is float or raw["mast_offset_e_m"] is int:
			target["mast_offset_e_m"] = float(raw["mast_offset_e_m"])
		else:
			_errors.append("%s: mast_offset_e_m must be a number, got %s" % [label, JSON.stringify(raw["mast_offset_e_m"])])
	if raw.has("mast_present"):
		if raw["mast_present"] is bool:
			target["mast_present"] = raw["mast_present"]
		else:
			_errors.append("%s: mast_present must be true or false, got %s" % [label, JSON.stringify(raw["mast_present"])])
	if raw.has("mast_at_focus"):
		if raw["mast_at_focus"] is bool:
			target["mast_at_focus"] = raw["mast_at_focus"]
		else:
			_errors.append("%s: mast_at_focus must be true or false, got %s" % [label, JSON.stringify(raw["mast_at_focus"])])
	if raw.has("sun_utc"):
		if raw["sun_utc"] is String and not String(raw["sun_utc"]).is_empty():
			target["sun_utc"] = raw["sun_utc"]
		else:
			_errors.append("%s: sun_utc must be an ISO 8601 UTC time string, got %s" % [label, JSON.stringify(raw["sun_utc"])])


## The terrain opacity of a block (T-144 B): a whole percentage from 0 to 100 of the Terrain layer's opacity, as the Layers slider sets it.
func _read_terrain_opacity(label: String, raw: Dictionary, target: Dictionary) -> void:
	if not raw.has("terrain_opacity"):
		return
	var percent: Variant = _integer(label + ": terrain_opacity", raw["terrain_opacity"])
	if percent == null:
		return
	if percent < 0 or percent > 100:
		_errors.append("%s: terrain_opacity must be 0 to 100, got %d" % [label, percent])
	else:
		target["terrain_opacity"] = percent


## T-145 B: the `round_trip` block names the shot before which the project is reopened, and that shot must exist.
func _read_round_trip(value: Variant) -> void:
	if not (value is Dictionary):
		_errors.append("round_trip must be an object")
		return
	var block := value as Dictionary
	_reject_unknown_keys("round_trip", block, _ROUND_TRIP_KEYS)
	var before: Variant = block.get("reopen_before")
	if not (before is String) or (before as String).is_empty():
		_errors.append("round_trip needs reopen_before, the name of the shot it reopens the project before")
		return
	for shot in shots:
		if shot.get("name") == before:
			round_trip = {"reopen_before": before}
			return
	_errors.append("round_trip reopen_before names no shot: %s" % JSON.stringify(before))


## Each entry is one `import.run` parameter object; anything else is an error that names its position.
func _read_imports(value: Variant) -> void:
	if not (value is Array):
		_errors.append("imports must be an array of import.run parameter objects")
		return
	var entries: Array = value
	for i in entries.size():
		if not (entries[i] is Dictionary):
			_errors.append("imports[%d] must be an object (an import.run parameter set)" % i)
			continue
		imports.append((entries[i] as Dictionary).duplicate(true))


func _read_resolution(value: Variant) -> void:
	if not (value is Array) or (value as Array).size() != 2:
		_errors.append("resolution must be [width, height]")
		return
	var width: Variant = _integer("resolution width", value[0])
	var height: Variant = _integer("resolution height", value[1])
	if width == null or height == null:
		return
	if width <= 0 or height <= 0:
		_errors.append("resolution must be positive, got [%d, %d]" % [width, height])
		return
	resolution = Vector2i(width, height)


func _read_shots(raw_shots: Array) -> void:
	var seen := {}
	var name_pattern := RegEx.create_from_string("^[a-z0-9_]+$")
	for i in raw_shots.size():
		var label := "shot %d" % i
		if not (raw_shots[i] is Dictionary):
			_errors.append("%s must be an object" % label)
			continue
		var raw: Dictionary = raw_shots[i]
		_reject_unknown_keys(label, raw, _SHOT_KEYS)

		var shot_name := ""
		if not raw.has("name"):
			_errors.append("%s: name is required" % label)
		elif not (raw["name"] is String) or name_pattern.search(raw["name"] as String) == null:
			_errors.append("%s: name must match [a-z0-9_]+, got %s" % [label, JSON.stringify(raw["name"])])
		else:
			shot_name = raw["name"]
			label = "shot '%s'" % shot_name
			if seen.has(shot_name):
				_errors.append("%s: duplicate name" % label)
			seen[shot_name] = true

		var shot := {"name": shot_name, "settle_frames": DEFAULT_SETTLE_FRAMES, "ui": DEFAULT_UI, "preset": DEFAULT_PRESET}
		_read_ui(label, raw, shot, true)
		if raw.has("ribbon_tab"):
			_read_ribbon_tab(label, raw, shot)
		if raw.has("output_tab"):
			_read_output_tab(label, raw, shot)
		if raw.has("runs") or raw.has("run_picker"):
			_read_runs(label, raw, shot)
		if raw.has("settings_page"):  # T-363: the settings open on this page
			if SettingsDialog.PAGES.has(StringName(raw["settings_page"])):
				shot["settings_page"] = StringName(raw["settings_page"])
			else:
				_errors.append("%s: settings_page must be one of %s" % [label, ", ".join(SettingsDialog.PAGES)])
		if raw.has("look_menu"):  # T-362: the menu Appearance open
			shot["look_menu"] = raw["look_menu"] == true
		if raw.has("colours"):  # T-362: "theme/accent/chart colours", as "dark/teal/mono"
			var named := String(raw["colours"]).split("/")
			if named.size() == 3 and UserSettings.themes().has(StringName(named[0])) and CoypuLook.ACCENTS.has(StringName(named[1])) \
					and CoypuLook.PALETTES.has(StringName(named[2])):
				shot["colours"] = named
			else:
				_errors.append("%s: colours must be \"theme/accent/chart colours\", got %s" % [label, JSON.stringify(raw["colours"])])
		if raw.has("command_text"):  # T-352: the command field open with this text
			shot["command_text"] = String(raw["command_text"])
		if raw.has("compute_dialog"):
			_read_compute_dialog(label, raw, shot)
		if raw.has("import_dialog"):
			_read_import_dialog(label, raw, shot)
		var camera := _read_camera(label, raw)
		if camera != "":
			shot["camera"] = camera
		if raw.has("time_s"):
			var time_s: Variant = _non_negative(label + ": time_s", raw["time_s"])
			if time_s != null:
				shot["time_s"] = time_s
		if raw.has("between_stops"):
			var between: Variant = _integer(label + ": between_stops", raw["between_stops"])
			if between != null:
				if between < 0:
					_errors.append("%s: between_stops must not be negative" % label)
				else:
					shot["between_stops"] = between
			if raw.has("time_s"):
				_errors.append("%s: between_stops and time_s both place the clock; give one" % label)
		if raw.has("pointer"):
			_read_pointer(label, raw["pointer"], shot)
		_read_source_keys(label, raw, shot)
		if raw.has("source_boundaries"):
			if raw["source_boundaries"] is bool:
				shot["source_boundaries"] = raw["source_boundaries"]
			else:
				_errors.append("%s: source_boundaries must be true or false, got %s" % [label, JSON.stringify(raw["source_boundaries"])])
		if raw.has("context_checks"):
			if raw["context_checks"] is bool:
				shot["context_checks"] = raw["context_checks"]
			else:
				_errors.append("%s: context_checks must be true or false, got %s" % [label, JSON.stringify(raw["context_checks"])])
		shot["first_look"] = first_look
		if raw.has("first_look"):
			if raw["first_look"] is bool:
				shot["first_look"] = raw["first_look"]
			else:
				_errors.append("%s: first_look must be true or false, got %s" % [label, JSON.stringify(raw["first_look"])])
		if raw.has("frame_s"):
			var frame_s: Variant = _non_negative(label + ": frame_s", raw["frame_s"])
			if frame_s != null:
				shot["frame_s"] = frame_s
		if raw.has("tint_poses"):
			_read_tint_poses(label, raw["tint_poses"], shot)
		if raw.has("vehicle"):
			_read_vehicle(label, raw["vehicle"], shot)
		if raw.has("orbit_view"):
			# T-155 C fix 5: only an orbit shot has an orbit view; on a wayside or cab shot it would be silently ignored, so it is an error.
			if raw.get("camera") != "orbit":
				_errors.append("%s: orbit_view is only for an orbit shot, and this shot's camera is %s" % [label, JSON.stringify(raw.get("camera"))])
			else:
				_read_orbit_view(label, raw["orbit_view"], shot)
		_read_view_mode(label, raw, shot)
		_read_look(label, raw, shot)
		_read_terrain_opacity(label, raw, shot)
		_read_diagnostics(label, raw, shot)
		if raw.has("msaa"):
			var samples: Variant = _integer(label + ": msaa", raw["msaa"])
			if samples != null:
				if UserSettings.MSAA_CHOICES.has(samples):
					shot["msaa"] = samples
				else:
					_errors.append("%s: msaa must be 0, 2, 4 or 8, got %d" % [label, samples])
		if raw.has("scene_fraction_max"):
			var maximum: Variant = _fraction(label + ": scene_fraction_max", raw["scene_fraction_max"])
			if maximum != null:
				shot["scene_fraction_max"] = maximum
		if raw.has("focus_station_m"):
			var station: Variant = _non_negative(label + ": focus_station_m", raw["focus_station_m"])
			if station != null:
				shot["focus_station_m"] = station
		if raw.has("orbit_zoom_notches"):
			var notches: Variant = _integer(label + ": orbit_zoom_notches", raw["orbit_zoom_notches"])
			if notches != null:
				shot["orbit_zoom_notches"] = notches
		if raw.has("orbit_drag_px"):
			var drag: Variant = _read_drag(label, raw["orbit_drag_px"])
			if drag != null:
				shot["orbit_drag_px"] = drag
		if (raw.has("orbit_zoom_notches") or raw.has("orbit_drag_px")) and camera != "orbit":
			_errors.append("%s: orbit_zoom_notches and orbit_drag_px need the orbit camera" % label)
		# T-235 A: the shot waits until every streaming source of the view has settled (ViewSettle), after the waits it has already.
		if raw.has("wait_settled"):
			if raw["wait_settled"] is bool:
				shot["wait_settled"] = raw["wait_settled"]
			else:
				_errors.append("%s: wait_settled must be true or false, got %s" % [label, JSON.stringify(raw["wait_settled"])])
		# T-245: the context-shadow check (criterion 1): a building the driver chooses casts a shadow on the ground of the shot's picture.
		if raw.has("context_shadow"):
			if raw["context_shadow"] is bool:
				shot["context_shadow"] = raw["context_shadow"]
			else:
				_errors.append("%s: context_shadow must be true or false, got %s" % [label, JSON.stringify(raw["context_shadow"])])
		# T-242: the orbit camera over a station of a named design, and a sheet shown on the Sheets page (see CaptureDriver).
		if raw.has("focus_design"):
			_read_focus_design(label, raw, shot)
		if raw.has("panel"):
			if TUTORIAL_PANELS.has(raw["panel"]):
				shot["panel"] = raw["panel"]
			else:
				_errors.append("%s: panel must be one of %s, got %s" % [label, ", ".join(TUTORIAL_PANELS), JSON.stringify(raw["panel"])])
		if raw.has("panel_issue"):
			if raw["panel_issue"] is String and not (raw["panel_issue"] as String).is_empty() and raw.get("panel", "") == "checks":
				shot["panel_issue"] = raw["panel_issue"]
			else:
				_errors.append("%s: panel_issue must be the id of a check, with the panel checks, got %s" % [label, JSON.stringify(raw["panel_issue"])])
		if raw.has("panel_report"):
			if raw["panel_report"] is String and not (raw["panel_report"] as String).is_empty() and raw.get("panel", "") == "checks":
				shot["panel_report"] = raw["panel_report"]
			else:
				_errors.append("%s: panel_report must be the id of a check, with the panel checks, got %s" % [label, JSON.stringify(raw["panel_report"])])
		if raw.has("sheet"):
			if raw["sheet"] is String and not (raw["sheet"] as String).is_empty():
				shot["sheet"] = raw["sheet"]
			else:
				_errors.append("%s: sheet must be the start of a sheet's title, got %s" % [label, JSON.stringify(raw["sheet"])])
		if raw.has("sheet_zoom"):
			_read_sheet_zoom(label, raw, shot)
		if raw.has("sheet_structures"):
			_read_sheet_structures(label, raw, shot)
		if raw.has("settle_frames"):
			var frames: Variant = _integer(label + ": settle_frames", raw["settle_frames"])
			if frames != null:
				if frames < 0:
					_errors.append("%s: settle_frames must not be negative, got %d" % [label, frames])
				else:
					shot["settle_frames"] = frames
		shots.append(shot)


## Reads the T-140 keys `ui`, `preset`, `panel_opacity` (and `dialog` when `allow_dialog`) of `raw` into `target`, and the T-137 B
## key `bottom_tab`, which a perf block takes too. They describe the visible shell, so any of the last four without `"ui": "visible"`
## is an error.
func _read_ui(label: String, raw: Dictionary, target: Dictionary, allow_dialog: bool) -> void:
	if raw.has("ui"):
		if raw["ui"] is String and UI_MODES.has(raw["ui"]):
			target["ui"] = raw["ui"]
		else:
			_errors.append("%s: ui must be one of %s, got %s" % [label, ", ".join(UI_MODES), JSON.stringify(raw["ui"])])
	if raw.has("preset"):
		if raw["preset"] is String and PRESETS.has(raw["preset"]):
			target["preset"] = raw["preset"]
		else:
			_errors.append("%s: preset must be one of %s, got %s" % [label, ", ".join(PRESETS), JSON.stringify(raw["preset"])])
	if raw.has("panel_opacity"):
		var opacity: Variant = _number(label + ": panel_opacity", raw["panel_opacity"])
		if opacity != null:
			if opacity < UiPreset.OPACITY_MIN or opacity > UiPreset.OPACITY_MAX:
				_errors.append(
					"%s: panel_opacity must be within %s..%s, got %s"
					% [label, UiPreset.OPACITY_MIN, UiPreset.OPACITY_MAX, str(raw["panel_opacity"])]
				)
			else:
				target["panel_opacity"] = opacity
	if allow_dialog and raw.has("dialog"):
		if raw["dialog"] is String and DIALOGS.has(raw["dialog"]):
			target["dialog"] = raw["dialog"]
		else:
			_errors.append("%s: dialog must be one of %s, got %s" % [label, ", ".join(DIALOGS), JSON.stringify(raw["dialog"])])
	if allow_dialog and raw.has("dialog_offset_px"):
		var offset: Variant = _read_drag(label, raw["dialog_offset_px"], "dialog_offset_px")
		if offset != null:
			target["dialog_offset_px"] = offset
		if not raw.has("dialog"):
			_errors.append("%s: dialog_offset_px needs a dialog" % label)
	if allow_dialog and raw.has("overlay_text"):
		if raw["overlay_text"] is String and not (raw["overlay_text"] as String).is_empty():
			target["overlay_text"] = raw["overlay_text"]
		else:
			_errors.append("%s: overlay_text must be a non-empty string" % label)
	if raw.has("bottom_tab"):
		if raw["bottom_tab"] is String and BOTTOM_TABS.has(raw["bottom_tab"]):
			target["bottom_tab"] = raw["bottom_tab"]
		else:
			_errors.append("%s: bottom_tab must be one of %s, got %s" % [label, ", ".join(BOTTOM_TABS), JSON.stringify(raw["bottom_tab"])])
	if raw.has("focus"):
		if raw["focus"] is String and FOCUS_REGIONS.has(raw["focus"]):
			target["focus"] = raw["focus"]
		else:
			_errors.append("%s: focus must be one of %s, got %s" % [label, ", ".join(FOCUS_REGIONS), JSON.stringify(raw["focus"])])
	if target.get("ui", DEFAULT_UI) == "hidden":
		for key in ["preset", "colours", "look_menu", "panel_opacity", "dialog", "bottom_tab", "focus", "pointer", "select_source", "hidden_sources", "select_alignment",
				"select_row", "inspector_details", "pick_context"]:
			if raw.has(key):
				_errors.append("%s: %s needs \"ui\": \"visible\"" % [label, key])


## T-142: the Layers panel's keys. `select_source` names a source the driver selects before the shot; `hidden_sources` names the sources
## the driver hides for the shot and shows again after it. A `dialog` of "remove_source" needs `select_source`, the source it asks about.
## The names are looked up in the project by the driver: an unknown name is reported there, naming the source.
## T-143: `select_alignment` is an alignment's index (0 is the first) the driver selects for the Inspector; it excludes `select_source`.
## T-207 D: it may also be an alignment's name (the first alignment with that name, in the order the project lists them), so a
## sample written again (its designs listed by a new id) selects the same design.
## `inspector_details: true` opens the Details of the shown subject before the shot and waits for a source's detail reply.
## T-226: `pick_context` names a context kind; once the context has settled, the driver picks the object of that kind nearest the
## view's centre, as a click on it does, so the Inspector shows its card.
## T-350: `select_row` names a row of the Layers panel's structures, which the driver selects.
func _read_source_keys(label: String, raw: Dictionary, target: Dictionary) -> void:
	if raw.has("select_row"):
		if raw["select_row"] is String and not String(raw["select_row"]).is_empty():
			target["select_row"] = raw["select_row"]
		else:
			_errors.append("%s: select_row must be a row's name" % label)
	if raw.has("select_alignment"):
		var value: Variant = raw["select_alignment"]
		if value is String:
			if (value as String).strip_edges().is_empty():
				_errors.append("%s: select_alignment must be a number or an alignment's name, got \"\"" % label)
			else:
				target["select_alignment"] = value
		else:
			var index: Variant = _integer(label + ": select_alignment", value)
			if index != null:
				if index < 0:
					_errors.append("%s: select_alignment must not be negative, got %s" % [label, JSON.stringify(value)])
				else:
					target["select_alignment"] = index
		if raw.has("select_source"):
			_errors.append("%s: select_alignment and select_source both select; give one" % label)
	if raw.has("inspector_details"):
		if raw["inspector_details"] is bool:
			target["inspector_details"] = raw["inspector_details"]
		else:
			_errors.append("%s: inspector_details must be true or false, got %s" % [label, JSON.stringify(raw["inspector_details"])])
	if raw.has("select_source"):
		if raw["select_source"] is String and not (raw["select_source"] as String).strip_edges().is_empty():
			target["select_source"] = raw["select_source"]
		else:
			_errors.append("%s: select_source must be a non-empty source name, got %s" % [label, JSON.stringify(raw["select_source"])])
	if raw.has("pick_context"):
		if raw["pick_context"] is String and PICK_CONTEXT_KINDS.has(raw["pick_context"]):
			target["pick_context"] = raw["pick_context"]
		else:
			_errors.append("%s: pick_context must be one of %s, got %s" % [label, ", ".join(PICK_CONTEXT_KINDS), JSON.stringify(raw["pick_context"])])
		if raw.has("select_source") or raw.has("select_alignment"):
			_errors.append("%s: pick_context selects a context object; give no select_source or select_alignment with it" % label)
	if raw.has("hidden_sources"):
		var names: Variant = raw["hidden_sources"]
		if names is Array and not (names as Array).is_empty() and _are_source_names(names as Array):
			target["hidden_sources"] = names
		else:
			_errors.append("%s: hidden_sources must be a non-empty list of source names, got %s" % [label, JSON.stringify(names)])
	if String(target.get("dialog", "")) == "remove_source" and not target.has("select_source"):
		_errors.append('%s: dialog "remove_source" needs select_source, the source to remove' % label)


static func _are_source_names(names: Array) -> bool:
	for name: Variant in names:
		if not (name is String) or (name as String).strip_edges().is_empty():
			return false
	return true


## T-141: the `pointer` block of a shot. It names exactly one of `scrub_s` (a time in seconds on the scrub row), `stop_index` (a
## stop's marker) and `profile_fraction` (a share of the Profile plot's width, above 0 and at most 1).
func _read_pointer(label: String, value: Variant, target: Dictionary) -> void:
	if not (value is Dictionary):
		_errors.append("%s: pointer must be an object" % label)
		return
	var block: Dictionary = value
	_reject_unknown_keys(label + ": pointer", block, _POINTER_KEYS)
	var given := 0
	for key: String in _POINTER_KEYS:
		if block.has(key):
			given += 1
	if given != 1:
		_errors.append("%s: pointer names one of %s" % [label, ", ".join(_POINTER_KEYS)])
		return
	if block.has("scrub_s"):
		var seconds: Variant = _non_negative(label + ": pointer scrub_s", block["scrub_s"])
		if seconds != null:
			target["pointer"] = {"scrub_s": seconds}
	elif block.has("stop_index"):
		var index: Variant = _integer(label + ": pointer stop_index", block["stop_index"])
		if index != null:
			if index < 0:
				_errors.append("%s: pointer stop_index must not be negative" % label)
			else:
				target["pointer"] = {"stop_index": index}
	else:
		var fraction: Variant = _fraction(label + ": pointer profile_fraction", block["profile_fraction"])
		if fraction != null:
			if fraction <= 0.0:
				_errors.append("%s: pointer profile_fraction must be above 0" % label)
			else:
				target["pointer"] = {"profile_fraction": fraction}


## T-136 Part C2: the `import_dialog` block of a shot. It needs the visible shell with the `import` dialog, and a step. The
## online step takes no files; the others take the files they import. `settings` (only on the settings and result steps)
## holds `horizontal_crs`, a CRS text, and `clip`, which may only be "none"; `crs_query` (settings step only) is typed into
## the horizontal CRS field; `provider` (online step only) chooses an online source of `import.formats`. The stored block has
## `step`, `files` (an array, which may hold `${NAME}` variables), and the optional `settings`, `crs_query` and `provider`.
func _read_import_dialog(label: String, raw: Dictionary, target: Dictionary) -> void:
	var block: Variant = raw["import_dialog"]
	if not (block is Dictionary):
		_errors.append("%s: import_dialog must be an object" % label)
		return
	var values := block as Dictionary
	_reject_unknown_keys(label + ": import_dialog", values, _IMPORT_DIALOG_KEYS)
	if String(target.get("dialog", "")) != "import" or String(target.get("ui", DEFAULT_UI)) != "visible":
		_errors.append('%s: import_dialog needs "ui": "visible" and "dialog": "import"' % label)
	var step: Variant = values.get("step")
	if not (step is String) or not IMPORT_STEPS.has(step):
		_errors.append("%s: import_dialog step must be one of %s, got %s" % [label, ", ".join(IMPORT_STEPS), JSON.stringify(step)])
		return
	var files: Array = []
	if values.has("files"):
		if values["files"] is Array and not (values["files"] as Array).is_empty():
			for entry: Variant in values["files"]:
				if entry is String and not (entry as String).is_empty():
					files.append(entry)
				else:
					_errors.append("%s: import_dialog files must be non-empty strings" % label)
		else:
			_errors.append("%s: import_dialog files must be a non-empty array of paths" % label)
	if step == "online" and not files.is_empty():
		_errors.append("%s: the online step takes no files" % label)
	if step != "online" and files.is_empty():
		_errors.append("%s: import_dialog step %s needs files" % [label, step])
	var settings := {}
	if values.has("settings"):
		if not (values["settings"] is Dictionary):
			_errors.append("%s: import_dialog settings must be an object" % label)
		else:
			_read_import_settings(label, values["settings"] as Dictionary, settings)
		if step != "settings" and step != "result":
			_errors.append("%s: import_dialog settings need the settings or result step" % label)
	var crs_query: Variant = values.get("crs_query")
	if crs_query != null:
		if not (crs_query is String) or (crs_query as String).is_empty():
			_errors.append("%s: import_dialog crs_query must be a non-empty string" % label)
		elif step != "settings":
			_errors.append("%s: import_dialog crs_query needs the settings step" % label)
	var provider: Variant = values.get("provider")
	if provider != null:
		if not (provider is String) or (provider as String).is_empty():
			_errors.append("%s: import_dialog provider must be a non-empty string" % label)
		elif step != "online":
			_errors.append("%s: import_dialog provider needs the online step" % label)
	target["import_dialog"] = {"step": step, "files": files, "settings": settings, "crs_query": crs_query, "provider": provider}


## The `settings` of an `import_dialog` block: a CRS text, and the clip "none" (the one clip a test shot needs).
func _read_import_settings(label: String, raw: Dictionary, target: Dictionary) -> void:
	_reject_unknown_keys(label + ": import_dialog settings", raw, _IMPORT_SETTINGS_KEYS)
	if raw.has("horizontal_crs"):
		if raw["horizontal_crs"] is String and not (raw["horizontal_crs"] as String).is_empty():
			target["horizontal_crs"] = raw["horizontal_crs"]
		else:
			_errors.append("%s: horizontal_crs must be a non-empty string" % label)
	if raw.has("clip"):
		if raw["clip"] == "none":
			target["clip"] = "none"
		else:
			_errors.append('%s: import_dialog settings clip must be "none", got %s' % [label, JSON.stringify(raw["clip"])])
	_read_insertion_settings(label, raw, target)


# T-246: the placement of an IFC model without a map conversion, typed into the dialog's insertion fields.
## The insertion point `[E, N, H]` and the rotation in degrees of an `import_dialog` block's settings, when it gives them.
func _read_insertion_settings(label: String, raw: Dictionary, target: Dictionary) -> void:
	if raw.has("insertion_point"):
		var point: Variant = raw["insertion_point"]
		if point is Array and (point as Array).size() == 3:
			var values: Array = []
			for index in 3:
				values.append(_number("%s: insertion_point[%d]" % [label, index], point[index]))
			if not values.has(null):
				target["insertion_point"] = values
		else:
			_errors.append("%s: insertion_point must be [E, N, H]" % label)
	if raw.has("insertion_rotation_deg"):
		var rotation: Variant = _number("%s: insertion_rotation_deg" % label, raw["insertion_rotation_deg"])
		if rotation != null:
			target["insertion_rotation_deg"] = rotation


## `[dx, dy]` in pixels as a [Vector2], or null after recording why it is not one.
func _read_drag(label: String, value: Variant, key: String = "orbit_drag_px") -> Variant:
	if not (value is Array) or (value as Array).size() != 2:
		_errors.append("%s: %s must be [dx, dy]" % [label, key])
		return null
	var dx: Variant = _number("%s: %s[0]" % [label, key], value[0])
	var dy: Variant = _number("%s: %s[1]" % [label, key], value[1])
	if dx == null or dy == null:
		return null
	return Vector2(dx, dy)


func _read_perf(raw: Dictionary) -> void:
	_reject_unknown_keys("perf", raw, _PERF_KEYS)
	var block := {"time_s": 0.0, "rate": DEFAULT_PERF_RATE, "ui": DEFAULT_UI, "preset": DEFAULT_PRESET, "baseline": false}
	_read_ui("perf", raw, block, false)
	_read_view_mode("perf", raw, block)
	_read_look("perf", raw, block)
	_read_terrain_opacity("perf", raw, block)
	_read_diagnostics("perf", raw, block)
	if raw.has("baseline"):
		if raw["baseline"] is bool:
			block["baseline"] = raw["baseline"]
		else:
			_errors.append("perf: baseline must be true or false, got %s" % JSON.stringify(raw["baseline"]))
	block["first"] = false
	if raw.has("first"):
		if raw["first"] is bool:
			block["first"] = raw["first"]
		else:
			_errors.append("perf: first must be true or false, got %s" % JSON.stringify(raw["first"]))
	var camera := _read_camera("perf", raw)
	if camera != "":
		block["camera"] = camera
	if raw.has("time_s"):
		var time_s: Variant = _non_negative("perf: time_s", raw["time_s"])
		if time_s != null:
			block["time_s"] = time_s
	if raw.has("rate"):
		var rate: Variant = _number("perf: rate", raw["rate"])
		if rate != null:
			if rate < TimelineState.MIN_RATE or rate > TimelineState.MAX_RATE:
				_errors.append(
					"perf: rate must be within %s..%s, got %s"
					% [TimelineState.MIN_RATE, TimelineState.MAX_RATE, str(raw["rate"])]
				)
			else:
				block["rate"] = rate
	if not raw.has("duration_s"):
		_errors.append("perf: duration_s is required")
	else:
		var duration: Variant = _number("perf: duration_s", raw["duration_s"])
		if duration != null:
			if duration <= 0.0:
				_errors.append("perf: duration_s must be positive, got %s" % str(raw["duration_s"]))
			else:
				block["duration_s"] = duration
	perf = block


## Returns the camera name, or "" after recording why it is unusable.
func _read_camera(label: String, raw: Dictionary) -> String:
	if not raw.has("camera"):
		_errors.append("%s: camera is required (one of %s)" % [label, ", ".join(CAMERAS)])
		return ""
	if not (raw["camera"] is String) or not CAMERAS.has(raw["camera"]):
		_errors.append(
			"%s: unknown camera %s (expected one of %s)" % [label, JSON.stringify(raw["camera"]), ", ".join(CAMERAS)]
		)
		return ""
	return raw["camera"]


## T-174 round 2: the tabs a shot can show on the ribbon (ribbon.gd: Home, Construct and, since T-170 B2, Animate; T-193 Model;
## integration 7 Review; T-188 Junctions).
const RIBBON_TABS: Array[String] = ["home", "construct", "model", "review", "animate", "drawings"]
## The tabs of the Output panel a shot's `output_tab` may name, in the panel's order (T-254).
const OUTPUT_TABS: Array[String] = ["pictures", "video", "offline"]
## T-170 B2: the keys of a shot's `runs` block, and the values of its `compute` step.
const _RUNS_KEYS: Array[String] = ["cancel", "await", "play", "edit", "compute"]
const RUNS_COMPUTE_STEPS: Array[String] = ["in_progress", "done"]
const _ALIGNMENT_DRAG_KEYS: Array[String] = ["presets", "pi_index", "duration_s", "path_m", "normal_s"]
const _DESIGN_START_KEYS: Array[String] = ["presets", "draw_points"]
const _PARALLEL_TRACK_KEYS: Array[String] = ["presets", "side", "spacing_m", "pi_index", "drag_east_m", "distance_m"]
const _LIBRARY_PLACEMENT_KEYS: Array[String] = ["presets", "array_half_length_m", "offset_m", "spacing", "trees", "model"]
const _ASSEMBLY_EDITOR_KEYS: Array[String] = ["presets", "orbit_s"]
## The files `library_placement.model` may name (T-193 Part B): the formats `model.import` reads.
const MODEL_EXTENSIONS: Array[String] = ["gltf", "glb", "obj", "ifc"]
## The keys of a `structures` block (T-195).
const _STRUCTURES_KEYS: Array[String] = ["presets", "family", "range_m", "distance_m", "fallback_offset_m", "terrain_opacity"]
## The keys of a `systems` block (T-198).
const _SYSTEMS_KEYS: Array[String] = ["presets", "catenary_half_length_m", "platform_half_length_m", "cant_mm"]
## The keys of a `level_crossing` block (T-280).
const _LEVEL_CROSSING_KEYS: Array[String] = ["spacing_m", "angle_deg", "road_half_length_m", "line_speed_kmh"]
## The keys of a `packs` block (T-261).
const _PACKS_KEYS: Array[String] = ["pack", "posts_length_m", "post_view_m"]
## The keys of a `cables` block (T-282).
const _CABLES_KEYS: Array[String] = ["design", "station", "view_distance_m", "pitch"]
## The keys of a `point_clouds` block (T-314).
const _POINT_CLOUDS_KEYS: Array[String] = ["station", "section_station", "view_distance_m", "yaw", "pitch"]
## The keys of an `exports` block (T-291).
const _EXPORTS_KEYS: Array[String] = ["station", "length_m", "margin_m"]
## The keys of a `czech_pack` block (T-266).
const _CZECH_PACK_KEYS: Array[String] = ["pack", "section", "override_parameter", "override_value", "cant_pi", "cant_mm"]
## T-274: `radial_menu` pictures the right-click ring in each of `presets`: on the track of the design derived from the first import,
## `station_m` past its start, seen from `distance_m`, its Add ring, on a signal placed there, and on the ground beside it.
func _read_radial_menu(raw: Dictionary) -> void:
	_reject_unknown_keys("radial_menu", raw, ["presets", "station_m", "distance_m"])
	var block := {"presets": PRESETS.duplicate(), "station_m": 1000.0, "distance_m": 45.0}
	if raw.has("presets"):
		block["presets"] = (raw["presets"] as Array).filter(func(preset: Variant) -> bool: return PRESETS.has(preset)) if raw["presets"] is Array else []
		if (block["presets"] as Array).is_empty():
			_errors.append("radial_menu: presets must name %s" % ", ".join(PRESETS))
	for key: String in ["station_m", "distance_m"]:
		if raw.has(key):
			var value: Variant = _number("radial_menu: %s" % key, raw[key])
			if value != null and value > 0.0:
				block[key] = value
			else:
				_errors.append("radial_menu: %s must be a positive number" % key)
	radial_menu = block


## The keys of a `materials` block (T-278).
const _MATERIALS_KEYS: Array[String] = ["pack", "image", "use", "name"]


## The keys of a `signs_signals` block (T-281), of each of its views and of each item of a view.
const _SIGNS_KEYS: Array[String] = ["pack", "library", "views", "playback_item"]
const _SIGNS_VIEW_KEYS: Array[String] = ["name", "station", "spacing_m", "eye", "target", "items"]
const _SIGNS_ITEM_KEYS: Array[String] = ["item", "parameters", "ds", "y", "z", "heading_deg"]
## The keys of a `measure` block (T-202).
const _MEASURE_KEYS: Array[String] = ["presets", "bridge_offset_m", "range_m", "distance_m", "plan_view_size_m"]
## The keys of a `review_topics` block (T-230).
const _REVIEW_TOPICS_KEYS: Array[String] = ["presets", "mast_offset_m", "distance_m"]
## The keys of a `quantities` block (T-214 A).
const _QUANTITIES_KEYS: Array[String] = ["presets", "mast_offset_m", "mast_count", "spacing_m", "distance_m"]
## The keys of an `ifc_export` block (T-227).
const _IFC_EXPORT_KEYS: Array[String] = ["presets", "mast_station_m", "mast_offset_m", "distance_m"]
## The keys of a `structures_authoring` block and of each of its placements (T-257), and of each of its section shots (T-262).
const _STRUCTURES_AUTHORING_KEYS: Array[String] = ["preset", "design_of", "terrain_opacity", "placements", "edit", "section_shots"]
const _STRUCTURE_SECTION_SHOT_KEYS: Array[String] = ["station", "shot"]
const _STRUCTURE_PLACEMENT_KEYS: Array[String] = ["family", "s_from", "s_to", "click_side", "view_station", "view_angle_deg",
	"view_side", "pitch", "distance_m", "shot"]
## The keys of a `sheets` block (T-221 A).
const _SHEETS_KEYS: Array[String] = ["presets", "wait_s", "index"]
## The keys of a `dxf_attach` block (T-283).
const _DXF_ATTACH_KEYS: Array[String] = ["file", "line_at", "range", "wait_s"]
const _JUNCTION_PLACE_KEYS: Array[String] = ["presets", "station_m", "spacing_m", "flag_station_m", "flag_pi", "flag_transition_m"]
## The keys of a `double_track_section` block (T-180).
const _DOUBLE_TRACK_SECTION_KEYS: Array[String] = ["presets", "section", "spacing_m", "cant_pi", "cant_mm", "formation_half_width",
	"transition_m", "boundary_m", "distance_m", "terrain_opacity", "expect_collapsed", "pick_slope"]


## T-170 B2: a shot's `runs` block (Compute runs, driven before the shot) and its `run_picker` ("open" opens the run picker for the
## picture). Both need the visible shell.
func _read_runs(label: String, raw: Dictionary, target: Dictionary) -> void:
	if String(target.get("ui", DEFAULT_UI)) != "visible":
		_errors.append('%s: runs and run_picker need "ui": "visible"' % label)
		return
	if raw.has("run_picker"):
		if raw["run_picker"] is String and raw["run_picker"] == "open":
			target["run_picker"] = "open"
		else:
			_errors.append('%s: run_picker must be "open", got %s' % [label, JSON.stringify(raw["run_picker"])])
	if not raw.has("runs"):
		return
	if not (raw["runs"] is Dictionary):
		_errors.append("%s: runs must be an object" % label)
		return
	var block: Dictionary = raw["runs"]
	_reject_unknown_keys(label + ": runs", block, _RUNS_KEYS)
	for flag: String in ["cancel", "await"]:
		if block.has(flag) and not (block[flag] is bool):
			_errors.append("%s: runs.%s must be true or false, got %s" % [label, flag, JSON.stringify(block[flag])])
	if block.has("edit") and not (block["edit"] is String and not String(block["edit"]).strip_edges().is_empty()):
		_errors.append("%s: runs.edit must be the alignment's new name, got %s" % [label, JSON.stringify(block["edit"])])
	if block.has("play") and not (block["play"] is String and block["play"] == "computed"):
		_errors.append('%s: runs.play must be "computed", got %s' % [label, JSON.stringify(block["play"])])
	if block.has("compute") and not (block["compute"] is String and RUNS_COMPUTE_STEPS.has(block["compute"])):
		_errors.append("%s: runs.compute must be one of %s, got %s" % [label, ", ".join(RUNS_COMPUTE_STEPS), JSON.stringify(block["compute"])])
	target["runs"] = block.duplicate(true)


## T-174 round 2: a shot shows one ribbon tab. It needs the visible shell, since the ribbon is part of it.
func _read_ribbon_tab(label: String, raw: Dictionary, target: Dictionary) -> void:
	var tab: Variant = raw["ribbon_tab"]
	if not (tab is String) or not RIBBON_TABS.has(tab):
		_errors.append("%s: ribbon_tab must be one of %s, got %s" % [label, ", ".join(RIBBON_TABS), JSON.stringify(tab)])
		return
	if String(target.get("ui", DEFAULT_UI)) != "visible":
		_errors.append('%s: ribbon_tab needs "ui": "visible"' % label)
		return
	target["ribbon_tab"] = tab


## T-254: a shot shows the Output panel open on one of its tabs. It needs the visible shell, whose ribbon opens the panel.
func _read_output_tab(label: String, raw: Dictionary, target: Dictionary) -> void:
	var tab: Variant = raw["output_tab"]
	if not (tab is String) or not OUTPUT_TABS.has(tab):
		_errors.append("%s: output_tab must be one of %s, got %s" % [label, ", ".join(OUTPUT_TABS), JSON.stringify(tab)])
		return
	if String(target.get("ui", DEFAULT_UI)) != "visible":
		_errors.append('%s: output_tab needs "ui": "visible"' % label)
		return
	target["output_tab"] = tab


## T-174 round 2: the alignment drag of the capture. The design of the first imported alignment is made, a PI of it is dragged
## through the alignment editor in each preset, and the drag is judged. `path_m` is a list of [time_s, east_m] waypoints, linear
## between them, the first at time 0 and the last no later than `duration_s`: the pointer's east offset from where the press began.
## The mid-drag normal shot is taken at `normal_s`.
func _read_alignment_drag(raw: Dictionary) -> void:
	_reject_unknown_keys("alignment_drag", raw, _ALIGNMENT_DRAG_KEYS)
	var block := {"presets": PRESETS.duplicate(), "pi_index": 1, "duration_s": 3.0, "path_m": [], "normal_s": 1.0}
	if raw.has("presets"):
		if raw["presets"] is Array and not (raw["presets"] as Array).is_empty():
			var presets: Array[String] = []
			for preset: Variant in raw["presets"]:
				if preset is String and PRESETS.has(preset):
					presets.append(preset)
				else:
					_errors.append("alignment_drag: presets must name %s, got %s" % [", ".join(PRESETS), JSON.stringify(preset)])
			block["presets"] = presets
		else:
			_errors.append("alignment_drag: presets must be a non-empty array")
	if raw.has("pi_index"):
		var index: Variant = _integer("alignment_drag: pi_index", raw["pi_index"])
		if index != null:
			if index < 0:
				_errors.append("alignment_drag: pi_index must not be negative, got %s" % str(raw["pi_index"]))
			else:
				block["pi_index"] = index
	if not raw.has("duration_s"):
		_errors.append("alignment_drag: duration_s is required")
	else:
		var duration: Variant = _number("alignment_drag: duration_s", raw["duration_s"])
		if duration != null and duration <= 0.0:
			_errors.append("alignment_drag: duration_s must be positive, got %s" % str(raw["duration_s"]))
		elif duration != null:
			block["duration_s"] = duration
	var path: Array = []
	if not raw.has("path_m") or not (raw["path_m"] is Array) or (raw["path_m"] as Array).size() < 2:
		_errors.append("alignment_drag: path_m must be a list of at least two [time_s, east_m] pairs")
	else:
		var last_time := -1.0
		for pair: Variant in raw["path_m"]:
			if not (pair is Array) or (pair as Array).size() != 2:
				_errors.append("alignment_drag: each path_m entry must be [time_s, east_m], got %s" % JSON.stringify(pair))
				continue
			var time: Variant = _non_negative("alignment_drag: path_m time_s", (pair as Array)[0])
			var east: Variant = _number("alignment_drag: path_m east_m", (pair as Array)[1])
			if time == null or east == null:
				continue
			if path.is_empty() and time != 0.0:
				_errors.append("alignment_drag: path_m must start at time 0")
			if time < last_time:
				_errors.append("alignment_drag: path_m times must not decrease")
			last_time = time
			path.append([time, east])
		if last_time > float(block["duration_s"]):
			_errors.append("alignment_drag: path_m runs past duration_s")
	block["path_m"] = path
	if raw.has("normal_s"):
		var normal: Variant = _number("alignment_drag: normal_s", raw["normal_s"])
		if normal != null and (normal <= 0.0 or normal >= float(block["duration_s"])):
			_errors.append("alignment_drag: normal_s must lie strictly between 0 and duration_s")
		elif normal != null:
			block["normal_s"] = normal
	alignment_drag = block


## T-261: `{pack, posts_length_m, post_view_m}`. The pack (a folder, relative to the repository) is chosen in Import pack… and its
## summary shot, then imported with its rule packs active; a posts rule runs over `posts_length_m` of a design derived from the first
## import, and a kilometre and a hectometre post are shot from `post_view_m`, their sign materials on the boards.
func _read_packs(raw: Dictionary) -> void:
	_reject_unknown_keys("packs", raw, _PACKS_KEYS)
	var block := {"pack": "", "posts_length_m": 1200.0, "post_view_m": 6.0}
	if raw.get("pack") is String and not String(raw["pack"]).is_empty():
		block["pack"] = String(raw["pack"])
	else:
		_errors.append("packs: pack must name the pack's folder")
	for key: String in ["posts_length_m", "post_view_m"]:
		if raw.has(key):
			var value: Variant = _number("packs: " + key, raw[key])
			if value != null and value <= 0.0:
				_errors.append("packs: %s must be positive, got %s" % [key, str(raw[key])])
			elif value != null:
				block[key] = value
	packs = block


## T-279: `{section, start_m, length_m, distance_m, pitch, look, types: [{shot, overrides}]}`: the longest import's design gets one region of
## `section` for each of `types`, `length_m` long from `start_m`, with the type's parameter overrides, and a close picture of each; a last
## picture, `track_detail_along`, looks along the track from the first.
func _read_track_detail(raw: Dictionary) -> void:
	_reject_unknown_keys("track_detail", raw, ["section", "start_m", "length_m", "distance_m", "pitch", "look", "types"])
	var block := {"section": "", "start_m": 0.0, "length_m": 40.0, "distance_m": 4.0, "pitch": 0.6, "look": ViewState.ENGINEERING, "types": []}
	if raw.get("section") is String and not String(raw["section"]).is_empty():
		block["section"] = String(raw["section"])
	else:
		_errors.append("track_detail: section must be named")
	for key: String in ["start_m", "length_m", "distance_m", "pitch"]:
		if raw.has(key):
			var value: Variant = _number("track_detail: " + key, raw[key])
			if value != null and value <= 0.0:
				_errors.append("track_detail: %s must be positive, got %s" % [key, str(raw[key])])
			elif value != null:
				block[key] = value
	if raw.has("look"):
		if raw["look"] is String and ViewState.LOOKS.has(StringName(raw["look"])):
			block["look"] = raw["look"]
		else:
			_errors.append("track_detail: look must be one of %s, got %s" % [", ".join(ViewState.LOOKS), JSON.stringify(raw["look"])])
	for entry: Variant in raw.get("types", []) if raw.get("types") is Array else []:
		if entry is Dictionary and entry.get("shot") is String and entry.get("overrides") is Dictionary:
			(block["types"] as Array).append(entry)
		else:
			_errors.append("track_detail: each type must have a shot and its overrides")
	if (block["types"] as Array).is_empty():
		_errors.append("track_detail: types must be a non-empty array")
	track_detail = block


## T-278: `{pack, image, name, use}`. The bundled pack `pack` (its folder's name) is imported, and each entry of `use` puts the pack's
## material of that name in place of a surface's; `image`, a file of the pack, is shown in the import dialog. `name` starts the pictures'
## names.
func _read_materials(raw: Dictionary) -> void:
	_reject_unknown_keys("materials", raw, _MATERIALS_KEYS)
	var block := {"pack": "", "image": "", "name": "materials_1280", "use": {}}
	for key: String in ["pack", "image", "name"]:
		if raw.get(key) is String and not String(raw[key]).is_empty():
			block[key] = String(raw[key])
		elif raw.has(key) or key != "name":
			_errors.append("materials: %s must be named" % key)
	if raw.get("use") is Dictionary and not (raw["use"] as Dictionary).is_empty():
		block["use"] = raw["use"]
	else:
		_errors.append("materials: use must map a surface's name to a material's")
	materials = block


## T-281: `{pack, library, views, playback_item}`. The bundled pack `pack` is imported; `library` lists `[shot name, group, search]` for
## pictures of the library panel. Each view `{name, station, spacing_m, eye, target, items}` places its items on the first track at
## `station` metres past its start and looks from `eye` to `target`, both `[ds, y, z]` from there: along the track, left of it and above
## the rail. An item `{item, parameters, ds, y, z, heading_deg}` without a `y` stands `spacing_m` right of the one before it, the row in the
## middle of the target. `playback_item` is the main signal placed behind and ahead of the train for the picture of a run.
func _read_signs_signals(raw: Dictionary) -> void:
	_reject_unknown_keys("signs_signals", raw, _SIGNS_KEYS)
	for key: String in ["pack", "playback_item"]:
		if not raw.get(key) is String or String(raw[key]).is_empty():
			_errors.append("signs_signals: %s must be named" % key)
	var views: Array = []
	for view: Variant in raw.get("views", []):
		if not view is Dictionary or not (view as Dictionary).get("items") is Array or String((view as Dictionary).get("name", "")).is_empty():
			_errors.append("signs_signals: a view needs a name and its items")
			continue
		_reject_unknown_keys("signs_signals: views", view as Dictionary, _SIGNS_VIEW_KEYS)
		for entry: Variant in view["items"]:
			if not entry is Dictionary or String((entry as Dictionary).get("item", "")).is_empty():
				_errors.append("signs_signals: an item of view %s must be named" % view["name"])
			else:
				_reject_unknown_keys("signs_signals: items", entry as Dictionary, _SIGNS_ITEM_KEYS)
		for key: String in ["eye", "target"]:
			if not view.get(key) is Array or (view[key] as Array).size() != 3:
				_errors.append("signs_signals: %s of view %s must be [ds, y, z]" % [key, view["name"]])
		views.append(view)
	signs_signals = {"pack": String(raw.get("pack", "")), "library": raw.get("library", []), "views": views,
		"playback_item": String(raw.get("playback_item", ""))}


## T-266: `{pack, section, override_parameter, override_value, cant_pi, cant_mm}`. The bundled pack `pack` (its folder's name) is
## chosen from Import pack…'s Bundled menu and imported with its rule pack active; the section `section` is assigned to the first
## design with its `override_parameter` overridden by `override_value`, and its overrides are shot with their sources; the curve at
## PI `cant_pi` is given `cant_mm` of cant, above the pack's limit, and the issue is shot with its rule and source; then Pack details….
## T-282: `{design, station, view_distance_m, pitch}`: the design by name and the station the cables start at.
func _read_exports(raw: Dictionary) -> void:
	var block := {"station": 0.0, "length_m": 500.0, "margin_m": 50.0}
	_reject_unknown_keys("exports", raw, _EXPORTS_KEYS)
	for key: String in _EXPORTS_KEYS:
		if raw.has(key):
			var value: Variant = _number("exports: " + key, raw[key])
			if value != null:
				block[key] = value
	exports = block


func _read_cables(raw: Dictionary) -> void:
	var block := {"design": "", "station": 0.0, "view_distance_m": 90.0, "pitch": 0.5}
	_reject_unknown_keys("cables", raw, _CABLES_KEYS)
	if raw.get("design") is String:
		block["design"] = raw["design"]
	for key: String in ["station", "view_distance_m", "pitch"]:
		if raw.has(key):
			var value: Variant = _number("cables: " + key, raw[key])
			if value != null:
				block[key] = value
	cables = block


## T-319: `{station, yaw, pitch}`: where the mesh is looked at.
func _read_reality_meshes(raw: Dictionary) -> void:
	var block := {"station": 0.0, "yaw": 0.6, "pitch": 0.4}
	_reject_unknown_keys("reality_meshes", raw, PackedStringArray(block.keys()))
	for key: String in block.keys():
		if raw.has(key):
			var value: Variant = _number("reality_meshes: " + key, raw[key])
			if value != null:
				block[key] = value
	reality_meshes = block


## T-314: `{station, section_station, view_distance_m, yaw, pitch}`: where the scan is looked at and where the section cuts it.
func _read_point_clouds(raw: Dictionary) -> void:
	var block := {"station": 0.0, "section_station": 0.0, "view_distance_m": 40.0, "yaw": 0.6, "pitch": 0.4}
	_reject_unknown_keys("point_clouds", raw, _POINT_CLOUDS_KEYS)
	for key: String in _POINT_CLOUDS_KEYS:
		if raw.has(key):
			var value: Variant = _number("point_clouds: " + key, raw[key])
			if value != null:
				block[key] = value
	point_clouds = block


func _read_czech_pack(raw: Dictionary) -> void:
	_reject_unknown_keys("czech_pack", raw, _CZECH_PACK_KEYS)
	var block := {"pack": "", "section": "", "override_parameter": "fill_slope", "override_value": "1:1.75", "cant_pi": 1, "cant_mm": 170.0}
	for key: String in ["pack", "section"]:
		if raw.get(key) is String and not String(raw[key]).is_empty():
			block[key] = String(raw[key])
		else:
			_errors.append("czech_pack: %s must be named" % key)
	for key: String in ["override_parameter", "override_value"]:
		if raw.has(key):
			if raw[key] is String and not String(raw[key]).is_empty():
				block[key] = String(raw[key])
			else:
				_errors.append("czech_pack: %s must be a text" % key)
	for key: String in ["cant_pi", "cant_mm"]:
		if raw.has(key):
			var value: Variant = _number("czech_pack: " + key, raw[key])
			if value != null and value <= 0.0:
				_errors.append("czech_pack: %s must be positive, got %s" % [key, str(raw[key])])
			elif value != null:
				block[key] = int(value) if key == "cant_pi" else value
	czech_pack = block


## T-286: `{scenes, library_shot, library_group}`. A scene is `{name, at, platform, items, eye, look}`: `at` is `straight` (the middle of
## the design's longest straight, moved by `along`) or `end` (its last station); `platform` is `{from, to, width, height, furniture}` along
## the track from there; an item is `[ref, along, left, up, turn in degrees, parameters]`; `eye` and `look` are `[along, left, up]`, metres.
## `library_shot` names the picture of the Library panel with `library_group` chosen.
func _read_equipment(raw: Dictionary) -> void:
	_reject_unknown_keys("equipment", raw, ["scenes", "library_shot", "library_group"])
	var block := {"scenes": [], "library_shot": String(raw.get("library_shot", "")), "library_group": String(raw.get("library_group", ""))}
	for scene: Variant in raw.get("scenes", []):
		if not (scene is Dictionary):
			_errors.append("equipment: a scene must be an object")
			continue
		_reject_unknown_keys("equipment scene", scene, ["name", "at", "along", "platform", "items", "eye", "look"])
		if String(scene.get("name", "")).is_empty() or not ["straight", "end"].has(String(scene.get("at", ""))):
			_errors.append("equipment: a scene needs a name, and an 'at' that is straight or end")
		for key: String in ["eye", "look"]:
			if not (scene.get(key) is Array) or (scene[key] as Array).size() != 3:
				_errors.append("equipment: %s must be [along, left, up]" % key)
		(block["scenes"] as Array).append(scene)
	if (block["scenes"] as Array).is_empty():
		_errors.append("equipment: scenes must not be empty")
	equipment = block


## T-198: `{presets, catenary_half_length_m, platform_half_length_m, cant_mm}`. A catenary picked with two clicks either side of the
## sharpest curve (its dialog, its ghost, the committed masts and wires), a platform on that curve with the given cant (drawn swept), the
## Inspector of a mast with a pack lacking the stagger active (its flag), and the ribbon's Systems group in each preset.
func _read_systems(raw: Dictionary) -> void:
	_reject_unknown_keys("systems", raw, _SYSTEMS_KEYS)
	var block := {"presets": PRESETS.duplicate(), "catenary_half_length_m": 250.0, "platform_half_length_m": 100.0, "cant_mm": 100.0}
	if raw.has("presets"):
		var presets: Array[String] = []
		if raw["presets"] is Array and not (raw["presets"] as Array).is_empty():
			for preset: Variant in raw["presets"]:
				if preset is String and PRESETS.has(preset):
					presets.append(preset)
				else:
					_errors.append("systems: presets must name %s, got %s" % [", ".join(PRESETS), JSON.stringify(preset)])
		else:
			_errors.append("systems: presets must be a non-empty array")
		block["presets"] = presets
	for key: String in ["catenary_half_length_m", "platform_half_length_m"]:
		if raw.has(key):
			var value: Variant = _number("systems: " + key, raw[key])
			if value != null and value <= 0.0:
				_errors.append("systems: %s must be positive, got %s" % [key, str(raw[key])])
			elif value != null:
				block[key] = value
	if raw.has("cant_mm"):
		var cant: Variant = _number("systems: cant_mm", raw["cant_mm"])
		if cant != null and cant < 0.0:
			_errors.append("systems: cant_mm must not be negative, got %s" % str(raw["cant_mm"]))
		elif cant != null:
			block["cant_mm"] = cant
	systems = block


## T-193: the library and placement pictures. On the derived design's sharpest curve, in the first preset: the library panel, the
## Place tool's ghost, the Array tool's ghost over `array_half_length_m` either side of the curve at `offset_m` with `spacing` (a
## constant or a table, as the readout card takes it), the placed masts, the masts after a PI drag, the gizmo of a selected mast and,
## when `trees` is above 0, that many scattered trees with the frame times shown and hidden. With `model`, a repository-relative model
## file (a synthetic one, from `tools/make_model_fixtures.py`), the Import model dialog: refused without a licence, then imported and
## placed (T-193 Part B). In every other preset, the library panel.
func _read_library_placement(raw: Dictionary) -> void:
	_reject_unknown_keys("library_placement", raw, _LIBRARY_PLACEMENT_KEYS)
	var block := {"presets": PRESETS.duplicate(), "array_half_length_m": 300.0, "offset_m": 3.5, "spacing": "60", "trees": 0, "model": ""}
	if raw.has("presets"):
		var presets: Array[String] = []
		if raw["presets"] is Array and not (raw["presets"] as Array).is_empty():
			for preset: Variant in raw["presets"]:
				if preset is String and PRESETS.has(preset):
					presets.append(preset)
				else:
					_errors.append("library_placement: presets must name %s, got %s" % [", ".join(PRESETS), JSON.stringify(preset)])
		else:
			_errors.append("library_placement: presets must be a non-empty array")
		block["presets"] = presets
	for key: String in ["array_half_length_m", "offset_m"]:
		if raw.has(key):
			var value: Variant = _number("library_placement: " + key, raw[key])
			if value != null and value <= 0.0:
				_errors.append("library_placement: %s must be positive, got %s" % [key, str(raw[key])])
			elif value != null:
				block[key] = value
	if raw.has("spacing"):
		if raw["spacing"] is String and (raw["spacing"] as String).strip_edges() != "":
			block["spacing"] = raw["spacing"]
		else:
			_errors.append("library_placement: spacing must be a text such as \"60\" or \"0: 40; 1000: 60\"")
	if raw.has("trees"):
		var trees: Variant = _integer("library_placement: trees", raw["trees"])
		if trees != null and trees < 0:
			_errors.append("library_placement: trees must not be negative, got %s" % str(raw["trees"]))
		elif trees != null:
			block["trees"] = trees
	if raw.has("model"):
		var model: Variant = raw["model"]
		if model is String and is_repository_model(model):
			block["model"] = model
		else:
			_errors.append("library_placement: model must be a repository-relative .gltf, .glb, .obj or .ifc file, got %s" % JSON.stringify(model))
	library_placement = block


## T-194: the assembly editor in each of `presets` (default both): the library's New assembly… and Edit assembly…, the editor with
## the starter built by drops (a drag's candidate highlighted, the chosen part and its grid), a refusal at its line in the Text tab,
## and the frame times while the preview orbits for `orbit_s` seconds (default 2).
func _read_assembly_editor(raw: Dictionary) -> void:
	_reject_unknown_keys("assembly_editor", raw, _ASSEMBLY_EDITOR_KEYS)
	var block := {"presets": PRESETS.duplicate(), "orbit_s": 2.0}
	if raw.has("presets"):
		var presets: Array[String] = []
		if raw["presets"] is Array and not (raw["presets"] as Array).is_empty():
			for preset: Variant in raw["presets"]:
				if preset is String and PRESETS.has(preset):
					presets.append(preset)
				else:
					_errors.append("assembly_editor: presets must name %s, got %s" % [", ".join(PRESETS), JSON.stringify(preset)])
		else:
			_errors.append("assembly_editor: presets must be a non-empty array")
		block["presets"] = presets
	if raw.has("orbit_s"):
		var value: Variant = _number("assembly_editor: orbit_s", raw["orbit_s"])
		if value != null and value <= 0.0:
			_errors.append("assembly_editor: orbit_s must be positive, got %s" % str(raw["orbit_s"]))
		elif value != null:
			block["orbit_s"] = value
	assembly_editor = block


## Whether `path` names a model file inside the repository: relative, without `..`, a drive or a scheme, of a format the import reads.
static func is_repository_model(path: String) -> bool:
	if path.strip_edges() != path or path.is_empty() or path.is_absolute_path() or path.contains(":") or path.contains("\\"):
		return false
	if path.split("/").has(".."):
		return false
	return MODEL_EXTENSIONS.has(path.get_extension().to_lower())


## T-280: the level crossing pictures. A track is derived from the first import and a parallel one laid `spacing_m` to its left; a road
## `road_half_length_m` long either way crosses both at `angle_deg` on the straightest stretch, and the tracks get `line_speed_kmh`.
func _read_level_crossing(raw: Dictionary) -> void:
	_reject_unknown_keys("level_crossing", raw, _LEVEL_CROSSING_KEYS)
	var block := {"spacing_m": 4.5, "angle_deg": 60.0, "road_half_length_m": 300.0, "line_speed_kmh": 80.0}
	for key: String in block.keys():
		if not raw.has(key):
			continue
		var value: Variant = _number("level_crossing: " + key, raw[key])
		if value != null and value <= 0.0:
			_errors.append("level_crossing: %s must be positive, got %s" % [key, str(raw[key])])
		elif value != null:
			block[key] = value
	level_crossing = block


## T-188: the junction pictures, in each preset, on a design derived from the first import with a parallel track `spacing_m` to its
## left: the Track and junctions tab, the turnout tool's ghost and card at `station_m`, the placed turnout selected with its Inspector section,
## the crossover tool's ghost to the parallel track, the plan view's symbols and labels, and a turnout at `flag_station_m` flagged by
## lengthening the transition into PI `flag_pi`'s curve to `flag_transition_m` (its marker, the Layers warning, the Inspector's reason
## and the topology dialog). Every change is undone after the preset's pictures.
func _read_junction_place(raw: Dictionary) -> void:
	_reject_unknown_keys("junction_place", raw, _JUNCTION_PLACE_KEYS)
	var block := {"presets": PRESETS.duplicate(), "station_m": 2500.0, "spacing_m": 4.0, "flag_station_m": 3400.0, "flag_pi": 4,
		"flag_transition_m": 150.0}
	if raw.has("presets"):
		var presets: Array[String] = []
		if raw["presets"] is Array and not (raw["presets"] as Array).is_empty():
			for preset: Variant in raw["presets"]:
				if preset is String and PRESETS.has(preset):
					presets.append(preset)
				else:
					_errors.append("junction_place: presets must name %s, got %s" % [", ".join(PRESETS), JSON.stringify(preset)])
		else:
			_errors.append("junction_place: presets must be a non-empty array")
		block["presets"] = presets
	for key: String in ["station_m", "spacing_m", "flag_station_m", "flag_transition_m"]:
		if raw.has(key):
			var value: Variant = _number("junction_place: " + key, raw[key])
			if value != null and value <= 0.0:
				_errors.append("junction_place: %s must be positive, got %s" % [key, str(raw[key])])
			elif value != null:
				block[key] = value
	if raw.has("flag_pi"):
		var index: Variant = _integer("junction_place: flag_pi", raw["flag_pi"])
		if index != null and index < 1:
			_errors.append("junction_place: flag_pi must be an inner PI (1 or more), got %s" % str(raw["flag_pi"]))
		elif index != null:
			block["flag_pi"] = index
	junction_place = block


## T-202: `measure` places a bridge of `range_m` at `bridge_offset_m` past the start of the design derived from the first import,
## then pictures, in each preset, the measure tool from the Review tab: in the 3D view (from `distance_m`), a distance whose first
## point snapped to the track's axis and whose ghost snaps to the bridge's start, with the running value; in the plan view
## (`plan_view_size_m` high), the results panel after a distance, an offset and a path, with an area's ghost. The bridge is undone
## at the end.
func _read_measure(raw: Dictionary) -> void:
	_reject_unknown_keys("measure", raw, _MEASURE_KEYS)
	var block := {"presets": PRESETS.duplicate(), "bridge_offset_m": 1000.0, "range_m": 300.0, "distance_m": 220.0,
		"plan_view_size_m": 200.0}
	if raw.has("presets"):
		var presets: Array[String] = []
		if raw["presets"] is Array and not (raw["presets"] as Array).is_empty():
			for preset: Variant in raw["presets"]:
				if preset is String and PRESETS.has(preset):
					presets.append(preset)
				else:
					_errors.append("measure: presets must name %s, got %s" % [", ".join(PRESETS), JSON.stringify(preset)])
		else:
			_errors.append("measure: presets must be a non-empty array")
		block["presets"] = presets
	for key in ["bridge_offset_m", "range_m", "distance_m", "plan_view_size_m"]:
		if raw.has(key):
			var value: Variant = _number("measure: %s" % key, raw[key])
			if value != null and value <= 0.0:
				_errors.append("measure: %s must be positive, got %s" % [key, str(raw[key])])
			elif value != null:
				block[key] = value
	measure = block


const _PLACE_LABELS_KEYS: Array[String] = ["offset_m", "distance_m", "pitch", "categories"]


## T-328: `navigation` pictures the map and the figures with the run at `time_s`, `width_m` metres across the map, and the view at the station
## `station_m`; `vr` pictures the panel in VR instead of the desktop.
func _read_navigation(raw: Dictionary) -> void:
	var block := {"time_s": 900.0, "station_m": 16000.0, "width_m": 1500.0, "vr": false}
	_reject_unknown_keys("navigation", raw, ["time_s", "station_m", "width_m", "vr"] as Array[String])
	for key in ["time_s", "station_m", "width_m"]:
		if raw.has(key):
			var value: Variant = _number("navigation: %s" % key, raw[key])
			if value != null and value > 0.0:
				block[key] = value
			else:
				_errors.append("navigation: %s must be a positive number" % key)
	if raw.get("vr", false) is bool:
		block["vr"] = raw.get("vr", false)
	else:
		_errors.append("navigation: vr must be true or false")
	navigation = block


## T-275: `place_labels` pictures the names in the 3D view around the station `offset_m` past the design's start, from `distance_m` at
## `pitch` (radians); `categories` are the label categories the first pictures must show.
func _read_place_labels(raw: Dictionary) -> void:
	var block := {"offset_m": 1500.0, "distance_m": 520.0, "pitch": 0.5, "categories": []}
	_reject_unknown_keys("place_labels", raw, _PLACE_LABELS_KEYS)
	for key in ["offset_m", "distance_m", "pitch"]:
		if raw.has(key):
			var value: Variant = _number("place_labels: %s" % key, raw[key])
			if value != null and value > 0.0:
				block[key] = value
			else:
				_errors.append("place_labels: %s must be a positive number" % key)
	if raw.get("categories", []) is Array:
		block["categories"] = raw.get("categories", [])
	else:
		_errors.append("place_labels: categories must be an array")
	place_labels = block


## T-289: `library_docks` pictures the library's group `group` with the bundled pack `pack` by its Czech titles, then the issues found
## with the least radius `radius_min_m`, the date for rules and the Offline tab.
func _read_library_docks(raw: Dictionary) -> void:
	_reject_unknown_keys("library_docks", raw, ["pack", "group", "radius_min_m"])
	library_docks = {"pack": String(raw.get("pack", "cz_rail")), "group": String(raw.get("group", "")), "radius_min_m": 5000.0}
	if raw.has("radius_min_m"):
		var value: Variant = _number("library_docks: radius_min_m", raw["radius_min_m"])
		if value != null and value > 0.0:
			library_docks["radius_min_m"] = value
		else:
			_errors.append("library_docks: radius_min_m must be a positive number")


## T-295: `run_plans` takes a run each way on the two designs `tracks`, which stop at a platform between the stations `stop_from` and
## `stop_to`, and pictures the plan made of them from `view_distance_m` at `pitch` and `yaw` (radians), in the look `preset`.
func _read_run_plans(raw: Dictionary) -> void:
	var block := {"tracks": [], "stop_from": 0.0, "stop_to": 0.0, "view_distance_m": 60.0, "pitch": 0.4, "yaw": 0.0, "preset": "engineering"}
	var keys: Array[String] = []
	keys.assign(block.keys())
	_reject_unknown_keys("run_plans", raw, keys)
	for key: String in ["stop_from", "stop_to", "view_distance_m", "pitch", "yaw"]:
		if raw.has(key):
			var value: Variant = _number("run_plans: %s" % key, raw[key])
			if value != null:
				block[key] = value
	block["preset"] = raw.get("preset", block["preset"])
	if raw.get("tracks") is Array and (raw["tracks"] as Array).size() == 2:
		block["tracks"] = raw["tracks"]
	else:
		_errors.append("run_plans: tracks must name two designs")
	run_plans = block


## T-321: `section_tables` names the section, the parameter that changes, what is typed in the search and as the new value, and the station.
func _read_section_tables(raw: Dictionary) -> void:
	var keys: Array[String] = ["section", "parameter", "search", "to", "preset", "station", "stay_m", "curve_radius_m"]
	_reject_unknown_keys("section_tables", raw, keys)
	for key: String in keys:
		if key in ["station", "stay_m", "curve_radius_m"]:
			if not raw.get(key) is float:
				_errors.append("section_tables: %s must be a number" % key)
		elif not raw.get(key) is String:
			_errors.append("section_tables: %s must be a text" % key)
	section_tables = raw


## T-311: `timetable` names a made-up timetable, its line, the note of one trip, the line's stops and the look (`preset`, optional).
func _read_timetable(raw: Dictionary) -> void:
	var keys: Array[String] = ["name", "line", "note", "stops", "preset"]
	_reject_unknown_keys("timetable", raw, keys)
	for key: String in ["name", "line", "note"]:
		if not raw.get(key) is String:
			_errors.append("timetable: %s must be a text" % key)
	if not raw.get("stops") is Array or (raw["stops"] as Array).size() < 2:
		_errors.append("timetable: stops must name two stops or more")
	timetable = raw


## T-323: `tour` names the steps to picture, `{name, lesson, step}` each, in the order of the lessons; `start` pictures the Start card.
func _read_tour(raw: Dictionary) -> void:
	_reject_unknown_keys("tour", raw, ["start", "preset", "pictures"] as Array[String])
	if not raw.get("pictures") is Array:
		_errors.append("tour: pictures must be a list")
		return
	for picture: Variant in raw["pictures"]:
		if not picture is Dictionary or not (picture as Dictionary).has_all(["name", "lesson", "step"]):
			_errors.append("tour: a picture needs a name, a lesson and a step")
	tour = raw


## T-313: `vr_first_use` pictures VR through the scripted headset: the cab at the run's `time_s`, the walk and the table at `station_m`. With
## `tour` true (T-325) a scripted user takes the tour from there instead.
func _read_vr_first_use(raw: Dictionary) -> void:
	_reject_unknown_keys("vr_first_use", raw, ["time_s", "station_m", "tour", "table"] as Array[String])
	vr_first_use["table"] = PackedStringArray(raw.get("table", []) as Array)
	vr_first_use["tour"] = raw.get("tour", false) == true
	for key: String in ["time_s", "station_m"]:
		var value: Variant = _number("vr_first_use: %s" % key, raw.get(key))
		vr_first_use[key] = value if value != null else 0.0


## The keys of an `output` block (T-235 A) and of its stills, panoramas and colour cube.
const _OUTPUT_KEYS: Array[String] = ["stills", "panoramas", "edge_pair", "colour_cube", "videos", "panels_disjoint"]
const _OUTPUT_STILL_KEYS: Array[String] = ["name", "width", "height", "supersample", "look", "max_render_s", "may_refuse"]
const _OUTPUT_PANORAMA_KEYS: Array[String] = ["name", "width", "look"]
const _COLOUR_CUBE_KEYS: Array[String] = ["width", "tolerance", "seam_max"]
## T-235 B: the keys of the output block's videos.
const _OUTPUT_VIDEO_KEYS: Array[String] = ["name", "kind", "duration_s", "fps", "width", "height", "look", "min_frames_per_s", "t_from_s",
		"min_clearance_m"]


## T-235 A: `output` makes real-time outputs from the view the last shot left, through the Output mode's [RealtimeStill] and [Panorama360]:
## `stills` (`name`, `width`, `height`, `supersample` 1 or 2, `look`, `max_render_s` the most seconds from settling to the file, and
## `may_refuse` when a refusal with `output.still_too_large` is an outcome to report rather than an error), `panoramas` (`name`, `width`,
## `look`), `edge_pair` (the names of a plain and a supersampled still of one size, whose edge energy along the scenario's mast is compared:
## the supersampled one must have less; the mast is moved onto the camera's line of sight first) and `colour_cube` (a panorama of six coloured quads round the camera, checked at 26 directions
## within `tolerance`, and of a smooth sky, whose step between neighbouring pixels across a face border may pass the largest step inside a
## face by at most `seam_max`).
func _read_output(raw: Dictionary) -> void:
	_reject_unknown_keys("output", raw, _OUTPUT_KEYS)
	var block := {"stills": [], "panoramas": [], "edge_pair": [], "colour_cube": {}}
	var names := {}
	for key: String in ["stills", "panoramas"]:
		if not raw.has(key):
			continue
		if not (raw[key] is Array):
			_errors.append("output: %s must be an array" % key)
			continue
		for value: Variant in raw[key]:
			if not (value is Dictionary):
				_errors.append("output: each of %s must be an object" % key)
				continue
			var entry: Dictionary = value
			_reject_unknown_keys("output %s" % key, entry, _OUTPUT_STILL_KEYS if key == "stills" else _OUTPUT_PANORAMA_KEYS)
			var entry_name := String(entry.get("name", ""))
			if entry_name.is_empty() or names.has(entry_name):
				_errors.append("output: each of %s needs a name of its own, got %s" % [key, JSON.stringify(entry.get("name"))])
				continue
			names[entry_name] = true
			var required: Array = ["width", "height"] if key == "stills" else ["width"]
			var good := true
			for field: Variant in required:
				var number: Variant = _integer("output %s: %s" % [entry_name, field], entry.get(field))
				good = good and number != null and number > 0
			if entry.has("look") and not (entry["look"] is String and ["presentation", "engineering"].has(entry["look"])):
				_errors.append("output %s: look must be presentation or engineering" % entry_name)
				good = false
			if entry.has("supersample") and not (entry["supersample"] is float and [1, 2].has(int(entry["supersample"]))):
				_errors.append("output %s: supersample must be 1 or 2" % entry_name)
				good = false
			if good:
				(block[key] as Array).append(entry.duplicate())
	if raw.has("edge_pair"):
		var pair: Variant = raw["edge_pair"]
		if pair is Array and (pair as Array).size() == 2 and names.has(String(pair[0])) and names.has(String(pair[1])):
			block["edge_pair"] = [String(pair[0]), String(pair[1])]
		else:
			_errors.append("output: edge_pair must name two of its stills")
		if not mast:
			_errors.append("output: edge_pair needs the scenario's mast")
	if raw.has("colour_cube"):
		if raw["colour_cube"] is Dictionary:
			_reject_unknown_keys("output colour_cube", raw["colour_cube"], _COLOUR_CUBE_KEYS)
			var cube := {"width": 1024, "tolerance": 0.1, "seam_max": 2.0 / 255.0}
			cube.merge(raw["colour_cube"], true)
			block["colour_cube"] = cube
		else:
			_errors.append("output: colour_cube must be an object")
	_read_output_videos(raw, block, names)
	output = block


## T-235 B: `videos`, each a camera path made for the capture and written as a PNG sequence by the Output mode's [VideoWriter]: `name`,
## `kind` (`along_track`, on the first alignment from the train's place, or `follow_run`, in the cab of the run being played),
## `duration_s`, `fps`, `width`, `height`, `look`, and `min_frames_per_s`, the slowest rate the frames may be written at (scaled by
## `COYPU_TIMING_SCALE`). A `follow_run` video may name `t_from_s`, the run's time its clip starts at (else the time being played), and
## `min_clearance_m`, the least height of the camera above the shown terrain at the clip's first and last frames (T-250, F219).
## `panels_disjoint` opens the Measure panel and the Output mode together and checks that they do not overlap.
func _read_output_videos(raw: Dictionary, block: Dictionary, names: Dictionary) -> void:
	block["videos"] = []
	block["panels_disjoint"] = bool(raw.get("panels_disjoint", false))
	if not raw.has("videos"):
		return
	if not (raw["videos"] is Array):
		_errors.append("output: videos must be an array")
		return
	for value: Variant in raw["videos"]:
		if not (value is Dictionary):
			_errors.append("output: each of videos must be an object")
			continue
		var entry: Dictionary = value
		_reject_unknown_keys("output videos", entry, _OUTPUT_VIDEO_KEYS)
		var entry_name := String(entry.get("name", ""))
		if entry_name.is_empty() or names.has(entry_name):
			_errors.append("output: each of videos needs a name of its own, got %s" % JSON.stringify(entry.get("name")))
			continue
		names[entry_name] = true
		var good := true
		if not ["along_track", "follow_run"].has(String(entry.get("kind", ""))):
			_errors.append("output %s: kind must be along_track or follow_run" % entry_name)
			good = false
		for field: String in ["fps", "width", "height"]:
			var number: Variant = _integer("output %s: %s" % [entry_name, field], entry.get(field))
			good = good and number != null and number > 0
		var duration: Variant = _number("output %s: duration_s" % entry_name, entry.get("duration_s"))
		good = good and duration != null and duration > 0.0
		if entry.has("look") and not (entry["look"] is String and ["presentation", "engineering"].has(entry["look"])):
			_errors.append("output %s: look must be presentation or engineering" % entry_name)
			good = false
		for field: String in ["t_from_s", "min_clearance_m"]:
			if not entry.has(field):
				continue
			if String(entry.get("kind", "")) != "follow_run":
				_errors.append("output %s: %s is only for a follow_run video" % [entry_name, field])
				good = false
				continue
			var bound: Variant = _number("output %s: %s" % [entry_name, field], entry[field])
			if bound != null and bound < 0.0:
				_errors.append("output %s: %s must be >= 0, got %s" % [entry_name, field, str(entry[field])])
			good = good and bound != null and bound >= 0.0
		if good:
			(block["videos"] as Array).append(entry.duplicate())


## T-230: `review_topics` places a catenary mast array `mast_offset_m` past the start of the design derived from the first import, adds
## two review topics from the 3D view (one with two masts as components, its snapshot and two comments) and pictures, in each preset,
## the review panel with that topic open, then Go to viewpoint from another camera with the topic's picture beside the view.
func _read_review_topics(raw: Dictionary) -> void:
	_reject_unknown_keys("review_topics", raw, _REVIEW_TOPICS_KEYS)
	var block := {"presets": PRESETS.duplicate(), "mast_offset_m": 600.0, "distance_m": 70.0}
	if raw.has("presets"):
		var presets: Array[String] = []
		if raw["presets"] is Array and not (raw["presets"] as Array).is_empty():
			for preset: Variant in raw["presets"]:
				if preset is String and PRESETS.has(preset):
					presets.append(preset)
				else:
					_errors.append("review_topics: presets must name %s, got %s" % [", ".join(PRESETS), JSON.stringify(preset)])
		else:
			_errors.append("review_topics: presets must be a non-empty array")
		block["presets"] = presets
	for key in ["mast_offset_m", "distance_m"]:
		if raw.has(key):
			var value: Variant = _number("review_topics: %s" % key, raw[key])
			if value != null and value <= 0.0:
				_errors.append("review_topics: %s must be positive, got %s" % [key, str(raw[key])])
			elif value != null:
				block[key] = value
	review_topics = block


## T-354: `states` pictures, in each preset, the panels of the project as it opens, which have nothing yet; the quantities, the list of issues
## and the check report after an edit that made them old; and a failed save.
func _read_states(raw: Dictionary) -> void:
	_reject_unknown_keys("states", raw, ["presets"] as Array[String])
	var presets: Array[String] = []
	for preset: Variant in raw.get("presets", PRESETS) if raw.get("presets", PRESETS) is Array else []:
		if preset is String and PRESETS.has(preset):
			presets.append(preset)
		else:
			_errors.append("states: presets must name %s, got %s" % [", ".join(PRESETS), JSON.stringify(preset)])
	if presets.is_empty():
		_errors.append("states: presets must be a non-empty array")
	states = {"presets": presets}


## T-214 A: `quantities` places `mast_count` catenary masts `spacing_m` apart from `mast_offset_m` past the start of the design derived
## from the first import, applies the example WBS template, makes the example price list active and computes the quantities. In each
## preset it pictures the Quantities panel grouped by WBS level 1 and track with the masts' row selected, beside the review panel, and
## then its Estimate tab.
func _read_quantities(raw: Dictionary) -> void:
	_reject_unknown_keys("quantities", raw, _QUANTITIES_KEYS)
	var block := {"presets": PRESETS.duplicate(), "mast_offset_m": 600.0, "mast_count": 50.0, "spacing_m": 20.0, "distance_m": 160.0}
	if raw.has("presets"):
		var presets: Array[String] = []
		if raw["presets"] is Array and not (raw["presets"] as Array).is_empty():
			for preset: Variant in raw["presets"]:
				if preset is String and PRESETS.has(preset):
					presets.append(preset)
				else:
					_errors.append("quantities: presets must name %s, got %s" % [", ".join(PRESETS), JSON.stringify(preset)])
		else:
			_errors.append("quantities: presets must be a non-empty array")
		block["presets"] = presets
	for key in ["mast_offset_m", "mast_count", "spacing_m", "distance_m"]:
		if raw.has(key):
			var value: Variant = _number("quantities: %s" % key, raw[key])
			if value != null and value <= 0.0:
				_errors.append("quantities: %s must be positive, got %s" % [key, str(raw[key])])
			elif value != null:
				block[key] = value
	quantities = block


## T-227: `ifc_export` places one catenary mast `mast_station_m` past the start of the design derived from the first import,
## `mast_offset_m` beside it, and overrides its IFC class in the Inspector's IFC section. In each preset it pictures the Export IFC dialog
## with its options, the dialog's result after an export and its validation, and the IFC section of the mast with its override, the
## orbit camera `distance_m` from the mast. The file is written under user://, outside the repository.
func _read_ifc_export(raw: Dictionary) -> void:
	_reject_unknown_keys("ifc_export", raw, _IFC_EXPORT_KEYS)
	var block := {"presets": PRESETS.duplicate(), "mast_station_m": 400.0, "mast_offset_m": 4.0, "distance_m": 40.0}
	if raw.has("presets"):
		var presets: Array[String] = []
		if raw["presets"] is Array and not (raw["presets"] as Array).is_empty():
			for preset: Variant in raw["presets"]:
				if preset is String and PRESETS.has(preset):
					presets.append(preset)
				else:
					_errors.append("ifc_export: presets must name %s, got %s" % [", ".join(PRESETS), JSON.stringify(preset)])
		else:
			_errors.append("ifc_export: presets must be a non-empty array")
		block["presets"] = presets
	for key in ["mast_station_m", "mast_offset_m", "distance_m"]:
		if raw.has(key):
			var value: Variant = _number("ifc_export: %s" % key, raw[key])
			if value != null and value <= 0.0:
				_errors.append("ifc_export: %s must be positive, got %s" % [key, str(raw[key])])
			elif value != null:
				block[key] = value
	ifc_export = block


## T-283: `dxf_attach` drops the drawing `file` on the window, pictures its preview, imports it, reads the line nearest the plan point
## `line_at` ([E, N]) as a design, puts the drawing under the plan sheet of the stations `range` ([from, to]), and shows the Model as DXF
## dialog. Every wait ends after `wait_s` seconds. No file is written.
func _read_dxf_attach(raw: Variant) -> void:
	if not raw is Dictionary:
		_errors.append("dxf_attach must be an object")
		return
	_reject_unknown_keys("dxf_attach", raw, _DXF_ATTACH_KEYS)
	for key: String in ["line_at", "range"]:
		var pair: Variant = (raw as Dictionary).get(key)
		if not (pair is Array and (pair as Array).size() == 2):
			_errors.append("dxf_attach: %s must be two numbers" % key)
			return
	if not (raw as Dictionary).get("file") is String:
		_errors.append("dxf_attach: file must be a path")
		return
	dxf_attach = {"file": raw["file"], "line_at": raw["line_at"], "range": raw["range"], "wait_s": float((raw as Dictionary).get("wait_s", 60.0))}


## T-221 A: `sheets` derives a design from the first import and generates the built-in example drawing set over it through the
## Generate set dialog. In each preset it pictures the set's first plan sheet and its profile sheet on the Sheets page, each sheet waited
## for up to `wait_s` seconds, and in the first preset the Generate set and Export dialogs. Nothing is written. With `index` true (T-284)
## the set has an index sheet, and the pictures are of it and of a plan sheet with a table, a revision cloud, a callout and a note instead.
func _read_sheets(raw: Dictionary) -> void:
	_reject_unknown_keys("sheets", raw, _SHEETS_KEYS)
	var block := {"presets": PRESETS.duplicate(), "wait_s": 60.0, "index": raw.get("index", false)}
	if not block["index"] is bool:
		_errors.append("sheets: index must be true or false")
	if raw.has("presets"):
		var presets: Array[String] = []
		if raw["presets"] is Array and not (raw["presets"] as Array).is_empty():
			for preset: Variant in raw["presets"]:
				if preset is String and PRESETS.has(preset):
					presets.append(preset)
				else:
					_errors.append("sheets: presets must name %s, got %s" % [", ".join(PRESETS), JSON.stringify(preset)])
		else:
			_errors.append("sheets: presets must be a non-empty array")
		block["presets"] = presets
	if raw.has("wait_s"):
		var value: Variant = _number("sheets: wait_s", raw["wait_s"])
		if value != null and value <= 0.0:
			_errors.append("sheets: wait_s must be positive, got %s" % str(raw["wait_s"]))
		elif value != null:
			block["wait_s"] = value
	sheets = block


## T-257: `structures_authoring` places each of `placements` with the Structure tool on the design that carries the structure named
## `design_of`, in `preset`: `family`, `s_from` and `s_to` (absolute stations), the first click on `click_side` of the track (1 left,
## -1 right, 0 the axis). Its picture `shot` looks at `view_station` from `view_side` of the track, turned `view_angle_deg` towards
## the track's direction (-90 from behind), `pitch` radians above the horizontal, from `distance_m`. `edit` names the placement whose
## Inspector edit form is pictured, with the tool's parameter card. Every placement is undone at the end.
func _read_structures_authoring(raw: Dictionary) -> void:
	_reject_unknown_keys("structures_authoring", raw, _STRUCTURES_AUTHORING_KEYS)
	var block := {"preset": "engineering", "design_of": "", "terrain_opacity": 100.0, "placements": [], "edit": -1, "section_shots": []}
	if raw.has("preset"):
		if raw["preset"] is String and PRESETS.has(raw["preset"]):
			block["preset"] = raw["preset"]
		else:
			_errors.append("structures_authoring: preset must name %s, got %s" % [", ".join(PRESETS), JSON.stringify(raw["preset"])])
	if raw.get("design_of") is String and not String(raw["design_of"]).is_empty():
		block["design_of"] = raw["design_of"]
	else:
		_errors.append("structures_authoring: design_of must name a placed structure")
	if raw.has("terrain_opacity"):
		var opacity: Variant = _number("structures_authoring: terrain_opacity", raw["terrain_opacity"])
		if opacity != null and (opacity < 0.0 or opacity > 100.0):
			_errors.append("structures_authoring: terrain_opacity must be within 0..100, got %s" % str(raw["terrain_opacity"]))
		elif opacity != null:
			block["terrain_opacity"] = opacity
	var placements: Array = []
	if raw.get("placements") is Array and not (raw["placements"] as Array).is_empty():
		for item: Variant in raw["placements"]:
			if not item is Dictionary:
				_errors.append("structures_authoring: each placement must be an object")
				continue
			var entry := item as Dictionary
			_reject_unknown_keys("structures_authoring placement", entry, _STRUCTURE_PLACEMENT_KEYS)
			var placement := {"family": "", "click_side": 0.0, "view_angle_deg": 0.0, "view_side": 1.0, "pitch": 0.3,
				"distance_m": 100.0, "shot": ""}
			for key: String in ["family", "shot"]:
				if entry.get(key) is String and not String(entry[key]).is_empty():
					placement[key] = entry[key]
				else:
					_errors.append("structures_authoring: a placement's %s must be a non-empty string" % key)
			for key: String in ["s_from", "s_to", "view_station"]:
				var value: Variant = _number("structures_authoring: %s" % key, entry.get(key))
				if value != null:
					placement[key] = value
			for key: String in ["click_side", "view_angle_deg", "view_side", "pitch", "distance_m"]:
				if entry.has(key):
					var value: Variant = _number("structures_authoring: %s" % key, entry[key])
					if value != null:
						placement[key] = value
			placements.append(placement)
	else:
		_errors.append("structures_authoring: placements must be a non-empty array")
	block["placements"] = placements
	if raw.has("edit"):
		var index: Variant = _number("structures_authoring: edit", raw["edit"])
		if index != null and (index < 0.0 or int(index) >= placements.size()):
			_errors.append("structures_authoring: edit must be a placement's index, got %s" % str(raw["edit"]))
		elif index != null:
			block["edit"] = int(index)
	if raw.has("section_shots"):
		block["section_shots"] = _read_structure_section_shots(raw["section_shots"])
	structures_authoring = block


## T-262: the `section_shots` of a `structures_authoring` block, each `{station, shot}`: the cross-section panel at that station of the
## design's built corridor, with the structures' parts it cuts.
func _read_structure_section_shots(raw: Variant) -> Array:
	var shots: Array = []
	if not (raw is Array) or (raw as Array).is_empty():
		_errors.append("structures_authoring: section_shots must be a non-empty array")
		return shots
	for item: Variant in raw:
		if not item is Dictionary:
			_errors.append("structures_authoring: each section shot must be an object")
			continue
		var entry := item as Dictionary
		_reject_unknown_keys("structures_authoring section shot", entry, _STRUCTURE_SECTION_SHOT_KEYS)
		var station: Variant = _number("structures_authoring: a section shot's station", entry.get("station"))
		if not (entry.get("shot") is String) or String(entry["shot"]).is_empty():
			_errors.append("structures_authoring: a section shot's shot must be a non-empty string")
		elif station != null:
			shots.append({"station": station, "shot": entry["shot"]})
	return shots


## T-299: `place`, the E and N of the new project's base point, and `draw_points`, at least three fractions of the view: the last one is
## where the pointer stands.
func _read_first_hour(raw: Dictionary) -> void:
	_reject_unknown_keys("first_hour", raw, ["place", "draw_points"])
	var place: Variant = raw.get("place")
	var points: Variant = raw.get("draw_points")
	if not (place is Array) or (place as Array).size() != 2:
		_errors.append("first_hour: place must be [E, N]")
	if not (points is Array) or (points as Array).size() < 3:
		_errors.append("first_hour: draw_points must be a list of at least three [x, y] fractions")
	first_hour = raw.duplicate(true)


## T-176: the design starts of the capture, in each preset: the New project dialog with the template start chosen, the Draw design
## tool with `draw_points` placed (fractions [x, y] of the 3D view, at least two), and the CSV dialog for an import into and an
## export of a design derived from the first imported alignment.
func _read_design_start(raw: Dictionary) -> void:
	_reject_unknown_keys("design_start", raw, _DESIGN_START_KEYS)
	var block := {"presets": PRESETS.duplicate(), "draw_points": [[0.3, 0.6], [0.45, 0.4], [0.6, 0.55], [0.72, 0.35]]}
	if raw.has("presets"):
		var presets: Array[String] = []
		if raw["presets"] is Array and not (raw["presets"] as Array).is_empty():
			for preset: Variant in raw["presets"]:
				if preset is String and PRESETS.has(preset):
					presets.append(preset)
				else:
					_errors.append("design_start: presets must name %s, got %s" % [", ".join(PRESETS), JSON.stringify(preset)])
		else:
			_errors.append("design_start: presets must be a non-empty array")
		block["presets"] = presets
	if raw.has("draw_points"):
		var points: Array = []
		if not (raw["draw_points"] is Array) or (raw["draw_points"] as Array).size() < 2:
			_errors.append("design_start: draw_points must be a list of at least two [x, y] fractions")
		else:
			for pair: Variant in raw["draw_points"]:
				if not (pair is Array) or (pair as Array).size() != 2:
					_errors.append("design_start: each draw_points entry must be [x, y], got %s" % JSON.stringify(pair))
					continue
				var x: Variant = _fraction("design_start: draw_points x", (pair as Array)[0])
				var y: Variant = _fraction("design_start: draw_points y", (pair as Array)[1])
				if x != null and y != null:
					points.append([x, y])
		block["draw_points"] = points
	design_start = block


const _PROFILE_VPI_DRAG_KEYS: Array[String] = ["presets", "vpi_index", "duration_s", "path_px", "normal_s"]
const _PLAN_VIEW_KEYS: Array[String] = ["preset", "view_sizes_m", "focus_station_m", "edit_view_size_m"]
const _CHECKS_KEYS: Array[String] = ["presets", "radius_min_m"]
const _CROSS_SECTION_GAUGE_KEYS: Array[String] = ["presets", "half_width_m", "range_m", "side"]


## T-175: the VPI drag of the capture. The design of the first imported alignment is opened in the alignment editor, which puts the
## Profile panel in edit mode; in each preset VPI `vpi_index` is dragged by real pointer events along `path_px`, a list of
## [time_s, up_px] waypoints (the pointer's offset above the press, linear between them, the first at time 0), and the picture at
## `normal_s` shows the ghost and the readout mid-drag.
func _read_profile_vpi_drag(raw: Dictionary) -> void:
	_reject_unknown_keys("profile_vpi_drag", raw, _PROFILE_VPI_DRAG_KEYS)
	var block := {"presets": PRESETS.duplicate(), "vpi_index": 2, "duration_s": 2.0, "path_px": [], "normal_s": 1.0}
	if raw.has("presets"):
		var presets: Array[String] = []
		if raw["presets"] is Array:
			for preset: Variant in raw["presets"]:
				if preset is String and PRESETS.has(preset):
					presets.append(preset)
				else:
					_errors.append("profile_vpi_drag: presets must name %s, got %s" % [", ".join(PRESETS), JSON.stringify(preset)])
		if presets.is_empty():
			_errors.append("profile_vpi_drag: presets must be a non-empty array")
		block["presets"] = presets
	if raw.has("vpi_index"):
		var index: Variant = _integer("profile_vpi_drag: vpi_index", raw["vpi_index"])
		if index != null and index < 1:
			_errors.append("profile_vpi_drag: vpi_index must name an inner VPI (1 or more), got %s" % str(raw["vpi_index"]))
		elif index != null:
			block["vpi_index"] = index
	if raw.has("duration_s"):
		var duration: Variant = _number("profile_vpi_drag: duration_s", raw["duration_s"])
		if duration != null and duration <= 0.0:
			_errors.append("profile_vpi_drag: duration_s must be positive, got %s" % str(raw["duration_s"]))
		elif duration != null:
			block["duration_s"] = duration
	var path: Array = []
	if not raw.has("path_px") or not (raw["path_px"] is Array) or (raw["path_px"] as Array).size() < 2:
		_errors.append("profile_vpi_drag: path_px must be a list of at least two [time_s, up_px] pairs")
	else:
		var last_time := -1.0
		for pair: Variant in raw["path_px"]:
			if not (pair is Array) or (pair as Array).size() != 2:
				_errors.append("profile_vpi_drag: each path_px entry must be [time_s, up_px], got %s" % JSON.stringify(pair))
				continue
			var time: Variant = _non_negative("profile_vpi_drag: path_px time_s", (pair as Array)[0])
			var up: Variant = _number("profile_vpi_drag: path_px up_px", (pair as Array)[1])
			if time == null or up == null:
				continue
			if path.is_empty() and time != 0.0:
				_errors.append("profile_vpi_drag: path_px must start at time 0")
			if time < last_time:
				_errors.append("profile_vpi_drag: path_px times must not decrease")
			last_time = time
			path.append([time, up])
		if last_time > float(block["duration_s"]):
			_errors.append("profile_vpi_drag: path_px runs past duration_s")
	block["path_px"] = path
	if raw.has("normal_s"):
		var normal: Variant = _number("profile_vpi_drag: normal_s", raw["normal_s"])
		if normal != null and (normal <= 0.0 or normal >= float(block["duration_s"])):
			_errors.append("profile_vpi_drag: normal_s must lie strictly between 0 and duration_s")
		elif normal != null:
			block["normal_s"] = normal
	profile_vpi_drag = block


## T-175: the plan view. The view is switched to plan through the ribbon's own command, and a picture is taken at each of
## `view_sizes_m` (the metres across the view), centred on `focus_station_m` of the first alignment; then the design of that alignment
## is opened in the editor and one more picture, at `edit_view_size_m`, shows T-174's handles in plan.
func _read_plan_view(raw: Dictionary) -> void:
	_reject_unknown_keys("plan_view", raw, _PLAN_VIEW_KEYS)
	var block := {"preset": "engineering", "view_sizes_m": [], "focus_station_m": null, "edit_view_size_m": 1500.0}
	if raw.has("preset"):
		if raw["preset"] is String and PRESETS.has(raw["preset"]):
			block["preset"] = raw["preset"]
		else:
			_errors.append("plan_view: preset must be one of %s, got %s" % [", ".join(PRESETS), JSON.stringify(raw["preset"])])
	var sizes: Array = []
	if raw.has("view_sizes_m") and raw["view_sizes_m"] is Array:
		for value: Variant in raw["view_sizes_m"]:
			var metres: Variant = _number("plan_view: view_sizes_m", value)
			if metres != null and metres <= 0.0:
				_errors.append("plan_view: view_sizes_m must be positive, got %s" % str(value))
			elif metres != null:
				sizes.append(metres)
	if sizes.is_empty():
		_errors.append("plan_view: view_sizes_m must be a non-empty list of positive numbers")
	block["view_sizes_m"] = sizes
	if raw.has("focus_station_m"):
		block["focus_station_m"] = _non_negative("plan_view: focus_station_m", raw["focus_station_m"])
	if raw.has("edit_view_size_m"):
		var edit_size: Variant = _number("plan_view: edit_view_size_m", raw["edit_view_size_m"])
		if edit_size != null and edit_size <= 0.0:
			_errors.append("plan_view: edit_view_size_m must be positive, got %s" % str(raw["edit_view_size_m"]))
		elif edit_size != null:
			block["edit_view_size_m"] = edit_size
	plan_view = block


## T-178: the parallel track of the capture. A track is derived on `side` (+1 left, -1 right) at `spacing_m` from the design of the first
## imported alignment, through the Add parallel track dialog. In each preset the double track, the derived track's Inspector, the tooltip
## of its locked handle at PI `pi_index`, and a drag of the reference's PI `pi_index` by `drag_east_m` with the derived track following
## are shot, from an orbit camera `distance_m` from the PI.
func _read_parallel_track(raw: Dictionary) -> void:
	_reject_unknown_keys("parallel_track", raw, _PARALLEL_TRACK_KEYS)
	var block := {"presets": PRESETS.duplicate(), "side": 1, "spacing_m": 4.0, "pi_index": 1, "drag_east_m": -40.0, "distance_m": 160.0}
	if raw.has("presets"):
		var presets: Array[String] = []
		if raw["presets"] is Array and not (raw["presets"] as Array).is_empty():
			for preset: Variant in raw["presets"]:
				if preset is String and PRESETS.has(preset):
					presets.append(preset)
				else:
					_errors.append("parallel_track: presets must name %s, got %s" % [", ".join(PRESETS), JSON.stringify(preset)])
		else:
			_errors.append("parallel_track: presets must be a non-empty array")
		block["presets"] = presets
	if raw.has("side"):
		var side: Variant = _integer("parallel_track: side", raw["side"])
		if side != null and side != 1 and side != -1:
			_errors.append("parallel_track: side must be 1 (left) or -1 (right), got %s" % str(raw["side"]))
		elif side != null:
			block["side"] = side
	for key in ["spacing_m", "distance_m"]:
		if raw.has(key):
			var value: Variant = _number("parallel_track: %s" % key, raw[key])
			if value != null and value <= 0.0:
				_errors.append("parallel_track: %s must be positive, got %s" % [key, str(raw[key])])
			elif value != null:
				block[key] = value
	if raw.has("pi_index"):
		var index: Variant = _integer("parallel_track: pi_index", raw["pi_index"])
		if index != null and index < 0:
			_errors.append("parallel_track: pi_index must not be negative, got %s" % str(raw["pi_index"]))
		elif index != null:
			block["pi_index"] = index
	if raw.has("drag_east_m"):
		var east: Variant = _number("parallel_track: drag_east_m", raw["drag_east_m"])
		if east != null:
			block["drag_east_m"] = east
	parallel_track = block


## T-190: the checks. The design of the first import is opened in the editor; in each of `presets` a picture shows the issue list with
## no pack active, then the example heavy-rail pack with every band's `radius.min` raised to `radius_min_m` is made active and run, and
## pictures show the list and the issues in 3D, in the plan view and in the Checks view mode.
## T-203 Part B: `cross_section_gauge` places catenary and a platform on one `side` over `range_m` (metres of station),
## widens the example heavy-rail pack's outline to `half_width_m` so they infringe it, builds a single-track section
## over the design, and opens the cross-section panel at the first gauge issue in the range, in each preset.
func _read_cross_section_gauge(raw: Dictionary) -> void:
	_reject_unknown_keys("cross_section_gauge", raw, _CROSS_SECTION_GAUGE_KEYS)
	var block := {"presets": PRESETS.duplicate(), "half_width_m": 2.5, "range_m": [5000.0, 5300.0], "side": -1}
	if raw.has("presets"):
		var presets: Array = []
		if raw["presets"] is Array:
			for preset: Variant in raw["presets"]:
				if preset is String and PRESETS.has(preset):
					presets.append(preset)
				else:
					_errors.append("cross_section_gauge: presets must be among %s, got %s" % [", ".join(PRESETS), JSON.stringify(preset)])
		if presets.is_empty():
			_errors.append("cross_section_gauge: presets must be a non-empty list")
		block["presets"] = presets
	if raw.has("half_width_m"):
		var half: Variant = _number("cross_section_gauge: half_width_m", raw["half_width_m"])
		if half != null and half <= 0.0:
			_errors.append("cross_section_gauge: half_width_m must be positive, got %s" % str(raw["half_width_m"]))
		elif half != null:
			block["half_width_m"] = half
	if raw.has("range_m"):
		if raw["range_m"] is Array and (raw["range_m"] as Array).size() == 2:
			var low: Variant = _number("cross_section_gauge: range_m", raw["range_m"][0])
			var high: Variant = _number("cross_section_gauge: range_m", raw["range_m"][1])
			if low != null and high != null and low < high:
				block["range_m"] = [low, high]
			elif low != null and high != null:
				_errors.append("cross_section_gauge: range_m must run from low to high, got %s" % JSON.stringify(raw["range_m"]))
		else:
			_errors.append("cross_section_gauge: range_m must be [from, to] in metres")
	if raw.has("side"):
		var side: Variant = _number("cross_section_gauge: side", raw["side"])
		if side != null and (side == 1.0 or side == -1.0):
			block["side"] = int(side)
		elif side != null:
			_errors.append("cross_section_gauge: side must be 1 or -1, got %s" % str(raw["side"]))
	cross_section_gauge = block


func _read_checks(raw: Dictionary) -> void:
	_reject_unknown_keys("checks", raw, _CHECKS_KEYS)
	var block := {"presets": PRESETS.duplicate(), "radius_min_m": 400.0}
	if raw.has("presets"):
		var presets: Array = []
		if raw["presets"] is Array:
			for preset: Variant in raw["presets"]:
				if preset is String and PRESETS.has(preset):
					presets.append(preset)
				else:
					_errors.append("checks: presets must be among %s, got %s" % [", ".join(PRESETS), JSON.stringify(preset)])
		if presets.is_empty():
			_errors.append("checks: presets must be a non-empty list")
		block["presets"] = presets
	if raw.has("radius_min_m"):
		var radius: Variant = _number("checks: radius_min_m", raw["radius_min_m"])
		if radius != null and radius <= 0.0:
			_errors.append("checks: radius_min_m must be positive, got %s" % str(raw["radius_min_m"]))
		elif radius != null:
			block["radius_min_m"] = radius
	checks = block


## T-195: `structures` places one structure of `family` over `range_m` on the design derived from the first import, where the
## ground profile has ground under the whole range (else `fallback_offset_m` past the design's start), and pictures, in each preset,
## the ghost between the two clicks, the placed structure in 3D, the profile with its bands, and the Inspector; the placement is
## undone after each preset. `terrain_opacity` (percent) is the terrain's opacity in the 3D pictures, so a structure in a cutting shows.
func _read_structures(raw: Dictionary) -> void:
	_reject_unknown_keys("structures", raw, _STRUCTURES_KEYS)
	var block := {
		"presets": PRESETS.duplicate(), "family": "bridge_beam_spans_max30", "range_m": 300.0, "distance_m": 420.0,
		"fallback_offset_m": 1000.0, "terrain_opacity": 100.0,
	}
	if raw.has("presets"):
		var presets: Array[String] = []
		if raw["presets"] is Array and not (raw["presets"] as Array).is_empty():
			for preset: Variant in raw["presets"]:
				if preset is String and PRESETS.has(preset):
					presets.append(preset)
				else:
					_errors.append("structures: presets must name %s, got %s" % [", ".join(PRESETS), JSON.stringify(preset)])
		else:
			_errors.append("structures: presets must be a non-empty array")
		block["presets"] = presets
	if raw.has("family"):
		if raw["family"] is String and not String(raw["family"]).is_empty():
			block["family"] = raw["family"]
		else:
			_errors.append("structures: family must be a family's name")
	if raw.has("terrain_opacity"):
		var opacity: Variant = _number("structures: terrain_opacity", raw["terrain_opacity"])
		if opacity != null and (opacity < 0.0 or opacity > 100.0):
			_errors.append("structures: terrain_opacity must be within 0..100, got %s" % str(raw["terrain_opacity"]))
		elif opacity != null:
			block["terrain_opacity"] = opacity
	for key in ["range_m", "distance_m", "fallback_offset_m"]:
		if raw.has(key):
			var value: Variant = _number("structures: %s" % key, raw[key])
			if value != null and value <= 0.0:
				_errors.append("structures: %s must be positive, got %s" % [key, str(raw[key])])
			elif value != null:
				block[key] = value
	structures = block


## T-180: `double_track_section` derives a design from the longest import, cants PI `cant_pi` by `cant_mm`, adds a parallel track
## `spacing_m` to its left with a widening row, and gives the design the double-track `section` in two regions that meet at `boundary_m`
## (the design's middle when 0), the second with a wider formation (`formation_half_width`, an expression with its unit) blended over
## `transition_m`. It builds the corridor once, then
## pictures, in each preset, the corridor in 3D from `distance_m`, the cross-section panel in the canted curve, and the profile's
## Volumes row. `terrain_opacity` (percent) is the terrain's opacity in the 3D picture.
func _read_double_track_section(raw: Dictionary) -> void:
	_reject_unknown_keys("double_track_section", raw, _DOUBLE_TRACK_SECTION_KEYS)
	var block := {
		"presets": PRESETS.duplicate(), "section": "heavy_rail_ballasted_double", "spacing_m": 4.0, "cant_pi": 4, "cant_mm": 100.0,
		"formation_half_width": "4.5 m", "transition_m": 50.0, "boundary_m": 0.0, "distance_m": 55.0, "terrain_opacity": 60.0,
	}
	if raw.has("presets"):
		var presets: Array[String] = []
		if raw["presets"] is Array and not (raw["presets"] as Array).is_empty():
			for preset: Variant in raw["presets"]:
				if preset is String and PRESETS.has(preset):
					presets.append(preset)
				else:
					_errors.append("double_track_section: presets must name %s, got %s" % [", ".join(PRESETS), JSON.stringify(preset)])
		else:
			_errors.append("double_track_section: presets must be a non-empty array")
		block["presets"] = presets
	# T-199 item 15: a shot whose Cross-section card must be folded to its header at this window size, checked as the picture is taken.
	if raw.has("expect_collapsed"):
		if raw["expect_collapsed"] is bool:
			block["expect_collapsed"] = raw["expect_collapsed"]
		else:
			_errors.append("double_track_section: expect_collapsed must be true or false, got %s" % JSON.stringify(raw["expect_collapsed"]))
	# T-260: after the presets, a fill slope picked in 3D, with the Inspector showing what shapes it.
	if raw.has("pick_slope"):
		if raw["pick_slope"] is bool:
			block["pick_slope"] = raw["pick_slope"]
		else:
			_errors.append("double_track_section: pick_slope must be true or false, got %s" % JSON.stringify(raw["pick_slope"]))
	for key: String in ["section", "formation_half_width"]:
		if raw.has(key):
			if raw[key] is String and not String(raw[key]).strip_edges().is_empty():
				block[key] = raw[key]
			else:
				_errors.append("double_track_section: %s must be a non-empty string" % key)
	for key: String in ["spacing_m", "cant_mm", "transition_m", "distance_m"]:
		if raw.has(key):
			var value: Variant = _number("double_track_section: %s" % key, raw[key])
			if value != null and value <= 0.0:
				_errors.append("double_track_section: %s must be positive, got %s" % [key, str(raw[key])])
			elif value != null:
				block[key] = value
	if raw.has("boundary_m"):
		var boundary: Variant = _number("double_track_section: boundary_m", raw["boundary_m"])
		if boundary != null and boundary < 0.0:
			_errors.append("double_track_section: boundary_m must not be negative, got %s" % str(raw["boundary_m"]))
		elif boundary != null:
			block["boundary_m"] = boundary
	if raw.has("cant_pi"):
		var index: Variant = _integer("double_track_section: cant_pi", raw["cant_pi"])
		if index != null and index < 1:
			_errors.append("double_track_section: cant_pi must be an inner PI (1 or more), got %s" % str(raw["cant_pi"]))
		elif index != null:
			block["cant_pi"] = index
	if raw.has("terrain_opacity"):
		var opacity: Variant = _number("double_track_section: terrain_opacity", raw["terrain_opacity"])
		if opacity != null and (opacity < 0.0 or opacity > 100.0):
			_errors.append("double_track_section: terrain_opacity must be within 0..100, got %s" % str(raw["terrain_opacity"]))
		elif opacity != null:
			block["terrain_opacity"] = opacity
	double_track_section = block


func _reject_unknown_keys(label: String, raw: Dictionary, allowed: Array[String]) -> void:
	for key: Variant in raw.keys():
		if not allowed.has(str(key)):
			_errors.append("%s: unknown key '%s'" % [label, str(key)])


## T-263: `sheet_structures` on a `sheet` shot: structures placed through `structure.place` before the sheet is shown, each
## `{family, design, s_from, s_to, parameters?}` with `design` the name of a design of the project.
func _read_sheet_structures(label: String, raw: Dictionary, shot: Dictionary) -> void:
	var value: Variant = raw["sheet_structures"]
	if not raw.has("sheet"):
		_errors.append("%s: sheet_structures is only for a sheet shot" % label)
		return
	if not (value is Array and not (value as Array).is_empty()):
		_errors.append("%s: sheet_structures must be a list of placements, got %s" % [label, JSON.stringify(value)])
		return
	var placements: Array = []
	for index in (value as Array).size():
		var entry: Variant = value[index]
		var at := "%s: sheet_structures[%d]" % [label, index]
		if not entry is Dictionary:
			_errors.append("%s must be an object, got %s" % [at, JSON.stringify(entry)])
			return
		var allowed: Array[String] = ["family", "design", "s_from", "s_to", "parameters"]
		_reject_unknown_keys(at, entry, allowed)
		for key: String in ["family", "design"]:
			if not ((entry as Dictionary).get(key) is String and not String(entry[key]).is_empty()):
				_errors.append("%s: %s must be a name, got %s" % [at, key, JSON.stringify((entry as Dictionary).get(key))])
				return
		var s_from: Variant = _number(at + ": s_from", (entry as Dictionary).get("s_from"))
		var s_to: Variant = _number(at + ": s_to", (entry as Dictionary).get("s_to"))
		if s_from == null or s_to == null:
			return
		if float(s_to) <= float(s_from):
			_errors.append("%s: s_to must be after s_from" % at)
			return
		var placement := {"family": entry["family"], "design": entry["design"], "s_from": float(s_from), "s_to": float(s_to)}
		if (entry as Dictionary).has("parameters"):
			if not entry["parameters"] is Dictionary:
				_errors.append("%s: parameters must be an object" % at)
				return
			placement["parameters"] = entry["parameters"]
		placements.append(placement)
	shot["sheet_structures"] = placements


## T-258: `sheet_zoom` [x, y, factor] on a `sheet` shot centres the paper's point at fractions x and y of its width and height (from
## its top left) in the fit area, at `factor` times the fitted zoom (1 to 32).
func _read_sheet_zoom(label: String, raw: Dictionary, shot: Dictionary) -> void:
	var value: Variant = raw["sheet_zoom"]
	if not raw.has("sheet"):
		_errors.append("%s: sheet_zoom is only for a sheet shot" % label)
		return
	if not (value is Array and (value as Array).size() == 3):
		_errors.append("%s: sheet_zoom must be [x, y, factor], got %s" % [label, JSON.stringify(value)])
		return
	var numbers: Array[float] = []
	for index in 3:
		var number: Variant = _number("%s: sheet_zoom[%d]" % [label, index], value[index])
		if number == null:
			return
		numbers.append(float(number))
	if numbers[0] < 0.0 or numbers[0] > 1.0 or numbers[1] < 0.0 or numbers[1] > 1.0:
		_errors.append("%s: sheet_zoom's x and y must lie in 0 to 1, got %s" % [label, JSON.stringify(value)])
		return
	if numbers[2] < 1.0 or numbers[2] > 32.0:
		_errors.append("%s: sheet_zoom's factor must lie in 1 to 32, got %s" % [label, JSON.stringify(value)])
		return
	shot["sheet_zoom"] = Vector3(numbers[0], numbers[1], numbers[2])


## A finite JSON number as a float, or null after recording why it is not one. Booleans are not numbers.
func _number(label: String, value: Variant) -> Variant:
	if (value is float or value is int) and is_finite(float(value)):
		return float(value)
	_errors.append("%s must be a number, got %s" % [label, JSON.stringify(value)])
	return null


func _non_negative(label: String, value: Variant) -> Variant:
	var number: Variant = _number(label, value)
	if number != null and number < 0.0:
		_errors.append("%s must not be negative, got %s" % [label, str(value)])
		return null
	return number


## T-276: a shot's `vehicle` block: the catalogue key of the set, which car the camera stands at and where it stands,
## and the `livery` of the set by its place in [constant VehicleLivery.KEYS] (T-310; -1, the default, leaves it as it is).
func _read_vehicle(label: String, raw: Variant, shot: Dictionary) -> void:
	if not raw is Dictionary or not (raw as Dictionary).get("set") is String or String(raw["set"]).is_empty():
		_errors.append("%s: vehicle must be an object that names a set" % label)
		return
	var block := {"set": raw["set"], "car": 0.0, "side_deg": 35.0, "distance_m": 14.0, "height_m": 3.0, "aim_back_m": 5.0, "aim_up_m": 1.8, "livery": -1.0}
	for key: String in raw:
		if key == "set":
			continue
		if not block.has(key):
			_errors.append("%s: vehicle has an unknown key '%s'" % [label, key])
		elif raw[key] is float or raw[key] is int:
			block[key] = float(raw[key])
		else:
			_errors.append("%s: vehicle: %s must be a number" % [label, key])
	shot["vehicle"] = block


## T-155 C fix 4: a shot's `orbit_view`, the view an orbit shot is taken from: `yaw` in radians (any number), `pitch` in radians from the rig's
## minimum elevation to its limit, and `distance_m` from the rig's minimum to its maximum. Recorded as `orbit_view` in the shot, as
## `{yaw, pitch, distance_m}`; out of range is an error, not a clamp, so a scenario states the view it gets.
func _read_orbit_view(label: String, value: Variant, shot: Dictionary) -> void:
	if not (value is Dictionary):
		_errors.append("%s: orbit_view must be an object with yaw, pitch and distance_m" % label)
		return
	var raw: Dictionary = value
	var yaw: Variant = _number("%s: orbit_view yaw" % label, raw.get("yaw"))
	var pitch: Variant = _number("%s: orbit_view pitch" % label, raw.get("pitch"))
	var distance: Variant = _number("%s: orbit_view distance_m" % label, raw.get("distance_m"))
	if yaw == null or pitch == null or distance == null:
		return
	if pitch < OrbitCamera.MIN_ELEVATION or pitch > OrbitCamera.MAX_PITCH:
		_errors.append("%s: orbit_view pitch %s is outside %s to %s" % [label, str(pitch), str(OrbitCamera.MIN_ELEVATION), str(OrbitCamera.MAX_PITCH)])
		return
	if distance < OrbitCamera.MIN_DISTANCE_M or distance > OrbitCamera.MAX_DISTANCE_M:
		_errors.append("%s: orbit_view distance_m %s is outside %s to %s" % [label, str(distance), str(OrbitCamera.MIN_DISTANCE_M), str(OrbitCamera.MAX_DISTANCE_M)])
		return
	shot["orbit_view"] = {"yaw": yaw, "pitch": pitch, "distance_m": distance}


## T-155 Part C (round 2): a shot's `tint_poses`, an object with one free check-camera pose per tint target by its label. A pose is
## `{station_m, lateral_m, height_m, target_station_m, target_lateral_m, target_height_m}`: the check camera stands at `station_m` on
## the track, `lateral_m` to the left of travel (negative: right) and `height_m` above the track, and looks at the point
## `target_lateral_m` and `target_height_m` from the track at `target_station_m`. The stations are absolute metres; the heights are
## optional and default to 0. A bad pose is recorded and left out.
func _read_tint_poses(label: String, value: Variant, shot: Dictionary) -> void:
	if not (value is Dictionary):
		_errors.append("%s: tint_poses must be an object of poses, one per tint target" % label)
		return
	var raw: Dictionary = value
	var poses := {}
	for key: Variant in raw.keys():
		var pose := _read_tint_pose("%s: tint_poses %s" % [label, str(key)], raw[key])
		if not pose.is_empty():
			poses[str(key)] = pose
	shot["tint_poses"] = poses


## One check-camera pose (see [method _read_tint_poses]); empty after recording why it is not one.
func _read_tint_pose(label: String, value: Variant) -> Dictionary:
	if not (value is Dictionary):
		_errors.append("%s must be an object" % label)
		return {}
	var raw: Dictionary = value
	var pose := {}
	for key: String in ["station_m", "target_station_m"]:
		var station: Variant = _non_negative("%s %s" % [label, key], raw.get(key))
		if station == null:
			return {}
		pose[key] = station
	for key: String in ["lateral_m", "target_lateral_m", "height_m", "target_height_m"]:
		if not raw.has(key) and key.ends_with("height_m") and key.begins_with("target"):
			pose[key] = 0.0
			continue
		var number: Variant = _number("%s %s" % [label, key], raw.get(key))
		if number == null:
			return {}
		pose[key] = number
	return pose


## A number from 0 to 1 inclusive, or null after recording why it is not one.
func _fraction(label: String, value: Variant) -> Variant:
	var number: Variant = _number(label, value)
	if number == null:
		return null
	if number < 0.0 or number > 1.0:
		_errors.append("%s must be between 0 and 1, got %s" % [label, str(value)])
		return null
	return number


## A whole-valued JSON number as an int, or null after recording why it is not one.
func _integer(label: String, value: Variant) -> Variant:
	var number: Variant = _number(label, value)
	if number == null:
		return null
	if number != floorf(number):
		_errors.append("%s must be a whole number, got %s" % [label, str(value)])
		return null
	return int(number)


## T-255: a shot's `compute_dialog` block (the compute dialog, posed before the shot): `archive_matrix`, `preset`, `compute` and `close`
## are true or false, `form` is the dialog's choice (`tiers`, `pattern`, `directions`). It needs the visible shell.
const _COMPUTE_DIALOG_KEYS: Array[String] = ["archive_matrix", "preset", "form", "compute", "close"]


func _read_compute_dialog(label: String, raw: Dictionary, target: Dictionary) -> void:
	if String(target.get("ui", DEFAULT_UI)) != "visible":
		_errors.append('%s: compute_dialog needs "ui": "visible"' % label)
		return
	if not (raw["compute_dialog"] is Dictionary):
		_errors.append("%s: compute_dialog must be an object" % label)
		return
	var block: Dictionary = raw["compute_dialog"]
	_reject_unknown_keys(label + ": compute_dialog", block, _COMPUTE_DIALOG_KEYS)
	for flag: String in ["archive_matrix", "preset", "compute", "close"]:
		if block.has(flag) and not (block[flag] is bool):
			_errors.append("%s: compute_dialog.%s must be true or false, got %s" % [label, flag, JSON.stringify(block[flag])])
	if block.has("form") and not (block["form"] is Dictionary):
		_errors.append("%s: compute_dialog.form must be an object" % label)
	target["compute_dialog"] = block.duplicate(true)


## T-242: a shot's `focus_design`, `{name, station_m, yaw, pitch, distance_m}`: the design named `name`, the station on it, and the
## orbit view, its pitch and distance within the orbit camera's range. Only an orbit shot has one.
func _read_focus_design(label: String, raw: Dictionary, shot: Dictionary) -> void:
	var value: Variant = raw["focus_design"]
	if raw.get("camera") != "orbit":
		_errors.append("%s: focus_design is only for an orbit shot, and this shot's camera is %s" % [label, JSON.stringify(raw.get("camera"))])
		return
	if not (value is Dictionary) or not ((value as Dictionary).get("name") is String):
		_errors.append("%s: focus_design must be an object with name, station_m, yaw, pitch and distance_m" % label)
		return
	var block: Dictionary = value
	_reject_unknown_keys(label + ": focus_design", block, ["name", "station_m", "yaw", "pitch", "distance_m"])
	var station: Variant = _non_negative("%s: focus_design station_m" % label, block.get("station_m"))
	var view := {}
	_read_orbit_view(label, {"yaw": block.get("yaw"), "pitch": block.get("pitch"), "distance_m": block.get("distance_m")}, view)
	if station == null or not view.has("orbit_view"):
		return
	var orbit: Dictionary = view["orbit_view"]
	shot["focus_design"] = {"name": block["name"], "station_m": station, "yaw": orbit["yaw"], "pitch": orbit["pitch"], "distance_m": orbit["distance_m"]}
