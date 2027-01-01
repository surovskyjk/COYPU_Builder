class_name UserSettings
extends RefCounted
## Per-user client preferences (T-140): the interface style and the floating-panel opacity. Stored in a
## [ConfigFile] at [code]user://settings.cfg[/code]; never project data, never part of a saved project.
##
## A missing, unreadable or hand-damaged file gives the defaults and never an error dialog: every value is
## validated on load and anything that is not what it should be is ignored. An instance built with an empty
## path is memory-only ([method save] is a no-op), which is what the capture driver and the tests use so
## that they never touch the real file.
##
## Opacity is clamped to [constant UiPreset.OPACITY_MIN] .. [constant UiPreset.OPACITY_MAX]. Until the user
## picks one, [method panel_opacity] answers with the current preset's own default.
##
## The colours of the interface (T-362) are `theme`, `accent` and `chart_colours` in `[interface]`, as the manual names them. Without a theme
## the panels' place gives it: light beside the 3D view and dark over it, which is what a file written before T-362 showed.
##
## The interface's language (T-307) is `language` in `[interface]`: one of [constant LANGUAGES]. It is taken once, as the process starts
## ([method apply_language]), so a change waits for the next start.
##
## The recent project files (T-145 B) are in their own `[recent]` section: absolute paths, most recent first, at most
## [constant RECENT_MAX], no duplicates. They are the user's own paths and never part of a project.
##
## The view (T-144 A) is in the `[view]` section: the mode, the diagnostics quantity and its scale, as [ViewState] names them, and the
## terrain's opacity (T-144 B). The render settings are in `[render]`: the 3D view's anti-aliasing (MSAA samples, one of
## [constant MSAA_CHOICES]) and TAA.
##
## The library's favourites (T-193) are in `[library]`: the SHA-256 of each favourite catalogue entry, at most
## [constant FAVOURITES_MAX], in the order they were marked.
##
## The junction family the Track and junctions tab's picker chose last (T-188) is in `[junctions]`, by its SHA-256.
##
## The width the sheet list was dragged to (T-284) is in `[sheets]`, in pixels; without one the list takes its default width.
##
## The comfort settings of VR (T-237) are in `[xr]`: the snap turn's angle (one of [constant XR_SNAP_CHOICES]), smooth turning and the
## vignette.
##
## The Output mode's results folder (T-235) is in `[output]`: an absolute path, chosen once and kept. The paths of Blender and FFmpeg
## (T-236 B) are kept there too, each an absolute path or nothing; with nothing, the backend looks for the program itself.
##
## The quantities' station-range breakpoints (T-214 B) are in `[quantities]`, per project: one track and its stations, at most
## [constant BREAKPOINT_PROJECTS_MAX] projects. They are the user's view of the quantities, never part of a project.
##
## The tutorial's progress (T-323) is in `[tour]`: the ids of the finished lessons, and whether the Start card has offered it.
##
## Where the files of a project's drawings were (F416) is in `[drawings]`: per project and source, their absolute paths, at most
## [constant DRAWINGS_MAX] sources. A project file keeps a drawing's name only, so a folder of this computer never goes with a project.

const DEFAULT_PATH := "user://settings.cfg"
const SECTION := "interface"
## The languages the Settings offer (T-307): the system's own, or one of the interface's.
const LANGUAGE_SYSTEM := "system"
const LANGUAGES: Array[String] = [LANGUAGE_SYSTEM, "en", "cs", "de"]
## The languages in which what the backend names only in English and Czech shows in English (T-356, T-358); Settings says so.
const PARTLY_ENGLISH_LANGUAGES: Array[String] = ["de"]
## The theme that follows the system's light or dark mode.
const THEME_SYSTEM := &"system"
const RECENT_SECTION := "recent"
const RECENT_MAX := 8
const _RECENT_KEY_PREFIX := "file_"
const VIEW_SECTION := "view"
const RENDER_SECTION := "render"
## The MSAA samples the Settings offer: 0 is off. The default is 4 (T-144 A).
const MSAA_CHOICES: Array[int] = [0, 2, 4, 8]
const MSAA_DEFAULT := 4

## The Diagnostics limits (T-144 C): one block per alignment mode, keyed by the backend's `Mode` values. The defaults are the user's
## values (2026-12-03); 0 means no limit.
const DIAGNOSTICS_SECTION := "diagnostics"
const DIAGNOSTIC_MODES: Array[String] = ["heavy_rail", "light_rail_tram", "trolleybus", "road_service"]
const DIAGNOSTIC_LIMIT_KEYS: Array[String] = ["cant_mm", "min_radius_m", "gradient_permille"]

## The OpenStreetMap server (T-154 C): the Overpass API the OSM provider queries. The default is the public server; a keyed URL the
## user enters is kept here, in the user's own file, never in a project. [constant OVERPASS_MAX_CHARS] is the backend's limit.
const OVERPASS_SECTION := "overpass"
const LIBRARY_SECTION := "library"
const JUNCTIONS_SECTION := "junctions"
const CORRIDOR_SECTION := "corridor"
const SHEETS_SECTION := "sheets"
const SHEET_LIST_W_MAX := 2000.0
const CHECKS_SECTION := "checks"
const ISSUE_DETAILS_MAX := 2000.0
const XR_SECTION := "xr"
const OUTPUT_SECTION := "output"
## T-230: the review topics' section; its `author` is the name a topic or a comment carries.
const REVIEW_SECTION := "review"
const REVIEW_AUTHOR_MAX := 200
const QUANTITIES_SECTION := "quantities"
const DRAWINGS_SECTION := "drawings"
const DRAWINGS_MAX := 256
const TOUR_SECTION := "tour"  # T-323
const BREAKPOINT_PROJECTS_MAX := 64
const BREAKPOINTS_MAX := 64
const _BREAKPOINTS_KEY_PREFIX := "breakpoints_"
## The snap turn's angles in degrees (T-237), and the default.
const XR_SNAP_CHOICES: Array[int] = [15, 30, 45]
const XR_SNAP_DEFAULT := 30
## T-313: the sizes of the text in VR, as factors of the panel's and the labels' normal size.
const XR_TEXT_SCALES: Array[float] = [1.0, 1.2, 1.4]
## T-313: the switches of the `[xr]` section that [method xr_flag] reads, each with its value until it is chosen: the hands swapped, a
## seated user, the button labels always shown, the runtime's own controller models, whether "Show me how" has been offered, and whether
## the model ends at the table's edge (T-340).
const XR_FLAGS := {
	&"left_handed": false, &"seated": false, &"labels": false, &"runtime_models": true, &"guide_offered": false,
	&"table_edge": true,
}
## T-328: the map and the figures, each with its value until it is chosen: whether the map shows on the desktop, whether it turns with the
## view, the metres across it, whose figures show ([enum LiveFigures.Whose]) and which, as a list of their ids; empty for the default ones;
## and where the map stays open ([enum NavigationCard.Pin], T-348).
const NAVIGATION_SECTION := "navigation"
const NAVIGATION := {&"shown": true, &"turning": false, &"width_m": 1500.0, &"whose": 0, &"figures": "", &"pin": 0}
const NAVIGATION_PINS := 4  # the places the map can stay open in
## T-340: the closest scales the table can be let come to, 1 to the number, and the default.
const TABLE_CLOSEST_CHOICES: Array[int] = [10, 20, 50, 100]
const TABLE_CLOSEST_DEFAULT := 10
const _DISTANCE_KEY_PREFIX := "draw_distance_"
const FAVOURITES_MAX := 256
const _FAVOURITE_KEY_PREFIX := "favourite_"
const OVERPASS_DEFAULT_ENDPOINT := "https://overpass-api.de/api/interpreter"
const OVERPASS_MAX_CHARS := 2048
const OVERPASS_LOOPBACK := "http://127.0.0.1"

