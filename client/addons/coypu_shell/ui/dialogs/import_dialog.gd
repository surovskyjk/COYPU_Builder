class_name ImportDialog
extends ConfirmationDialog
## "Import data..." (T-136 Part B; the context kinds are T-150 C): the five steps of ADR 0009, source, inspect, settings, import and
## result. The backend reads and checks each file (`import.inspect`) and imports it with exactly the settings the user
## confirmed (`import.run`); the client only shows the reports and sends what was entered. It never parses a data file.
##
## Rules this dialog enforces:
## - Every request is a coroutine that the UI awaits; nothing blocks. An `E_BUSY` reply is retried with backoff
##   ([method busy_backoff_sec]) through the [member wait] seam, at most [constant MAX_BUSY_RETRIES] times.
## - A setting the user did not touch is sent as the backend suggested it, `null` included. The settings dictionary
##   is kept whole and each field writes only its own key. A number is never rounded, snapped or clamped on the way
##   through: every number is a [NumberField], which keeps the exact float.
## - The primary button is disabled only with a stated reason ([method reason_for_step]), shown as its tooltip and in
##   the hint line. Enter in the name field, or in a chosen CRS, presses the enabled primary button; Enter in a number
##   only confirms it.
## - The window fits the screen: after each step change it is resized to its contents and centred, never taller than
##   [constant SCREEN_SHARE] of the screen. Long reports and settings scroll.
## - A closed window does not stop an import: its outcome is reported in the status bar ([signal EventBus.status_message]).
## - Every failure is one plain sentence ([method plain_error]); raw backend codes never reach the user.

## A re-import finished (T-156 B1): the `import.run` result (with its `changes` report) and the source's overrides as they stood before the
## run, so the report can name each one the re-import dropped.
signal reimported(result: Dictionary, overrides: Array)
## "New project…" on the Source step, which offers it while no project is open (T-301).
signal new_project_requested

const STEP_SOURCE := 1
const STEP_INSPECT := 2
const STEP_SETTINGS := 3
const STEP_IMPORT := 4
const STEP_RESULT := 5

const ORDER_CHOICES: Array[String] = ["auto", "EN", "NE"]
## The DXF height modes (T-183, Part C): null is the default rule of the backend, and the rest are `ImportSettings.height_mode`.
const HEIGHT_MODE_CHOICES := [null, "file", "drape", "flat"]
const CLIP_CORRIDOR := 0
const CLIP_BBOX := 1
const CLIP_NONE := 2
const KIND_CHOICES: Array[String] = ["terrain", "imagery", "buildings", "vegetation", "water", "models", "pointcloud", "reality_mesh"]
## The context kinds (T-150): vector data, whose settings are the vector ones (no resolution, no no-data value). An IFC model
## (`models`, T-246) is not one: its file says what it holds, and its products are objects, not features.
const VECTOR_KINDS: Array[String] = ["buildings", "vegetation", "water"]
## "Import as" on step 1: the empty kind is Detect, which sends no `kind` to `import.inspect`.
const IMPORT_AS_CHOICES: Array[String] = ["", "terrain", "imagery", "buildings", "vegetation", "water", "models", "pointcloud", "reality_mesh"]
## The backend key of the inspection's warning for an IFC model without a map conversion (io-ifc, T-226): such a model is
## placed at an insertion point the user gives (T-246).
const NO_MAP_CONVERSION_KEY := "ifc.no_map_conversion"
## The largest coordinate of an insertion point, and the largest turn, as `coypu_model/sources.py` checks them.
const PLACE_DELAY_SEC := 0.25
const INSERTION_MAX_M := 1.0e8
## The up axis of a photogrammetric mesh (T-319): the format's own, or the one the user names.
const UP_AXIS_CHOICES := [null, "Z", "Y"]
const ROTATION_MAX_DEG := 360.0
## The counts of a multi-table file (a GeoPackage) are `layer:<name>`; a file with one table shows no layer checklist.
const LAYER_COUNT_PREFIX := "layer:"

const MAX_BUSY_RETRIES := 8
const BUSY_BACKOFF_START_SEC := 0.5
const BUSY_BACKOFF_MAX_SEC := 4.0
const INSPECT_TIMEOUT_SEC := 300.0
const IMPORT_TIMEOUT_SEC := 1800.0
const CORRIDOR_DEFAULT_M := 250.0
const UNIT_SUFFIX := "m"
const DEGREE_SUFFIX := "°"
const RESOLUTION_DEFAULT_M := 1.0
const NODATA_DEFAULT := -9999.0
## The backend keys of the warning for a source with no declared CRS (io-gis `import.no_crs`, and `import.no_crs_files` when
## it names files). The red notice says the same, so the report skips that warning while it shows the notice.
const NO_CRS_KEYS := ["import.no_crs", "import.no_crs_files"]
## The backend keys of the sentences that already point to Settings, so the server hint is not added to them.
const SETTINGS_POINTING_KEYS := ["osm.bad_gateway"]
## The backend's transformation for a source already in the project's CRS (`io/sources/runner.py`): none was applied.
const NO_TRANSFORMATION := "none"
const SCREEN_SHARE := 0.9
## The least a scrolling page part is given, however little room the screen leaves.
const PAGE_MIN_PX := 120
## The most fit passes one fit makes, a frame apart: the first measures, a second settles the wrapped labels.
const PAGE_SETTLE_PASSES := 3
const SETTINGS_PAGE_WIDTH := 740
## The title of an online source, in the size of the theme's panel titles, so it reads above its muted description.
const PROVIDER_TITLE_PX := 15
## The unchecked radio of an online source: a ring in this grey, which shows on the light and the dark theme alike (the
## theme's own radio is dark, so it disappears on the dark one).
const RADIO_RING_COLOUR := Color(0.6039, 0.6549, 0.7098)
const RADIO_RING_PX := 18
const LABEL_COLUMN_PX := 170
const WRAP_MIN_PX := 320
const NUMBER_MIN_PX := 120
const NODATA_TEXT_MIN_PX := 320
## The largest buffer the client accepts, as `domain/sources.py` does.
const BUFFER_MAX_M := 5000.0
## The vegetation settings (T-155 Part B, launch note 2): the backend's defaults and the bounds of each. The notes and the reasons
## are the words the dialog shows.
const NEAR_BAND_DEFAULT_M := 150.0
const NEAR_BAND_MAX_M := 1000.0
const TREE_SPACING_DEFAULT_M := 7.0
const TREE_SPACING_MIN_M := 3.0
const TREE_SPACING_MAX_M := 30.0
## The backend's placeholder for a source whose licence is not known (`io/sources/runner.py: UNKNOWN_LICENCE`). It is
## shown as an empty field, so it is never sent back as a licence.
const UNKNOWN_LICENCE := "unknown"
## The failures after which the backend may still finish a run it was given (a time-out, a lost connection).
const UNCERTAIN_CODES: Array[String] = ["E_TIMEOUT", "E_DISCONNECTED"]
## The longest stored request a re-import reads (T-156 B2): the request is untrusted input, and a larger one is not offered.
const STORED_QUERY_LIMIT := 16384
const OSM_PROVIDER_ID := "osm-overpass"
static func step_names() -> Array[String]:
	return [TranslationServer.translate("Source"), TranslationServer.translate("Inspect"), TranslationServer.translate("Settings"), TranslationServer.translate("Import", "import step"), TranslationServer.translate("Result")]


static func order_titles() -> Array[String]:
	return [TranslationServer.translate("Auto"), TranslationServer.translate("East-North"), TranslationServer.translate("North-East")]


static func clip_titles() -> Array[String]:
	return [TranslationServer.translate("Corridor"), TranslationServer.translate("Bounding box"), TranslationServer.translate("None", "clip")]


static func kind_titles() -> Array[String]:
	return [TranslationServer.translate("Terrain"), TranslationServer.translate("Imagery"), TranslationServer.translate("Buildings"), TranslationServer.translate("Vegetation"), TranslationServer.translate("Water"), TranslationServer.translate("Models"), TranslationServer.translate("Point cloud"), TranslationServer.translate("Photogrammetric mesh")]


static func import_as_titles() -> Array[String]:
	return [
		TranslationServer.translate("Detect from the files"), TranslationServer.translate("Terrain (heights)"), TranslationServer.translate("Imagery (orthophoto)"),
		TranslationServer.translate("Buildings"), TranslationServer.translate("Vegetation"), TranslationServer.translate("Water"), TranslationServer.translate("Models"),
		TranslationServer.translate("Point cloud (scan)"), TranslationServer.translate("Photogrammetric mesh"),
	]


static func box_captions() -> Array[String]:
	return [TranslationServer.translate("Min E"), TranslationServer.translate("Min N"), TranslationServer.translate("Max E"), TranslationServer.translate("Max N")]


static func format_labels() -> Dictionary:
	return {
		"las": TranslationServer.translate("LAS point cloud"),
		"las-cloud": TranslationServer.translate("LAS point cloud"),
		"obj-mesh": TranslationServer.translate("Photogrammetric mesh (OBJ)"),
		"glb-mesh": TranslationServer.translate("Photogrammetric mesh (GLB)"),
		"text-cloud": TranslationServer.translate("Text file of points"),
		"geotiff": TranslationServer.translate("GeoTIFF raster"),
		"landxml-surface": TranslationServer.translate("LandXML surface"),
		"raster-image": TranslationServer.translate("Georeferenced image"),
		"wmts-descriptor": TranslationServer.translate("ČÚZK orthophoto service (.wmts)"),
		"cuzk-ortho-sheet": TranslationServer.translate("ČÚZK orthophoto sheet"),
		"gpkg": TranslationServer.translate("GeoPackage"),
		"geojson": TranslationServer.translate("GeoJSON"),
		"shapefile": TranslationServer.translate("Shapefile"),
		"osm-xml": TranslationServer.translate("OSM XML"),
		"ifc": TranslationServer.translate("IFC model"),
		"wms-descriptor": TranslationServer.translate("ČÚZK cadastral map service (.wms)"),
		"cuzk-parcels": TranslationServer.translate("ČÚZK parcels"),
		"cityjson": TranslationServer.translate("CityJSON city model"),
		"citygml": TranslationServer.translate("CityGML city model"),
		"inspire-bu": TranslationServer.translate("INSPIRE buildings"),
	}


## The layers of a map service (T-259), by the key the backend counts them under: a service layer has no feature count, so its row
## gives only this name.
static func service_layer_titles() -> Dictionary:
	return {
		"parcel_boundaries": TranslationServer.translate("Parcel boundaries"),
		"parcel_numbers": TranslationServer.translate("Parcel numbers"),
		"buildings": TranslationServer.translate("Buildings"),
	}


## The standard classification names of the LAS 1.4 specification (ASPRS). These are display labels only. Codes 8 and 12
## are reserved in LAS 1.4 and have no name, so they show only their number.
static func class_names() -> Dictionary:
	return {
		0: TranslationServer.translate("Created, never classified"),
		1: TranslationServer.translate("Unclassified"),
		2: TranslationServer.translate("Ground"),
		3: TranslationServer.translate("Low Vegetation"),
		4: TranslationServer.translate("Medium Vegetation"),
		5: TranslationServer.translate("High Vegetation"),
		6: TranslationServer.translate("Building"),
		7: TranslationServer.translate("Low Point (noise)"),
		9: TranslationServer.translate("Water"),
		10: TranslationServer.translate("Rail"),
		11: TranslationServer.translate("Road Surface"),
		13: TranslationServer.translate("Wire - Guard (Shield)"),
		14: TranslationServer.translate("Wire - Conductor (Phase)"),
		15: TranslationServer.translate("Transmission Tower"),
		16: TranslationServer.translate("Wire-structure Connector"),
		17: TranslationServer.translate("Bridge Deck"),
		18: TranslationServer.translate("High Noise"),
	}



## `func(method: String, params: Dictionary) -> IpcEnvelope` (a coroutine). Tests replace it with a fake backend; the
## two pickers get the same callable.
var requester: Callable = _backend_request:
	set(value):
		requester = value
		_share_requester()

## `func(seconds: float)` (a coroutine): the backoff between retries. Tests record the calls instead of sleeping.
var wait: Callable = _pause

## The rectangle the window must fit. Empty means the root viewport's visible rectangle; the tests set 1280 x 720.
var screen_rect := Rect2i()

var _alignments: Array[Dictionary] = []
var _readers: Array[Dictionary] = []
var _files := PackedStringArray()
var _step := STEP_SOURCE
var _report: Dictionary = {}
var _inspect_error := ""
var _source_error := ""
var _settings: Dictionary = {}
var _suggested_classes: Variant = null
var _initial_ticks: Array[int] = []
var _format_id := ""
var _kind := "terrain"
var _auto_name := ""
var _busy := false
var _import_running := false
## The `job_id` of the inspection or import request in flight (T-163 Part B), "" when none is.
var _job_id := ""
## Cancel was pressed while a job ran: `job.cancel` is sent and the window shows "Stopping…" until the request ends.
var _stopping := false
var _busy_text := ""
var _elapsed_sec := 0.0
var _settings_error := ""
var _outcome_unseen := false
var _result: Dictionary = {}
var _result_licence := ""
var _result_attribution := ""
var _populating := false
var _bbox_edited := false
var _nodata_suggested: Variant = null
var _nodata_edited := false
var _fit_queued := false
var _fits_running := 0
## The scrolling page parts (report, Settings, result), whose heights [method _fit_now] sets from the screen.
var _scroll_pages: Array[ScrollContainer] = []
## The online sources of `import.formats`, and the one chosen ("" when the source is files).
var _providers: Array[Dictionary] = []
var _provider_id := ""
var _provider_title := ""
var _provider_query: Dictionary = {}
## The Overpass server an OpenStreetMap source is queried from (T-154 C): the Settings value, sent with its query.
var overpass_endpoint := UserSettings.OVERPASS_DEFAULT_ENDPOINT
## The existing sources of this kind and format (`source.list`), and the re-import chosen from them ("" for none).
var _sources: Array[Dictionary] = []
var _reimport_of := ""
## Re-import of a file source (T-156 B1): the re-import is locked to `_reimport_of`; the source whose files the native dialog is choosing
## ("" when none); and the settings `source.get` gave, which the inspection keeps in place of the suggestion.
var _reimport_locked := false
var _reimport_pending := ""
var _reimport_settings: Dictionary = {}
var _reimport_name := ""
## Set when the user types in a field: a typed value wins over the prefill of a re-import or a hint.
var _attribution_edited := false
var _licence_edited := false
## Set when the user types in Name: a typed name wins over the re-import source's name and the automatic one.
var _name_edited := false
## Set when `import.formats` failed, so the online list says it could not be read rather than that none exist.
var _providers_failed := false
## The one radio group of the online list: one source is chosen at a time.
var _provider_group := ButtonGroup.new()

var _column: VBoxContainer
var _pages: Array[Control] = []
var _step_labels: Array[Label] = []
## The row of step names above the pages. An online source's re-import shows no steps, only its run and its result (T-156 B2, fix round 1).
var _steps_row: Control = null
var _hint: Label
var _back: Button
var _online: Button
var _import_as: OptionButton
var _file_dialog: FileDialog
var _files_label: Label
var _source_error_label: Label
var _new_project: Button
var _inspect_busy: Label
var _report_box: VBoxContainer
var _import_busy: Label
var _result_box: VBoxContainer
var _settings_error_label: Label
var _horizontal: CrsPicker
var _vertical: CrsPicker
var _order: OptionButton
var _order_note: Label
var _linear_row: Control
var _dxf_box: VBoxContainer
var _dxf_preview: DxfPreview
var _drawing_unit: NumberField
var _height_mode: OptionButton
var _flat_row: Control
var _flat_height: NumberField
var _label_attribute: LineEdit
var _height_attribute: LineEdit
var _model_box: VBoxContainer
var _model_crs_note: Label
var _insertion_row: Control
var _up_axis: OptionButton  # T-319
var _up_axis_row: Control
var _place_turn := 0       # the latest question where the mesh lies: an older answer is not taken
var _place_asked := false  # its answer is on the way
var _place_problem := ""   # why these settings cannot place the mesh, or ""
var _insertion: Array[NumberField] = []
var _insertion_note: Label
var _rotation_row: Control
var _rotation: NumberField
var _unit: NumberField
var _clip: OptionButton
var _corridor_box: VBoxContainer
var _buffer: NumberField
var _row_station: HBoxContainer
var _station_check: CheckBox
var _station_from: NumberField
var _station_to: NumberField
var _bbox_box: VBoxContainer
var _bbox: Array[NumberField] = []
var _bbox_note: Label
var _row_classes: HBoxContainer
var _class_box: VBoxContainer
var _class_checks: Array[CheckBox] = []
var _row_resolution: HBoxContainer
var _resolution_check: CheckBox
var _resolution: NumberField
var _row_layers: HBoxContainer
var _layer_box: VBoxContainer
var _layer_checks: Array[CheckBox] = []
var _row_nodata: HBoxContainer
var _nodata_check: CheckBox
var _nodata: NumberField
var _kind_choice: OptionButton
var _kind_text: Label
var _kind_note: Label
var _kind_definition_note: Label
var _name_field: LineEdit
var _name_row: HBoxContainer
var _storage := ImportStorageBox.new()  # T-312: where the files are kept
var _storage_row: HBoxContainer
var _storage_store: ReferenceStore
var _import_as_row: HBoxContainer
var _provider_scroll: ScrollContainer
var _provider_box: VBoxContainer
var _provider_kind_row: HBoxContainer
var _provider_kind: OptionButton
## Provider id -> its toggle button, and -> the notices shown while it is the chosen one.
var _provider_rows: Dictionary = {}
var _provider_notices: Dictionary = {}
var _reimport: OptionButton
var _reimport_row: HBoxContainer
var _attribution: LineEdit
var _attribution_row: HBoxContainer
var _licence: LineEdit
var _licence_row: HBoxContainer
var _near_band: NumberField
var _row_near_band: VBoxContainer
var _tree_spacing: NumberField
var _row_tree_spacing: VBoxContainer
var _max_total: NumberField
var _row_max_total: HBoxContainer
var _max_total_note: Label
var _clip_note: Label
var _reimport_note: Label
var _source_intro: Label
var _import_as_note: Label
var _settings_reimport_note: Label
var _attribution_note: Label
var _licence_note: Label


