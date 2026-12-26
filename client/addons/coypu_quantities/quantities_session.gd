class_name QuantitiesSession
extends Node
## The client's copy of the quantities and the estimate (T-214 A, ADR 0027): per variant the newest `quantities.get` answer and its
## stale flag, the estimates of the panel's grouping from `estimate.get`, the price lists, and the computation as a job. Every number it
## holds is the backend's: it sums nothing, rounds nothing and parses no amount. What it adds is bookkeeping and the matching of a record
## to the group it falls in, which compares texts and never adds a value.
##
## - **Reads.** `quantities.get` with the grouping and the filters is asked again when `quantities.updated` arrives (a run finished, here
##   or on another connection), when the active variant changes, when the grouping or the filters change, and after a document change,
##   so the stale flag and the active price list follow an edit and an undo. A burst of changes is read once, at the end of the frame; a
##   reply older than one asked for since is dropped. With a price list active and a result held, `estimate.get` is asked for the
##   grouping, for the grouping with the code as its last key (the table's unit prices and amounts per code), and for the codes alone
##   (the total row's).
## - **Records** (`include_records`) are asked only for a selection (contract A4): once per result, variant and filters, on the first row
##   or view selection, and kept until one of them changes.
## - **Compute** is the job `quantities.compute`, with its progress; one at a time, and Cancel ends it.
## - **Station ranges** (T-214 B, contract 7): with `range` among the keys and breakpoints set on one track, every read sends them as
##   `breakpoints`, the records' read included. They are the user's: the editor keeps them per project in the user settings and sets
##   them when a project opens; the document never holds them.
## - **Comparison** (contract 8): with a variant to compare with, `quantities.compare` is read after each read, the shown variant as
##   `a` and the other as `b`, priced with the active list when there is one.
## - **The WBS** (contract 6): `wbs.list` is read with the names, and [method send] is the path the WBS editor, the report dialog and
##   the Inspector's WBS row send their requests through.
##
## A test fakes the requests through [method set_request_override].

## The answer held for `variant_id` changed.
signal result_changed(variant_id: String)
## The stale flag of `variant_id` changed: true until a run of the current history position finishes.
signal stale_changed(variant_id: String, stale: bool)
## The estimates, or the estimate's refusal, changed.
signal estimate_changed()
## The price lists or the active one changed.
signal pricelists_changed()
## A computation started, moved on or ended.
signal compute_changed()
## The comparison, or its refusal, changed.
signal compare_changed()
## The WBS tree was read again.
signal wbs_changed()
## The station-range breakpoints changed.
signal breakpoints_changed()
## The latest read has settled: its answer or its refusal is held, or a reset dropped it.
signal read_settled()

## The grouping keys of the engine, in the order the grouping bar lists them (ADR 0027 §4). The WBS key takes a depth as `wbs:<n>`.
const KEYS: Array[String] = ["wbs", "track", "range", "status", "stage", "mode", "code"]
const MAX_KEYS := 3
const MAX_WBS_DEPTH := 3
const STATUSES: Array[String] = ["existing", "new", "modified", "to_be_removed"]
const MODES: Array[String] = ["heavy_rail", "light_rail_tram", "trolleybus", "road_service"]
## The labels the engine gives a missing value (`coypu_design.quantities.group`).
const UNASSIGNED := "unassigned"
const NO_STATION := "no station"
const RANGE_SEPARATOR := " to "
## A range label carries six significant digits (Python's `:g`), so a station is matched within this share of itself.
const RANGE_MATCH_SHARE := 1e-5
const COMPUTE_TIMEOUT_SEC := 600.0
const BUILTIN := "builtin"
const NO_PROJECT_CODES: Array[String] = ["E_NO_PROJECT", "E_NO_SESSION"]
## The record field each key reads.
const FIELDS := {"wbs": "wbs_code", "track": "track_id", "status": "status", "stage": "stage_id", "mode": "mode", "code": "code"}
## The name of the example WBS template the backend ships, which `wbs.apply_template`'s `builtin` names (T-251).
const EXAMPLE_WBS := "example"

var _request := Callable()
var _results := {}  # variant id -> the quantities.get answer
var _stale := {}  # variant id -> bool
var _variant := ""  # the variant of the newest answer
var _group_by := PackedStringArray()
var _filters: Array[Dictionary] = []
var _estimates := {}  # the group_by joined by "|" -> the estimate.get answer
var _estimate_error := {}
var _pricelists := {}
var _stages: Array[Dictionary] = []
var _wbs_names := {}
var _project_known := false
var _read_error := {}
var _job_id := ""
var _progress := Vector2i(0, -1)
var _last_error := ""
var _generation := 0
var _settled_generation := 0
var _refresh_queued := false
var _lists_queued := false
var _records := {}  # the records' key -> Array[Dictionary]
var _reads := 0
var _record_reads := 0
var _estimate_reads := 0
var _breakpoint_track := ""
var _breakpoint_stations := PackedFloat64Array()
var _compare_with := ""
var _compare := {}
var _compare_error := {}
var _compare_reads := 0
var _compare_generation := 0
var _wbs_nodes: Array[Dictionary] = []
var _wbs_template := ""