signal changed()

## The one memory-only instance of a process, kept across scene reloads (see [method shared_memory]).
static var _shared_memory: UserSettings

## The language is taken once in a process: a project switch reloads the scene, and half of the texts must not change with it.
static var _language_applied := false
static var _started_language := LANGUAGE_SYSTEM

var _path := ""
var _preset_id: StringName = UiPreset.DEFAULT_ID
var _opacity := -1.0  # < 0: not chosen
var _theme := &""  # T-362: not chosen
var _accent: StringName = CoypuLook.ACCENTS[0]
var _chart_colours: StringName = CoypuLook.PALETTES[0]
var _language := LANGUAGE_SYSTEM  # T-307: the interface's language
var _view_mode: StringName = ViewState.REALISTIC
var _view_quantity: StringName = ViewState.CURVATURE
var _view_scale: StringName = ViewState.RAMP
var _view_look: StringName = ViewState.ENGINEERING  # T-234: the 3D view's look
var _show_overlays := false  # T-234: "Show editing overlays", for the presentation look
var _ground_grid := true  # T-306: "Show ground grid"
var _terrain_opacity := 1.0  # T-144 B: the Layers slider, 0 to 1
var _msaa := MSAA_DEFAULT
var _taa := false
var _point_budget := 0  # T-314: the points of the scans drawn at once; 0 is the default of the Point clouds addon
var _mesh_detail := -1  # T-319: how much of the photogrammetric meshes is drawn; -1 is the default of their addon
var _source_boundaries := false  # View > Source boundaries (T-135 Part B)
var _recent := PackedStringArray()
var _tour_finished := PackedStringArray()  # T-323: the ids of the finished lessons of the tutorial
var _tour_resume := ""  # T-323: where the tutorial goes on when the app starts again for VR
var _tour_offered := false  # T-323: the Start card has offered the tutorial once
var _limits := default_diagnostics_limits()  # T-144 C: mode -> {cant_mm, min_radius_m, gradient_permille}
var _overpass_endpoint := OVERPASS_DEFAULT_ENDPOINT  # T-154 C: the Overpass server the OSM provider queries
var _favourites := PackedStringArray()  # T-193: the library's favourite entries, by SHA-256
var _junction_family := ""  # T-188: the junction family chosen last, by SHA-256
var _sheet_list_width := 0.0  # T-284: the width the sheet list was dragged to, or 0 for the default
var _issue_details_size := Vector2.ZERO  # T-289: the issue details' width beside the rows and height under them, or 0 for the default
var _corridor_auto_rebuild := false  # T-180: a stale corridor is built again at once
var _xr_snap_deg := XR_SNAP_DEFAULT  # T-237: the snap turn's angle
var _xr_smooth_turn := false  # T-237: smooth turning instead of snap turns
var _xr_vignette := true  # T-237: the comfort vignette under acceleration
var _xr_flags := XR_FLAGS.duplicate()  # T-313
var _xr_text_scale := 1.0  # T-313: one of [constant XR_TEXT_SCALES]
var _navigation := NAVIGATION.duplicate()  # T-328
var _table_closest := TABLE_CLOSEST_DEFAULT  # T-340
var _draw_distances := DrawDistance.DEFAULTS.duplicate()  # T-340: mode -> metres
var _output_folder := ""  # T-235: the folder the Output mode writes its results to
var _blender_path := ""  # T-236 B: Blender's program file, or "" to let the backend look for it
var _ffmpeg_path := ""  # T-236 B: FFmpeg's program file, or "" to let the backend look for it
var _review_author := ""  # T-230: `review.author`, the name a review topic or comment carries
var _drawings := {}  # F416: "<project id>_<source id>" -> the absolute paths, the oldest entry first
var _breakpoints := {}  # T-214 B: project id -> {"track": String, "stations": PackedFloat64Array}


## The Diagnostics limits every mode starts with (T-144 C, the user's values of 2026-12-03). A user's saved values still win.
static func default_diagnostics_limits() -> Dictionary:
	return {
		"heavy_rail": {"cant_mm": 160.0, "min_radius_m": 150.0, "gradient_permille": 40.0},
		"light_rail_tram": {"cant_mm": 150.0, "min_radius_m": 20.0, "gradient_permille": 80.0},
		"trolleybus": {"cant_mm": 0.0, "min_radius_m": 15.0, "gradient_permille": 80.0},
		"road_service": {"cant_mm": 0.0, "min_radius_m": 15.0, "gradient_permille": 120.0},
	}


## `path` is the file to read now and to write on [method save]; empty means memory-only.
func _init(path: String = "") -> void:
	_path = path
	if not path.is_empty():
		_load()


## The settings of the current user, read from [constant DEFAULT_PATH].
static func for_user() -> UserSettings:
	return UserSettings.new(DEFAULT_PATH)


## The memory-only settings of a capture run (T-145 B): one instance for the whole process, so a scene reload keeps the
## choices made in it and never reads or writes the user's file.
static func shared_memory() -> UserSettings:
	if _shared_memory == null:
		_shared_memory = UserSettings.new()
	return _shared_memory


func path() -> String:
	return _path


func preset_id() -> StringName:
	return _preset_id


## An unknown id is ignored (the previous value stays).
func set_preset_id(id: StringName) -> void:
	if not UiPreset.is_known(id) or id == _preset_id:
		return
	_preset_id = id
	changed.emit()