func _init() -> void:
	title = tr("Import data")
	ok_button_text = tr("Next")
	cancel_button_text = tr("Cancel")
	dialog_hide_on_ok = false
	min_size = Vector2i(780, 0)
	exclusive = true
	set_process(false)
	_build()
	confirmed.connect(_on_confirmed)
	custom_action.connect(_on_custom_action)
	canceled.connect(_on_canceled)
	EventBus.project_changed.connect(_refresh_buttons)


func _process(delta: float) -> void:
	_elapsed_sec += delta
	_update_busy_labels()


# --- static helpers (pure; unit-tested) ------------------------------------------------------------------------

## Backoff before the retry after the `attempt`-th (0-based) `E_BUSY`: 0.5 s, doubling, capped at 4 s.
static func busy_backoff_sec(attempt: int) -> float:
	return minf(BUSY_BACKOFF_MAX_SEC, BUSY_BACKOFF_START_SEC * pow(2.0, attempt))


## One plain sentence, with the next step, for a backend error. The raw message is used only for the one case
## whose text the backend wrote for the user (`E_BAD_PARAMS`).
static func plain_error(code: String, message: String) -> String:
	match code:
		"E_CRS_REQUIRED":
			return TranslationServer.translate("This file declares no coordinate system — choose one")
		"E_BAD_PARAMS":
			if message.strip_edges().is_empty():
				return TranslationServer.translate("Those settings cannot be used — check them and try again.")
			return message.strip_edges()
		"E_NO_PROJECT":
			return TranslationServer.translate("Open or create a project first")
		"E_NOT_FOUND":
			return TranslationServer.translate("A file could not be found — choose it again")
		"E_EMPTY":
			return TranslationServer.translate("Nothing of this data lies inside the clip — widen the clip or choose none")
		"E_BUSY":
			return TranslationServer.translate("The calculation service stayed busy — try again in a moment.")
		"E_INTERNAL":
			return TranslationServer.translate("Something went wrong in the calculation — the log has the details")
		"E_DISCONNECTED":
			return TranslationServer.translate("The calculation service is not running — wait for it to reconnect, then try again")
		"E_TIMEOUT", "E_CLIENT_TIMEOUT":
			return TranslationServer.translate("The calculation service did not answer in time — try again, or import fewer files")
	return TranslationServer.translate("The import failed — try again; if it repeats, check the calculation service log")


## The label of a reader's format for people, falling back to its id in capitals.
static func format_label(format_id: String) -> String:
	if format_labels().has(format_id):
		return String(format_labels()[format_id])
	return format_id.to_upper()


## What "Auto" means for a format: LandXML is read as North, East; the other readers as East, North.
static func auto_order_text(format_id: String) -> String:
	var order := TranslationServer.translate("North, East") if format_id.begins_with("landxml") else TranslationServer.translate("East, North")
	return TranslationServer.translate("Auto reads %s as %s.") % [format_label(format_id), order]


## A point class for people: its code and its standard name, or only its code when the name is not standard.
static func class_label(code: int) -> String:
	if class_names().has(code):
		return TranslationServer.translate("%s %s") % [Fmt.count(code), String(class_names()[code])]
	return str(code)


## The extent as E and N ranges. It has no unit: the file's own coordinate system decides it (metres or degrees).
## Values of 1,000 or more show one decimal; smaller ones (degrees) show six.
static func extent_text(extent: Variant) -> String:
	if not (extent is Array) or (extent as Array).size() != 4:
		return TranslationServer.translate("Not known")
	var values: Array = extent
	return TranslationServer.translate("E %s to %s, N %s to %s") % [
		_coordinate_text(float(values[0])), _coordinate_text(float(values[2])),
		_coordinate_text(float(values[1])), _coordinate_text(float(values[3])),
	]


## The status-bar line for a successful import.
static func summary_of(result: Dictionary, kind: String) -> String:
	var added := int(result.get("added", 0))
	return TranslationServer.translate("Imported 1 %s source \"%s\" (%s %s added)") % [
		kind, String(result.get("name", "")), Fmt.count(added), TranslationServer.translate_plural("object", "objects", added),
	]


## A raster's size in words: its pixels and its bands.
static func raster_text(counts: Dictionary) -> String:
	var bands := int(counts.get("bands", 1))
	return TranslationServer.translate("%s × %s pixels, %s") % [Fmt.count(int(counts["width"])), Fmt.count(int(counts["height"])),
		TranslationServer.translate_plural("%s band", "%s bands", bands) % Fmt.count(bands)]


## A copy of the backend's suggested settings with every key present and the types the wire expects: point classes
## are whole numbers (JSON numbers arrive as floats), and the optional numbers are `null` when unset.
static func normalised_settings(raw: Dictionary) -> Dictionary:
	return {
		"horizontal_crs": _text_or_null(raw.get("horizontal_crs")),
		"vertical_crs": _text_or_null(raw.get("vertical_crs")),
		"coordinate_order": String(raw.get("coordinate_order", "auto")),
		"linear_unit_m": float(raw.get("linear_unit_m", 1.0)),
		"clip": raw.get("clip"),
		"point_classes": _whole_numbers_or_null(raw.get("point_classes")),
		"display_resolution_m": _number_or_null(raw.get("display_resolution_m")),
		"nodata": _number_or_null(raw.get("nodata")),
		"near_band_m": float(raw.get("near_band_m", NEAR_BAND_DEFAULT_M)),
		"tree_spacing_m": float(raw.get("tree_spacing_m", TREE_SPACING_DEFAULT_M)),
	}.merged(_insertion_settings(raw))


## The settings only a drawing has (T-283), those `raw` holds: a re-import keeps its unit, its heights, its layers and the move made by
## picked points.
static func drawing_settings(raw: Dictionary) -> Dictionary:
	var kept := {}
	for key: String in ["drawing_unit_m", "height_mode", "flat_height_m", "label_attribute", "height_attribute", "layers", "hidden_layers", "placement"]:
		if raw.get(key) != null:
			kept[key] = raw[key]
	return kept


## The insertion of an IFC model (T-246), kept only when `raw` holds it: a re-import sends back the point and the turn its source
## was imported with. The point is three floats or null.
static func _insertion_settings(raw: Dictionary) -> Dictionary:
	var kept := {}
	if raw.has("insertion_point"):
		var point: Variant = raw["insertion_point"]
		kept["insertion_point"] = [float(point[0]), float(point[1]), float(point[2])] if point is Array and (point as Array).size() == 3 else null
	if raw.has("insertion_rotation_deg"):
		kept["insertion_rotation_deg"] = float(raw["insertion_rotation_deg"])
	if raw.get("up_axis") != null:  # a photogrammetric mesh's (T-319)
		kept["up_axis"] = String(raw["up_axis"])
	return kept


## Whether an inspection report of an IFC model says the file has a map conversion: the report then carries no
## [constant NO_MAP_CONVERSION_KEY] warning (T-246). Only a `models` report is asked.
static func has_map_conversion(report: Dictionary) -> bool:
	for ref: Variant in report.get("warning_refs", []):
		if ref is Dictionary and String((ref as Dictionary).get("key", "")) == NO_MAP_CONVERSION_KEY:
			return false
	return true


static func _coordinate_text(value: float) -> String:
	return Fmt.number(value, 1) if absf(value) >= 1000.0 else Fmt.number(value, 6)


## A licence as people read it: the backend's placeholder for an unknown licence is no licence at all.
static func _known_licence(licence: String) -> String:
	return "" if licence == UNKNOWN_LICENCE else licence


static func _text_or_null(value: Variant) -> Variant:
	if value == null or String(value).is_empty():
		return null
	return String(value)


static func _number_or_null(value: Variant) -> Variant:
	if value == null:
		return null
	return float(value)


static func _whole_numbers_or_null(value: Variant) -> Variant:
	if not (value is Array):
		return null
	var codes: Array[int] = []
	for code: Variant in value:
		codes.append(int(code))
	return codes


# --- accessors for the tests and the capture driver --------------------------------------------------------------

## The step shown now, 1 to 5 (see [method step_names]).
func step() -> int:
	return _step


func primary_button() -> Button:
	return get_ok_button()


func back_button() -> Button:
	return _back


func hint_label() -> Label:
	return _hint


func online_button() -> Button:
	return _online


func import_as_choice() -> OptionButton:
	return _import_as


func horizontal_picker() -> CrsPicker:
	return _horizontal


func vertical_picker() -> CrsPicker:
	return _vertical


func order_choice() -> OptionButton:
	return _order


func unit_field() -> NumberField:
	return _unit


func clip_choice() -> OptionButton:
	return _clip


func corridor_box() -> Control:
	return _corridor_box


func bbox_box() -> Control:
	return _bbox_box


func buffer_field() -> NumberField:
	return _buffer


func station_row() -> Control:
	return _row_station


func station_check() -> CheckBox:
	return _station_check


func station_from_field() -> NumberField:
	return _station_from


func station_to_field() -> NumberField:
	return _station_to


## The four bounding-box fields in the order min E, min N, max E, max N.
func bbox_fields() -> Array[NumberField]:
	return _bbox


func class_checks() -> Array[CheckBox]:
	return _class_checks


func classes_row() -> Control:
	return _row_classes


## The layer checklist of a file with more than one table (empty for one table or none), one box per `layer:<name>`.
func layer_checks() -> Array[CheckBox]:
	return _layer_checks


func layers_row() -> Control:
	return _row_layers


func resolution_row() -> Control:
	return _row_resolution


func resolution_check() -> CheckBox:
	return _resolution_check


func resolution_field() -> NumberField:
	return _resolution


func nodata_row() -> Control:
	return _row_nodata


func nodata_check() -> CheckBox:
	return _nodata_check


## The no-data value: the exact float, edited by hand when the user types.
func nodata_field() -> NumberField:
	return _nodata


func kind_choice() -> OptionButton:
	return _kind_choice


## The kind as text, shown in place of the choice where the reader takes only one kind.
func kind_text() -> Label:
	return _kind_text


## The note under the kind: why the kind is fixed, or how to choose another one.
func kind_note() -> Label:
	return _kind_note


## The static note under the kind, which says what terrain and imagery are: shown only beside the terrain and imagery choice.
func kind_definition_note() -> Label:
	return _kind_definition_note


func name_field() -> LineEdit:
	return _name_field


## The kind the source is imported as: the report's, or the online source's.
func kind() -> String:
	return _kind


## The chosen online source's id, or "" when the source is files.
func provider_id() -> String:
	return _provider_id


## The query the online source is inspected with: its default query, with the download limit as the user has set it. The
## clip is merged in only when the import runs, from the Settings clip ([method _run_query]).
func provider_query() -> Dictionary:
	return _provider_query.duplicate(true)


func import_as_row() -> Control:
	return _import_as_row


## The toggle that chooses online source `provider_id` on the source step, or null when there is no such source.
func provider_button(provider_id_text: String) -> Button:
	return _provider_rows.get(provider_id_text) as Button


func provider_scroll() -> Control:
	return _provider_scroll


## The kind choice of an online source that supplies several kinds (T-154 C), and its row, for the dialog's tests.
func provider_kind_choice() -> OptionButton:
	return _provider_kind


func provider_kind_row() -> Control:
	return _provider_kind_row


## How many online sources `import.formats` listed. Zero when the list failed or was empty.
func provider_count() -> int:
	return _providers.size()


## Whether the notices of online source `provider_id_text` are shown: true only while it is the chosen one.
func provider_notices_visible(provider_id_text: String) -> bool:
	var notices: Variant = _provider_notices.get(provider_id_text)
	return notices is Control and (notices as Control).visible


## The text of every label in the online list, in order: the sources' descriptions and licences, or the one sentence that
## says the list is empty or could not be read.
func provider_list_texts() -> PackedStringArray:
	var texts := PackedStringArray()
	_collect_texts(_provider_box, texts)
	return texts


func clip_note() -> Label:
	return _clip_note


func reimport_note() -> Label:
	return _reimport_note


func attribution_note() -> Label:
	return _attribution_note


func licence_note() -> Label:
	return _licence_note


## The Source step's line under its buttons: the chosen files or online source, or "Nothing chosen yet.".
func source_summary() -> String:
	return _files_label.text


func reimport_choice() -> OptionButton:
	return _reimport


func reimport_row() -> Control:
	return _reimport_row


func attribution_field() -> LineEdit:
	return _attribution


func attribution_row() -> Control:
	return _attribution_row


func licence_field() -> LineEdit:
	return _licence


func licence_row() -> Control:
	return _licence_row


## The row of the Name field, with its hint: where it sits in the settings form depends on the fit (review fix 2, F1).
func name_row() -> Control:
	return _name_row


## The download limit of an online source (`max_total_mb`), in MB.
func max_total_field() -> NumberField:
	return _max_total


func max_total_row() -> Control:
	return _row_max_total


func max_total_note() -> Label:
	return _max_total_note


func is_busy() -> bool:
	return _busy or _import_running


## Whether Cancel has asked the backend to stop the running request, and the window waits for it to end (T-163 Part B).
func is_stopping() -> bool:
	return _stopping


## The `job_id` of the request in flight, "" when none is.
func job_id() -> String:
	return _job_id


## The busy line the current step shows ("" when none shows): what runs, and for how long.
func busy_line() -> String:
	if _inspect_busy.visible:
		return _inspect_busy.text
	if _import_busy.visible:
		return _import_busy.text
	return ""


## The text of every label in the inspection report, in order (the no-CRS notice among them).
func report_texts() -> PackedStringArray:
	var texts := PackedStringArray()
	_collect_texts(_report_box, texts)
	return texts


## The text of every label on the result page, in order.
func result_texts() -> PackedStringArray:
	var texts := PackedStringArray()
	_collect_texts(_result_box, texts)
	return texts


## The one sentence the dialog shows for the failure of the current step, or "".
func error_text() -> String:
	if not _settings_error.is_empty():
		return _settings_error
	if not _inspect_error.is_empty():
		return _inspect_error
	return _source_error


## Whether the Settings page shows its error line.
func settings_error_shown() -> bool:
	return _settings_error_label.visible


## The settings as they would be sent now.
func settings_snapshot() -> Dictionary:
	return _settings.duplicate(true)


## The file filters of the native dialog: one per reader, then "All supported", from `import.formats`.
func file_filters(only_format_id: String = "") -> PackedStringArray:
	var filters := PackedStringArray()
	var every := PackedStringArray()
	for reader in _readers:
		if not only_format_id.is_empty() and String(reader.get("format_id", "")) != only_format_id:
			continue
		var patterns := PackedStringArray()
		var suffixes: Array = reader.get("suffixes", [])
		for suffix: Variant in suffixes:
			var pattern := "*" + String(suffix)
			patterns.append(pattern)
			if not every.has(pattern):
				every.append(pattern)
		if not patterns.is_empty():
			filters.append("%s ; %s" % [", ".join(patterns), format_label(String(reader.get("format_id", "")))])
	if not every.is_empty():
		filters.insert(0, ", ".join(every) + " ; " + tr("All supported"))
	return filters


## Chooses the files (the native dialog's `files_selected` calls this). Paths are absolute. A different list clears the
## report, so the next Next inspects again; the same list keeps it.
func set_files(paths: PackedStringArray) -> void:
	if paths != _files or not _provider_id.is_empty():
		_clear_report()
	_provider_id = ""
	_provider_title = ""
	_provider_query = {}
	_refresh_provider_kinds()
	_files = paths.duplicate()
	_source_error = ""
	_source_error_label.text = ""
	_source_error_label.visible = false
	_refresh_source_page()
	if not _reimport_pending.is_empty():
		_adopt_reimport(_reimport_pending)


## Chooses online source `provider_id` from `import.formats` (the toggle of its row does the same). Its kind and default
## query are taken from the source, and any files or report it replaces are dropped. Choosing the source already chosen
## changes nothing.
func choose_provider(provider_id_text: String) -> void:
	var info := _provider_info(provider_id_text)
	if info.is_empty() or provider_id_text == _provider_id:
		_refresh_provider_rows()
		return
	_clear_report()
	_provider_id = provider_id_text
	_provider_title = String(info.get("title", provider_id_text))
	var default_query: Variant = info.get("default_query", {})
	_provider_query = (default_query as Dictionary).duplicate(true) if default_query is Dictionary else {}
	var kinds: Array = info.get("kinds", [])
	_kind = String(kinds[0]) if not kinds.is_empty() else "terrain"
	_files = PackedStringArray()
	_source_error = ""
	_source_error_label.text = ""
	_source_error_label.visible = false
	_refresh_provider_kinds()
	_refresh_source_page()


## Shows the list of online sources (the Source step's "Online source" button does the same).
func show_online_sources() -> void:
	_provider_scroll.visible = true
	_fit_later()


## Chooses the existing source at `index` of the re-import selector (0 is "— none —") and prefills the attribution and the
## licence from it, unless the user has typed in them.
func choose_reimport(index: int) -> void:
	var choice := clampi(index, 0, _sources.size())
	_reimport.select(choice)
	_reimport_of = String(_sources[choice - 1].get("id", "")) if choice > 0 else ""
	_populate_storage()
	_prefill_name()
	_prefill_text_fields()
	_refresh_buttons()


## Chooses the clip at `index` of the Clip selector, as the user would.
func choose_clip(index: int) -> void:
	_clip.select(index)
	_on_clip_selected(index)


## Shows the Source step's controls for the current source: the file names or the online source's title, and the Import as
## choice, which an online source does not take.
func _refresh_source_page() -> void:
	_files_label.text = _describe_source()
	_files_label.tooltip_text = "\n".join(_files)
	_import_as_row.visible = _provider_id.is_empty()
	_refresh_provider_rows()
	_refresh_buttons()
	_fit_later()