func _init() -> void:
	name = "QuantitiesSession"


func _ready() -> void:
	Backend.event_received.connect(_on_event)
	Backend.document_changed.connect(_on_document_changed)
	Backend.job_progress.connect(_on_job_progress)
	EventBus.project_changed.connect(_on_project_changed)
	EventBus.variants_changed.connect(_on_variants_changed)
	EventBus.corridor_built.connect(func(_design: String) -> void: _on_corridor_built())


## Test seam: the Callable `(method, params) -> IpcEnvelope` every request goes through. Empty restores `Backend.request`.
func set_request_override(override: Callable) -> void:
	_request = override


# --- what it holds --------------------------------------------------------------------------------------------------

## The variant the panel shows: the active one when it holds an answer, else the variant of the newest answer.
func variant_id() -> String:
	var active := Session.active_variant_id()
	return active if not active.is_empty() and _results.has(active) else _variant


## The newest `quantities.get` answer of `variant` (the shown one when empty), or an empty dictionary.
func result(variant := "") -> Dictionary:
	return _results.get(variant if not variant.is_empty() else variant_id(), {})


## Whether a run has finished for the shown variant: an answer with a history position.
func has_result() -> bool:
	return result().get("history_position") != null and not result().is_empty()


## True unless the shown result is of the current history position; true too when none is held.
func is_stale(variant := "") -> bool:
	return bool(_stale.get(variant if not variant.is_empty() else variant_id(), true))


## Whether a project is open, as the last read found it.
func has_project() -> bool:
	return _project_known


## The error of the last `quantities.get` that was refused, or an empty dictionary.
func read_error() -> Dictionary:
	return _read_error


func group_by() -> PackedStringArray:
	return _group_by


func filters() -> Array[Dictionary]:
	return _filters


## The estimate of `keys` (the panel's grouping when null), or an empty dictionary.
func estimate(keys: Variant = null) -> Dictionary:
	return _estimates.get(_join(_group_by if keys == null else PackedStringArray(keys)), {})


## The refusal of the last `estimate.get` (`pricelist.none_active` with no list active), or an empty dictionary.
func estimate_error() -> Dictionary:
	return _estimate_error


## The `pricelist.list` answer: `lists`, `active` and `builtin`.
func pricelists() -> Dictionary:
	return _pricelists


## The hash of the active list, or "".
func active_pricelist() -> String:
	var active: Variant = _pricelists.get("active")
	return String(active) if active != null else ""


## The name of the active list, or "".
func active_pricelist_name() -> String:
	var active := active_pricelist()
	for entry: Dictionary in _dictionaries(_pricelists.get("lists", [])) + _dictionaries(_pricelists.get("builtin", [])):
		if String(entry.get("hash", "")) == active:
			return String(entry.get("name", ""))
	return ""


## The project's stages, as `stage.list` gives them: the stage filter's chips.
func stages() -> Array[Dictionary]:
	return _stages


func is_computing() -> bool:
	return not _job_id.is_empty()


## The run's progress as (done, total); total is -1 while it is not known.
func progress() -> Vector2i:
	return _progress


## The code of the last run that failed (`E_CANCELLED` after a cancel), or "".
func last_error() -> String:
	return _last_error


## How many `quantities.get` reads this node sent, those with records and the estimates: what a test counts.
func reads() -> int:
	return _reads


func record_reads() -> int:
	return _record_reads


func estimate_reads() -> int:
	return _estimate_reads


# --- the grouping and the filters -----------------------------------------------------------------------------------

## Sets the grouping keys, at most [constant MAX_KEYS], in order, and reads again.
func set_grouping(keys: PackedStringArray) -> void:
	var kept := PackedStringArray()
	for key: String in keys:
		if not key.is_empty() and kept.size() < MAX_KEYS:
			kept.append(key)
	if kept == _group_by:
		return
	_group_by = kept
	await refresh()


## Sets the filters, each `{key, values}` as `QuantityFilterDTO`, and reads again.
func set_filters(chosen: Array[Dictionary]) -> void:
	if chosen == _filters:
		return
	_filters = chosen.duplicate(true)
	await refresh()


# --- reads ----------------------------------------------------------------------------------------------------------

## Coroutine. `quantities.get` of the active variant with the grouping and the filters, then the estimates when a list is active.
## A read that a newer one supersedes (an event's read starting while a grouping's is out) returns when the newest has settled, so
## the answer held then is the one asked for.
func refresh() -> void:
	_generation += 1
	var generation := _generation
	await _read(generation)
	if generation == _generation:
		_settled_generation = generation
		read_settled.emit()
	while _settled_generation < _generation:
		await read_settled