## The themes that can be chosen (T-362): the manual's, and the system's.
static func themes() -> Array[StringName]:
	return CoypuLook.THEMES + ([THEME_SYSTEM] as Array[StringName])


## The chosen theme, one of [method themes], or &"" until one is.
func theme() -> StringName:
	return _theme


## An unknown theme, accent or palette is ignored, here and below.
func set_theme(id: StringName) -> void:
	if themes().has(id) and id != _theme:
		_theme = id
		changed.emit()


## One of [constant CoypuLook.ACCENTS].
func accent() -> StringName:
	return _accent


func set_accent(id: StringName) -> void:
	if CoypuLook.ACCENTS.has(id) and id != _accent:
		_accent = id
		changed.emit()


## One of [constant CoypuLook.PALETTES].
func chart_colours() -> StringName:
	return _chart_colours


func set_chart_colours(id: StringName) -> void:
	if CoypuLook.PALETTES.has(id) and id != _chart_colours:
		_chart_colours = id
		changed.emit()


## The interface's language (T-307), one of [constant LANGUAGES]; the system's own until chosen.
func language() -> String:
	return _language


## An unknown language is ignored. Emits [signal changed] only on a real change. The caller saves.
func set_language(code: String) -> void:
	if not LANGUAGES.has(code) or code == _language:
		return
	_language = code
	changed.emit()


## The choice this process started with (T-307): another one waits for a restart.
static func started_language() -> String:
	return _started_language


## Gives the interface the kept language, once in a process and before any text is built. The system's own language is what the engine
## started with, so nothing is set for it: a start with `--language` keeps that one.
func apply_language() -> void:
	if _language_applied:
		return
	_language_applied = true
	_started_language = _language
	if _language != LANGUAGE_SYSTEM:
		TranslationServer.set_locale(_language)


## The chosen opacity, or the current preset's default when none was chosen.
func panel_opacity() -> float:
	if _opacity < 0.0:
		return UiPreset.builtin(_preset_id).panel_opacity
	return _opacity


func has_panel_opacity() -> bool:
	return _opacity >= 0.0


func set_panel_opacity(x: float) -> void:
	var clamped := UiPreset.clamp_opacity(x)
	if clamped == _opacity:
		return
	_opacity = clamped
	changed.emit()


## Whether the terrain's source boundaries are drawn (View > Source boundaries, T-135 Part B). Off until chosen.
func terrain_source_boundaries() -> bool:
	return _source_boundaries


func set_terrain_source_boundaries(on: bool) -> void:
	if on == _source_boundaries:
		return
	_source_boundaries = on
	changed.emit()


## The view's mode, quantity and scale (T-144 A), as [ViewState] keeps them. Realistic, curvature and ramp until chosen.
func view_mode() -> StringName:
	return _view_mode


## The 3D view's look (T-234), as [ViewState] keeps it. Engineering until chosen.
func view_look() -> StringName:
	return _view_look


## An unknown look is ignored.
func set_view_look(look: StringName) -> void:
	if not ViewState.LOOKS.has(look) or look == _view_look:
		return
	_view_look = look
	changed.emit()


## "Show ground grid" (T-306): on until the user clears it.
func ground_grid() -> bool:
	return _ground_grid


func set_ground_grid(on: bool) -> void:
	if on == _ground_grid:
		return
	_ground_grid = on
	changed.emit()


## "Show editing overlays" (T-234): kept for the presentation look.
func show_overlays() -> bool:
	return _show_overlays


func set_show_overlays(on: bool) -> void:
	if on == _show_overlays:
		return
	_show_overlays = on
	changed.emit()


## An unknown mode is ignored.
func set_view_mode(mode: StringName) -> void:
	if not ViewState.MODES.has(mode) or mode == _view_mode:
		return
	_view_mode = mode
	changed.emit()


func view_quantity() -> StringName:
	return _view_quantity


func set_view_quantity(quantity: StringName) -> void:
	if not ViewState.QUANTITIES.has(quantity) or quantity == _view_quantity:
		return
	_view_quantity = quantity
	changed.emit()


## The terrain's opacity, 0 to 1 (T-144 B): the Layers slider's value, kept in `[view]`. Fully opaque until the user chooses.
func terrain_opacity() -> float:
	return _terrain_opacity


## Clamped to 0 .. 1. Emits [signal changed] only on a real change.
func set_terrain_opacity(x: float) -> void:
	var clamped := clampf(x, 0.0, 1.0)
	if clamped == _terrain_opacity:
		return
	_terrain_opacity = clamped
	changed.emit()


func view_scale() -> StringName:
	return _view_scale


func set_view_scale(scale: StringName) -> void:
	if not ViewState.SCALES.has(scale) or scale == _view_scale:
		return
	_view_scale = scale
	changed.emit()


## One mode's Diagnostics limits, as a copy: `cant_mm`, `min_radius_m` and `gradient_permille` (T-144 C).
func diagnostics_limits(mode: String) -> Dictionary:
	return (_limits.get(mode, {}) as Dictionary).duplicate()


## Every mode's Diagnostics limits, as a copy, for the Settings dialog (T-144 C).
func diagnostics_limits_by_mode() -> Dictionary:
	return _limits.duplicate(true)


## Sets one limit (T-144 C). An unknown mode or key, a negative value or a value that is not finite is ignored; emits [signal changed]
## only on a real change.
func set_diagnostics_limit(mode: String, key: String, value: float) -> void:
	if not DIAGNOSTIC_MODES.has(mode) or not DIAGNOSTIC_LIMIT_KEYS.has(key) or not is_finite(value) or value < 0.0:
		return
	var block := _limits[mode] as Dictionary
	if is_equal_approx(float(block[key]), value):
		return
	block[key] = value
	changed.emit()


## The 3D view's MSAA samples: 0, 2, 4 or 8. 4 until chosen (T-144 A).
func msaa() -> int:
	return _msaa


## A value that is not one of [constant MSAA_CHOICES] is ignored.
func set_msaa(samples: int) -> void:
	if not MSAA_CHOICES.has(samples) or samples == _msaa:
		return
	_msaa = samples
	changed.emit()


## Temporal anti-aliasing of the 3D view (T-144 A). Off until chosen; it is off in VR.
func taa() -> bool:
	return _taa


func set_taa(on: bool) -> void:
	if on == _taa:
		return
	_taa = on
	changed.emit()


## The most points of the scans drawn at once (T-314); 0 until chosen, which is the Point clouds addon's default.
func point_budget() -> int:
	return _point_budget


func set_point_budget(points: int) -> void:
	if points < 0 or points == _point_budget:
		return
	_point_budget = points
	changed.emit()