## Why the primary button of `step` is disabled, or "" when it is enabled.
func reason_for_step(step_number: int) -> String:
	match step_number:
		STEP_SOURCE:
			if Session.project_id().is_empty():
				return tr("Open or create a project first — imported data belongs to a project")
			if Session.crs().is_empty():
				return tr("The project has no coordinate system yet — import an alignment first")
			if not _provider_id.is_empty():
				# An online source is cut to a corridor, which needs an alignment (no box is offered for that case).
				return "" if not _alignments.is_empty() else tr("An online source is cut to a corridor around an alignment — import an alignment first")
			return "" if not _files.is_empty() else tr("Choose one or more files, or an online source, first")
		STEP_INSPECT:
			if _busy:
				return tr("The inspection is still running")
			if _report.is_empty():
				return tr("The inspection failed — go back and choose other files")
		STEP_SETTINGS:
			if _text_of(_settings, "horizontal_crs").is_empty():
				return tr("Choose a coordinate system for this data")
			if not _class_checks.is_empty() and _checked_classes().is_empty():
				return tr("Keep at least one point class")
			if (not _layer_checks.is_empty() and _checked_layer_names().is_empty()) or _no_dxf_layer():
				return tr("Keep at least one layer")
			if _kind == "reality_mesh" and not _place_problem.is_empty():
				return _place_problem
			if _needs_insertion() and not _insertion_given():
				return tr("Enter the insertion point: the file has no map conversion, so the model is placed there") if _kind == "models" \
						else tr("Enter the insertion point: nothing in the files says where the mesh lies")
			var blocked := _number_reason()
			if not blocked.is_empty():
				return blocked
			if _kind == "reality_mesh" and _place_asked:
				return tr("Finding out where the mesh lies with these settings…")
			if _clip.selected == CLIP_BBOX and not _bbox_is_valid():
				return tr("Enter a box whose minimum is below its maximum")
			if _station_range_active() and _station_from.value() >= _station_to.value():
				return tr("Enter a station range whose From is smaller than To")
		STEP_IMPORT:
			return tr("The import is running")
	return ""


## The reason of the first numeric setting that the settings would send and that is not a number in range, or "". Only
## the fields in use are checked: the buffer under a corridor, the station range when it is on, the box under a box, the
## resolution when it is set, and the no-data value when it is ticked.
func _number_reason() -> String:
	var reason := number_reason(_unit, tr("the linear unit"), tr("The linear unit must be above 0"))
	if reason.is_empty() and _clip.selected == CLIP_CORRIDOR:
		reason = _buffer_reason()
	if reason.is_empty() and _station_range_active():
		reason = number_reason(_station_from, tr("the station From"), "")
	if reason.is_empty() and _station_range_active():
		reason = number_reason(_station_to, tr("the station To"), "")
	if reason.is_empty() and _clip.selected == CLIP_BBOX:
		for index in 4:
			reason = number_reason(_bbox[index], box_captions()[index], "")
			if not reason.is_empty():
				break
	if reason.is_empty() and _row_resolution.visible and _resolution_check.button_pressed:
		reason = number_reason(_resolution, tr("the display resolution"), tr("The display resolution must be above 0"))
	if reason.is_empty() and _nodata_check.button_pressed:
		reason = number_reason(_nodata, tr("no data"), tr("Enter a number for no data"))
	if reason.is_empty() and _row_max_total.visible:
		reason = number_reason(_max_total, tr("the download limit"), tr("The download limit must be above 0 MB"))
	if reason.is_empty() and _row_near_band.visible:
		reason = number_reason(_near_band, tr("the near band"), tr("The near band must be from 0 to 1000 m"))
	if reason.is_empty() and _row_tree_spacing.visible:
		reason = number_reason(_tree_spacing, tr("the tree spacing"), tr("The tree spacing must be from 3 to 30 m"))
	if reason.is_empty() and _needs_insertion():
		reason = number_reason(_rotation, tr("the rotation"), tr("The rotation must be from -360 to 360°"))
	return reason


## The reason the buffer blocks Import: the maximum when the typed number is above it, the minimum rule otherwise.
func _buffer_reason() -> String:
	if _buffer.is_valid():
		return ""
	if _buffer.is_number() and NumberField.plain(_buffer.text).to_float() > BUFFER_MAX_M:
		return tr("The buffer must be at most 5000 m")
	return number_reason(_buffer, tr("the buffer"), tr("The buffer must be above 0"))


## The reason one numeric field blocks Import: `bound_text` when the text is a number outside its bounds, otherwise
## "Enter a number for" the field's name. "" when the field holds a value.
static func number_reason(field: NumberField, name_text: String, bound_text: String) -> String:
	if field.is_valid():
		return ""
	if field.is_number() and not bound_text.is_empty():
		return bound_text
	return TranslationServer.translate("Enter a number for %s") % name_text


## Opens the dialog on the first step, with the file filters loaded from the backend.
func open(alignments: Array[Dictionary]) -> void:
	prepare(alignments)
	popup_centered()
	_fit_later()


## [method open] without showing the window (tests, and the capture driver which shows it itself).
func prepare(alignments: Array[Dictionary]) -> void:
	_alignments = alignments
	_load_formats()
	if _busy or _import_running:
		_enter_step(_step)
	elif _outcome_unseen:
		_outcome_unseen = false
	else:
		_unlock_reimport()
		_enter_step(STEP_SOURCE)
	_refresh_buttons()


## Coroutine, the primary button: step 1 inspects the files (or goes on with the report it has), step 2 opens Settings,
## step 3 starts the import, and step 5 closes the window. A disabled step does nothing.
func go_next() -> void:
	if _step == STEP_RESULT:
		hide()
		return
	if not reason_for_step(_step).is_empty():
		return
	match _step:
		STEP_SOURCE:
			if _report.is_empty():
				await _inspect()
			else:
				_enter_step(STEP_INSPECT)
		STEP_INSPECT:
			_enter_step(STEP_SETTINGS)
		STEP_SETTINGS:
			await _run_import()


## The Back button: from Inspect to Source, from Settings to Inspect. What was entered is kept.
func go_back() -> void:
	if _busy or _import_running:
		return
	if _step == STEP_INSPECT:
		_enter_step(STEP_SOURCE)
	elif _step == STEP_SETTINGS:
		_enter_step(STEP_INSPECT)
	_refresh_buttons()


# --- requests -----------------------------------------------------------------------------------------------------

func _backend_request(method: String, params: Dictionary) -> IpcEnvelope:
	return await Backend.request(method, params, request_timeout_sec(method))


## How long the default requester waits for a reply to `method`: an import may take half an hour, an inspection five
## minutes, and every other method the client's default. The backend answers pings meanwhile (ADR 0003 addendum), so a
## long wait is not a dead connection.
static func request_timeout_sec(method: String) -> float:
	match method:
		"import.run":
			return IMPORT_TIMEOUT_SEC
		"import.inspect":
			return INSPECT_TIMEOUT_SEC
		"job.cancel":
			return Backend.JOB_CANCEL_TIMEOUT_SEC
	return Backend.REQUEST_TIMEOUT_SEC


func _pause(seconds: float) -> void:
	await get_tree().create_timer(seconds).timeout


func _share_requester() -> void:
	if _horizontal != null:
		_horizontal.requester = requester
	if _vertical != null:
		_vertical.requester = requester


func _load_formats() -> void:
	var reply: IpcEnvelope = await requester.call("import.formats", {})
	_providers.clear()
	if reply.type != "res":
		_providers_failed = true
		_rebuild_provider_rows()
		return
	_providers_failed = false
	_readers.clear()
	var readers: Array = reply.result.get("readers", [])
	for entry: Variant in readers:
		if entry is Dictionary:
			_readers.append(entry as Dictionary)
	var providers: Array = reply.result.get("providers", [])
	for entry: Variant in providers:
		if entry is Dictionary:
			_providers.append(entry as Dictionary)
	_file_dialog.filters = file_filters()
	_rebuild_provider_rows()


## Coroutine (T-156 B1): the re-import of file source `source_id`. The native file dialog opens, filtered to the source's own format; the
## files it gives open this dialog in re-import mode (see [method _adopt_reimport]). The window stays closed until then.
func begin_reimport(source_id: String, alignments: Array[Dictionary]) -> void:
	# A run in flight owns the dialog: a re-import asked meanwhile is refused, not queued (T-156 B1, D9). The refusal says so, as the online
	# source's re-import does (T-156 B2, fix round 2, S13).
	if is_busy():
		EventBus.status_message.emit(tr("The import is running"))
		return
	_unlock_reimport()
	_alignments = alignments
	_reimport_pending = source_id
	await _load_formats()
	var detail: Dictionary = await Session.fetch_source_detail(source_id)
	if detail.is_empty():
		_reimport_pending = ""
		return
	_file_dialog.filters = file_filters(String(detail.get("format_id", "")))
	_file_dialog.popup_centered_ratio(0.6)


## Coroutine (T-156 B2, fix round 1): the fetch of online source `source_id`, run at once. Its stored request is the query the run sends,
## unchanged, and its clip and download limit are locked. The dialog opens on the progress step and ends on the result: there are no
## source, inspect or settings steps, and no files to choose. An import already running is not interrupted: the status line says so and
## nothing is sent. A source whose stored request cannot be read is not fetched. Returns whether the run started.
func begin_provider_fetch(source_id: String, alignments: Array[Dictionary]) -> bool:
	if is_busy():
		EventBus.status_message.emit(tr("The import is running"))
		return false
	_unlock_reimport()
	_alignments = alignments
	await _load_formats()
	var detail: Dictionary = await Session.fetch_source_detail(source_id)
	var origin: Variant = detail.get("origin")
	var provider_id := String((origin as Dictionary).get("provider_id", "")) if origin is Dictionary else ""
	var stored := stored_query(String((origin as Dictionary).get("query", ""))) if origin is Dictionary else {}
	if detail.is_empty() or provider_id.is_empty() or stored.is_empty():
		EventBus.status_message.emit(tr("“%s” cannot be fetched: its stored request cannot be read") % String(detail.get("name", "")))
		return false
	_reimport_of = source_id
	_reimport_locked = true
	_reimport_name = String(detail.get("name", ""))
	_provider_id = provider_id
	_provider_title = String(_provider_info(provider_id).get("title", provider_id))
	_provider_query = stored
	_kind = String(detail.get("kind", _kind))
	_format_id = String(detail.get("format_id", _format_id))
	var stored_settings: Variant = detail.get("settings", {})
	_reimport_settings = (stored_settings as Dictionary).duplicate(true) if stored_settings is Dictionary else {}
	_settings = normalised_settings(_reimport_settings)
	_files = PackedStringArray()
	_refresh_reimport_state()
	# The window opens on the progress step, so no earlier step shows while the overrides are read (T-156 B2, fix round 1, item 9).
	_enter_step(STEP_IMPORT)
	popup_centered()
	_fit_later()
	await _run_import()
	return true


## The request a re-import sends back (T-156 B2): the stored query text, read as untrusted input. It must be a JSON object of at most
## [constant STORED_QUERY_LIMIT] characters. Anything else gives {}, and the re-import is not offered.
static func stored_query(text: String) -> Dictionary:
	if text.is_empty() or text.length() > STORED_QUERY_LIMIT:
		return {}
	# JSON.new().parse answers with an error code and logs nothing, so a damaged stored request is refused quietly.
	var json := JSON.new()
	if json.parse(text) != OK:
		return {}
	var parsed: Variant = json.data
	return (parsed as Dictionary).duplicate(true) if parsed is Dictionary else {}


## The files of a re-import are chosen (T-156 B1): the source becomes the locked re-import, its kind and format come from `source.get`, its
## settings are kept for the inspection, and the dialog opens at the Source step with the files set.
func _adopt_reimport(source_id: String) -> void:
	_reimport_pending = ""
	var detail: Dictionary = await Session.fetch_source_detail(source_id)
	if detail.is_empty():
		return
	_reimport_of = source_id
	_reimport_locked = true
	_reimport_name = String(detail.get("name", ""))
	_kind = String(detail.get("kind", _kind))
	_format_id = String(detail.get("format_id", _format_id))
	var stored: Variant = detail.get("settings", {})
	_reimport_settings = (stored as Dictionary).duplicate(true) if stored is Dictionary else {}
	_refresh_reimport_state()
	# The selector lists the sources of the kind and format just taken from the source, so it is listed again (T-156 B1).
	await _load_sources()
	_enter_step(STEP_SOURCE)
	popup_centered()
	_fit_later()
	_refresh_buttons()


## The file dialog was cancelled: a re-import that waited for its files is dropped (T-156 B1).
func _on_files_canceled() -> void:
	_reimport_pending = ""


## Ends the re-import lock, so the next import is a plain one (T-156 B1). The source choice is free again.
func _unlock_reimport() -> void:
	var was_locked := _reimport_locked
	_reimport_locked = false
	_reimport_pending = ""
	_reimport_settings = {}
	_reimport_of = ""
	_reimport_name = ""
	# The files a re-import chose belong to that re-import: they do not carry into the next plain import (T-156 B1, fix round 4).
	if was_locked:
		_files = PackedStringArray()
		# An online source's re-import leaves its provider with it (T-156 B2): the next import chooses its own source.
		_provider_id = ""
		_provider_title = ""
		_provider_query = {}
		_source_error = ""
		_source_error_label.text = ""
		_source_error_label.visible = false
		_refresh_source_page()
	if _reimport != null:
		_reimport.clear()
		_reimport.add_item(tr("— none —"))
		_reimport.select(0)
		_reimport.disabled = _sources.is_empty()
	_refresh_reimport_state()


## The window says it is a re-import while one is locked: its title names the source, "Import as" stays on the source's kind and cannot
## be changed, and the settings page says the settings are the source's (T-156 B1, D9).
func _refresh_reimport_state() -> void:
	title = tr("Re-import “%s”") % _reimport_name if _reimport_locked else tr("Import data")
	if _import_as != null:
		_import_as.disabled = _reimport_locked
		if _reimport_locked:
			_import_as.select(maxi(IMPORT_AS_CHOICES.find(_kind), 0))
	if _import_as_note != null:
		_import_as_note.text = tr("A re-import keeps the kind of its source, so Import as cannot change it.") if _reimport_locked else tr("Detect reads the files and finds their kind. Choose a kind only when that is wrong.")
	# An online source's re-import keeps its stored request, so its clip, its download limit and its kind are locked (T-156 B2).
	var online_reimport := _reimport_locked and not _provider_id.is_empty()
	if _source_intro != null:
		_source_intro.text = (
			tr("The online source is fetched again with the request it was made with, so its area and download limit stay as they were.")
			if online_reimport
			else (
				tr("Choose the files that refresh this source. They keep its kind and format, such as the sheets of one survey.")
				if _reimport_locked
				else tr("Choose files to import, or an online source. Several files of one format, such as the sheets of one survey, form one source.")
			)
		)
	# A locked re-import takes files only: an online source is not offered while it is locked (T-156 B1, fix round 2).
	if _online != null:
		_online.visible = not _reimport_locked
	if _reimport_locked and _provider_scroll != null:
		_provider_scroll.visible = false
	if _settings_reimport_note != null:
		_settings_reimport_note.visible = _reimport_locked
	# An online source's re-import shows no Source, Inspect or Settings step, so the step names are left out (T-156 B2, fix round 1, item 9).
	if _steps_row != null:
		_steps_row.visible = not online_reimport
	if _clip != null:
		_clip.disabled = online_reimport
	if _max_total != null:
		_max_total.editable = not online_reimport
	if _provider_kind != null:
		_provider_kind.disabled = online_reimport


## Coroutine: `import.inspect` for the chosen files, with a busy indicator, retries and the report. Inspecting clears the
## Settings error of an earlier import.
func _inspect() -> void:
	_enter_step(STEP_INSPECT)
	_place_turn += 1  # an answer for the files before is not taken
	_place_asked = false
	_place_problem = ""
	_clear_settings_error()
	var busy_text := tr("Inspecting the online source…") if not _provider_id.is_empty() else tr("Inspecting the files…")
	_set_busy(true, busy_text)
	var params := _inspect_params()
	params["job_id"] = _begin_job()
	var reply: IpcEnvelope = await _request_with_retry("import.inspect", params, busy_text)
	if _end_job(reply):
		_set_busy(false, "")
		_report = {}
		_inspect_error = ""
		_enter_step(STEP_SOURCE)
		return
	if reply.type != "res":
		_set_busy(false, "")
		_report = {}
		_inspect_error = _with_server_hint(_error_sentence(_code_of(reply), _message_of(reply)), _key_of(reply))
		_render_report()
		_refresh_buttons()
		return
	_format_id = String(reply.result.get("format_id", ""))
	# An online source imports the kind the user chose: the reply's kind is the backend's answer for a file only.
	if _provider_id.is_empty() and not _reimport_locked:
		_kind = String(reply.result.get("kind", "terrain"))
	# The existing sources are listed while the dialog still counts as busy, so Next cannot pass them by.
	await _load_sources()
	_set_busy(false, "")
	_inspect_error = ""
	_report = reply.result
	_auto_name = _provider_title if not _provider_id.is_empty() else _files[0].get_file().get_basename()
	_attribution_edited = false
	_licence_edited = false
	var suggested: Dictionary = reply.result.get("suggested_settings", {})
	# A clip the user chose for an online source survives the inspect: the run and the inspect both send it (T-154 C fix 2).
	var chosen_clip: Variant = _settings.get("clip") if not _provider_id.is_empty() else null
	_settings = normalised_settings(suggested)
	# A re-import keeps the settings its source was imported with (T-156 B1): `source.get` gives them, not the suggestion.
	if _reimport_locked and not _reimport_settings.is_empty():
		_settings = normalised_settings(_reimport_settings)
		if _format_id == DxfFiles.FORMAT_ID:
			_settings.merge(drawing_settings(_reimport_settings))
	# A drawing declares no coordinate system: it is taken to be in the project's (T-183), and the preview shows whether that is right (T-283).
	if _format_id == DxfFiles.FORMAT_ID and _settings["horizontal_crs"] == null:
		_settings["horizontal_crs"] = _text_or_null(Session.crs())
	if chosen_clip is Dictionary:
		_settings["clip"] = (chosen_clip as Dictionary).duplicate(true)
	_suggested_classes = _settings["point_classes"]
	_populate_settings()
	_ask_place()
	_render_report()
	_refresh_buttons()


## What `import.inspect` is asked: the online source and its query, or the files, with the kind when the user chose one.
func _inspect_params() -> Dictionary:
	if not _provider_id.is_empty():
		return {"provider": _provider_id, "query": _run_query(), "kind": _kind}
	var params := {"paths": _path_list()}
	var kind := _import_as_kind()
	if _reimport_locked:
		kind = _kind
	if not kind.is_empty():
		params["kind"] = kind
	return params