func _read(generation: int) -> void:
	_reads += 1
	var envelope := await _call("quantities.get", _get_params({"group_by": Array(_group_by), "filters": _filters.duplicate(true)}))
	if generation != _generation or envelope == null:
		return
	if envelope.type != "res":
		_read_error = envelope.error
		if NO_PROJECT_CODES.has(String(envelope.error.get("code", ""))):
			_project_known = false
			_results.clear()
			_stale.clear()
			_estimates.clear()
		result_changed.emit(_variant)
		estimate_changed.emit()
		return
	_read_error = {}
	_project_known = true
	var answer := envelope.result
	var variant := String(answer.get("variant_id", ""))
	_variant = variant
	_results[variant] = answer
	var was: Variant = _stale.get(variant)
	var stale := bool(answer.get("stale", true))
	_stale[variant] = stale
	result_changed.emit(variant)
	if was == null or bool(was) != stale:
		stale_changed.emit(variant, stale)
	await _read_estimates(generation)
	if generation == _generation:
		await _read_compare()


func _read_estimates(generation: int) -> void:
	if not has_result() or active_pricelist().is_empty():
		var had := not _estimates.is_empty() or not _estimate_error.is_empty()
		_estimates.clear()
		_estimate_error = {}
		if had:
			estimate_changed.emit()
		return
	var found := {}
	var error := {}
	for keys: PackedStringArray in estimate_groupings():
		_estimate_reads += 1
		var envelope := await _call("estimate.get", {"group_by": Array(keys), "filters": _filters.duplicate(true)})
		if generation != _generation:
			return
		if envelope == null:
			continue
		if envelope.type != "res":
			error = envelope.error
			break
		found[_join(keys)] = envelope.result
	_estimates = found if error.is_empty() else {}
	_estimate_error = error
	estimate_changed.emit()


## The groupings the estimates are read for: the panel's, the panel's with the code as its last key, and the codes alone, each once.
func estimate_groupings() -> Array[PackedStringArray]:
	var out: Array[PackedStringArray] = [_group_by]
	if not _group_by.has("code"):
		var with_code := _group_by.duplicate()
		with_code.append("code")
		out.append(with_code)
	var codes := PackedStringArray(["code"])
	if not out.has(codes):
		out.append(codes)
	return out


## Coroutine. `pricelist.list`: the project's lists, the examples and the active one.
func refresh_pricelists() -> void:
	var envelope := await _call("pricelist.list", {})
	if envelope == null or envelope.type != "res":
		return
	_pricelists = envelope.result
	pricelists_changed.emit()


## Coroutine. `stage.list` and `wbs.list`: the stage chips and the names of the WBS codes.
func refresh_names() -> void:
	var stages_reply := await _call("stage.list", {})
	if stages_reply != null and stages_reply.type == "res":
		_stages = _dictionaries(stages_reply.result.get("stages", []))
	var wbs_reply := await _call("wbs.list", {})
	if wbs_reply != null and wbs_reply.type == "res":
		_wbs_names.clear()
		_wbs_nodes = _dictionaries(wbs_reply.result.get("nodes", []))
		for node: Dictionary in _wbs_nodes:
			_wbs_names[String(node.get("code", ""))] = String(node.get("name", ""))
		var template: Variant = wbs_reply.result.get("template_name")
		_wbs_template = String(template) if template != null else ""
		wbs_changed.emit()
	result_changed.emit(variant_id())


## Coroutine. Reads the lists, the names and the quantities.
func refresh_all() -> void:
	await refresh_pricelists()
	await refresh_names()
	await refresh()


# --- station ranges (T-214 B, contract 7) --------------------------------------------------------------------------

## Sets the breakpoints: `stations` on the design `track`, kept in order, each once. Read again when `range` is among the keys.
func set_breakpoints(track: String, stations: PackedFloat64Array) -> void:
	var kept := PackedFloat64Array()
	for station: float in stations:
		if is_finite(station) and not kept.has(station):
			kept.append(station)
	kept.sort()
	if track == _breakpoint_track and kept == _breakpoint_stations:
		return
	_breakpoint_track = track
	_breakpoint_stations = kept
	breakpoints_changed.emit()
	if uses_ranges():
		await refresh()


func breakpoint_track() -> String:
	return _breakpoint_track


func breakpoint_stations() -> PackedFloat64Array:
	return _breakpoint_stations


## Whether `range` is among the grouping keys: the breakpoints bar is shown and the breakpoints are sent.
func uses_ranges() -> bool:
	return _group_by.has("range")


## The `breakpoints` a read sends (`QuantityBreakpointsDTO`), or null: none while `range` is not a key, no track is chosen or no station
## is set.
func breakpoint_params() -> Variant:
	if not uses_ranges() or _breakpoint_track.is_empty() or _breakpoint_stations.is_empty():
		return null
	return {"track": _breakpoint_track, "stations": Array(_breakpoint_stations)}