## How much of the photogrammetric meshes is drawn (T-319), a level of their addon; -1 until chosen, which is the addon's default.
func mesh_detail() -> int:
	return _mesh_detail


func set_mesh_detail(level: int) -> void:
	if level < 0 or level == _mesh_detail:
		return
	_mesh_detail = level
	changed.emit()


## The Overpass server the OpenStreetMap provider queries (T-154 C). The default until the user sets one.
func overpass_endpoint() -> String:
	return _overpass_endpoint


## Sets the Overpass server. An empty address restores the default. An address [method overpass_refusal] refuses is
## ignored, so the setting only ever holds a usable address.
func set_overpass_endpoint(url: String) -> void:
	var next := url.strip_edges()
	if next.is_empty():
		next = OVERPASS_DEFAULT_ENDPOINT
	if next == _overpass_endpoint or not overpass_refusal(next).is_empty():
		return
	_overpass_endpoint = next
	changed.emit()


## The reason an Overpass address cannot be used, or "" when it can. The same rules as the backend's gate: https to any
## host, or http to 127.0.0.1 alone; no user information, no fragment, no spaces, no quotes or backslashes, at most
## [constant OVERPASS_MAX_CHARS] characters. The reason never repeats the address, since a keyed address must not show.
static func overpass_refusal(url: String) -> String:
	if url.length() > OVERPASS_MAX_CHARS:
		return TranslationServer.translate("The server address is longer than %s characters.") % Fmt.count(OVERPASS_MAX_CHARS)
	for index in url.length():
		if url.unicode_at(index) > 127:
			return TranslationServer.translate("The server address holds a character that is not allowed.")
	if url.contains(" ") or url.contains("\t") or url.contains("\n") or url.contains("\r") \
			or url.contains("\\") or url.contains("\""):
		return TranslationServer.translate("The server address holds a character that is not allowed.")
	if url.contains("#"):
		return TranslationServer.translate("The server address holds a fragment.")
	var authority := ""
	if url.begins_with("https://"):
		authority = url.substr(8).split("/")[0]
	elif url == OVERPASS_LOOPBACK or url.begins_with(OVERPASS_LOOPBACK + "/") or url.begins_with(OVERPASS_LOOPBACK + ":"):
		authority = url.substr(7).split("/")[0]
	else:
		return TranslationServer.translate("The server address must be https, or http on 127.0.0.1 for tests and self-hosting.")
	if authority.contains("@"):
		return TranslationServer.translate("The server address holds user information.")
	if url.begins_with("https://") and authority.is_empty():
		return TranslationServer.translate("The server address has no host.")
	return ""


## The engine's MSAA mode for `samples` (0, 2, 4 or 8; anything else is off).
static func msaa_mode(samples: int) -> Viewport.MSAA:
	match samples:
		2:
			return Viewport.MSAA_2X
		4:
			return Viewport.MSAA_4X
		8:
			return Viewport.MSAA_8X
	return Viewport.MSAA_DISABLED


## The sample count (0, 2, 4 or 8) of an engine MSAA mode, as the capture manifest records it (T-144 A).
static func msaa_samples(mode: Viewport.MSAA) -> int:
	match mode:
		Viewport.MSAA_2X:
			return 2
		Viewport.MSAA_4X:
			return 4
		Viewport.MSAA_8X:
			return 8
	return 0


## The recent project files, most recent first (at most [constant RECENT_MAX]).
func recent_files() -> PackedStringArray:
	return PackedStringArray(_recent)


## Moves `path` to the top of the recent list. A relative or empty path is ignored; a path already in the list is moved,
## not repeated; the list is cut to [constant RECENT_MAX].
func push_recent(path: String) -> void:
	if path.is_empty() or not path.is_absolute_path():
		return
	var next := PackedStringArray([path])
	for entry in _recent:
		if entry != path and next.size() < RECENT_MAX:
			next.append(entry)
	if next == _recent:
		return
	_recent = next
	changed.emit()


func remove_recent(path: String) -> void:
	if not _recent.has(path):
		return
	var next := PackedStringArray()
	for entry in _recent:
		if entry != path:
			next.append(entry)
	_recent = next
	changed.emit()


## The library's favourite entries, by SHA-256, in the order they were marked (T-193).
func library_favourites() -> PackedStringArray:
	return PackedStringArray(_favourites)


func is_library_favourite(key: String) -> bool:
	return _favourites.has(key)


## Marks or unmarks the catalogue entry `key` (its SHA-256) as a favourite. A key that is not a SHA-256 is ignored; emits
## [signal changed] only on a real change. The caller saves.
func set_library_favourite(key: String, on: bool) -> void:
	if not is_favourite_key(key) or on == _favourites.has(key):
		return
	if on:
		if _favourites.size() >= FAVOURITES_MAX:
			return
		_favourites.append(key)
	else:
		_favourites.remove_at(_favourites.find(key))
	changed.emit()


## Whether `key` is a SHA-256 in lower-case hex, the only key a favourite is kept by.
static func is_favourite_key(key: String) -> bool:
	if key.length() != 64:
		return false
	for character in key:
		if not "0123456789abcdef".contains(character):
			return false
	return true


## The junction family the picker chose last, by its SHA-256 (T-188), or "".
func junction_family() -> String:
	return _junction_family


## Keeps the junction family the picker chose, by its SHA-256 (T-188). A key that is not a SHA-256 is ignored; emits [signal changed]
## only on a real change. The caller saves.
func set_junction_family(key: String) -> void:
	if not is_favourite_key(key) or key == _junction_family:
		return
	_junction_family = key
	changed.emit()


## The width in pixels the sheet list was dragged to (T-284), or 0 for its default.
func sheet_list_width() -> float:
	return _sheet_list_width


## Emits [signal changed] only on a real change; a width that is no number or out of 0 to [constant SHEET_LIST_W_MAX] is ignored. The
## caller saves.
func set_sheet_list_width(width: float) -> void:
	if not is_finite(width) or width < 0.0 or width > SHEET_LIST_W_MAX or is_equal_approx(width, _sheet_list_width):
		return
	_sheet_list_width = width
	changed.emit()


## The size in pixels the issue list's details were dragged to (T-289): the width beside the rows (x) and the height under them (y), 0 for
## the default.
func issue_details_size() -> Vector2:
	return _issue_details_size


## Emits [signal changed] only on a real change; a size that is no number or out of 0 to [constant ISSUE_DETAILS_MAX] is ignored. The caller
## saves.
func set_issue_details_size(sizes: Vector2) -> void:
	if not sizes.is_finite() or sizes.x < 0.0 or sizes.y < 0.0 or sizes.x > ISSUE_DETAILS_MAX or sizes.y > ISSUE_DETAILS_MAX:
		return
	if sizes.is_equal_approx(_issue_details_size):
		return
	_issue_details_size = sizes
	changed.emit()