## Coroutine: the existing sources of this kind and format (`source.list`) for the re-import selector. A failed list leaves
## the selector at "— none —"; a re-import is never required.
func _load_sources() -> void:
	_sources.clear()
	var reply: IpcEnvelope = await _request_with_retry("source.list", {}, _busy_text)
	if reply.type == "res":
		for entry: Variant in reply.result.get("sources", []):
			if entry is Dictionary and _is_reimport_candidate(entry as Dictionary):
				if not _reimport_locked or String((entry as Dictionary).get("id", "")) == _reimport_of:
					_sources.append(entry as Dictionary)
	if not _reimport_locked:
		_reimport_of = ""
	_reimport.clear()
	_reimport.add_item(tr("— none —"))
	for source in _sources:
		var objects := int(source.get("object_count", 0))
		_reimport.add_item(tr("%s · %s") % [String(source.get("name", "")), held_text(objects, _kind)])
	_reimport.select(1 if _reimport_locked and not _sources.is_empty() else 0)
	# A locked re-import names its source and cannot be changed (T-156 B1): the choice is set and disabled.
	_reimport.disabled = _reimport_locked or _sources.is_empty()
	_reimport_note.text = tr("No earlier source of this kind and format") if _sources.is_empty() else _re_import_note()


## `count` of what a source of `kind` holds, in words: features for a context kind (T-150 C), objects for terrain and imagery.
static func held_text(count: int, kind: String) -> String:
	if VECTOR_KINDS.has(kind):
		return TranslationServer.translate_plural("%s feature", "%s features", count) % Fmt.count(count)
	return TranslationServer.translate_plural("%s object", "%s objects", count) % Fmt.count(count)


func _re_import_note() -> String:
	if VECTOR_KINDS.has(_kind):
		return tr("Choose a source to refresh it: features that match keep their identifiers, and the source keeps its id.")
	return tr("Choose a source to refresh it: objects that match keep their identifiers, and the source keeps its id.")


## Whether a listed source can be re-imported by this import: the same kind and the same format.
func _is_reimport_candidate(source: Dictionary) -> bool:
	return String(source.get("kind", "")) == _kind and String(source.get("format_id", "")) == _format_id


## Coroutine: `import.run` with the settings exactly as they stand, then the outcome.
func _run_import() -> void:
	# The flag goes up before the first await, so a second activation meanwhile sends no second import.run (T-156 B1, D4).
	if _import_running:
		return
	_import_running = true
	_refresh_buttons()
	var params := _import_params()
	var reimport := not _reimport_of.is_empty()
	# A re-import keeps the overrides as they stand before the run (T-156 B1): the report names the ones the run drops.
	var overrides_before: Array[Dictionary] = []
	if reimport:
		overrides_before = await Session.fetch_overrides(_reimport_of)
	_clear_settings_error()
	_enter_step(STEP_IMPORT)
	_set_busy(true, "Importing…")
	params["job_id"] = _begin_job()
	var reply: IpcEnvelope = await _request_with_retry("import.run", params, "Importing…")
	var cancelled := _end_job(reply)
	_set_busy(false, "")
	# The flag stays up until the outcome is shown, source lookup included, so a window reopened meanwhile shows step 4.
	if cancelled:
		# Nothing was imported (T-163 Part B): the Settings stay as they were, for the next try.
		_enter_step(STEP_SETTINGS)
		EventBus.status_message.emit(tr("The import was stopped; nothing was imported"))
	elif reply.type != "res":
		_fail_import(reply)
	else:
		await _finish_import(reply.result)
		if reimport:
			reimported.emit(reply.result, overrides_before)
	_import_running = false
	_refresh_buttons()


## Coroutine: a request that waits out `E_BUSY` with [method busy_backoff_sec], at most [constant MAX_BUSY_RETRIES]
## times. `E_BUSY` is answered before the backend does any work, so the retry is safe.
func _request_with_retry(method: String, params: Dictionary, busy_text: String) -> IpcEnvelope:
	var reply: IpcEnvelope = await requester.call(method, params)
	var retries := 0
	while _is_busy_reply(reply) and retries < MAX_BUSY_RETRIES:
		_busy_text = tr("Calculation service busy, retrying…")
		_update_busy_labels()
		await wait.call(busy_backoff_sec(retries))
		if _stopping:
			# Cancel came during the backoff: the request is not sent again (T-163 Part B)
			return _cancelled_reply(method)
		retries += 1
		_busy_text = busy_text
		_update_busy_labels()
		reply = await requester.call(method, params)
	return reply


## The reply of a request that Cancel stopped before the backend ran it.
static func _cancelled_reply(method: String) -> IpcEnvelope:
	var envelope := IpcEnvelope.new()
	envelope.type = "err"
	envelope.method = method
	envelope.error = {"code": Backend.CANCELLED_CODE, "message": ""}
	envelope.blobs = {}
	return envelope


## A new `job_id` for the request about to be sent (T-163 Part B).
func _begin_job() -> String:
	_job_id = Backend.new_job_id()
	_stopping = false
	return _job_id


## The request of the job has ended with `reply`. A window that was stopping closes now. Returns whether the request was
## cancelled, by its code (never by its message), so the caller shows no failure.
func _end_job(reply: IpcEnvelope) -> bool:
	_job_id = ""
	if _stopping:
		_stopping = false
		hide()
	return Backend.is_cancelled(reply)


## Cancel, Escape or the close button (T-163 Part B). With no request running the window just closes. While an inspection
## or an import runs, the backend is asked to stop it, and the window stays open with "Stopping…" until the request ends.
func _on_canceled() -> void:
	if _job_id.is_empty():
		return
	# the dialog hides itself after this signal; it is shown again once that has happened
	_show_while_stopping.call_deferred()
	if _stopping:
		return
	_stopping = true
	requester.call("job.cancel", {"job_id": _job_id})
	_busy_text = tr("Stopping…")
	_update_busy_labels()
	_refresh_buttons()


func _show_while_stopping() -> void:
	if _stopping and not visible:
		show()


func _fail_import(reply: IpcEnvelope) -> void:
	var code := _code_of(reply)
	var sentence := _error_sentence(code, _message_of(reply))
	if code == "E_TIMEOUT":
		# The backend may still be importing: the sources may change, so the terrain lists them again.
		sentence = tr("The import is taking longer than expected — it may still finish; check the data sources before importing again")
		EventBus.sources_changed.emit(_kind)
	if _reimport_locked and not _provider_id.is_empty():
		# An online source's re-import failed (T-156 B2): the Result step shows the answer. Only a failure the backend reported says the
		# source is as it was; after a time-out or a lost connection the import may still finish (fix round 1, item 4). A request that
		# was never sent says so (fix round 2, S11).
		if _never_sent(reply):
			_show_failed_reimport(_with_server_hint(sentence, _key_of(reply)), tr("Nothing was sent, so the project is unchanged."))
		elif UNCERTAIN_CODES.has(code):
			_read_source_list_at_next_change()
			_show_failed_reimport(_with_server_hint(sentence, _key_of(reply)), tr("The import may still finish. The source list is read again at the next project change."))
		else:
			_show_failed_reimport(_with_server_hint(sentence, _key_of(reply)), tr("Nothing was changed: the source is as it was."))
		return
	if code == "E_NOT_FOUND" or _is_project_crs_error(code):
		# Neither is fixed in Settings: a file that is gone is chosen again, and a project without a CRS needs an alignment.
		if code == "E_NOT_FOUND":
			_report = {}
		_source_error = sentence
		_source_error_label.text = sentence
		_source_error_label.visible = true
		_enter_step(STEP_SOURCE)
	else:
		sentence = _with_server_hint(sentence, _key_of(reply))
		_settings_error = sentence
		_settings_error_label.text = sentence
		_settings_error_label.visible = true
		_enter_step(STEP_SETTINGS)
		if code == "E_CRS_REQUIRED":
			_horizontal.focus()
	_outcome_unseen = not visible
	if not visible:
		EventBus.status_message.emit(sentence)


## The Result step of a failed re-import of an online source (T-156 B2): the service's sentence and `note`, which says whether the source
## is as it was. It has the one button, Close, as a finished import does; the status line carries the sentence while the window is hidden.
func _show_failed_reimport(sentence: String, note: String) -> void:
	_clear(_result_box)
	_result_box.add_child(_wrapped_label(tr("“%s” was not re-imported") % _reimport_name, &"PanelTitle"))
	_result_box.add_child(_wrapped_label(sentence))
	_result_box.add_child(_wrapped_label(note))
	_outcome_unseen = not visible
	_enter_step(STEP_RESULT)
	_fit_later()
	if not visible:
		EventBus.status_message.emit(sentence)


## After an uncertain failure the source list may be out of date (T-156 B2, fix round 1): it is read again at the next project change.
func _read_source_list_at_next_change() -> void:
	if not EventBus.project_changed.is_connected(_on_project_changed_after_uncertain_import):
		EventBus.project_changed.connect(_on_project_changed_after_uncertain_import, CONNECT_ONE_SHOT)


func _on_project_changed_after_uncertain_import() -> void:
	Session.fetch_sources()


func _finish_import(result: Dictionary) -> void:
	_result = result
	_result_licence = _text_or_default(_report.get("licence_hint"), "")
	_result_attribution = ""
	var detail: IpcEnvelope = await requester.call("source.get", {"source_id": String(result.get("source_id", ""))})
	if detail.type == "res":
		_result_licence = _known_licence(String(detail.result.get("licence", _result_licence)))
		_result_attribution = String(detail.result.get("attribution", ""))
	EventBus.sources_changed.emit(_kind)
	_outcome_unseen = not visible
	_enter_step(STEP_RESULT)
	_render_result()
	# The report is spent: the next Next inspects again, so "Re-import of" lists the source this import has just made.
	_clear_report()
	if not visible:
		EventBus.status_message.emit(summary_of(result, _kind))


func _is_busy_reply(reply: IpcEnvelope) -> bool:
	return reply.type != "res" and _code_of(reply) == "E_BUSY"


## Whether a failure came before the request left the client (T-156 B2, fix round 2, S11). The backend's own reply carries the request's id,
## and so does a request lost after it went out; a request it could not send (not connected) is answered with an E_DISCONNECTED envelope with
## no id (see Backend.request).
func _never_sent(reply: IpcEnvelope) -> bool:
	return _code_of(reply) == "E_DISCONNECTED" and reply.id.is_empty()


func _code_of(reply: IpcEnvelope) -> String:
	return String(reply.error.get("code", ""))


func _message_of(reply: IpcEnvelope) -> String:
	return Messages.of_error(reply.error)


func _key_of(reply: IpcEnvelope) -> String:
	return String(reply.error.get("key", ""))


## The sentence for a failed request: the project's sentence for the project's `E_CRS_REQUIRED`, else [method plain_error].
func _error_sentence(code: String, message: String) -> String:
	return tr("The project has no coordinate system yet — import an alignment first") if _is_project_crs_error(code) else plain_error(code, message)


## A failure of the OpenStreetMap source names the one thing Settings can change: the Overpass server it asks. The hint is
## joined with a full stop unless the sentence already ends with one (T-154 C fix 2, nit 7). A sentence whose backend key
## already points to Settings gets no second hint (ADR 0019: keys, not English, decide).
func _with_server_hint(sentence: String, key: String) -> String:
	if _provider_id != OSM_PROVIDER_ID:
		return sentence
	if SETTINGS_POINTING_KEYS.has(key):
		return sentence  # the message already points to Settings: a second hint would say it twice
	if sentence.is_empty():
		return tr("Check the server in Settings, under OpenStreetMap server.")
	var ends_with_stop := sentence.ends_with(".") or sentence.ends_with("!") or sentence.ends_with("?")
	var hint := tr("Check the server in Settings, under OpenStreetMap server.")
	if ends_with_stop:
		return tr("%s %s") % [sentence, hint]
	return tr("%s. %s") % [sentence, hint]


## Whether `code` is `E_CRS_REQUIRED` about the project: the project has no coordinate system, or a horizontal CRS is already
## chosen, so Settings cannot change the answer. Only a file with no CRS and no choice sends the user to Settings.
func _is_project_crs_error(code: String) -> bool:
	return code == "E_CRS_REQUIRED" and (Session.crs().is_empty() or not _text_of(_settings, "horizontal_crs").is_empty())


## What `import.run` is sent. The settings go exactly as they stand. A file import takes the format of its report and the
## typed attribution and licence, and an empty field is not sent (the backend then keeps the previous values). An online
## source takes its query, with the clip from the settings, and no file values (the backend refuses them for a provider).
func _import_params() -> Dictionary:
	var params := {"kind": _kind, "settings": _settings.duplicate(true)}
	if _provider_id.is_empty():
		params["paths"] = _path_list()
		params["format_id"] = _format_id
		var attribution := _attribution.text.strip_edges()
		if not attribution.is_empty():
			params["attribution"] = attribution
		var licence := _licence.text.strip_edges()
		if not licence.is_empty():
			params["licence"] = licence
	else:
		params["provider"] = _provider_id
		params["query"] = _run_query()
	var chosen_name := _name_field.text.strip_edges()
	if not chosen_name.is_empty():
		params["name"] = chosen_name
	if not _reimport_of.is_empty():
		params["reimport_of"] = _reimport_of
	if _storage_row.visible:
		params.merge(_storage.choice())
	return params


## The online source's query for the import: its default query and download limit, with the clip the settings hold, so the
## fetch selects what the settings say.
func _run_query() -> Dictionary:
	# A re-import of an online source sends its stored request back unchanged (T-156 B2): the clip is the one it was made with.
	if _reimport_locked and not _provider_id.is_empty():
		return _wire_query(_provider_query.duplicate(true))
	var query := _provider_query.duplicate(true)
	var clip: Variant = _settings.get("clip")
	if clip is Dictionary:
		query["clip"] = (clip as Dictionary).duplicate(true)
	return _wire_query(query)


## The query as it is sent (T-154 C): an OpenStreetMap source names the Overpass server the Settings hold, and every other source's
## query goes unchanged.
func _wire_query(query: Dictionary) -> Dictionary:
	if _provider_id == OSM_PROVIDER_ID and not overpass_endpoint.is_empty():
		query["endpoint"] = overpass_endpoint
	return query


func _path_list() -> Array:
	var paths: Array = []
	for file in _files:
		paths.append(file)
	return paths


func _import_as_kind() -> String:
	return IMPORT_AS_CHOICES[_import_as.selected]


# --- steps --------------------------------------------------------------------------------------------------------

func _enter_step(step_number: int) -> void:
	_step = step_number
	for index in _pages.size():
		_pages[index].visible = index + 1 == step_number
	for index in _step_labels.size():
		_step_labels[index].theme_type_variation = &"PanelTitle" if index + 1 == step_number else &"MutedLabel"
	_update_busy_labels()
	_refresh_buttons()
	_fit_later()


func _refresh_buttons() -> void:
	var primary := get_ok_button()
	var reason := reason_for_step(_step)
	match _step:
		STEP_SETTINGS, STEP_IMPORT:
			primary.text = tr("Re-import") if _reimport_locked else tr("Import")
		STEP_RESULT:
			primary.text = tr("Close")
		_:
			primary.text = tr("Next")
	primary.disabled = _import_running or not reason.is_empty()
	primary.tooltip_text = reason
	# A direct fetch has no step to go back to and nothing to confirm while it runs: Back and the primary button are hidden, and Cancel stays
	# (T-156 B2, fix round 2, S10). Its progress line, the reason, is ordinary text, not an error.
	var direct_run := _direct_fetch_running()
	primary.visible = not direct_run
	var hint_shown := _hint.visible
	var hint_text := _hint.text
	_hint.text = reason
	_hint.visible = not reason.is_empty()
	# T-301: what the Source step still waits for is the next thing to do, not something that went wrong.
	_hint.theme_type_variation = &"" if direct_run else ThemeText.MUTED if _step == STEP_SOURCE else ThemeText.ERROR
	_new_project.visible = Session.project_id().is_empty()
	# A hint line that appears or changes makes the window taller, so the window is fitted again.
	if _hint.visible != hint_shown or _hint.text != hint_text:
		_fit_later()
	_back.disabled = _busy or _import_running or _step == STEP_SOURCE or _step == STEP_RESULT
	# The Result step has one button, Close: Back and Cancel would both only close the window.
	_back.visible = _step != STEP_RESULT and not direct_run
	get_cancel_button().visible = _step != STEP_RESULT
	get_cancel_button().disabled = _stopping


## Whether the progress step of a direct fetch of an online source is running (T-156 B2, fix round 2, S10).
func _direct_fetch_running() -> bool:
	return _import_running and _step == STEP_IMPORT and _reimport_locked and not _provider_id.is_empty()


func _set_busy(on: bool, text: String) -> void:
	_busy = on
	_busy_text = text
	_elapsed_sec = 0.0
	set_process(on)
	_update_busy_labels()
	_refresh_buttons()


func _update_busy_labels() -> void:
	var shown := tr("%s  %s s") % [_busy_text, Fmt.count(int(_elapsed_sec))]
	_inspect_busy.text = shown
	_import_busy.text = shown
	_inspect_busy.visible = _busy and _step == STEP_INSPECT
	_import_busy.visible = _busy and _step == STEP_IMPORT


func _clear_settings_error() -> void:
	_settings_error = ""
	_settings_error_label.text = ""
	_settings_error_label.visible = false


## Drops the report, so that the next Next inspects the files again. The settings go with it when they are replaced.
func _clear_report() -> void:
	_report = {}
	_inspect_error = ""
	_render_report()


func _on_confirmed() -> void:
	go_next()


func _on_custom_action(action: String) -> void:
	if action == "back":
		go_back()


## Enter in the name field or a chosen CRS: presses the primary button when it is enabled. Numbers do not use it.
func _on_field_submitted(_text: String = "") -> void:
	if not get_ok_button().disabled:
		go_next()


## Any typed number, valid or not, refreshes the buttons: an invalid one disables Import with its reason.
func _on_number_typed(_text: String) -> void:
	_refresh_buttons()


func _on_import_as_selected(_index: int) -> void:
	_clear_report()
	_refresh_buttons()


## A typed attribution or licence is the user's: a later re-import or hint does not replace it.
func _on_attribution_typed(_text: String) -> void:
	if not _populating:
		_attribution_edited = true
		_refresh_text_notes()


func _on_licence_typed(_text: String) -> void:
	if not _populating:
		_licence_edited = true
		_refresh_text_notes()


func _on_reimport_selected(index: int) -> void:
	choose_reimport(index)


## The download limit the user sets is the `max_total_mb` the import sends.
func _on_max_total_changed(value: float) -> void:
	if _populating:
		return
	_provider_query["max_total_mb"] = value
	_refresh_buttons()


func _on_provider_toggled(on: bool, provider_id_text: String) -> void:
	if on:
		choose_provider(provider_id_text)
	else:
		# The chosen online source cannot be un-chosen by its toggle: it is pressed again.
		_refresh_provider_rows()


