class_name SheetsSession
extends Node
## The client's copy of the project's sheets (T-221 A, contract 1): `sheet_set.list`'s answer, the newest `drawing.compose` answer of
## each sheet with its blobs, and the drawing font. Every value it holds is the backend's (ADR 0023 §1): it composes nothing and measures
## nothing on the model.
##
## - **The list** is read when the page is first shown, after each command this client sends through [method send], and, while the page is
##   shown, after each document revision event. A reply older than one asked for since is dropped.
## - **Compositions.** One compose is in flight at a time: asking for another sheet sends `job.cancel` for the one in flight first. The
##   newest answer of a sheet is kept by its digest. While the page is shown, a document revision event asks again for the shown sheet; the
##   backend's cache answers an unchanged sheet at once.
## - **Staleness.** A sheet is stale when the list says so and no composition of it has arrived since the last document revision: the
##   shown sheet recomposes, the others keep their stale dot until they are shown (criterion 5).
## - **The font** comes once per session from `drawing.font`, both faces, loaded into [FontFile]s with kerning and ligatures off, as the
##   composer measures (ADR 0023 §8).
##
## A test fakes the requests through [method set_request_override] and the job ids through [method set_job_ids].

## The list of sets and sheets was read again.
signal sets_changed()
## The composition held for `sheet_id` changed, or its refusal did.
signal composition_changed(sheet_id: String)
## A compose of `sheet_id` started (`busy`) or ended.
signal compose_busy(sheet_id: String, busy: bool)
## The definitions of `drawing.templates` were read again.
signal templates_changed()
## Both faces of the drawing font are loaded.
signal fonts_ready()
## A compose ended (answered, refused or cancelled): the next one may be sent.
signal _compose_ended()

const FACES: Array[String] = ["regular", "bold"]
## The composition of a dense plan sheet takes up to 2 s (ADR 0023 §11); the wait is a backstop.
const COMPOSE_TIMEOUT_SEC := 120.0
const LIST_TIMEOUT_SEC := 30.0
const CANCELLED_CODE := "E_CANCELLED"
## The font size the canvas shapes and draws every text at, scaled to its em size: the composer's advances are matched within a
## thousandth of an em per glyph (criterion 2).
const REFERENCE_FONT_SIZE := 1000

var _request := Callable()
var _job_ids := Callable()
var _sets: Array[Dictionary] = []
var _compositions := {}  # sheet id -> {"result": Dictionary, "points": PackedFloat32Array, "images": Array[PackedByteArray]}
var _errors := {}  # sheet id -> the error of its last refused compose
var _fresh := {}  # sheet id -> true: composed since the last document revision
var _fonts := {}  # face -> FontFile
var _fonts_loading := false
var _templates: Array[Dictionary] = []
var _page_shown := false
var _shown_sheet := ""
var _compose_job := ""
var _compose_sheet := ""
var _compose_serial := 0
var _cancelling := ""  # the job a cancel was sent for
var _epoch := 0  # raised by reset(): an answer to an older epoch is dropped
var _busy := {}  # sheet id -> the serial of the compose of it in flight
var _list_serial := 0
var _list_error := {}
var _compose_requests := 0
var _cancel_requests := 0


func _init() -> void:
	name = "SheetsSession"


func _ready() -> void:
	Backend.document_changed.connect(_on_document_changed)
	EventBus.project_changed.connect(_on_project_changed)


## Test seam: the Callable `(method, params) -> IpcEnvelope` every request goes through. Empty restores `Backend.request`.
func set_request_override(override: Callable) -> void:
	_request = override


## Test seam: `func() -> String`, a new job id. Empty restores [method Backend.new_job_id].
func set_job_ids(ids: Callable) -> void:
	_job_ids = ids


# --- what it holds --------------------------------------------------------------------------------------------------

## The sets of the active variant as `sheet_set.list` gives them, each with its `sheets` in order.
func sets() -> Array[Dictionary]:
	return _sets


## The set `set_id`, or an empty dictionary.
func sheet_set(set_id: String) -> Dictionary:
	for entry: Dictionary in _sets:
		if String(entry.get("id", "")) == set_id:
			return entry
	return {}