## Whether a stale corridor is built again at once (T-180); off by default, so a rebuild is on demand.
func corridor_auto_rebuild() -> bool:
	return _corridor_auto_rebuild


## Emits [signal changed] only on a real change. The caller saves.
func set_corridor_auto_rebuild(on: bool) -> void:
	if on == _corridor_auto_rebuild:
		return
	_corridor_auto_rebuild = on
	changed.emit()


## The snap turn's angle in degrees (T-237): 15, 30 or 45; 30 until chosen.
func xr_snap_deg() -> int:
	return _xr_snap_deg


## An angle that is not one of [constant XR_SNAP_CHOICES] is ignored. Emits [signal changed] only on a real change.
func set_xr_snap_deg(degrees: int) -> void:
	if not XR_SNAP_CHOICES.has(degrees) or degrees == _xr_snap_deg:
		return
	_xr_snap_deg = degrees
	changed.emit()


## Whether the thumbstick turns smoothly instead of in snaps (T-237); off by default.
func xr_smooth_turn() -> bool:
	return _xr_smooth_turn


func set_xr_smooth_turn(on: bool) -> void:
	if on == _xr_smooth_turn:
		return
	_xr_smooth_turn = on
	changed.emit()


## Whether the comfort vignette narrows the view under acceleration (T-237); on by default.
func xr_vignette() -> bool:
	return _xr_vignette


func set_xr_vignette(on: bool) -> void:
	if on == _xr_vignette:
		return
	_xr_vignette = on
	changed.emit()


## A switch of the VR settings (T-313), one of [constant XR_FLAGS].
func xr_flag(flag: StringName) -> bool:
	return bool(_xr_flags.get(flag, false))


## Emits [signal changed] only on a real change of a known switch. The caller saves.
func set_xr_flag(flag: StringName, on: bool) -> void:
	if not XR_FLAGS.has(flag) or on == bool(_xr_flags[flag]):
		return
	_xr_flags[flag] = on
	changed.emit()


## How much larger than normal the text in VR is (T-313).
func xr_text_scale() -> float:
	return _xr_text_scale


## A factor that is not one of [constant XR_TEXT_SCALES] is ignored.
func set_xr_text_scale(factor: float) -> void:
	if not XR_TEXT_SCALES.has(factor) or factor == _xr_text_scale:
		return
	_xr_text_scale = factor
	changed.emit()


## A choice of the map and the figures (T-328), one of [constant NAVIGATION].
func navigation(choice: StringName) -> Variant:
	return _navigation[choice]


## Keeps a choice of the map and the figures. An unknown one, or a value of another type, changes nothing.
func set_navigation(choice: StringName, value: Variant) -> void:
	if not NAVIGATION.has(choice) or typeof(value) != typeof(NAVIGATION[choice]) or _navigation[choice] == value:
		return
	if value is float and not is_finite(value):
		return
	_navigation[choice] = value
	save()
	changed.emit()


## How far the mode `of_mode` ([constant DrawDistance.MODES]) draws, in metres (T-340).
func draw_distance_m(of_mode: StringName) -> int:
	return int(_draw_distances[of_mode])


## The distance is taken to the nearest one a mode can have. Emits [signal changed] only on a real change of a known mode.
func set_draw_distance_m(of_mode: StringName, metres: float) -> void:
	if not _draw_distances.has(of_mode) or not is_finite(metres) or DrawDistance.clamp_m(metres) == int(_draw_distances[of_mode]):
		return
	_draw_distances[of_mode] = DrawDistance.clamp_m(metres)
	changed.emit()


## The closest scale of the model on VR's table, 1 to this (T-340).
func table_closest() -> int:
	return _table_closest


## A scale that is not one of [constant TABLE_CLOSEST_CHOICES] is ignored.
func set_table_closest(denominator: int) -> void:
	if not TABLE_CLOSEST_CHOICES.has(denominator) or denominator == _table_closest:
		return
	_table_closest = denominator
	changed.emit()


## The folder the Output mode writes its stills and panoramas to (T-235), an absolute path, or "" until one is chosen.
func output_folder() -> String:
	return _output_folder


## Keeps the results folder (T-235). A path that is not absolute is ignored; emits [signal changed] only on a real change. The caller saves.
func set_output_folder(path: String) -> void:
	if not path.is_absolute_path() or path == _output_folder:
		return
	_output_folder = path
	changed.emit()


## The Blender program file the user chose (T-236 B), an absolute path, or "" to let the backend look for Blender.
func blender_path() -> String:
	return _blender_path


## Keeps the Blender path (T-236 B): an absolute path, or "" to clear it. Any other text is ignored; emits [signal changed] only on a
## real change. The caller saves.
func set_blender_path(path: String) -> void:
	var kept := path.strip_edges()
	if (not kept.is_empty() and not kept.is_absolute_path()) or kept == _blender_path:
		return
	_blender_path = kept
	changed.emit()


## The FFmpeg program file the user chose (T-236 B), an absolute path, or "" to let the backend look for FFmpeg.
func ffmpeg_path() -> String:
	return _ffmpeg_path


## Keeps the FFmpeg path (T-236 B), as [method set_blender_path] keeps Blender's.
func set_ffmpeg_path(path: String) -> void:
	var kept := path.strip_edges()
	if (not kept.is_empty() and not kept.is_absolute_path()) or kept == _ffmpeg_path:
		return
	_ffmpeg_path = kept
	changed.emit()


## The name a review topic or comment carries (T-230, `review.author`); empty until the user gives one, and the backend then writes
## "unknown".
func review_author() -> String:
	return _review_author


## One line of at most [constant REVIEW_AUTHOR_MAX] characters, trimmed: line breaks and other control characters become spaces.
## Emits [signal changed] only on a real change. The caller saves.
func set_review_author(author: String) -> void:
	var cleaned := clean_author(author)
	if cleaned == _review_author:
		return
	_review_author = cleaned
	changed.emit()


static func clean_author(author: String) -> String:
	var line := ""
	for character in author:
		line += " " if character.unicode_at(0) < 32 or character.unicode_at(0) == 127 else character
	return line.strip_edges().left(REVIEW_AUTHOR_MAX)


## The station-range breakpoints kept for the project `project_id` (T-214 B): `{track, stations}`, or an empty dictionary.
func quantity_breakpoints(project_id: String) -> Dictionary:
	var kept: Variant = _breakpoints.get(project_id)
	return (kept as Dictionary).duplicate(true) if kept is Dictionary else {}