func _get_params(params: Dictionary) -> Dictionary:
	var split: Variant = breakpoint_params()
	if split != null:
		params["breakpoints"] = split
	return params


# --- the comparison (T-214 B, contract 8) ---------------------------------------------------------------------------

## Compares the shown variant with `variant` ("" for no comparison), and reads the comparison.
func set_compare_with(variant: String) -> void:
	if variant == _compare_with:
		return
	_compare_with = variant
	_compare = {}
	_compare_error = {}
	compare_changed.emit()
	await _read_compare()


## The variant the shown one is compared with, or "".
func compare_with() -> String:
	return _compare_with


## The `quantities.compare` answer, or an empty dictionary.
func comparison() -> Dictionary:
	return _compare


## The refusal of the last `quantities.compare` (`quantities.compare_missing` when a side holds no result), or an empty dictionary.
func compare_error() -> Dictionary:
	return _compare_error


func compare_reads() -> int:
	return _compare_reads


func _read_compare() -> void:
	_compare_generation += 1
	var generation := _compare_generation
	if _compare_with.is_empty() or not has_result():
		var had := not _compare.is_empty() or not _compare_error.is_empty()
		_compare = {}
		_compare_error = {}
		if had:
			compare_changed.emit()
		return
	_compare_reads += 1
	var envelope := await _call("quantities.compare", {"variant_a": variant_id(), "variant_b": _compare_with, "group_by": Array(_group_by),
		"filters": _filters.duplicate(true), "with_amounts": not active_pricelist().is_empty()})
	if generation != _compare_generation or envelope == null:
		return
	_compare = envelope.result if envelope.type == "res" else {}
	_compare_error = {} if envelope.type == "res" else envelope.error
	compare_changed.emit()


# --- the WBS (T-214 B, contract 6) ----------------------------------------------------------------------------------

## The nodes of `wbs.list`, in its order: `{id, parent_id, code, name, explicit}`.
func wbs_nodes() -> Array[Dictionary]:
	return _wbs_nodes


## The name of the active WBS template, or "".
func wbs_template_name() -> String:
	return _wbs_template


## The node with `id`, or an empty dictionary.
func wbs_node(id: String) -> Dictionary:
	for node: Dictionary in _wbs_nodes:
		if String(node.get("id", "")) == id:
			return node
	return {}


## Coroutine. Sends `method` with `params` through the session's path (the test seam included), for the WBS editor, the report dialog
## and the Inspector's WBS row.
func send(method: String, params: Dictionary, timeout_sec: float = Backend.REQUEST_TIMEOUT_SEC) -> IpcEnvelope:
	return await _call(method, params, timeout_sec)


# --- records and the selection --------------------------------------------------------------------------------------

## Coroutine. The records of the shown result after the filters, asked once per result, variant and filters (contract A4).
func records() -> Array[Dictionary]:
	if not has_result():
		return []
	var key := _records_key()
	if _records.has(key):
		return _records[key]
	_record_reads += 1
	var envelope := await _call("quantities.get", _get_params({"group_by": [], "filters": _filters.duplicate(true), "include_records": true}))
	if envelope == null or envelope.type != "res":
		return []
	var kept: Array[Dictionary] = []
	for record: Dictionary in _dictionaries(envelope.result.get("records", [])):
		if record_passes(record, _filters):
			kept.append(record)
	_records.clear()
	_records[key] = kept
	return kept


func _records_key() -> String:
	var shown := result()
	return "%s|%s|%s|%s" % [variant_id(), str(shown.get("history_position")), JSON.stringify(_filters), JSON.stringify(breakpoint_params())]


## Coroutine. The entities of the row `labels` (one per grouping key) and `code` ("" for a group row: every code of it), each once,
## in the records' order.
func entities_of(labels: PackedStringArray, code: String) -> PackedStringArray:
	var found := PackedStringArray()
	for record: Dictionary in await records():
		if not code.is_empty() and String(record.get("code", "")) != code:
			continue
		if not in_group(record, _group_by, labels, variant_id()):
			continue
		var entity := String(record.get("entity_id", ""))
		if not found.has(entity):
			found.append(entity)
	return found


## Coroutine. The rows that hold `entity_id`: each `{labels, code}` of the shown result's groups and codes it has a record in, then the
## Total row's codes (`labels` empty).
func rows_holding(entity_id: String) -> Array[Dictionary]:
	var own: Array[Dictionary] = []
	for record: Dictionary in await records():
		if String(record.get("entity_id", "")) == entity_id:
			own.append(record)
	var rows: Array[Dictionary] = []
	if own.is_empty():
		return rows
	for group: Dictionary in _dictionaries(result().get("groups", [])):
		var labels := PackedStringArray(group.get("labels", []))
		for item: Dictionary in _dictionaries(group.get("sums", [])):
			var code := String(item.get("code", ""))
			for record: Dictionary in own:
				if String(record.get("code", "")) == code and in_group(record, _group_by, labels, variant_id()):
					rows.append({"labels": labels, "code": code})
					break
	var codes := PackedStringArray()
	for record: Dictionary in own:
		var code := String(record.get("code", ""))
		if not codes.has(code):
			codes.append(code)
			rows.append({"labels": PackedStringArray(), "code": code})
	return rows