## The summary of `sheet_id` in the list, or an empty dictionary.
func sheet(sheet_id: String) -> Dictionary:
	for entry: Dictionary in _sets:
		for summary: Variant in entry.get("sheets", []):
			if summary is Dictionary and String((summary as Dictionary).get("id", "")) == sheet_id:
				return summary
	return {}


## The id of the set `sheet_id` belongs to, or "".
func set_of_sheet(sheet_id: String) -> String:
	for entry: Dictionary in _sets:
		for summary: Variant in entry.get("sheets", []):
			if summary is Dictionary and String((summary as Dictionary).get("id", "")) == sheet_id:
				return String(entry.get("id", ""))
	return ""


## The sheet ids of `set_id`, in the set's order.
func sheet_ids(set_id: String) -> PackedStringArray:
	var ids := PackedStringArray()
	for summary: Variant in sheet_set(set_id).get("sheets", []):
		if summary is Dictionary:
			ids.append(String((summary as Dictionary).get("id", "")))
	return ids


## The newest composition of `sheet_id`: `result` (the `drawing.compose` answer), `points` (the float32 blob, two floats a point) and
## `images` (the PNG bytes of each image, in order). Empty when none has arrived.
func composition(sheet_id: String) -> Dictionary:
	return _compositions.get(sheet_id, {})


## The error of the last refused compose of `sheet_id`, or an empty dictionary.
func compose_error(sheet_id: String) -> Dictionary:
	return _errors.get(sheet_id, {})


## The labels the newest held composition of `sheet_id` could not place: the raw count, as the export counts them (F233). -1 when the
## sheet has not been composed in this session.
func unplaced_count(sheet_id: String) -> int:
	var held := composition(sheet_id)
	if held.is_empty():
		return -1
	return ((held["result"] as Dictionary).get("unplaced", []) as Array).size()


## Whether `sheet_id` shows the stale dot: the list says no composition of its current content is cached, and none has arrived here since
## the last document revision.
func is_stale(sheet_id: String) -> bool:
	return bool(sheet(sheet_id).get("stale", false)) and not _fresh.has(sheet_id)


## Selects in `choice`, whose items carry a definition's hash, the first built-in one of `entries` in the interface's language, so a sheet
## or a set made in the Czech interface is drawn in Czech (T-315). With none in that language the choice stays.
static func select_language(choice: OptionButton, entries: Array[Dictionary]) -> void:
	var language := "cs" if TranslationServer.get_locale().begins_with("cs") else "en"
	for entry: Dictionary in entries:
		if not bool(entry.get("builtin", false)) or String(entry.get("language", "")) != language:
			continue
		for index in choice.item_count:
			if String(choice.get_item_metadata(index)) == String(entry.get("hash", "")):
				choice.select(index)
				return


## The definitions `drawing.templates` lists: sheets, styles and sets, built-in and imported.
func templates(kind := "") -> Array[Dictionary]:
	if kind.is_empty():
		return _templates
	var found: Array[Dictionary] = []
	for entry: Dictionary in _templates:
		if String(entry.get("kind", "")) == kind:
			found.append(entry)
	return found


## The loaded face `face` ("regular" or "bold"), or null before the font has arrived.
func font(face: String) -> FontFile:
	return _fonts.get(face) as FontFile


func fonts_loaded() -> bool:
	return _fonts.size() == FACES.size()


func shown_sheet() -> String:
	return _shown_sheet


func is_page_shown() -> bool:
	return _page_shown


## Whether a compose is in flight, of any sheet.
func is_composing() -> bool:
	return not _compose_job.is_empty()


## The sheet whose compose is in flight, or "".
func composing_sheet() -> String:
	return _compose_sheet


## The error of the last refused `sheet_set.list`, or an empty dictionary.
func list_error() -> Dictionary:
	return _list_error


## The number of `drawing.compose` and `job.cancel` requests sent (for the tests).
func compose_requests() -> int:
	return _compose_requests


func cancel_requests() -> int:
	return _cancel_requests


# --- requests -------------------------------------------------------------------------------------------------------

## The page was shown or hidden. Shown, the list is read and the shown sheet composed again, as after a revision.
func set_page_shown(shown: bool) -> void:
	_page_shown = shown
	if shown:
		refresh_list()
		ensure_fonts()
		if not _shown_sheet.is_empty():
			compose(_shown_sheet)