## Keeps the breakpoints of `project_id`: the design `track` and its `stations`, finite and at most [constant BREAKPOINTS_MAX]; no
## stations or no track forget them. An id that is not a project id is ignored. Emits [signal changed] only on a real change. The
## caller saves.
func set_quantity_breakpoints(project_id: String, track: String, stations: PackedFloat64Array) -> void:
	if not is_project_key(project_id):
		return
	var kept := PackedFloat64Array()
	for station: float in stations:
		if is_finite(station) and kept.size() < BREAKPOINTS_MAX:
			kept.append(station)
	var next := {} if track.is_empty() or kept.is_empty() else {"track": track, "stations": kept}
	if quantity_breakpoints(project_id) == next:
		return
	if next.is_empty():
		_breakpoints.erase(project_id)
	elif _breakpoints.has(project_id) or _breakpoints.size() < BREAKPOINT_PROJECTS_MAX:
		_breakpoints[project_id] = next
	changed.emit()


## Where the files of the drawing `source_id` of `project_id` were last (F416), or an empty array.
func drawing_paths(project_id: String, source_id: String) -> PackedStringArray:
	return PackedStringArray(_drawings.get("%s_%s" % [project_id, source_id], PackedStringArray()))


## Keeps where a drawing's files are (F416). Ids that are none and paths that are not absolute are ignored; the oldest entry goes when
## there are too many. Emits [signal changed] only on a real change. The caller saves.
func set_drawing_paths(project_id: String, source_id: String, paths: PackedStringArray) -> void:
	if not is_project_key(project_id) or not is_project_key(source_id) or paths.is_empty():
		return
	for path in paths:
		if not path.is_absolute_path():
			return
	var key := "%s_%s" % [project_id, source_id]
	if _drawings.get(key) == paths:
		return
	_drawings.erase(key)
	_drawings[key] = paths
	while _drawings.size() > DRAWINGS_MAX:
		_drawings.erase(_drawings.keys()[0])
	changed.emit()


## Whether `key` may name a project in the file: letters, digits and dashes, as a project's id is.
static func is_project_key(key: String) -> bool:
	if key.is_empty() or key.length() > 64:
		return false
	for character in key:
		if not (character == "-" or (character >= "0" and character <= "9") or (character.to_lower() >= "a" and character.to_lower() <= "z")):
			return false
	return true


## The finished lessons of the tutorial (T-323), in the order they were finished.
func tour_finished() -> PackedStringArray:
	return PackedStringArray(_tour_finished)


func set_tour_finished(lessons: PackedStringArray) -> void:
	if lessons == _tour_finished:
		return
	_tour_finished = PackedStringArray(lessons)
	changed.emit()


## Whether the Start card has offered the tutorial to a new user already.
func tour_offered() -> bool:
	return _tour_offered


## The lesson and step at which the app was left to start again for VR, `lesson:step`; empty when it was not.
func tour_resume() -> String:
	return _tour_resume


func set_tour_resume(at: String) -> void:
	if at == _tour_resume:
		return
	_tour_resume = at
	changed.emit()


func set_tour_offered(on: bool) -> void:
	if on == _tour_offered:
		return
	_tour_offered = on
	changed.emit()


## Writes the file. False when memory-only or when the write fails (the caller may carry on: a preference
## that cannot be stored is not worth interrupting the user for).
func save() -> bool:
	if _path.is_empty():
		return false
	var config := ConfigFile.new()
	config.set_value(SECTION, "preset", String(_preset_id))
	if _opacity >= 0.0:
		config.set_value(SECTION, "panel_opacity", _opacity)
	config.set_value(SECTION, "terrain_source_boundaries", _source_boundaries)
	config.set_value(SECTION, "language", _language)
	if _theme != &"":
		config.set_value(SECTION, "theme", String(_theme))
	config.set_value(SECTION, "accent", String(_accent))
	config.set_value(SECTION, "chart_colours", String(_chart_colours))
	config.set_value(VIEW_SECTION, "mode", String(_view_mode))
	config.set_value(VIEW_SECTION, "quantity", String(_view_quantity))
	config.set_value(VIEW_SECTION, "scale", String(_view_scale))
	config.set_value(VIEW_SECTION, "look", String(_view_look))
	config.set_value(VIEW_SECTION, "show_overlays", _show_overlays)
	config.set_value(VIEW_SECTION, "ground_grid", _ground_grid)
	config.set_value(VIEW_SECTION, "terrain_opacity", _terrain_opacity)
	for of_mode: StringName in _draw_distances:
		config.set_value(VIEW_SECTION, _DISTANCE_KEY_PREFIX + of_mode, int(_draw_distances[of_mode]))
	config.set_value(RENDER_SECTION, "msaa", _msaa)
	config.set_value(RENDER_SECTION, "taa", _taa)
	config.set_value(RENDER_SECTION, "point_budget", _point_budget)
	config.set_value(RENDER_SECTION, "mesh_detail", _mesh_detail)
	for mode in DIAGNOSTIC_MODES:
		for key in DIAGNOSTIC_LIMIT_KEYS:
			config.set_value(DIAGNOSTICS_SECTION, "%s_%s" % [mode, key], float(_limits[mode][key]))
	for index in _recent.size():
		config.set_value(RECENT_SECTION, "%s%d" % [_RECENT_KEY_PREFIX, index], _recent[index])
	config.set_value(OVERPASS_SECTION, "endpoint", _overpass_endpoint)
	for index in _favourites.size():
		config.set_value(LIBRARY_SECTION, "%s%d" % [_FAVOURITE_KEY_PREFIX, index], _favourites[index])
	if not _junction_family.is_empty():
		config.set_value(JUNCTIONS_SECTION, "family", _junction_family)
	config.set_value(CORRIDOR_SECTION, "auto_rebuild", _corridor_auto_rebuild)
	if _sheet_list_width > 0.0:
		config.set_value(SHEETS_SECTION, "list_width", _sheet_list_width)
	if _issue_details_size.x > 0.0:
		config.set_value(CHECKS_SECTION, "details_width", _issue_details_size.x)
	if _issue_details_size.y > 0.0:
		config.set_value(CHECKS_SECTION, "details_height", _issue_details_size.y)
	config.set_value(XR_SECTION, "snap_deg", _xr_snap_deg)
	config.set_value(XR_SECTION, "smooth_turn", _xr_smooth_turn)
	config.set_value(XR_SECTION, "vignette", _xr_vignette)
	config.set_value(XR_SECTION, "text_scale", _xr_text_scale)
	config.set_value(XR_SECTION, "table_closest", _table_closest)
	for flag: StringName in _xr_flags:
		config.set_value(XR_SECTION, String(flag), _xr_flags[flag])
	for choice: StringName in _navigation:
		config.set_value(NAVIGATION_SECTION, String(choice), _navigation[choice])
	if not _output_folder.is_empty():
		config.set_value(OUTPUT_SECTION, "folder", _output_folder)
	if not _blender_path.is_empty():
		config.set_value(OUTPUT_SECTION, "blender", _blender_path)
	if not _ffmpeg_path.is_empty():
		config.set_value(OUTPUT_SECTION, "ffmpeg", _ffmpeg_path)
	if not _review_author.is_empty():
		config.set_value(REVIEW_SECTION, "author", _review_author)
	for key: String in _drawings:
		config.set_value(DRAWINGS_SECTION, key, JSON.stringify(Array(_drawings[key])))
	for project_id: String in _breakpoints:
		var kept: Dictionary = _breakpoints[project_id]
		config.set_value(QUANTITIES_SECTION, _BREAKPOINTS_KEY_PREFIX + project_id,
			JSON.stringify({"track": kept["track"], "stations": Array(kept["stations"])}))
	if not _tour_finished.is_empty():
		config.set_value(TOUR_SECTION, "finished", ",".join(_tour_finished))
	if not _tour_resume.is_empty():
		config.set_value(TOUR_SECTION, "resume", _tour_resume)
	if _tour_offered:
		config.set_value(TOUR_SECTION, "offered", true)
	var err := config.save(_path)
	if err != OK:
		push_warning("UserSettings: could not write %s (%s)" % [_path, error_string(err)])
	return err == OK