## Whether `record` falls in the group labelled `labels` by the first keys of `keys` (fewer labels than keys name a level above the
## groups, none the whole result): each key's label compared with the record's value, by the engine's labelling rules. Nothing is
## summed.
static func in_group(record: Dictionary, keys: PackedStringArray, labels: PackedStringArray, variant: String) -> bool:
	if labels.size() > keys.size():
		return false
	for index in labels.size():
		if not label_matches(keys[index], labels[index], record, variant):
			return false
	return true


## Whether the record's value of `key` has the label `label`: a WBS code cut to its depth, a track or a range (`no station` when it has
## none), the variant, or the value itself (`unassigned` when it has none).
static func label_matches(key: String, label: String, record: Dictionary, variant: String) -> bool:
	var name := key_name(key)
	match name:
		"variant":
			return label == variant
		"range":
			if record.get("s_from") == null or record.get("s_to") == null:
				return label == NO_STATION
			var ends := label.split(RANGE_SEPARATOR)
			if ends.size() != 2 or not ends[0].is_valid_float() or not ends[1].is_valid_float():
				return false
			return _near(ends[0].to_float(), float(record["s_from"])) and _near(ends[1].to_float(), float(record["s_to"]))
		"wbs":
			var code: Variant = record.get("wbs_code")
			if code == null:
				return label == UNASSIGNED
			return wbs_at(String(code), key_depth(key)) == label
	var value: Variant = record.get(String(FIELDS.get(name, name)))
	if value == null:
		return label == (NO_STATION if name == "track" else UNASSIGNED)
	return String(value) == label


static func _near(shown: float, value: float) -> bool:
	return is_equal_approx(shown, value) or absf(shown - value) <= RANGE_MATCH_SHARE * maxf(absf(value), 1.0)


## Whether `record` passes `filters`, by the engine's rules: a WBS code matches itself and its descendants, a code may end with `*`, any
## other value matches itself. A record with no value for a filtered key never passes.
static func record_passes(record: Dictionary, chosen: Array[Dictionary]) -> bool:
	for item: Dictionary in chosen:
		var key := String(item.get("key", ""))
		var values: Array = item.get("values", [])
		if values.is_empty():
			continue
		var name := key_name(key)
		var value: Variant = record.get(String(FIELDS.get(name, name)))
		if value == null:
			return false
		var text := String(value)
		var hit := false
		for option: Variant in values:
			var wanted := String(option)
			if name == "wbs":
				hit = text == wanted or text.begins_with(wanted + ".")
			elif name == "code" and wanted.ends_with("*"):
				hit = text.begins_with(wanted.left(-1))
			else:
				hit = text == wanted
			if hit:
				break
		if not hit:
			return false
	return true


static func key_name(key: String) -> String:
	return key.get_slice(":", 0)


## The depth of a `wbs:<n>` key; 0 for the whole code.
static func key_depth(key: String) -> int:
	return key.get_slice(":", 1).to_int() if key.contains(":") else 0


## A WBS code cut to its first `depth` parts; the whole code for a depth of 0.
static func wbs_at(code: String, depth: int) -> String:
	var parts := code.split(".")
	if depth <= 0 or parts.size() <= depth:
		return code
	return ".".join(parts.slice(0, depth))


# --- the estimate's rows --------------------------------------------------------------------------------------------

## The estimate lines of the code `code` in the group `labels`: from the estimate grouped by the panel's keys and the code.
func code_lines(labels: PackedStringArray, code: String) -> Array[Dictionary]:
	var keys := _group_by.duplicate()
	var wanted := labels.duplicate()
	if not keys.has("code"):
		keys.append("code")
		wanted.append(code)
	return _lines_with(estimate(keys), wanted)


## The estimate lines of the code `code` over the whole result: the total row's.
func total_lines(code: String) -> Array[Dictionary]:
	return _lines_with(estimate(PackedStringArray(["code"])), PackedStringArray([code]))


## The subtotal of the group `labels` in the panel's estimate: its amount text, or "" when the group holds no priced line.
func subtotal(labels: PackedStringArray) -> String:
	for item: Dictionary in _dictionaries(estimate().get("subtotals", [])):
		if PackedStringArray(item.get("labels", [])) == labels:
			return String(item.get("amount", ""))
	return ""


static func _lines_with(found: Dictionary, labels: PackedStringArray) -> Array[Dictionary]:
	var lines: Array[Dictionary] = []
	for line: Dictionary in _dictionaries(found.get("lines", [])):
		if PackedStringArray(line.get("labels", [])) == labels:
			lines.append(line)
	return lines