## The `import.formats` entry of online source `provider_id_text`, or an empty dictionary.
func _provider_info(provider_id_text: String) -> Dictionary:
	for info: Dictionary in _providers:
		if String(info.get("provider_id", "")) == provider_id_text:
			return info
	return {}


## One row per online source: a radio choice with its title (the stronger line), its description and licence, and its
## notices in a box while it is chosen. With no source listed, the list says why in one sentence.
func _rebuild_provider_rows() -> void:
	_clear(_provider_box)
	_provider_rows.clear()
	_provider_notices.clear()
	if _providers.is_empty():
		_provider_box.add_child(_wrapped_label(tr("The online sources could not be listed — the calculation service did not answer.") if _providers_failed else tr("No online sources are available."), &"HintLabel"))
	var ring := _radio_ring()
	for info: Dictionary in _providers:
		var provider_key := String(info.get("provider_id", ""))
		var row := VBoxContainer.new()
		row.name = "Provider_" + provider_key.replace("-", "_")
		row.add_theme_constant_override(&"separation", 4)
		var pick := CheckBox.new()
		pick.name = "Pick"
		pick.button_group = _provider_group
		DataText.show(pick, String(info.get("title", provider_key)))
		pick.add_theme_font_size_override(&"font_size", PROVIDER_TITLE_PX)
		pick.add_theme_icon_override(&"radio_unchecked", ring)
		pick.toggled.connect(_on_provider_toggled.bind(provider_key))
		row.add_child(pick)
		var about := Messages.text(String(info.get("description_key", "")), {}, String(info.get("description", "")))
		row.add_child(_wrapped_label(about, &"MutedLabel"))
		var licence := String(info.get("licence", "")).strip_edges()
		row.add_child(_wrapped_label(tr("Licence: %s") % (licence if not licence.is_empty() else tr("Not stated")), &"MutedLabel"))
		var attribution := String(info.get("attribution", "")).strip_edges()
		if not attribution.is_empty():
			row.add_child(_wrapped_label(tr("Attribution: %s") % attribution, &"MutedLabel"))
		var kind_titles := PackedStringArray()
		for kind: Variant in info.get("kinds", []):
			var kind_index := KIND_CHOICES.find(String(kind))
			kind_titles.append(kind_titles()[kind_index] if kind_index >= 0 else String(kind))
		if not kind_titles.is_empty():
			row.add_child(_wrapped_label(tr("Kinds: %s") % ", ".join(kind_titles), &"MutedLabel"))
		var notice_texts: Array = info.get("notices", [])
		if not notice_texts.is_empty():
			var notices := PanelContainer.new()
			notices.name = "Notices"
			var column := VBoxContainer.new()
			column.add_theme_constant_override(&"separation", 4)
			for notice: Variant in notice_texts:
				column.add_child(_wrapped_label(String(notice)))
			notices.add_child(column)
			row.add_child(notices)
			_provider_notices[provider_key] = notices
		_provider_box.add_child(row)
		_provider_rows[provider_key] = pick
	_refresh_provider_rows()
	# The backend's reply may come while the user is on the page. The rows of a list that is not shown change nothing in it.
	if _provider_scroll.visible:
		_fit_later()


## The ring drawn for an unchecked radio of an online source (see [constant RADIO_RING_COLOUR]).
static func _radio_ring() -> ImageTexture:
	var image := Image.create(RADIO_RING_PX, RADIO_RING_PX, false, Image.FORMAT_RGBA8)
	var centre := Vector2(RADIO_RING_PX, RADIO_RING_PX) / 2.0
	for y in RADIO_RING_PX:
		for x in RADIO_RING_PX:
			var distance := Vector2(x + 0.5, y + 0.5).distance_to(centre)
			image.set_pixel(x, y, RADIO_RING_COLOUR if distance >= 6.0 and distance <= 8.0 else Color(0.0, 0.0, 0.0, 0.0))
	return ImageTexture.create_from_image(image)


## Shows the chosen online source's radio pressed and its notices, and the others unpressed and closed. Setting the state
## does not emit the toggle, so no source is chosen by this.
func _refresh_provider_rows() -> void:
	for provider_key: String in _provider_rows:
		var chosen := provider_key == _provider_id
		(_provider_rows[provider_key] as CheckBox).set_pressed_no_signal(chosen)
		if _provider_notices.has(provider_key):
			(_provider_notices[provider_key] as Control).visible = chosen
	_refresh_provider_kinds()


## The kind of an online source that supplies several (T-154 C): a choice among its kinds, shown only then. The chosen kind is the
## one the import takes; with no source chosen the row is hidden.
func _refresh_provider_kinds() -> void:
	var kinds: Array = _provider_info(_provider_id).get("kinds", [])
	_provider_kind.clear()
	for kind: Variant in kinds:
		var index := KIND_CHOICES.find(String(kind))
		_provider_kind.add_item(kind_titles()[index] if index >= 0 else String(kind))
	if kinds.size() > 0:
		_provider_kind.select(clampi(kinds.find(_kind), 0, kinds.size() - 1))
	_provider_kind_row.visible = kinds.size() > 1


func _on_provider_kind_selected(index: int) -> void:
	var kinds: Array = _provider_info(_provider_id).get("kinds", [])
	if index < 0 or index >= kinds.size():
		return
	_kind = String(kinds[index])
	_populate_kind()
	_refresh_buttons()


# --- window size -----------------------------------------------------------------------------------------------------

## Asks for a fit at the end of this frame, once the new page has its size. Several requests in one frame make one call.
func _fit_later() -> void:
	if _fit_queued or not visible:
		return
	_fit_queued = true
	call_deferred(&"_fit_now")


## Resizes the window to its contents and centres it on the screen. Its height never exceeds [constant SCREEN_SHARE] of
## the screen. A scrolling page part is as tall as its content, up to the room the screen leaves under the dialog's own
## chrome. Wrapped labels take their final height only once their width is set, so the content is measured again in the
## next frame while it still changes, at most [constant PAGE_SETTLE_PASSES] times. Growing or shrinking a page moves the
## window back into the middle, so no button falls off the bottom. A fit that keeps the size keeps the place too, so the
## window does not leave the pointer, nor the place the user dragged it to.
func _fit_now() -> void:
	_fit_queued = false
	_fits_running += 1
	var before := Rect2i(position, size)
	var previous := -1.0
	for pass_number in PAGE_SETTLE_PASSES:
		if not visible:
			break
		var content := _fit_pass(before)
		if content == previous or pass_number == PAGE_SETTLE_PASSES - 1:
			break
		previous = content
		await get_tree().process_frame
	_fits_running -= 1


## Whether the window is still being fitted to its page: until then its controls may move.
func is_fitting() -> bool:
	return _fit_queued or _fits_running > 0


## One pass of the fit of a window that was at `before`. Returns the content height measured for the visible scrolling page
## part, or -1 when no page part scrolls. The cap is the screen's room under the dialog's chrome, never less than
## [constant PAGE_MIN_PX].
func _fit_pass(before: Rect2i) -> float:
	var area := _screen_area()
	var limit := Vector2i(area.size.x, int(floorf(float(area.size.y) * SCREEN_SHARE)))
	_set_scroll_heights(0)
	reset_size()
	var cap := maxi(PAGE_MIN_PX, limit.y - size.y)
	var scroll := _visible_scroll()
	var content := -1.0
	if scroll != null:
		content = (scroll.get_child(0) as Control).get_combined_minimum_size().y
		scroll.custom_minimum_size.y = ceilf(minf(content, float(cap)))
	reset_size()
	var fitted := Vector2i(mini(size.x, limit.x), mini(size.y, limit.y))
	size = fitted
	if fitted == before.size and area.encloses(before):
		position = before.position
		return content
	var origin := area.position + (area.size - fitted) / 2
	position = Vector2i(maxi(origin.x, area.position.x), maxi(origin.y, area.position.y))
	return content


func _visible_scroll() -> ScrollContainer:
	for scroll in _scroll_pages:
		if scroll.is_visible_in_tree():
			return scroll
	return null


func _set_scroll_heights(height: int) -> void:
	for scroll in _scroll_pages:
		scroll.custom_minimum_size.y = height


func _screen_area() -> Rect2i:
	if screen_rect.size != Vector2i.ZERO:
		return screen_rect
	var rect := get_tree().root.get_visible_rect()
	return Rect2i(Vector2i(rect.position), Vector2i(rect.size))


# --- settings handlers ----------------------------------------------------------------------------------------------

func _on_horizontal_changed(code: String) -> void:
	if _populating:
		return
	_settings["horizontal_crs"] = _text_or_null(code)
	_dxf_preview.follow(_settings)
	_refresh_bbox_prefill()
	if _model_box.visible:
		_refresh_insertion_note()
	_ask_place()
	_refresh_buttons()


func _on_vertical_changed(code: String) -> void:
	if _populating:
		return
	_settings["vertical_crs"] = _text_or_null(code)


func _on_order_selected(index: int) -> void:
	if _populating:
		return
	_settings["coordinate_order"] = ORDER_CHOICES[index]
	_dxf_preview.follow(_settings)
	_ask_place()


func _on_unit_changed(value: float) -> void:
	if _populating:
		return
	_settings["linear_unit_m"] = value
	_ask_place()


## The DXF options (T-183, Part C): the drawing's unit, the heights of a base map, and the block attributes that label a point or
## give a survey block its height. They are shown for a DXF file only.
func _build_dxf_rows() -> Control:
	_dxf_box = VBoxContainer.new()
	_dxf_box.name = "DxfOptions"
	_dxf_box.add_theme_constant_override(&"separation", 8)
	_dxf_preview = DxfPreview.new()
	_dxf_preview.requester = func(method: String, params: Dictionary) -> IpcEnvelope: return await requester.call(method, params)
	_dxf_preview.layers_changed.connect(_on_dxf_layers_changed)
	_dxf_preview.shown.connect(_on_dxf_shown)
	_dxf_box.add_child(_dxf_preview)
	_drawing_unit = _number_field("DrawingUnit", 0.0, true, 0.01)
	_drawing_unit.value_edited.connect(_on_drawing_unit_changed)
	_dxf_box.add_child(_row(tr("Drawing unit"), _with_unit(_drawing_unit, UNIT_SUFFIX),
			[_note(tr("Metres per drawing unit. 0 reads the unit the file declares."))]))
	_height_mode = OptionButton.new()
	_height_mode.name = "HeightMode"
	for title: String in [tr("Automatic"), tr("From the file's Z"), tr("Drape on the terrain"), tr("Flat")]:
		_height_mode.add_item(title)
	_height_mode.item_selected.connect(_on_height_mode_selected)
	_dxf_box.add_child(_row(tr("Heights"), _height_mode,
			[_note(tr("Automatic drapes the base map on the terrain when the project has terrain and the file has no Z."))]))
	_flat_height = _number_field("FlatHeight", -INF, false, 0.1)
	_flat_height.value_edited.connect(_on_flat_height_changed)
	_flat_row = _row(tr("Flat height"), _with_unit(_flat_height, UNIT_SUFFIX))
	_dxf_box.add_child(_flat_row)
	_label_attribute = LineEdit.new()
	_label_attribute.name = "LabelAttribute"
	_label_attribute.placeholder_text = tr("Attribute name")
	_label_attribute.text_changed.connect(_on_label_attribute_typed)
	_dxf_box.add_child(_row(tr("Label attribute"), _label_attribute,
			[_note(tr("The block attribute whose value labels a point. Blank for none."))]))
	_height_attribute = LineEdit.new()
	_height_attribute.name = "HeightAttribute"
	_height_attribute.placeholder_text = tr("Attribute name")
	_height_attribute.text_changed.connect(_on_height_attribute_typed)
	_dxf_box.add_child(_row(tr("Height attribute"), _height_attribute,
			[_note(tr("For a survey: the block attribute that gives a block's height. Blank uses the block's Z."))]))
	return _dxf_box


func dxf_preview() -> DxfPreview:
	return _dxf_preview


## The layers ticked in the drawing's preview (T-283): null while every one is ticked.
func _on_dxf_layers_changed(names: Variant) -> void:
	_settings["layers"] = names
	_refresh_buttons()


func _on_dxf_shown() -> void:
	_refresh_buttons()
	_fit_later()


## Whether the drawing's preview is shown and every one of its layers is unticked.
func _no_dxf_layer() -> bool:
	return _format_id == "dxf" and not _dxf_preview.layer_checks().is_empty() and _dxf_preview.ticked() == []


func _on_drawing_unit_changed(value: float) -> void:
	if _populating:
		return
	_settings["drawing_unit_m"] = value if value > 0.0 else null
	_dxf_preview.follow(_settings)


func _on_height_mode_selected(index: int) -> void:
	if _populating:
		return
	var mode: Variant = HEIGHT_MODE_CHOICES[index]
	_settings["height_mode"] = mode
	_flat_row.visible = mode == "flat"


func _on_flat_height_changed(value: float) -> void:
	if _populating:
		return
	_settings["flat_height_m"] = value


func _on_label_attribute_typed(text: String) -> void:
	if _populating:
		return
	_settings["label_attribute"] = _attribute_or_null(text)


func _on_height_attribute_typed(text: String) -> void:
	if _populating:
		return
	_settings["height_attribute"] = _attribute_or_null(text)


static func _attribute_or_null(text: String) -> Variant:
	var name := text.strip_edges()
	return null if name.is_empty() else name


func _populate_dxf() -> void:
	var dxf := _format_id == "dxf"
	_linear_row.visible = not dxf
	_dxf_box.visible = dxf
	if dxf and not _files.is_empty():
		_dxf_preview.show_file(_files[0], _settings)
	else:
		_dxf_preview.clear()
	var unit: Variant = _settings.get("drawing_unit_m")
	_drawing_unit.set_value(0.0 if unit == null else float(unit))
	var mode: Variant = _settings.get("height_mode")
	_height_mode.select(maxi(0, HEIGHT_MODE_CHOICES.find(mode)))
	_flat_row.visible = mode == "flat"
	_flat_height.set_value(float(_settings.get("flat_height_m", 0.0)))
	var label: Variant = _settings.get("label_attribute")
	_label_attribute.text = "" if label == null else String(label)
	var height: Variant = _settings.get("height_attribute")
	_height_attribute.text = "" if height == null else String(height)


## The placement of an IFC model (T-246): the CRS of its map conversion when it has one, else the insertion point (east, north
## and height, in the coordinate system of the Horizontal CRS row, which the project's fills) and the rotation in degrees. Shown for a
## `models` import only.
func _build_model_rows() -> Control:
	_model_box = VBoxContainer.new()
	_model_box.name = "ModelOptions"
	_model_box.add_theme_constant_override(&"separation", 8)
	_model_crs_note = _wrapped_label("", &"MutedLabel")
	_model_crs_note.name = "ModelCrsNote"
	_model_box.add_child(_model_crs_note)
	var point := HBoxContainer.new()
	point.name = "InsertionPoint"
	point.add_theme_constant_override(&"separation", 12)
	_insertion.clear()
	var captions := insertion_captions()
	for index in 3:
		var field := _number_field("Insertion%d" % index, -INSERTION_MAX_M, false, 1.0)
		field.maximum = INSERTION_MAX_M
		field.value_edited.connect(_on_insertion_changed)
		field.text_changed.connect(_on_insertion_typed)
		_insertion.append(field)
		point.add_child(_field_column("InsertionField%d" % index, captions[index], _with_unit(field, UNIT_SUFFIX), []))
	_insertion_note = _note("")
	_insertion_row = _row(tr("Insertion point"), point, [_insertion_note])
	_model_box.add_child(_insertion_row)
	_rotation = _number_field("InsertionRotation", -ROTATION_MAX_DEG, false, 1.0)
	_rotation.maximum = ROTATION_MAX_DEG
	_rotation.value_edited.connect(_on_rotation_changed)
	_rotation_row = _row(tr("Rotation"), _with_unit(_rotation, DEGREE_SUFFIX),
			[_note(tr("The turn of the model about its vertical axis, counter-clockwise seen from above, before it is moved to the point."))])
	_model_box.add_child(_rotation_row)
	_up_axis = OptionButton.new()
	_up_axis.name = "UpAxis"
	for title in up_axis_titles():
		_up_axis.add_item(title)
	_up_axis.item_selected.connect(_on_up_axis_selected)
	_up_axis_row = _row(tr("Up axis"), _up_axis, [_note(tr("Which axis of the file points up. Change it when the mesh lies on its side."))])
	_model_box.add_child(_up_axis_row)
	_model_box.visible = false
	return _model_box


static func insertion_captions() -> Array[String]:
	return [TranslationServer.translate("East"), TranslationServer.translate("North"), TranslationServer.translate("Height")]


## The model rows of the settings page, from `_settings` and the report: hidden unless the import is a `models` one. A model with
## a map conversion states the CRS the inspection found, sends no insertion point and hides the fields; one without shows them,
## empty until the user (or a re-import's stored point) fills them, and takes the project's CRS when the file gives none.
func _populate_model() -> void:
	var mesh := _kind == "reality_mesh"
	var model := _kind == "models" or mesh
	_model_box.visible = model
	_up_axis_row.visible = mesh
	if mesh:
		_up_axis.select(maxi(UP_AXIS_CHOICES.find(_settings.get("up_axis")), 0))
	else:
		_settings.erase("up_axis")
	if not model:
		_settings.erase("insertion_point")
		_settings.erase("insertion_rotation_deg")
		_rotation_row.visible = false
		return
	var point: Variant = _settings.get("insertion_point")
	for index in 3:
		if point is Array:
			_insertion[index].set_value(float(point[index]))
		else:
			_clear_number(_insertion[index])
	_rotation.set_value(float(_settings.get("insertion_rotation_deg", 0.0)))
	_model_crs_note.visible = true
	if mesh:
		_show_mesh_rows()
		return
	var placed := has_map_conversion(_report)
	_model_crs_note.visible = placed
	_insertion_row.visible = not placed
	_rotation_row.visible = not placed
	if placed:
		var declared: Variant = _report.get("declared_crs")
		if declared != null:
			_model_crs_note.text = tr("Placed by the file's map conversion, in %s.") % String(declared)
		else:
			_model_crs_note.text = tr("Placed by the file's map conversion, whose coordinate system is not an EPSG code: choose it above.")
		_settings.erase("insertion_point")
		_settings.erase("insertion_rotation_deg")
		return
	if _text_of(_settings, "horizontal_crs").is_empty() and not Session.crs().is_empty():
		_settings["horizontal_crs"] = Session.crs()
		_horizontal.set_code(Session.crs())
	if not _settings.has("insertion_point"):
		_settings["insertion_point"] = null
	_settings["insertion_rotation_deg"] = _rotation.value()
	_refresh_insertion_note()