## Reads the file by hand instead of through [ConfigFile.load]: a damaged file makes ConfigFile print an engine
## error, and the contract here is that it never does anything visible. The file ConfigFile writes is plain
## `key = value` lines under `[interface]`; lines that are not that are skipped.
func _load() -> void:
	if not FileAccess.file_exists(_path):
		return
	var section := ""
	for raw_line in FileAccess.get_file_as_string(_path).split("\n"):
		var line := raw_line.strip_edges()
		if line.begins_with("["):
			section = line.trim_prefix("[").trim_suffix("]").strip_edges()
			continue
		if line.is_empty() or line.begins_with(";"):
			continue
		var equals := line.find("=")
		if equals < 1:
			continue
		var key := line.substr(0, equals).strip_edges()
		var value := line.substr(equals + 1).strip_edges()
		if section == RECENT_SECTION:
			_load_recent(key, value)
			continue
		if section == VIEW_SECTION:
			_load_view(key, value)
			continue
		if section == RENDER_SECTION:
			_load_render(key, value)
			continue
		if section == DIAGNOSTICS_SECTION:
			_load_diagnostics(key, value)
			continue
		if section == OVERPASS_SECTION:
			_load_overpass(key, value)
			continue
		if section == LIBRARY_SECTION:
			_load_library(key, value)
			continue
		if section == CORRIDOR_SECTION:
			if key == "auto_rebuild" and (value == "true" or value == "false"):
				_corridor_auto_rebuild = value == "true"
			continue
		if section == SHEETS_SECTION:
			if key == "list_width" and value.is_valid_float():
				set_sheet_list_width(value.to_float())
			continue
		if section == CHECKS_SECTION:
			if value.is_valid_float() and key == "details_width":
				set_issue_details_size(Vector2(value.to_float(), _issue_details_size.y))
			elif value.is_valid_float() and key == "details_height":
				set_issue_details_size(Vector2(_issue_details_size.x, value.to_float()))
			continue
		if section == JUNCTIONS_SECTION:
			if key == "family" and is_favourite_key(_unquoted(value)):
				_junction_family = _unquoted(value)
			continue
		if section == XR_SECTION:
			_load_xr(key, value)
			continue
		if section == NAVIGATION_SECTION:
			_load_navigation(StringName(key), value)
			continue
		if section == OUTPUT_SECTION:
			var kept: Variant = str_to_var(value) if value.begins_with("\"") else null
			if not kept is String or not (kept as String).is_absolute_path():
				continue
			if key == "folder":
				_output_folder = kept
			elif key == "blender":
				_blender_path = kept
			elif key == "ffmpeg":
				_ffmpeg_path = kept
			continue
		if section == QUANTITIES_SECTION:
			_load_breakpoints(key, value)
			continue
		if section == DRAWINGS_SECTION:
			_load_drawing(key, value)
			continue
		if section == TOUR_SECTION:
			if key == "finished":
				for lesson in _unquoted(value).split(",", false):
					if lesson.is_valid_identifier() and not _tour_finished.has(lesson):
						_tour_finished.append(lesson)
			elif key == "resume":
				_tour_resume = _unquoted(value)
			elif key == "offered":
				_tour_offered = value == "true"
			continue
		if section == REVIEW_SECTION:
			if key == "author":
				var parsed: Variant = str_to_var(value)
				if parsed is String:
					_review_author = clean_author(parsed)
			continue
		if section != SECTION:
			continue
		if key == "preset" and value.length() >= 2 and value.begins_with("\"") and value.ends_with("\""):
			var candidate := StringName(value.substr(1, value.length() - 2))
			if UiPreset.is_known(candidate):
				_preset_id = candidate
		elif key == "panel_opacity" and value.is_valid_float():
			var number := value.to_float()
			if is_finite(number):
				_opacity = UiPreset.clamp_opacity(number)
		elif key == "theme" and themes().has(StringName(_unquoted(value))):
			_theme = StringName(_unquoted(value))
		elif key == "accent" and CoypuLook.ACCENTS.has(StringName(_unquoted(value))):
			_accent = StringName(_unquoted(value))
		elif key == "chart_colours" and CoypuLook.PALETTES.has(StringName(_unquoted(value))):
			_chart_colours = StringName(_unquoted(value))
		elif key == "language" and LANGUAGES.has(_unquoted(value)):
			_language = _unquoted(value)
		elif key == "terrain_source_boundaries" and (value == "true" or value == "false"):
			_source_boundaries = value == "true"