# --- the texts ------------------------------------------------------------------------------------------------------

## A group's label as the user reads it: a track by its design's name, a stage by its name, a WBS code with its node's name, a status
## or a mode in words, a range in km, and the missing values in words.
func label_text(key: String, label: String) -> String:
	var name := key_name(key)
	if label == UNASSIGNED and name != "track" and name != "range":
		return TranslationServer.translate("Unassigned")
	if label == NO_STATION and (name == "track" or name == "range"):
		return TranslationServer.translate("No station")
	match name:
		"track":
			for entry: Dictionary in Session.alignments():
				if String(entry.get("alignment_id", "")) == label:
					return String(entry.get("name", label))
			return label.left(8)
		"stage":
			for stage: Dictionary in _stages:
				if String(stage.get("id", "")) == label:
					return String(stage.get("name", label))
			return label.left(8)
		"wbs":
			var title := String(_wbs_names.get(label, ""))
			return label if title.is_empty() else TranslationServer.translate("%s %s") % [label, title]
		"status":
			return status_title(label)
		"mode":
			return mode_title(label)
		"code":
			return code_title(label)
		"variant":
			return String(Session.variant_by_id(label).get("name", label.left(8)))
		"range":
			var ends := label.split(RANGE_SEPARATOR)
			if ends.size() == 2 and ends[0].is_valid_float() and ends[1].is_valid_float():
				return "%s – %s" % [Fmt.station(ends[0].to_float()), Fmt.station(ends[1].to_float())]
	return label


## "1 record", "2 records": a count of quantity records in words.
static func records_text(count: int) -> String:
	return TranslationServer.translate_plural("%s record", "%s records", count) % Fmt.count(count)


## The title of a grouping key, as the grouping bar lists it.
static func key_title(key: String) -> String:
	match key_name(key):
		"wbs":
			var depth := key_depth(key)
			return TranslationServer.translate("WBS") if depth == 0 else TranslationServer.translate("WBS, level %s") % Fmt.count(depth)
		"track":
			return TranslationServer.translate("Track")
		"range":
			return TranslationServer.translate("Station range")
		"status":
			return TranslationServer.translate("Status")
		"stage":
			return TranslationServer.translate("Stage")
		"mode":
			return TranslationServer.translate("Mode")
		"code":
			return TranslationServer.translate("Code")
		"variant":
			return TranslationServer.translate("Variant")
	return key


## The short title of a grouping key, as a grouping dropdown shows its choice; [method key_title] is its tooltip.
static func key_short_title(key: String) -> String:
	if key_name(key) == "wbs" and key_depth(key) > 0:
		return TranslationServer.translate("WBS %s") % Fmt.count(key_depth(key))
	if key_name(key) == "range":
		return TranslationServer.translate("Range")
	return key_title(key)


static func status_title(status: String) -> String:
	match status:
		"existing":
			return TranslationServer.translate("Existing")
		"new":
			return TranslationServer.translate("New")
		"modified":
			return TranslationServer.translate("Modified")
		"to_be_removed":
			return TranslationServer.translate("To be removed")
	return status


static func mode_title(mode: String) -> String:
	match mode:
		"heavy_rail":
			return TranslationServer.translate("Heavy rail")
		"light_rail_tram":
			return TranslationServer.translate("Tram")
		"trolleybus":
			return TranslationServer.translate("Trolleybus")
		"road_service":
			return TranslationServer.translate("Service road")
	return mode