## Shows the rows for the way these settings place the mesh. What was typed stays in the fields while they are hidden.
func _show_mesh_rows() -> void:
	var placed := _mesh_place_way() != "insertion"
	_insertion_row.visible = not placed
	_rotation_row.visible = not placed
	if placed:
		_settings.erase("insertion_point")
		_settings.erase("insertion_rotation_deg")
	else:
		if _text_of(_settings, "horizontal_crs").is_empty() and not Session.crs().is_empty():
			_settings["horizontal_crs"] = Session.crs()
			_horizontal.set_code(Session.crs())
		_settings["insertion_point"] = _insertion_point()
		if _rotation.is_valid():
			_settings["insertion_rotation_deg"] = _rotation.value()
	_refresh_insertion_note()


## Coroutine: asks the backend where the mesh lies with the settings as they stand, after a pause in the changes (T-319). It
## computes nothing itself: the unit, the up axis, the order, the system and the insertion point all move the mesh, and a unit can
## turn map coordinates into local ones, which need an insertion point.
func _ask_place() -> void:
	if _kind != "reality_mesh" or _populating or _report.is_empty():
		return
	_place_turn += 1
	var turn := _place_turn
	_place_asked = true
	_refresh_buttons()
	await wait.call(PLACE_DELAY_SEC)
	if turn != _place_turn or not is_inside_tree():
		return
	var params := _inspect_params()
	params["settings"] = _settings.duplicate(true)
	var reply: IpcEnvelope = await requester.call("import.inspect", params)
	if turn != _place_turn or not is_inside_tree():
		return
	_place_asked = false
	_place_problem = "" if reply.type == "res" or _is_busy_reply(reply) else _error_sentence(_code_of(reply), _message_of(reply))
	if reply.type == "res":
		_report["place"] = reply.result.get("place")
		_show_mesh_rows()
	else:
		_refresh_insertion_note()
	_refresh_buttons()
	_fit_later()


## Empties a number field: its text is gone and it holds no value until one is typed.
static func _clear_number(field: NumberField) -> void:
	field.text = ""
	field.text_changed.emit("")


func _refresh_insertion_note() -> void:
	var crs := _text_of(_settings, "horizontal_crs")
	if _kind == "reality_mesh":
		var place: Variant = _report.get("place")
		_model_crs_note.text = _place_problem if not _place_problem.is_empty() else mesh_place_text(place if place is Dictionary else {}, crs)
		_model_crs_note.visible = not _model_crs_note.text.is_empty()
		_insertion_note.text = tr("Where the mesh's origin goes, as east, north and height in %s. Nothing in the files says it.") % (crs if not crs.is_empty() else tr("the project's coordinate system"))
		return
	_insertion_note.text = tr("Where the model's origin goes, as east, north and height in %s. The file has no map conversion to place it.") % (crs if not crs.is_empty() else tr("the project's coordinate system"))


## Whether the import needs an insertion point: a `models` import of a file without a map conversion.
func _needs_insertion() -> bool:
	if _kind == "reality_mesh" and not _report.is_empty():
		return _mesh_place_way() == "insertion"
	return _kind == "models" and not _report.is_empty() and not has_map_conversion(_report)


## How the backend places a photogrammetric mesh (T-319): "offset", "own" or "insertion".
func _mesh_place_way() -> String:
	var place: Variant = _report.get("place")
	return String((place as Dictionary).get("how", "insertion")) if place is Dictionary else "insertion"


## What places a photogrammetric mesh, and where that is (T-319).
static func mesh_place_text(place: Dictionary, crs: String) -> String:
	var point: Variant = place.get("point")
	if not (point is Array) or (point as Array).size() != 3:
		return ""
	var system := crs if not crs.is_empty() else TranslationServer.translate("the coordinate system chosen above")
	var at := TranslationServer.translate("E %s, N %s, height %s m") % [Fmt.number(float(point[0]), 3), Fmt.number(float(point[1]), 3), Fmt.number(float(point[2]), 3)]
	if String(place.get("how", "")) == "offset":
		return TranslationServer.translate("Placed by the offset file \"%s\": the mesh's origin goes to %s in %s.") % [String(place.get("file", "")), at, system]
	if String(place.get("how", "")) == "insertion":
		return TranslationServer.translate("Placed by the insertion point: the mesh's origin goes to %s in %s.") % [at, system]
	return TranslationServer.translate("Placed by its own coordinates: the middle of the mesh is at %s in %s.") % [at, system]


static func up_axis_titles() -> Array[String]:
	return [TranslationServer.translate("As the format says (Z for OBJ, Y for GLB)"), TranslationServer.translate("Z axis"), TranslationServer.translate("Y axis")]


func _on_up_axis_selected(index: int) -> void:
	if _populating:
		return
	if UP_AXIS_CHOICES[index] == null:
		_settings.erase("up_axis")
	else:
		_settings["up_axis"] = UP_AXIS_CHOICES[index]
	_ask_place()


func up_axis_choice() -> OptionButton:
	return _up_axis


## Whether the three coordinates of the insertion point hold a value.
func _insertion_given() -> bool:
	for field: NumberField in _insertion:
		if not field.is_valid():
			return false
	return true


## The insertion point the fields hold, or null while one of them holds no number.
func _insertion_point() -> Variant:
	return [_insertion[0].value(), _insertion[1].value(), _insertion[2].value()] if _insertion_given() else null


func _on_insertion_changed(_value: float) -> void:
	if _populating:
		return
	_settings["insertion_point"] = _insertion_point()
	_ask_place()
	_refresh_buttons()


## Text that is no number (or none) takes the point back to null, so the settings never keep a coordinate the field no longer shows.
func _on_insertion_typed(_text: String) -> void:
	_on_insertion_changed(0.0)


func _on_rotation_changed(value: float) -> void:
	if _populating:
		return
	_settings["insertion_rotation_deg"] = value
	_ask_place()


## The model rows of the settings page (T-246): the box, the three insertion fields (east, north, height), the rotation and the
## note that states the map conversion's CRS.
func model_box() -> Control:
	return _model_box


func insertion_fields() -> Array[NumberField]:
	return _insertion


func insertion_row() -> Control:
	return _insertion_row


func rotation_field() -> NumberField:
	return _rotation


func model_crs_note() -> Label:
	return _model_crs_note


## The near band the vegetation import sends (`near_band_m`), as typed. Only a vegetation import shows the field.
func _on_near_band_changed(value: float) -> void:
	if _populating:
		return
	_settings["near_band_m"] = value


## The tree spacing the vegetation import sends (`tree_spacing_m`), as typed.
func _on_tree_spacing_changed(value: float) -> void:
	if _populating:
		return
	_settings["tree_spacing_m"] = value


func _on_clip_selected(index: int) -> void:
	if _populating:
		return
	_settings["clip"] = _clip_for(index)
	_refresh_clip_visibility()
	_refresh_buttons()


func _on_corridor_changed(_value: Variant = null) -> void:
	if _populating or _clip.selected != CLIP_CORRIDOR:
		return
	_settings["clip"] = _corridor_clip()
	_refresh_buttons()


## A box the user edits is theirs: the pre-fill from the extent no longer replaces it.
func _on_bbox_changed(_value: float) -> void:
	if _populating:
		return
	_bbox_edited = true
	if _clip.selected == CLIP_BBOX:
		_settings["clip"] = _bbox_clip()
	_refresh_buttons()


func _on_class_toggled(_on: bool) -> void:
	if _populating:
		return
	_settings["point_classes"] = _class_selection()
	_refresh_buttons()


func _on_resolution_changed(_value: Variant = null) -> void:
	if _populating:
		return
	_settings["display_resolution_m"] = _resolution.value() if _resolution_check.button_pressed else null


func _on_nodata_toggled(on: bool) -> void:
	if _populating:
		return
	if on and not _nodata_edited:
		_nodata.set_value(float(_nodata_suggested) if _nodata_suggested != null else NODATA_DEFAULT)
	_nodata.editable = on
	_apply_nodata()
	_refresh_buttons()


func _on_nodata_text_changed(_text: String) -> void:
	if _populating:
		return
	_nodata_edited = true
	_apply_nodata()
	_refresh_buttons()


func _on_kind_selected(index: int) -> void:
	_kind = KIND_CHOICES[index]


## Writes the no-data value: `null` while unticked, the exact number while ticked. Text that is not a number keeps the
## last number, and the reason on the primary button says why Import waits.
func _apply_nodata() -> void:
	if not _nodata_check.button_pressed:
		_settings["nodata"] = null
	elif _nodata.is_valid():
		_settings["nodata"] = _nodata.value()


## The point classes. Ticks unchanged from how they were filled send the suggestion as it is; otherwise every box ticked
## sends `null` (every class), and any other choice sends the sorted list of the ticked codes.
func _class_selection() -> Variant:
	var checked := _checked_classes()
	if checked == _initial_ticks:
		return _suggested_classes
	if checked.size() == _class_checks.size():
		return null
	return checked


func _checked_classes() -> Array[int]:
	var checked: Array[int] = []
	for check in _class_checks:
		if check.button_pressed:
			checked.append(int(check.get_meta(&"class_code")))
	checked.sort()
	return checked


## Fills the layer checklist from the report's `layer:<name>` counts, every layer ticked, or only those the report suggests when it
## names some (a map service's defaults, T-259). A file with one table or none has no checklist, and its settings carry no `layers` at
## all, so the backend reads what it reads.
func _populate_layers() -> void:
	_clear(_layer_box)
	_layer_checks.clear()
	var layers := _layer_counts()
	_row_layers.visible = layers.size() > 1
	if layers.size() <= 1:
		return
	var suggested: Variant = (_report.get("suggested_settings", {}) as Dictionary).get("layers")
	if _reimport_locked and _reimport_settings.get("layers") is Array:
		suggested = _reimport_settings["layers"]
	var titles := service_layer_titles()
	for layer: Dictionary in layers:
		var check := CheckBox.new()
		var layer_name := String(layer["name"])
		if _provider_id.is_empty() or not titles.has(layer_name):
			check.text = tr("%s (%s)") % [layer_name, Fmt.count(int(layer["count"]))]
		else:
			check.text = String(titles[layer_name])
		# A long name is cut with an ellipsis, so the dialog keeps its width; the tooltip gives the whole name and count.
		check.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
		check.tooltip_text = check.text
		check.set_meta(&"layer_name", layer_name)
		check.button_pressed = not (suggested is Array) or (suggested as Array).has(layer_name)
		check.toggled.connect(_on_layer_toggled)
		_layer_box.add_child(check)
		_layer_checks.append(check)
	_settings["layers"] = _checked_layer_names()


## The layers the report counts, in the order it lists them: each as {name, count}.
func _layer_counts() -> Array[Dictionary]:
	var counts: Dictionary = _report.get("counts", {})
	var layers: Array[Dictionary] = []
	for key: Variant in counts.keys():
		var key_name := String(key)
		if key_name.begins_with(LAYER_COUNT_PREFIX):
			layers.append({"name": key_name.trim_prefix(LAYER_COUNT_PREFIX), "count": int(counts[key])})
	return layers


## The names of the ticked layers, in the checklist's order: what `settings.layers` holds.
func _checked_layer_names() -> Array:
	var names: Array = []
	for check in _layer_checks:
		if check.button_pressed:
			names.append(String(check.get_meta(&"layer_name")))
	return names


func _on_layer_toggled(_on: bool) -> void:
	if _populating:
		return
	_settings["layers"] = _checked_layer_names()
	_refresh_buttons()


func _clip_for(index: int) -> Variant:
	match index:
		CLIP_CORRIDOR:
			return _corridor_clip()
		CLIP_BBOX:
			return _bbox_clip()
	return null


func _corridor_clip() -> Dictionary:
	var ranged := _station_range_active()
	return {
		"type": "corridor",
		"buffer_m": _buffer.value(),
		"alignment_ids": [],
		"station_from": _station_from.value() if ranged else null,
		"station_to": _station_to.value() if ranged else null,
	}


func _bbox_clip() -> Dictionary:
	return {
		"type": "bbox",
		"min_e": _bbox[0].value(),
		"min_n": _bbox[1].value(),
		"max_e": _bbox[2].value(),
		"max_n": _bbox[3].value(),
	}


func _station_range_active() -> bool:
	return _clip.selected == CLIP_CORRIDOR and _row_station.visible and _station_check.button_pressed


func _bbox_is_valid() -> bool:
	return _bbox[0].value() < _bbox[2].value() and _bbox[1].value() < _bbox[3].value()


## Re-fills the box from the extent while the user has not edited it. The extent is the answer only when the horizontal
## CRS is the project's CRS; otherwise the box starts at zero and has to be entered.
func _refresh_bbox_prefill() -> void:
	if _bbox_edited:
		return
	_populating = true
	_set_bbox_values(_extent_or_zero())
	_populating = false
	if _clip.selected == CLIP_BBOX:
		_settings["clip"] = _bbox_clip()


# --- population -----------------------------------------------------------------------------------------------------

func _populate_settings() -> void:
	_populating = true
	_horizontal.set_code(_text_of(_settings, "horizontal_crs"))
	_vertical.set_code(_text_of(_settings, "vertical_crs"))
	_order.select(maxi(0, ORDER_CHOICES.find(String(_settings["coordinate_order"]))))
	_order_note.text = auto_order_text(_format_id)
	_unit.set_value(float(_settings["linear_unit_m"]))
	_populate_dxf()
	_populate_model()
	_populate_clip()
	_populate_download()
	_attribution_row.visible = _provider_id.is_empty()
	_licence_row.visible = _provider_id.is_empty()
	_populate_classes()
	_populate_layers()
	_populate_raster()
	_populate_vegetation()
	_populate_kind()
	_populate_storage()
	_name_edited = false
	_prefill_name()
	_prefill_text_fields()
	_populating = false
	_refresh_buttons()
	_fit_later()


## Where the files are kept (T-312): only for files, and only when the backend's report proposes a storage.
func _populate_storage() -> void:
	var proposed := String(_report.get("storage", ""))
	_storage_row.visible = _provider_id.is_empty() and _storage_store != null and not proposed.is_empty()
	if _storage_row.visible:
		var present := String(_storage_store.reference(_reimport_of).get("storage", ""))
		_storage.show_for(PackedStringArray(_path_list()), int(_report.get("bytes", 0)), proposed, present)


## The choice of where the files are kept (T-312). `store` knows the project's place and the named folders.
func bind_references(store: ReferenceStore) -> void:
	_storage_store = store
	_storage.bind(store)
	_storage.minimum_size_changed.connect(_fit_later)


func storage_box() -> ImportStorageBox:
	return _storage


## The Name of the import: the re-import source's name, else the automatic name (the file's name, or the online source's title).
## A name the user has typed is kept.
func _prefill_name() -> void:
	if _name_edited:
		return
	var was_populating := _populating
	_populating = true
	var from_source := String(_reimport_entry().get("name", "")).strip_edges()
	_name_field.text = from_source if not from_source.is_empty() else _auto_name
	_populating = was_populating


## A typed name is the user's: a later re-import does not replace it.
func _on_name_typed(_text: String) -> void:
	if not _populating:
		_name_edited = true


## The attribution and the licence of the import: the re-import source's values, else the file names' hints, else empty. A
## field the user has typed in keeps what the user typed. The placeholder licence of a source is shown as empty.
func _prefill_text_fields() -> void:
	var was_populating := _populating
	_populating = true
	if not _attribution_edited:
		_attribution.text = _attribution_prefill()
	if not _licence_edited:
		_licence.text = _licence_prefill()
	_populating = was_populating
	_refresh_text_notes()


## The note under Attribution and under Licence. The file-name suggestion is named only while a hint fills the field the user
## has not typed in; otherwise Attribution says where it is shown, and Licence says what it means.
func _refresh_text_notes() -> void:
	_attribution_note.text = tr("Suggested from the file names; check it.") if _attribution_from_hint() else tr("Shown in Data sources.")
	_licence_note.text = tr("Suggested from the file names; check it.") if _licence_from_hint() else tr("The terms the data is shared under.")


func _attribution_from_hint() -> bool:
	if _attribution_edited or not String(_reimport_entry().get("attribution", "")).strip_edges().is_empty():
		return false
	return not _text_or_default(_report.get("attribution_hint"), "").is_empty()


func _licence_from_hint() -> bool:
	if _licence_edited or not _licence_from_source().is_empty():
		return false
	return not _text_or_default(_report.get("licence_hint"), "").is_empty()


func _attribution_prefill() -> String:
	var from_source := String(_reimport_entry().get("attribution", "")).strip_edges()
	if not from_source.is_empty():
		return from_source
	return _text_or_default(_report.get("attribution_hint"), "")


func _licence_prefill() -> String:
	var from_source := _licence_from_source()
	if not from_source.is_empty():
		return from_source
	return _text_or_default(_report.get("licence_hint"), "")


## The licence of the re-import source, or "" when it has none or only the unknown-licence placeholder.
func _licence_from_source() -> String:
	var from_source := String(_reimport_entry().get("licence", "")).strip_edges()
	return "" if from_source == UNKNOWN_LICENCE else from_source


## The existing source the re-import selector chose, or an empty dictionary.
func _reimport_entry() -> Dictionary:
	for source in _sources:
		if String(source.get("id", "")) == _reimport_of:
			return source
	return {}


## The download limit of an online source that has one (ČÚZK sources do, as `max_total_mb`), with the total the inspection
## reported beside it.
func _populate_download() -> void:
	var limited := not _provider_id.is_empty() and _provider_query.has("max_total_mb")
	_row_max_total.visible = limited
	if not limited:
		return
	_max_total.set_value(float(_provider_query["max_total_mb"]))
	_max_total_note.text = _download_text()


## The download the inspection counted, in plain words, or that it counted none.
func _download_text() -> String:
	var counts: Dictionary = _report.get("counts", {})
	if not counts.has("bytes"):
		return tr("The inspection did not count the download.")
	return tr("At inspection, the clip needed %s MB to download. The import is refused above this limit.") % Fmt.number(float(counts["bytes"]) / 1000000.0, 1)