## Coroutine: reads `sheet_set.list`. A reply older than one asked for since is dropped.
func refresh_list() -> void:
	_list_serial += 1
	var serial := _list_serial
	var envelope := await _call("sheet_set.list", {}, LIST_TIMEOUT_SEC)
	if serial != _list_serial or envelope == null:
		return
	if envelope.type != "res":
		_list_error = envelope.error
		_sets.clear()
	else:
		_list_error = {}
		_sets = _dictionaries(envelope.result.get("sets", []))
	sets_changed.emit()


## Coroutine: reads `drawing.templates`.
func refresh_templates() -> void:
	var envelope := await _call("drawing.templates", {}, LIST_TIMEOUT_SEC)
	if envelope != null and envelope.type == "res":
		_templates = _dictionaries(envelope.result.get("templates", []))
		templates_changed.emit()


## Coroutine: loads both faces of the drawing font once per session. A face that fails is asked for again the next time.
func ensure_fonts() -> void:
	if fonts_loaded() or _fonts_loading:
		return
	_fonts_loading = true
	for face: String in FACES:
		if _fonts.has(face):
			continue
		var envelope := await _call("drawing.font", {"face": face}, LIST_TIMEOUT_SEC)
		if envelope == null or envelope.type != "res":
			continue
		var data: Variant = envelope.blobs.get("font")
		if data is PackedByteArray and not (data as PackedByteArray).is_empty():
			_fonts[face] = font_from_bytes(data)
	_fonts_loading = false
	if fonts_loaded():
		fonts_ready.emit()


## Shows `sheet_id`: it becomes the shown sheet and, with `compose_now`, is composed (the cache answers an unchanged sheet at once).
func show_sheet(sheet_id: String, compose_now := true) -> void:
	_shown_sheet = sheet_id
	if compose_now and not sheet_id.is_empty():
		compose(sheet_id)


## Coroutine: composes `sheet_id`. A compose in flight, of this sheet or another, is cancelled first and its end awaited, so one is in
## flight at a time; of several asked for meanwhile, only the newest is sent.
func compose(sheet_id: String) -> void:
	_compose_serial += 1
	var serial := _compose_serial
	var epoch := _epoch
	_busy[sheet_id] = serial
	compose_busy.emit(sheet_id, true)
	if not _compose_job.is_empty() and _compose_job != _cancelling:
		_cancelling = _compose_job
		_cancel(_compose_job)
	while not _compose_job.is_empty():
		await _compose_ended
	if serial != _compose_serial:
		_end_busy(sheet_id, serial)
		return
	var job := String(_job_ids.call()) if _job_ids.is_valid() else Backend.new_job_id()
	_compose_job = job
	_compose_sheet = sheet_id
	_compose_requests += 1
	var envelope := await _call("drawing.compose", {"sheet_id": sheet_id, "job_id": job}, COMPOSE_TIMEOUT_SEC)
	_compose_job = ""
	_compose_sheet = ""
	_cancelling = ""
	_end_busy(sheet_id, serial)
	_compose_ended.emit()
	if envelope == null or epoch != _epoch:
		return
	if envelope.type == "res":
		_store(sheet_id, envelope)
		return
	if String(envelope.error.get("code", "")) == CANCELLED_CODE:
		return
	_errors[sheet_id] = envelope.error
	composition_changed.emit(sheet_id)


func _end_busy(sheet_id: String, serial: int) -> void:
	if int(_busy.get(sheet_id, -1)) == serial:
		_busy.erase(sheet_id)
		compose_busy.emit(sheet_id, false)


## Coroutine: sends a command or a read for the dialogs and the sheet list, and reads the list again after a command that changed it.
func send(method: String, params: Dictionary, timeout_sec: float = Backend.REQUEST_TIMEOUT_SEC) -> IpcEnvelope:
	var envelope := await _call(method, params, timeout_sec)
	if envelope != null and envelope.type == "res" and _changes_list(method):
		await refresh_list()
	return envelope