## The description of a quantity code (ADR 0027 §2), keyed by its pattern: an item's and a section's own names are shown as they are.
static func code_title(code: String) -> String:
	match code:
		"track.length":
			return TranslationServer.translate("Track length")
		"earthworks.cut":
			return TranslationServer.translate("Excavation (cut)")
		"earthworks.fill":
			return TranslationServer.translate("Embankment (fill)")
		"earthworks.topsoil":
			return TranslationServer.translate("Topsoil strip")
		"junction.count":
			return TranslationServer.translate("Junctions")
		"junction.bearer.count":
			return TranslationServer.translate("Junction bearers")
		"junction.bearer.length":
			return TranslationServer.translate("Junction bearers, length")
		"structure.bridge.deck_area":
			return TranslationServer.translate("Bridge deck area")
		"structure.bridge.pier.count":
			return TranslationServer.translate("Bridge piers")
		"structure.bridge.pier.height":
			return TranslationServer.translate("Bridge piers, height")
		"structure.tunnel.portal.count":
			return TranslationServer.translate("Tunnel portals")
		"structure.wall.face_area":
			return TranslationServer.translate("Wall face area")
		"cable.trench.excavation":
			return TranslationServer.translate("Cable trenches, excavation")
		"cable.trench.sand":
			return TranslationServer.translate("Cable trenches, sand")
		"cable.trench.tiles":
			return TranslationServer.translate("Cable trenches, cover tiles")
		"cable.trench.tape":
			return TranslationServer.translate("Cable trenches, warning tape")
		"cable.pipe":
			return TranslationServer.translate("Cable pipes")
		"cable.trough":
			return TranslationServer.translate("Cable troughs")
		"cable.trough.excavation":
			return TranslationServer.translate("Cable troughs, excavation")
		"cable.pole":
			return TranslationServer.translate("Cable poles")
	var parts := code.split(".")
	if parts.size() >= 3:
		var middle := ".".join(parts.slice(1, parts.size() - 1))
		var last := parts[parts.size() - 1]
		match parts[0]:
			"earthworks":
				if parts[1] == "fill":
					return TranslationServer.translate("Embankment (fill): %s") % ".".join(parts.slice(2))
			"layer":
				if last == "volume":
					return TranslationServer.translate("Layer %s, volume") % middle
			"surface":
				if last == "area":
					return TranslationServer.translate("Surface %s, area") % middle
			"junction":
				if parts.size() == 4 and parts[1] == "rail" and last == "length":
					return TranslationServer.translate("Junction rails %s, length") % parts[2]
			"structure":
				if parts.size() == 3 and last == "length":
					return TranslationServer.translate("%s, length") % structure_title(parts[1])
			"cable":
				if parts.size() == 4 and parts[1] == "laid" and last == "length":
					return TranslationServer.translate("Cables laid: %s") % CableText.system_name(parts[2])
			"item":
				if last == "count":
					return TranslationServer.translate("%s, count") % middle
				return TranslationServer.translate("%s, %s") % [".".join(parts.slice(1, parts.size() - 1)), last]
	if parts.size() == 2 and parts[0] == "section":
		return TranslationServer.translate("Section quantity %s") % parts[1]
	return code


## What a volume includes (T-297), for the tooltip of its description; empty for a code whose title says it all.
static func code_scope(code: String) -> String:
	match code:
		"earthworks.cut":
			return TranslationServer.translate("From the ground without its topsoil down to the bottom of the sub-ballast")
		"earthworks.fill":
			return TranslationServer.translate("From the ground up to the bottom of the sub-ballast; the layers above it are counted on their own")
		"earthworks.topsoil":
			return TranslationServer.translate("The strip taken off the ground under the cut and the fill")
	if code.begins_with("earthworks.fill."):
		return TranslationServer.translate("A zone of the fill: the part within its depth below the top of the fill")
	for plain: String in ["layer.ballast", "section.rail", "section.sleeper", "section.fastening", "section.ballast"]:
		if code.begins_with(plain):
			return TranslationServer.translate("Without the ranges where a junction lies")
	return ""


static func structure_title(kind: String) -> String:
	match kind:
		"bridge":
			return TranslationServer.translate("Bridge")
		"tunnel":
			return TranslationServer.translate("Tunnel")
		"culvert":
			return TranslationServer.translate("Culvert")
		"wall":
			return TranslationServer.translate("Retaining wall")
	return kind


## The SI unit of a record's dimension, as the table shows it (ADR 0027 §1: a value is in SI units).
static func unit_text(dimension: String) -> String:
	match dimension:
		"length":
			return "m"
		"area":
			return "m²"
		"volume":
			return "m³"
		"mass":
			return "kg"
		"count":
			return TranslationServer.translate("pcs")
	return dimension


## A price item's unit (`m`, `m2`, `m3`, `t`, `pcs`) as the estimate shows it.
static func item_unit_text(unit: String) -> String:
	match unit:
		"m2":
			return "m²"
		"m3":
			return "m³"
		"pcs":
			return TranslationServer.translate("pcs")
	return unit


## The decimals a value of `dimension` is shown with: a count whole, a mass to the kilogram, the others to the centimetre's order.
static func decimals_of(dimension: String) -> int:
	match dimension:
		"count", "mass":
			return 0
	return 2


## The decimals a quantity in a price item's `unit` is shown with: pieces and kilograms whole, the others as [method decimals_of].
static func item_decimals_of(unit: String) -> int:
	match unit:
		"pcs", "kg":
			return 0
	return 2


## An estimate's quantity, a decimal text of the backend, as the estimate shows it: through [Fmt] with its unit's decimals. Only a
## quantity is read as a number; money never is.
static func item_quantity_text(quantity: String, unit: String) -> String:
	if not quantity.is_valid_float():
		return quantity
	return Fmt.number(quantity.to_float(), item_decimals_of(unit))


## A record sum's value as the table shows it: the backend's float through [Fmt] with its unit's decimals.
static func quantity_text(value: float, dimension: String) -> String:
	return Fmt.number(value, decimals_of(dimension))


## A money text of the backend with its currency: the text itself, unchanged.
static func money_text(amount: String, currency: String) -> String:
	if amount.is_empty():
		return ""
	return amount if currency.is_empty() else "%s %s" % [amount, currency]


# --- commands -------------------------------------------------------------------------------------------------------