func _populate_clip() -> void:
	# An online source is always clipped, so its "None" is disabled and a missing clip becomes its corridor.
	var online := not _provider_id.is_empty()
	if _settings["clip"] == null and (online or not _alignments.is_empty()):
		_settings["clip"] = _default_corridor()
	var clip: Variant = _settings["clip"]
	var clip_dict: Dictionary = clip if clip is Dictionary else {}
	var choice := CLIP_NONE
	match String(clip_dict.get("type", "")):
		"corridor":
			choice = CLIP_CORRIDOR
		"bbox":
			choice = CLIP_BBOX
	_clip.set_item_disabled(CLIP_NONE, online)
	_clip_note.text = tr("An online source is always clipped: a corridor or a box, not the whole file.") if online else tr("The part of the file that is imported. None imports everything the file holds.")
	if online and choice == CLIP_NONE:
		choice = CLIP_CORRIDOR
	_bbox_edited = choice == CLIP_BBOX
	_buffer.set_value(float(clip_dict.get("buffer_m", CORRIDOR_DEFAULT_M)))
	var single := _alignments.size() == 1
	_row_station.visible = single
	if single:
		var start_m := float(_alignments[0].get("station_start", 0.0))
		var end_m := float(_alignments[0].get("station_end", 0.0))
		var from_value: Variant = clip_dict.get("station_from")
		var to_value: Variant = clip_dict.get("station_to")
		_station_from.set_value(float(from_value) if from_value != null else start_m)
		_station_to.set_value(float(to_value) if to_value != null else end_m)
	_station_check.button_pressed = clip_dict.get("station_from") != null and single
	if choice == CLIP_BBOX:
		_set_bbox_values([clip_dict.get("min_e", 0.0), clip_dict.get("min_n", 0.0), clip_dict.get("max_e", 0.0), clip_dict.get("max_n", 0.0)])
	else:
		_set_bbox_values(_extent_or_zero())
	_clip.select(choice)
	_refresh_clip_visibility()


func _default_corridor() -> Dictionary:
	return {"type": "corridor", "buffer_m": CORRIDOR_DEFAULT_M, "alignment_ids": [], "station_from": null, "station_to": null}


func _set_bbox_values(values: Array) -> void:
	for index in 4:
		_bbox[index].set_value(float(values[index]))
	var crs := Session.crs()
	if crs.is_empty():
		_bbox_note.text = tr("Box in the project's coordinate system.")
	else:
		_bbox_note.text = tr("Box in the project's coordinate system (%s).") % crs


## The report's extent when the horizontal CRS is the project's CRS (the only case where the box means the same place);
## otherwise zeros, so the box has to be entered.
func _extent_or_zero() -> Array:
	var extent: Variant = _report.get("extent")
	if extent is Array and _text_of(_settings, "horizontal_crs") == Session.crs() and not Session.crs().is_empty():
		return extent
	return [0.0, 0.0, 0.0, 0.0]


func _refresh_clip_visibility() -> void:
	_corridor_box.visible = _clip.selected == CLIP_CORRIDOR
	_bbox_box.visible = _clip.selected == CLIP_BBOX


func _populate_classes() -> void:
	_clear(_class_box)
	_class_checks.clear()
	var classes := _sample_classes()
	_row_classes.visible = not classes.is_empty()
	var listed: Variant = _settings["point_classes"]
	var total := _sample_total_points()
	for pair: Vector2i in classes:
		var share := 100.0 * float(pair.y) / float(maxi(1, total))
		var check := CheckBox.new()
		check.text = tr("%s · %s %% of the sample") % [class_label(pair.x), Fmt.number(share, 1)]
		check.set_meta(&"class_code", pair.x)
		check.button_pressed = listed == null or (listed as Array).has(pair.x)
		check.toggled.connect(_on_class_toggled)
		_class_box.add_child(check)
		_class_checks.append(check)
	_initial_ticks = _checked_classes()


func _populate_raster() -> void:
	var raster := _is_raster()
	_row_resolution.visible = raster
	# Imagery records its no-data value but never applies it (C1 review decision 8), so the row is shown for terrain only.
	_row_nodata.visible = raster and _kind != "imagery"
	var resolution: Variant = _settings["display_resolution_m"]
	_resolution_check.button_pressed = resolution != null
	_resolution.set_value(float(resolution) if resolution != null else RESOLUTION_DEFAULT_M)
	var nodata: Variant = _settings["nodata"]
	_nodata_suggested = nodata
	_nodata_edited = false
	_nodata_check.button_pressed = nodata != null
	_nodata.editable = nodata != null
	_nodata.set_value(float(nodata) if nodata != null else NODATA_DEFAULT)


func _populate_kind() -> void:
	var kinds := _reader_kinds(_format_id)
	# An online source supplies its own kind, so the kind is shown as text there, as for a reader that takes one kind.
	var fixed := not _provider_id.is_empty()
	var both := not fixed and kinds.has("terrain") and kinds.has("imagery")
	var shown := maxi(0, KIND_CHOICES.find(_kind))
	_kind_choice.select(shown)
	_kind_choice.visible = both
	_kind_choice.disabled = not both
	_kind_text.text = kind_titles()[shown]
	_kind_text.visible = not both
	if fixed:
		_kind_note.text = tr("The online source supplies this kind of data.")
	elif kinds.size() <= 1:
		_kind_note.text = tr("This reader takes only one kind. To import these files as the other kind, go back to the Source step.")
	else:
		_kind_note.text = tr("This reader takes several kinds. To import these files as another kind, go back to the Source step and choose it under Import as.")
	_kind_note.visible = not both
	_kind_definition_note.visible = both


func _reader_kinds(format_id: String) -> PackedStringArray:
	for reader in _readers:
		if String(reader.get("format_id", "")) == format_id:
			var kinds := PackedStringArray()
			var listed: Array = reader.get("kinds", [])
			for kind: Variant in listed:
				kinds.append(String(kind))
			return kinds
	return PackedStringArray()


func _is_raster() -> bool:
	var counts: Dictionary = _report.get("counts", {})
	return counts.has("width") and counts.has("height")


## The number of points the inspection sampled, the base of every class share.
func _sample_total_points() -> int:
	var counts: Dictionary = _report.get("counts", {})
	return int(counts.get("sample_points", 0))


## The `sample_class_<N>` counts as (code, points), sorted by code.
func _sample_classes() -> Array[Vector2i]:
	var counts: Dictionary = _report.get("counts", {})
	var classes: Array[Vector2i] = []
	for key: Variant in counts.keys():
		var key_name := String(key)
		if key_name.begins_with("sample_class_") and key_name.trim_prefix("sample_class_").is_valid_int():
			classes.append(Vector2i(int(key_name.trim_prefix("sample_class_")), int(counts[key])))
	classes.sort_custom(func(a: Vector2i, b: Vector2i) -> bool: return a.x < b.x)
	return classes


# --- the report and the result --------------------------------------------------------------------------------------

func _render_report() -> void:
	_clear(_report_box)
	if not _inspect_error.is_empty():
		_report_box.add_child(_wrapped_label(_inspect_error, &"ErrorLabel"))
	elif not _report.is_empty():
		_fill_report()
	_fit_later()


func _fill_report() -> void:
	var declared: Variant = _report.get("declared_crs")
	var grid := _pair_grid()
	_add_pair(grid, tr("Format"), format_label(_format_id))
	if _provider_id.is_empty():
		_add_pair(grid, tr("Files"), tr_n("%s file", "%s files", _files.size()) % Fmt.count(_files.size()))
	else:
		_add_pair(grid, tr("Source"), _provider_title)
		_add_pair(grid, tr("Attribution"), String(_provider_info(_provider_id).get("attribution", "")))
	_add_pair(grid, tr("Kind"), kind_titles()[maxi(0, KIND_CHOICES.find(_kind))])
	_add_pair(grid, tr("Declared CRS"), String(declared) if declared != null else tr("None declared"))
	_add_pair(grid, tr("Extent"), extent_text(_report.get("extent")))
	_add_pair(grid, tr("Counts"), _counts_text())
	_add_pair(grid, tr("Licence"), _text_or_default(_report.get("licence_hint"), tr("Not stated")))
	_report_box.add_child(grid)
	if _provider_id.is_empty() and VECTOR_KINDS.has(_kind) and _import_as_kind().is_empty():
		_report_box.add_child(_note(tr("A vector file does not say what it holds. Change this under Import as on the Source step.")))
	for notice: Variant in _provider_info(_provider_id).get("notices", []):
		_report_box.add_child(_note(String(notice)))
	if declared == null:
		_report_box.add_child(_wrapped_label(tr("No coordinate system declared — choose one in Settings"), &"ErrorLabel"))
	var warnings: Array = _report.get("warnings", [])
	var refs: Array = _report.get("warning_refs", [])
	for index in warnings.size():
		var ref: Dictionary = refs[index] if index < refs.size() else {}
		var key := String(ref.get("key", ""))
		if declared == null and NO_CRS_KEYS.has(key):
			continue  # the red notice above says it
		_report_box.add_child(_wrapped_label(Messages.text(key, ref.get("args", {}), String(warnings[index]))))
	if not _sample_classes().is_empty():
		_report_box.add_child(_class_table())


func _render_result() -> void:
	_clear(_result_box)
	_result_box.add_child(_wrapped_label(tr("Imported \"%s\"") % String(_result.get("name", "")), &"PanelTitle"))
	var grid := _pair_grid()
	_add_pair(grid, tr("Added"), str(int(_result.get("added", 0))))
	_add_pair(grid, tr("Changed"), str(int(_result.get("changed", 0))))
	_add_pair(grid, tr("Unchanged"), str(int(_result.get("unchanged", 0))))
	_add_pair(grid, tr("Removed"), str(int(_result.get("removed", 0))))
	_add_pair(grid, tr("Effective CRS"), String(_result.get("effective_crs", "")))
	_add_pair(grid, tr("Transformation"), _transformation_text())
	_add_pair(grid, tr("Licence"), _text_or_default(_result_licence, tr("Not stated")))
	_add_pair(grid, tr("Attribution"), _text_or_default(_result_attribution, tr("Not recorded")))
	_result_box.add_child(grid)
	# T-250: each warning of the import through Messages, from its key and arguments (F214)
	var warnings: Array = _result.get("warnings", [])
	var refs: Array = _result.get("warning_refs", [])
	for index in warnings.size():
		var ref: Dictionary = refs[index] if index < refs.size() and refs[index] is Dictionary else {}
		_result_box.add_child(_wrapped_label(Messages.text(String(ref.get("key", "")), ref.get("args", {}), String(warnings[index]))))
	_fit_later()


func _transformation_text() -> String:
	var transformation := String(_result.get("transformation", ""))
	if transformation.is_empty() or transformation == NO_TRANSFORMATION:
		return tr("None needed")
	var accuracy: Variant = _result.get("transformation_accuracy_m")
	if accuracy == null:
		return tr("%s (accuracy not stated)") % transformation
	return tr("%s, accurate to %s m") % [transformation, Fmt.number(float(accuracy), 2)]


func _counts_text() -> String:
	var counts: Dictionary = _report.get("counts", {})
	if _is_raster():
		return raster_text(counts)
	if counts.has("points"):
		var points := int(counts["points"])
		return tr_n("%s point", "%s points", points) % Fmt.count(points)
	if counts.has("sheets"):
		var sheets := int(counts["sheets"])
		var text := tr_n("%s sheet", "%s sheets", sheets) % Fmt.count(sheets)
		if counts.has("bytes"):
			text += tr(", %s MB to download") % Fmt.number(float(counts["bytes"]) / 1000000.0, 1)
		return text
	if counts.has("tiles"):
		var tiles := int(counts["tiles"])
		return tr_n("%s tile", "%s tiles", tiles) % Fmt.count(tiles)
	if counts.has("point") or counts.has("line") or counts.has("polygon"):
		var features := int(counts.get("point", 0)) + int(counts.get("line", 0)) + int(counts.get("polygon", 0))
		return tr_n("%s feature", "%s features", features) % Fmt.count(features)
	return tr("Not counted")


func _class_table() -> GridContainer:
	var grid := _pair_grid()
	_add_pair(grid, tr("Point class"), tr("Share of the sampled points"))
	var total := _sample_total_points()
	for pair: Vector2i in _sample_classes():
		_add_pair(grid, class_label(pair.x), tr("%s %%") % Fmt.number(100.0 * float(pair.y) / float(maxi(1, total)), 1))
	return grid


func _describe_source() -> String:
	if not _provider_id.is_empty():
		return tr("Online source: %s") % _provider_title
	if _files.is_empty():
		return tr("Nothing chosen yet.")
	var names := PackedStringArray()
	for file in _files:
		names.append(file.get_file())
	return tr("Chosen: %s") % ", ".join(names)


# --- building the dialog ---------------------------------------------------------------------------------------------

func _build() -> void:
	_populating = true
	_column = VBoxContainer.new()
	_column.add_theme_constant_override(&"separation", 12)
	add_child(_column)
	_steps_row = _build_steps()
	_column.add_child(_steps_row)
	_pages = [_build_source_page(), _build_inspect_page(), _build_settings_page(), _build_import_page(), _build_result_page()]
	for page in _pages:
		_column.add_child(page)
	# The footer shows only a refusal, so it takes the theme's error colour, as the inspect error does.
	_hint = _wrapped_label("", &"ErrorLabel")
	_hint.name = "Hint"
	_hint.visible = false
	_column.add_child(_hint)

	_file_dialog = FileDialog.new()
	_file_dialog.access = FileDialog.ACCESS_FILESYSTEM
	_file_dialog.file_mode = FileDialog.FILE_MODE_OPEN_FILES
	_file_dialog.use_native_dialog = true
	_file_dialog.title = tr("Choose files to import")
	_file_dialog.files_selected.connect(set_files)
	_file_dialog.canceled.connect(_on_files_canceled)
	add_child(_file_dialog)

	_back = add_button(tr("Back"), false, &"back")
	_share_requester()
	_populating = false
	_enter_step(STEP_SOURCE)


func _build_steps() -> Control:
	var row := HBoxContainer.new()
	row.name = "Steps"
	row.auto_translate_mode = Node.AUTO_TRANSLATE_MODE_DISABLED  # the names are translated already, see [method Ribbon._init]
	row.add_theme_constant_override(&"separation", 8)
	for index in step_names().size():
		if index > 0:
			var dot := Label.new()
			dot.text = "·"
			dot.theme_type_variation = &"MutedLabel"
			row.add_child(dot)
		var label := Label.new()
		label.text = tr("%s %s") % [Fmt.count(index + 1), step_names()[index]]
		row.add_child(label)
		_step_labels.append(label)
	return row


func _build_source_page() -> Control:
	var page := _page("SourcePage")
	_source_intro = _wrapped_label(tr("Choose files to import, or an online source. Several files of one format, such as the sheets of one survey, form one source."))
	page.add_child(_source_intro)
	var buttons := HBoxContainer.new()
	buttons.add_theme_constant_override(&"separation", 8)
	var files := Button.new()
	files.name = "Files"
	files.text = tr("Files…")
	files.pressed.connect(_on_files_pressed)
	buttons.add_child(files)
	_online = Button.new()
	_online.name = "OnlineSource"
	_online.text = tr("Online source")
	_online.tooltip_text = tr("Download a source from one of the online services listed below")
	_online.pressed.connect(show_online_sources)
	buttons.add_child(_online)
	_new_project = Button.new()
	_new_project.name = "NewProject"
	_new_project.text = tr("New project…")
	_new_project.tooltip_text = tr("Create the project the imported data will belong to")
	_new_project.pressed.connect(new_project_requested.emit)
	buttons.add_child(_new_project)
	page.add_child(buttons)
	_files_label = _wrapped_label(tr("Nothing chosen yet."), &"MutedLabel")
	page.add_child(_files_label)
	_provider_box = VBoxContainer.new()
	_provider_box.name = "Providers"
	_provider_box.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_provider_box.add_theme_constant_override(&"separation", 12)
	_provider_scroll = _capped_scroll(_provider_box, "ProviderScroll")
	_provider_scroll.visible = false
	page.add_child(_provider_scroll)
	_provider_kind = OptionButton.new()
	_provider_kind.name = "ProviderKind"
	_provider_kind.item_selected.connect(_on_provider_kind_selected)
	_provider_kind_row = _row(tr("Kind"), _provider_kind, [_note(tr("The online source supplies several kinds of data. Choose the one to import."))])
	_provider_kind_row.visible = false
	page.add_child(_provider_kind_row)
	_source_error_label = _wrapped_label("", &"ErrorLabel")
	_source_error_label.visible = false
	page.add_child(_source_error_label)
	_import_as_note = _note(tr("Detect reads the files and finds their kind. Choose a kind only when that is wrong."))
	_import_as_row = _row(tr("Import as"), _build_import_as(), [_import_as_note])
	page.add_child(_import_as_row)
	return page


func _build_import_as() -> OptionButton:
	_import_as = OptionButton.new()
	_import_as.name = "ImportAs"
	for choice_title in import_as_titles():
		_import_as.add_item(choice_title)
	_import_as.item_selected.connect(_on_import_as_selected)
	return _import_as


func _build_inspect_page() -> Control:
	var page := _page("InspectPage")
	_inspect_busy = _wrapped_label("")
	_inspect_busy.visible = false
	page.add_child(_inspect_busy)
	_report_box = VBoxContainer.new()
	_report_box.name = "Report"
	_report_box.add_theme_constant_override(&"separation", 8)
	page.add_child(_capped_scroll(_report_box, "ReportScroll"))
	return page