## One line of the `[view]` section: a quoted name that [ViewState] knows, or nothing.
func _load_view(key: String, value: String) -> void:
	var text := _unquoted(value)
	if key == "mode" and ViewState.MODES.has(StringName(text)):
		_view_mode = StringName(text)
	elif key == "quantity" and ViewState.QUANTITIES.has(StringName(text)):
		_view_quantity = StringName(text)
	elif key == "scale" and ViewState.SCALES.has(StringName(text)):
		_view_scale = StringName(text)
	elif key == "terrain_opacity" and value.is_valid_float() and is_finite(value.to_float()):
		_terrain_opacity = clampf(value.to_float(), 0.0, 1.0)
	elif key == "look" and ViewState.LOOKS.has(StringName(text)):
		_view_look = StringName(text)
	elif key == "show_overlays" and (value == "true" or value == "false"):
		_show_overlays = value == "true"
	elif key == "ground_grid" and (value == "true" or value == "false"):
		_ground_grid = value == "true"
	elif key.begins_with(_DISTANCE_KEY_PREFIX) and value.is_valid_int():
		var of_mode := StringName(key.trim_prefix(_DISTANCE_KEY_PREFIX))
		if _draw_distances.has(of_mode) and value.to_int() == DrawDistance.clamp_m(value.to_int()):
			_draw_distances[of_mode] = value.to_int()


## One line of the `[xr]` section (T-237): a snap angle from [constant XR_SNAP_CHOICES], or `true` or `false` for the two switches.
func _load_xr(key: String, value: String) -> void:
	if key == "snap_deg" and value.is_valid_int() and XR_SNAP_CHOICES.has(value.to_int()):
		_xr_snap_deg = value.to_int()
	elif key == "smooth_turn" and (value == "true" or value == "false"):
		_xr_smooth_turn = value == "true"
	elif key == "vignette" and (value == "true" or value == "false"):
		_xr_vignette = value == "true"
	elif key == "text_scale" and value.is_valid_float() and XR_TEXT_SCALES.has(value.to_float()):
		_xr_text_scale = value.to_float()
	elif key == "table_closest" and value.is_valid_int() and TABLE_CLOSEST_CHOICES.has(value.to_int()):
		_table_closest = value.to_int()
	elif XR_FLAGS.has(StringName(key)) and (value == "true" or value == "false"):
		_xr_flags[StringName(key)] = value == "true"


## One line of the `[navigation]` section (T-328): a value of the type of its default.
func _load_navigation(key: StringName, value: String) -> void:
	match typeof(NAVIGATION.get(key)):
		TYPE_BOOL:
			if value == "true" or value == "false":
				_navigation[key] = value == "true"
		TYPE_INT:
			if value.is_valid_int() and (key != &"pin" or value.to_int() in range(NAVIGATION_PINS)):
				_navigation[key] = value.to_int()
		TYPE_FLOAT:
			if value.is_valid_float() and is_finite(value.to_float()):
				_navigation[key] = value.to_float()
		TYPE_STRING:
			_navigation[key] = _unquoted(value)


## One line of the `[render]` section: an MSAA count from [constant MSAA_CHOICES], or `true` or `false` for TAA.
func _load_render(key: String, value: String) -> void:
	if key == "msaa" and value.is_valid_int() and MSAA_CHOICES.has(value.to_int()):
		_msaa = value.to_int()
	elif key == "taa" and (value == "true" or value == "false"):
		_taa = value == "true"
	elif key == "point_budget" and value.is_valid_int() and value.to_int() >= 0:
		_point_budget = value.to_int()
	elif key == "mesh_detail" and value.is_valid_int() and value.to_int() >= 0:
		_mesh_detail = value.to_int()


## One line of the `[diagnostics]` section (T-144 C): `<mode>_<key> = <number>`, a finite number that is not negative, or nothing.
func _load_diagnostics(key: String, value: String) -> void:
	if not value.is_valid_float() or not is_finite(value.to_float()) or value.to_float() < 0.0:
		return
	for mode in DIAGNOSTIC_MODES:
		for limit_key in DIAGNOSTIC_LIMIT_KEYS:
			if key == "%s_%s" % [mode, limit_key]:
				_limits[mode][limit_key] = value.to_float()


## One line of the `[overpass]` section (T-154 C): `endpoint = "<address>"`, kept only when [method overpass_refusal] accepts it.
func _load_overpass(key: String, value: String) -> void:
	if key != "endpoint":
		return
	var url := _unquoted(value)
	if not url.is_empty() and overpass_refusal(url).is_empty():
		_overpass_endpoint = url


## The text inside a pair of double quotes, or "" when `value` is not quoted.
static func _unquoted(value: String) -> String:
	if value.length() >= 2 and value.begins_with("\"") and value.ends_with("\""):
		return value.substr(1, value.length() - 2)
	return ""


## One `file_<n>` line of the `[recent]` section: a quoted absolute path, kept once and up to [constant RECENT_MAX]. Anything
## else in the section is skipped.
func _load_recent(key: String, value: String) -> void:
	if not key.begins_with(_RECENT_KEY_PREFIX) or value.length() < 2 or not value.begins_with("\"") or not value.ends_with("\""):
		return
	var path: Variant = str_to_var(value)
	if not (path is String) or not (path as String).is_absolute_path() or _recent.has(path) or _recent.size() >= RECENT_MAX:
		return
	_recent.append(path)


## One `<project id>_<source id>` line of the `[drawings]` section (F416): a quoted JSON array of absolute paths.
func _load_drawing(key: String, value: String) -> void:
	var ids := key.split("_")
	var text: Variant = str_to_var(value) if value.begins_with("\"") else null
	var parsed: Variant = JSON.parse_string(text) if text is String else null
	if ids.size() != 2 or not parsed is Array:
		return
	var paths := PackedStringArray()
	for path: Variant in parsed:
		paths.append(str(path))
	set_drawing_paths(ids[0], ids[1], paths)


## One `breakpoints_<project id>` line of the `[quantities]` section (T-214 B): a quoted JSON object with a track and its stations.
func _load_breakpoints(key: String, value: String) -> void:
	if not key.begins_with(_BREAKPOINTS_KEY_PREFIX):
		return
	var text: Variant = str_to_var(value) if value.begins_with("\"") else null
	var parsed: Variant = JSON.parse_string(text) if text is String else null
	if not parsed is Dictionary or not (parsed as Dictionary).get("track") is String or not (parsed as Dictionary).get("stations") is Array:
		return
	var stations := PackedFloat64Array()
	for station: Variant in (parsed as Dictionary)["stations"]:
		if station is float or station is int:
			stations.append(float(station))
	set_quantity_breakpoints(key.trim_prefix(_BREAKPOINTS_KEY_PREFIX), String(parsed["track"]), stations)


## One `favourite_<n>` line of the `[library]` section (T-193): a quoted SHA-256, kept once and up to [constant FAVOURITES_MAX].
func _load_library(key: String, value: String) -> void:
	if not key.begins_with(_FAVOURITE_KEY_PREFIX):
		return
	var text := _unquoted(value)
	if is_favourite_key(text) and not _favourites.has(text) and _favourites.size() < FAVOURITES_MAX:
		_favourites.append(text)