## Coroutine. "Compute quantities": the job `quantities.compute` of the active variant, with its progress. A run already going answers
## null. A cancel or a failure keeps the previous result and names its code in [method last_error].
func compute() -> IpcEnvelope:
	if is_computing():
		return null
	_job_id = Backend.new_job_id()
	_progress = Vector2i(0, -1)
	_last_error = ""
	compute_changed.emit()
	var envelope := await _call("quantities.compute", {"job_id": _job_id}, COMPUTE_TIMEOUT_SEC)
	_job_id = ""
	if envelope != null and envelope.type == "res":
		await refresh()
	else:
		_last_error = String(envelope.error.get("code", "E_INTERNAL")) if envelope != null else "E_INTERNAL"
	compute_changed.emit()
	return envelope


## Coroutine. Cancels the run going: it ends with `E_CANCELLED`, and the previous result stays.
func cancel_compute() -> void:
	if not is_computing():
		return
	if _request.is_valid():
		await _request.call("job.cancel", {"job_id": _job_id})
	else:
		await Backend.cancel_job(_job_id)


## Coroutine. `pricelist.set_active`: `digest` becomes the project's list (a built-in example is embedded as it does), "" leaves none
## active. One undoable command. The lists and the estimates are read again.
func set_active_pricelist(digest: String) -> IpcEnvelope:
	var envelope := await _call("pricelist.set_active", {"hash": null if digest.is_empty() else digest})
	if envelope != null and envelope.type == "res":
		await refresh_pricelists()
		await refresh()
	return envelope


## Coroutine. `pricelist.import` of the file at `path`, then it becomes the active list. Returns the import's reply, whose refusal names
## the line and the column.
func import_pricelist(path: String) -> IpcEnvelope:
	var envelope := await _call("pricelist.import", {"path": path})
	if envelope == null or envelope.type != "res":
		return envelope
	await set_active_pricelist(String(envelope.result.get("hash", "")))
	return envelope


## Forgets the project's answers (a project switch).
func reset() -> void:
	_generation += 1
	_settled_generation = _generation
	_results.clear()
	_stale.clear()
	_variant = ""
	_estimates.clear()
	_estimate_error = {}
	_records.clear()
	_pricelists = {}
	_stages.clear()
	_wbs_names.clear()
	_wbs_nodes.clear()
	_wbs_template = ""
	_compare_with = ""
	_compare_generation += 1
	_compare = {}
	_compare_error = {}
	_read_error = {}
	_project_known = false
	result_changed.emit("")
	estimate_changed.emit()
	pricelists_changed.emit()
	compare_changed.emit()
	wbs_changed.emit()
	read_settled.emit()


func _call(method: String, params: Dictionary, timeout_sec: float = Backend.REQUEST_TIMEOUT_SEC) -> IpcEnvelope:
	if _request.is_valid():
		var replaced: Variant = await _request.call(method, params)
		return replaced as IpcEnvelope if replaced is IpcEnvelope else null
	return await Backend.request(method, params, timeout_sec)


static func _join(keys: PackedStringArray) -> String:
	return "|".join(keys)


static func _dictionaries(values: Variant) -> Array[Dictionary]:
	var out: Array[Dictionary] = []
	if values is Array:
		for value: Variant in values:
			if value is Dictionary:
				out.append(value)
	return out


# --- events ---------------------------------------------------------------------------------------------------------

func _on_event(envelope: IpcEnvelope) -> void:
	if envelope.method == "quantities.updated":
		queue_refresh()


## A change moves the history position: the held result may turn stale, or fresh again after an undo, and the active list may move.
func _on_document_changed(_change: Dictionary) -> void:
	if _project_known:
		queue_refresh(true)


## A build does not move the history position, and the held result is out of date after it (T-317).
func _on_corridor_built() -> void:
	if _project_known:
		queue_refresh()


func _on_variants_changed() -> void:
	if _project_known and Session.active_variant_id() != _variant:
		queue_refresh()


## Reads again at the end of the frame, once for a burst; with `lists`, the price lists too.
func queue_refresh(lists := false) -> void:
	if lists:
		_lists_queued = true
	if _refresh_queued:
		return
	_refresh_queued = true
	_refresh_deferred.call_deferred()



func _refresh_deferred() -> void:
	_refresh_queued = false
	if not (Backend.state() == Backend.State.READY or _request.is_valid()):
		return
	if _lists_queued:
		_lists_queued = false
		await refresh_pricelists()
	await refresh()


func _on_job_progress(job_id: String, progress_info: Dictionary) -> void:
	if job_id.is_empty() or job_id != _job_id:
		return
	var total: Variant = progress_info.get("total")
	_progress = Vector2i(int(progress_info.get("done", 0)), int(total) if total != null else -1)
	compute_changed.emit()


func _on_project_changed() -> void:
	reset()
	if Backend.state() == Backend.State.READY:
		_project_known = true
		await refresh_all()