func _build_settings_page() -> Control:
	var page := _page("SettingsPage")
	_settings_error_label = _wrapped_label("", &"ErrorLabel")
	_settings_error_label.visible = false
	page.add_child(_settings_error_label)
	_settings_reimport_note = _wrapped_label(tr("A re-import keeps the settings of its source. Change them here only if the files now need it."), &"MutedLabel")
	_settings_reimport_note.name = "ReimportSettingsNote"
	_settings_reimport_note.visible = false
	page.add_child(_settings_reimport_note)

	var form := VBoxContainer.new()
	form.name = "Form"
	form.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	form.add_theme_constant_override(&"separation", 12)
	page.add_child(_capped_scroll(form, "SettingsScroll"))

	_horizontal = CrsPicker.new()
	_horizontal.name = "HorizontalCrs"
	_horizontal.set_kind_filter("horizontal")
	_horizontal.code_changed.connect(_on_horizontal_changed)
	_horizontal.submitted.connect(_on_field_submitted)
	form.add_child(_row(tr("Horizontal CRS"), _horizontal, [_note(tr("Required. The coordinate system the data is in, found by code or name."))]))

	_vertical = CrsPicker.new()
	_vertical.name = "VerticalCrs"
	_vertical.set_kind_filter("vertical")
	_vertical.code_changed.connect(_on_vertical_changed)
	_vertical.submitted.connect(_on_field_submitted)
	form.add_child(_row(tr("Vertical CRS"), _vertical, [_note(tr("Recorded only — heights are not transformed."))]))

	_order = OptionButton.new()
	_order.name = "CoordinateOrder"
	for choice_title in order_titles():
		_order.add_item(choice_title)
	_order.item_selected.connect(_on_order_selected)
	_order_note = _note("")
	form.add_child(_row(tr("Coordinate order"), _order, [_order_note]))

	_unit = _number_field("LinearUnit", 0.0, true, 0.01)
	_unit.value_edited.connect(_on_unit_changed)
	_linear_row = _row(tr("Linear unit"), _with_unit(_unit, UNIT_SUFFIX), [_note(tr("Metres per source unit: 1 for metres, 0.3048 for feet."))])
	form.add_child(_linear_row)
	form.add_child(_build_dxf_rows())
	form.add_child(_build_model_rows())
	form.add_child(_build_layers_row())

	form.add_child(_build_clip_row())
	form.add_child(_build_download_row())
	form.add_child(_build_classes_row())
	form.add_child(_build_raster_rows())
	form.add_child(_build_kind_row())
	# The Name row sits directly below Kind, for every kind (review fix 2, F1): with it at the foot of the form, the window at
	# 1600 x 900 shows neither Name nor Licence.
	form.add_child(_build_name_row())
	_storage_row = _row(tr("Keep the data"), _storage)
	_storage_row.visible = false
	form.add_child(_storage_row)
	form.add_child(_build_vegetation_rows())
	form.add_child(_build_reimport_row())
	form.add_child(_build_attribution_rows())
	return page


func _build_name_row() -> Control:
	_name_field = LineEdit.new()
	_name_field.name = "SourceName"
	_name_field.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_name_field.text_submitted.connect(_on_field_submitted)
	_name_field.text_changed.connect(_on_name_typed)
	_name_row = _row(tr("Name"), _name_field, [_note(tr("The name the source has in the project. Leave it empty for no name."))])
	return _name_row


## The vegetation settings (T-155 Part B): the near band and the tree spacing, shown only for a vegetation import, with the backend's
## defaults. A refusal of the backend names the field in its own message, which the dialog shows as it is.
func _build_vegetation_rows() -> Control:
	var group := VBoxContainer.new()
	group.name = "VegetationSettings"
	group.add_theme_constant_override(&"separation", 8)
	_near_band = _number_field("NearBand", 0.0, false, 10.0)
	_near_band.maximum = NEAR_BAND_MAX_M
	_near_band.value_edited.connect(_on_near_band_changed)
	_tree_spacing = _number_field("TreeSpacing", TREE_SPACING_MIN_M, false, 1.0)
	_tree_spacing.maximum = TREE_SPACING_MAX_M
	_tree_spacing.value_edited.connect(_on_tree_spacing_changed)
	# The two fields share one row (review fix 2, F1): each is a labelled column with its range hint under it.
	var pair := HBoxContainer.new()
	pair.name = "VegetationPair"
	pair.add_theme_constant_override(&"separation", 24)
	_row_near_band = _field_column("NearBandField", tr("Near band"), _with_unit(_near_band, UNIT_SUFFIX), [_note(tr("0 turns the near band off. A value below 6 m is widened to the 6 m track clearance."))])
	_row_tree_spacing = _field_column("TreeSpacingField", tr("Tree spacing"), _with_unit(_tree_spacing, UNIT_SUFFIX), [_note(tr("The spacing of the trees in a woodland, from 3 to 30 m."))])
	pair.add_child(_row_near_band)
	pair.add_child(_row_tree_spacing)
	group.add_child(pair)
	return group


## One labelled field of a shared row: its caption above the field, and its hints under it.
func _field_column(column_name: String, caption_text: String, field: Control, notes: Array) -> VBoxContainer:
	var column := VBoxContainer.new()
	column.name = column_name
	column.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	column.add_theme_constant_override(&"separation", 4)
	column.add_child(_caption(caption_text))
	field.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	column.add_child(field)
	for note: Variant in notes:
		column.add_child(note as Control)
	return column


## The vegetation settings of the settings page, from `_settings`: shown only when the import is a vegetation import.
func _populate_vegetation() -> void:
	var vegetation := _kind == "vegetation"
	_row_near_band.visible = vegetation
	_row_tree_spacing.visible = vegetation
	_near_band.set_value(float(_settings.get("near_band_m", NEAR_BAND_DEFAULT_M)))
	_tree_spacing.set_value(float(_settings.get("tree_spacing_m", TREE_SPACING_DEFAULT_M)))


## The near band field of the settings page (T-155 Part B).
func near_band_field() -> NumberField:
	return _near_band


func near_band_row() -> Control:
	return _row_near_band


## The tree spacing field of the settings page (T-155 Part B).
func tree_spacing_field() -> NumberField:
	return _tree_spacing


func tree_spacing_row() -> Control:
	return _row_tree_spacing


## The download limit of an online source (`max_total_mb`): a number in MB, with the download the inspection counted.
func _build_download_row() -> Control:
	_max_total = _number_field("DownloadLimit", 0.0, true, 10.0)
	_max_total.value_edited.connect(_on_max_total_changed)
	_max_total_note = _note("")
	_row_max_total = _row(tr("Download limit"), _with_unit(_max_total, "MB"), [_max_total_note])
	return _row_max_total


## The existing sources a re-import can refresh. "— none —" is the first choice, so the selector is never empty.
func _build_reimport_row() -> Control:
	_reimport = OptionButton.new()
	_reimport.name = "ReimportOf"
	_reimport.add_item(tr("— none —"))
	_reimport.item_selected.connect(_on_reimport_selected)
	_reimport_note = _note(tr("Choose a source to refresh it: objects that match keep their identifiers, and the source keeps its id."))
	_reimport_row = _row(tr("Re-import of"), _reimport, [_reimport_note])
	return _reimport_row


## Attribution and licence of a file import, recorded on the source (F53). An online source's come from the provider, so
## these rows are hidden for one.
func _build_attribution_rows() -> Control:
	var group := VBoxContainer.new()
	group.name = "AttributionFields"
	group.add_theme_constant_override(&"separation", 12)
	_attribution = LineEdit.new()
	_attribution.name = "AttributionField"
	_attribution.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_attribution.text_changed.connect(_on_attribution_typed)
	_attribution_note = _note(tr("Shown in Data sources."))
	_attribution_row = _row(tr("Attribution"), _attribution, [_attribution_note])
	group.add_child(_attribution_row)
	_licence = LineEdit.new()
	_licence.name = "LicenceField"
	_licence.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_licence.text_changed.connect(_on_licence_typed)
	_licence_note = _note(tr("The terms the data is shared under."))
	_licence_row = _row(tr("Licence"), _licence, [_licence_note])
	group.add_child(_licence_row)
	return group


func _build_kind_row() -> Control:
	var field := VBoxContainer.new()
	field.name = "KindField"
	field.add_theme_constant_override(&"separation", 4)
	_kind_choice = OptionButton.new()
	_kind_choice.name = "Kind"
	for choice_title in kind_titles():
		_kind_choice.add_item(choice_title)
	_kind_choice.item_selected.connect(_on_kind_selected)
	field.add_child(_kind_choice)
	_kind_text = Label.new()
	_kind_text.name = "KindText"
	field.add_child(_kind_text)
	_kind_note = _note(tr("This reader takes only one kind. To import these files as the other kind, go back to the Source step."))
	field.add_child(_kind_note)
	_kind_definition_note = _note(tr("Terrain is a height surface; imagery is a picture laid on it."))
	return _row(tr("Kind"), field, [_kind_definition_note])


func _build_clip_row() -> Control:
	var group := VBoxContainer.new()
	group.name = "ClipGroup"
	group.add_theme_constant_override(&"separation", 8)
	_clip = OptionButton.new()
	_clip.name = "Clip"
	for choice_title in clip_titles():
		_clip.add_item(choice_title)
	_clip.item_selected.connect(_on_clip_selected)
	group.add_child(_clip)

	_corridor_box = VBoxContainer.new()
	_corridor_box.name = "CorridorClip"
	_corridor_box.add_theme_constant_override(&"separation", 8)
	_buffer = _number_field("Buffer", 0.0, true, 1.0)
	_buffer.maximum = BUFFER_MAX_M
	_buffer.set_value(CORRIDOR_DEFAULT_M)
	_buffer.value_edited.connect(_on_corridor_changed)
	_corridor_box.add_child(_row(tr("Buffer half-width"), _with_unit(_buffer, UNIT_SUFFIX), [_note(tr("The corridor around the alignments, in metres."))]))
	_row_station = HBoxContainer.new()
	_row_station.name = "StationRange"
	_row_station.add_theme_constant_override(&"separation", 8)
	_station_check = CheckBox.new()
	_station_check.text = tr("Only part of the alignment")
	_station_check.toggled.connect(_on_corridor_changed)
	_row_station.add_child(_station_check)
	_station_from = _station_box("StationFrom")
	_station_to = _station_box("StationTo")
	_row_station.add_child(_caption(tr("From")))
	_row_station.add_child(_station_from)
	_row_station.add_child(_caption(tr("To")))
	_row_station.add_child(_station_to)
	_corridor_box.add_child(_row_station)
	group.add_child(_corridor_box)

	_bbox_box = VBoxContainer.new()
	_bbox_box.name = "BoundingBoxClip"
	_bbox_box.add_theme_constant_override(&"separation", 8)
	_bbox.clear()
	for index in 4:
		var box := _number_field("Bbox" + box_captions()[index].replace(" ", ""), -INF, false, 1.0)
		box.value_edited.connect(_on_bbox_changed)
		_bbox.append(box)
	var first := HBoxContainer.new()
	first.add_theme_constant_override(&"separation", 8)
	first.add_child(_caption(tr("Min E")))
	first.add_child(_with_unit(_bbox[0], UNIT_SUFFIX))
	first.add_child(_caption(tr("Min N")))
	first.add_child(_with_unit(_bbox[1], UNIT_SUFFIX))
	_bbox_box.add_child(first)
	var second := HBoxContainer.new()
	second.add_theme_constant_override(&"separation", 8)
	second.add_child(_caption(tr("Max E")))
	second.add_child(_with_unit(_bbox[2], UNIT_SUFFIX))
	second.add_child(_caption(tr("Max N")))
	second.add_child(_with_unit(_bbox[3], UNIT_SUFFIX))
	_bbox_box.add_child(second)
	_bbox_note = _note("")
	_bbox_box.add_child(_bbox_note)
	group.add_child(_bbox_box)
	_clip_note = _note(tr("The part of the file that is imported. None imports everything the file holds."))
	return _row(tr("Clip"), group, [_clip_note])


func _build_classes_row() -> Control:
	_class_box = VBoxContainer.new()
	_class_box.name = "PointClasses"
	_class_box.add_theme_constant_override(&"separation", 4)
	_row_classes = _row(tr("Point classes"), _class_box, [_note(tr("Every class is kept unless you untick it. Shares come from a sample of the points."))])
	return _row_classes


## The layer checklist of a file with several tables (T-150 C). Hidden until the report counts two or more layers.
func _build_layers_row() -> Control:
	_layer_box = VBoxContainer.new()
	_layer_box.name = "Layers"
	_layer_box.add_theme_constant_override(&"separation", 4)
	_row_layers = _row(tr("Layers"), _layer_box, [_note(tr("Every layer is read unless you untick it."))])
	_row_layers.visible = false
	return _row_layers


func _build_raster_rows() -> Control:
	var group := VBoxContainer.new()
	group.name = "RasterSettings"
	group.add_theme_constant_override(&"separation", 8)

	var resolution_field := HBoxContainer.new()
	resolution_field.add_theme_constant_override(&"separation", 8)
	_resolution_check = CheckBox.new()
	_resolution_check.text = tr("Set the display resolution")
	_resolution_check.toggled.connect(_on_resolution_changed)
	resolution_field.add_child(_resolution_check)
	_resolution = _number_field("DisplayResolution", 0.0, true, 0.1)
	_resolution.value_edited.connect(_on_resolution_changed)
	resolution_field.add_child(_with_unit(_resolution, UNIT_SUFFIX))
	_row_resolution = _row(tr("Display resolution"), resolution_field, [_note(tr("Rasters only: the cell size the display tiles aim for."))])
	group.add_child(_row_resolution)

	var nodata_field := HBoxContainer.new()
	nodata_field.add_theme_constant_override(&"separation", 8)
	_nodata_check = CheckBox.new()
	_nodata_check.text = tr("Treat a value as no data")
	_nodata_check.toggled.connect(_on_nodata_toggled)
	nodata_field.add_child(_nodata_check)
	_nodata = _number_field("NoData", -INF, false, 1.0)
	_nodata.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_nodata.custom_minimum_size = Vector2(NODATA_TEXT_MIN_PX, 0)
	_nodata.text_changed.connect(_on_nodata_text_changed)
	nodata_field.add_child(_nodata)
	_row_nodata = _row(tr("No data"), nodata_field, [_note(tr("Rasters only: cells that hold this value have no height."))])
	group.add_child(_row_nodata)
	return group


func _build_import_page() -> Control:
	var page := _page("ImportPage")
	_import_busy = _wrapped_label("")
	_import_busy.visible = false
	page.add_child(_import_busy)
	return page


func _build_result_page() -> Control:
	var page := _page("ResultPage")
	_result_box = VBoxContainer.new()
	_result_box.name = "Result"
	_result_box.add_theme_constant_override(&"separation", 8)
	page.add_child(_capped_scroll(_result_box, "ResultScroll"))
	return page


func _page(page_name: String) -> VBoxContainer:
	var page := VBoxContainer.new()
	page.name = page_name
	page.add_theme_constant_override(&"separation", 10)
	return page


## A page part that scrolls, so that no page makes the window taller than the screen. Its height is the room the screen
## leaves under the dialog's own chrome; [method _fit_now] sets it.
func _capped_scroll(content: Control, scroll_name: String) -> ScrollContainer:
	var scroll := ScrollContainer.new()
	scroll.name = scroll_name
	scroll.custom_minimum_size = Vector2(SETTINGS_PAGE_WIDTH, 0)
	scroll.horizontal_scroll_mode = ScrollContainer.SCROLL_MODE_DISABLED
	content.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	scroll.add_child(content)
	_scroll_pages.append(scroll)
	return scroll


func _on_files_pressed() -> void:
	_provider_scroll.visible = false
	_fit_later()
	_file_dialog.filters = file_filters()
	_file_dialog.popup_centered_ratio(0.6)


func _row(caption_text: String, field: Control, notes: Array = []) -> HBoxContainer:
	var row := HBoxContainer.new()
	row.name = caption_text.replace(" ", "")
	row.add_theme_constant_override(&"separation", 12)
	var caption := _caption(caption_text)
	caption.custom_minimum_size = Vector2(LABEL_COLUMN_PX, 0)
	row.add_child(caption)
	var column := VBoxContainer.new()
	column.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	column.add_theme_constant_override(&"separation", 4)
	field.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	column.add_child(field)
	for note: Variant in notes:
		column.add_child(note as Control)
	row.add_child(column)
	return row


func _caption(text: String) -> Label:
	var label := Label.new()
	label.text = text
	label.size_flags_vertical = Control.SIZE_SHRINK_CENTER
	return label


func _note(text: String) -> Label:
	return _wrapped_label(text, &"HintLabel")


## A numeric field that keeps the exact float (see [NumberField]). Its bound is `minimum_value`, refused when `exclusive`;
## the Up and Down keys step by `arrow`. Its typing refreshes the buttons. Enter in it only confirms the number, so it is
## not wired to the primary button.
func _number_field(field_name: String, minimum_value: float, exclusive: bool, arrow: float) -> NumberField:
	var field := NumberField.new()
	field.name = field_name
	field.minimum = minimum_value
	field.minimum_exclusive = exclusive
	field.arrow_step = arrow
	field.custom_minimum_size = Vector2(NUMBER_MIN_PX, 0)
	field.text_changed.connect(_on_number_typed)
	return field


## A number with its unit beside it: the unit is a label, not part of the number's text.
func _with_unit(field: NumberField, unit: String) -> HBoxContainer:
	var box := HBoxContainer.new()
	box.add_theme_constant_override(&"separation", 6)
	box.add_child(field)
	box.add_child(_caption(unit))
	return box


func _station_box(box_name: String) -> NumberField:
	var field := StationField.new()
	field.name = box_name
	field.custom_minimum_size = Vector2(NUMBER_MIN_PX, 0)
	field.text_changed.connect(_on_number_typed)
	field.value_edited.connect(_on_corridor_changed)
	return field


## An autowrapped label. Its minimum width is set, so that its height is computed for a real line length; without it
## a wrapped label asks for one word per line and the window grows out of the screen.
func _wrapped_label(text: String, variation: StringName = &"") -> Label:
	var label := Label.new()
	label.text = text
	label.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	label.custom_minimum_size = Vector2(WRAP_MIN_PX, 0)
	label.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	if variation != &"":
		label.theme_type_variation = variation
	return label


func _pair_grid() -> GridContainer:
	var grid := GridContainer.new()
	grid.columns = 2
	grid.add_theme_constant_override(&"h_separation", 16)
	grid.add_theme_constant_override(&"v_separation", 6)
	return grid


func _add_pair(grid: GridContainer, caption: String, value: String) -> void:
	var key := Label.new()
	key.text = caption
	key.theme_type_variation = &"MutedLabel"
	key.size_flags_vertical = Control.SIZE_SHRINK_BEGIN
	grid.add_child(key)
	grid.add_child(_wrapped_label(value))


## Removes and frees the children of `box` now: a child queued for freeing would outlive the call it was cleared in.
func _clear(box: Container) -> void:
	for child in box.get_children():
		box.remove_child(child)
		child.free()


func _collect_texts(node: Node, texts: PackedStringArray) -> void:
	for child in node.get_children():
		if child is Label:
			texts.append((child as Label).text)
		_collect_texts(child, texts)


static func _text_of(settings: Dictionary, key: String) -> String:
	var value: Variant = settings.get(key)
	return "" if value == null else String(value)


static func _text_or_default(value: Variant, fallback: String) -> String:
	if value == null or String(value).is_empty():
		return fallback
	return String(value)