## Forgets everything held: another project opened, or the session ended.
func reset() -> void:
	_sets.clear()
	_compositions.clear()
	_errors.clear()
	_fresh.clear()
	_templates.clear()
	_shown_sheet = ""
	_list_serial += 1
	_compose_serial += 1
	_epoch += 1
	if not _compose_job.is_empty() and _compose_job != _cancelling:
		_cancelling = _compose_job
		_cancel(_compose_job)
	_busy.clear()
	sets_changed.emit()


## A [FontFile] of the TrueType `data`, set up as the composer measures text: no kerning, no ligatures, no hinting, and a multichannel
## distance field, so one cache serves every zoom and the advances scale exactly with the size.
static func font_from_bytes(data: PackedByteArray) -> FontFile:
	var loaded := FontFile.new()
	loaded.multichannel_signed_distance_field = true
	loaded.hinting = TextServer.HINTING_NONE
	loaded.subpixel_positioning = TextServer.SUBPIXEL_POSITIONING_DISABLED
	var server := TextServerManager.get_primary_interface()
	loaded.opentype_feature_overrides = {
		server.name_to_tag("kern"): 0, server.name_to_tag("liga"): 0, server.name_to_tag("clig"): 0,
	}
	loaded.data = data
	return loaded


## The width in paper millimetres of `text` at `em_mm` in `font`, as the canvas draws it: shaped at [constant REFERENCE_FONT_SIZE] and
## scaled to the em size.
static func text_width_mm(font: Font, text: String, em_mm: float) -> float:
	return font.get_string_size(text, HORIZONTAL_ALIGNMENT_LEFT, -1.0, REFERENCE_FONT_SIZE).x * em_mm / REFERENCE_FONT_SIZE


## Splits a compose answer into what the canvas reads: the result, the points blob and the image blobs in order.
static func held_of(result: Dictionary, blobs: Dictionary) -> Dictionary:
	var points: Variant = blobs.get("points")
	var images: Array[PackedByteArray] = []
	for image: Variant in result.get("images", []):
		var blob: Variant = blobs.get(String((image as Dictionary).get("blob", ""))) if image is Dictionary else null
		images.append(blob as PackedByteArray if blob is PackedByteArray else PackedByteArray())
	return {
		"result": result,
		"points": points as PackedFloat32Array if points is PackedFloat32Array else PackedFloat32Array(),
		"images": images,
	}


func _store(sheet_id: String, envelope: IpcEnvelope) -> void:
	var held := held_of(envelope.result, envelope.blobs)
	var before := composition(sheet_id)
	_errors.erase(sheet_id)
	var was_stale := is_stale(sheet_id)
	_fresh[sheet_id] = true
	var same := not before.is_empty() and String((before["result"] as Dictionary).get("digest", "")) == String(envelope.result.get("digest", ""))
	if not same:
		_compositions[sheet_id] = held
		composition_changed.emit(sheet_id)
	if was_stale:
		sets_changed.emit()


func _cancel(job_id: String) -> void:
	_cancel_requests += 1
	await _call("job.cancel", {"job_id": job_id}, Backend.JOB_CANCEL_TIMEOUT_SEC)


static func _changes_list(method: String) -> bool:
	return method.begins_with("sheet_set.") or method.begins_with("sheet.") or method.begins_with("viewport.") or method == "drawing.generate_set"


func _call(method: String, params: Dictionary, timeout_sec: float) -> IpcEnvelope:
	if _request.is_valid():
		var replaced: Variant = await _request.call(method, params)
		return replaced as IpcEnvelope if replaced is IpcEnvelope else null
	return await Backend.request(method, params, timeout_sec)


static func _dictionaries(values: Variant) -> Array[Dictionary]:
	var out: Array[Dictionary] = []
	if values is Array:
		for value: Variant in values:
			if value is Dictionary:
				out.append(value)
	return out


# --- events ---------------------------------------------------------------------------------------------------------

## A document revision (an edit here or on another connection, an undo): every sheet may be stale. While the page is shown, the list and
## the shown sheet are asked for again.
func _on_document_changed(_change: Dictionary) -> void:
	_fresh.clear()
	if not _page_shown:
		return
	refresh_list()
	if not _shown_sheet.is_empty():
		compose(_shown_sheet)


func _on_project_changed() -> void:
	reset()
	if _page_shown:
		refresh_list()
