class_name SheetEditingFixture
extends RefCounted
## A synthetic sheet and a stub backend for the tests of editing on paper (T-221 B). The sheet `s-1` is 841 × 594 mm. It holds two plans
## (`v1`, `v2`), a legend (`v3`) that overlaps `v1` and is drawn over it, and a notes viewport (`v4`). Its composition has the sheet
## frame, a title block, each frame's outline, a dimension `dim:v1:d1`, a station label `station:v1:km1` and a text without a key. The
## stub keeps what it is sent and applies `viewport.set` (every member), `viewport.add`, `viewport.delete` and the marks of `sheet.set` to
## its sheet.

const PAPER := Vector2(841.0, 594.0)
const LABEL_KEY := "station:v1:km1"
const LABEL_ORIGIN := Vector2(200.0, 420.0)
const LABEL_ANCHOR := Vector2(195.0, 410.0)
const LABEL_EM := 3.5
const LABEL_TEXT := "1+200.000"
const DIMENSION_LINE: Array[Vector2] = [Vector2(60.0, 320.0), Vector2(160.0, 320.0)]
const ALIGNMENT := {"alignment_id": "a-1", "name": "Main line", "design": true, "station_start": 1000.0, "station_end": 3500.0}

var sent: Array[Dictionary] = []
## method -> an IpcEnvelope answered instead of the stub's own.
var replies := {}
## The answers `drawing.pick` gives, in turn: each `{anchor, snapped, paper}`.
var picks: Array[Dictionary] = []
var sheet := {}
var composition := {}
var templates: Array = []
var stages: Array = []

var _tree: SceneTree


func _init(tree: SceneTree) -> void:
	_tree = tree
	sheet = sheet_record()
	composition = compose_result()
	templates = [
		{"hash": "h-a1", "kind": "sheet", "name": "A1 landscape", "builtin": true, "paper": "A1", "user_fields": []},
		{"hash": "h-style", "kind": "drawing_style", "name": "Track drawings", "builtin": true, "layers": ["frame", "track", "structure"]},
	]
	stages = [
		{"id": "st-1", "name": "Stage one", "order": 0, "planned_start": null, "planned_end": null, "note": "", "objects": 2},
		{"id": "st-2", "name": "Stage two", "order": 1, "planned_start": null, "planned_end": null, "note": "", "objects": 1},
	]


## The sheet as `sheet.get` answers it.
static func sheet_record() -> Dictionary:
	return {
		"id": "s-1", "variant_id": "v", "sheet_set_id": "set-1", "position": 0, "number": 1, "title": "Plan 1", "template": "h-a1",
		"style": "h-style", "fields": {}, "revisions": [],
		"viewports": [
			{"id": "v1", "kind": "plan", "rect": [40.0, 300.0, 400.0, 200.0], "scale_n": 1000, "vertical_n": null, "orientation": "along_alignment",
				"target": {"kind": "alignment_range", "alignment_id": "a-1", "s_from": 1200.0, "s_to": 1800.0}, "layers": [], "statuses": [],
				"stage": null, "options": {"base_map": false},
				"dimensions": [{"id": "d1", "kind": "linear_horizontal", "offset_mm": 5.0, "text": null, "points": [
					{"kind": "track", "track_id": "t-1", "s": 1250.0, "y": 0.0, "h": null},
					{"kind": "track", "track_id": "t-1", "s": 1350.0, "y": 0.0, "h": null}]}],
				"label_overrides": {"other:v1:x": {"offset_mm": [1.0, 2.0], "rotation_rad": null, "hidden": false}}},
			{"id": "v2", "kind": "plan", "rect": [480.0, 300.0, 200.0, 120.0], "scale_n": 200, "vertical_n": null, "orientation": "north_up",
				"target": {"kind": "alignment_range", "alignment_id": "a-1", "s_from": 1400.0, "s_to": 1500.0}, "layers": [], "statuses": [],
				"stage": null, "options": {}, "dimensions": [], "label_overrides": {}},
			{"id": "v3", "kind": "legend", "rect": [100.0, 350.0, 100.0, 100.0], "scale_n": 1, "target": {"kind": "none"}, "options": {},
				"dimensions": [], "label_overrides": {}},
			{"id": "v4", "kind": "notes", "rect": [40.0, 40.0, 200.0, 100.0], "scale_n": 1, "target": {"kind": "none"},
				"options": {"text": "Notes"}, "dimensions": [], "label_overrides": {}},
		],
		"next_viewport": 5,
	}


## The composition of [method sheet_record] as [method SheetsSession.held_of] gives it, with `issues` added to its result.
static func compose_result(issues: Array = []) -> Dictionary:
	var paths: Array = []
	# An Array, not a PackedFloat32Array: a lambda captures a packed array by value, an Array by reference.
	var flat: Array = []
	var add := func(layer: String, outline: Array, closed: bool, key: Variant, viewport: Variant) -> void:
		for point: Vector2 in outline:
			flat.append(point.x)
			flat.append(point.y)
		paths.append({"layer": layer, "colour": "#000000", "width_mm": 0.35, "viewport": viewport, "closed": closed, "filled": false,
			"count": outline.size(), "key": key})
	add.call("frame", _corners(Rect2(10.0, 10.0, 821.0, 574.0)), true, null, null)
	add.call("title_block", _corners(Rect2(600.0, 10.0, 231.0, 80.0)), true, null, null)
	var viewports: Array = []
	for viewport: Dictionary in sheet_record()["viewports"]:
		var rect: Array = viewport["rect"]
		viewports.append({"id": viewport["id"], "kind": viewport["kind"], "rect": rect, "scale_n": viewport["scale_n"], "vertical_n": null})
		add.call("frame", _corners(Rect2(rect[0], rect[1], rect[2], rect[3])), true, null, null)
	add.call("track", [Vector2(45.0, 400.0), Vector2(435.0, 410.0)], false, null, "v1")
	add.call("dimensions", DIMENSION_LINE, false, "dim:v1:d1", null)
	var texts: Array = [
		{"text": LABEL_TEXT, "origin": [LABEL_ORIGIN.x, LABEL_ORIGIN.y], "em_mm": LABEL_EM, "rotation": 0.0, "face": "regular",
			"colour": "#000000", "viewport": null, "key": LABEL_KEY, "anchor": [LABEL_ANCHOR.x, LABEL_ANCHOR.y]},
		{"text": "100.000", "origin": [100.0, 322.0], "em_mm": 2.5, "rotation": 0.0, "face": "regular", "colour": "#000000",
			"viewport": null, "key": "dim:v1:d1", "anchor": null},
		{"text": "Title", "origin": [610.0, 50.0], "em_mm": 5.0, "rotation": 0.0, "face": "bold", "colour": "#000000", "viewport": null,
			"key": null, "anchor": null},
	]
	var result := {
		"sheet_id": "s-1", "digest": "d0", "content_key": "c", "cached": false, "paper": [PAPER.x, PAPER.y], "viewports": viewports,
		"paths": paths, "texts": texts, "images": [], "unplaced": [], "issues": issues, "layers": [], "pens": [],
	}
	return {"result": result, "points": PackedFloat32Array(flat), "images": []}


static func _corners(rect: Rect2) -> Array:
	return [rect.position, Vector2(rect.end.x, rect.position.y), rect.end, Vector2(rect.position.x, rect.end.y)]


static func envelope(type: String, result: Variant, error: Dictionary = {}, blobs: Dictionary = {}) -> IpcEnvelope:
	var reply := IpcEnvelope.new()
	reply.type = type
	reply.result = result
	reply.error = error
	reply.blobs = blobs
	return reply


## The requests sent of `method`, each `{method, params}`.
func of(method: String) -> Array[Dictionary]:
	var found: Array[Dictionary] = []
	for entry: Dictionary in sent:
		if entry["method"] == method:
			found.append(entry)
	return found


func viewport(id: String) -> Dictionary:
	for entry: Dictionary in sheet["viewports"]:
		if entry["id"] == id:
			return entry
	return {}


## The stub: `(method, params) -> IpcEnvelope`, for [method SheetsSession.set_request_override].
func request(method: String, params: Dictionary) -> IpcEnvelope:
	sent.append({"method": method, "params": params.duplicate(true)})
	await _tree.process_frame
	if replies.has(method):
		return replies[method]
	match method:
		"sheet_set.list":
			return envelope("res", {"sets": [{"id": "set-1", "name": "Stretch", "fields": {}, "sheets": [
				{"id": "s-1", "number": 1, "title": "Plan 1", "position": 0, "template": "h-a1", "template_name": "A1 landscape",
					"viewports": (sheet["viewports"] as Array).size(), "stale": false}]}]})
		"drawing.templates":
			return envelope("res", {"templates": templates.duplicate(true)})
		"stage.list":
			return envelope("res", {"stages": stages.duplicate(true)})
		"sheet.get":
			return envelope("res", sheet.duplicate(true))
		"drawing.compose":
			return envelope("res", (composition["result"] as Dictionary).duplicate(true), {}, {"points": composition["points"]})
		"drawing.pick":
			if picks.is_empty():
				return envelope("err", {}, {"code": "E_INVALID_PARAMS", "message": "drawing.pick_nothing"})
			return envelope("res", picks.pop_front())
		"viewport.set":
			var target := viewport(String(params["viewport_id"]))
			for key: String in params:
				if key not in ["sheet_id", "viewport_id", "clear_stage", "clear_vertical"]:
					target[key] = params[key].duplicate(true) if params[key] is Dictionary or params[key] is Array else params[key]
			if bool(params.get("clear_stage", false)):
				target["stage"] = null
			return envelope("res", {"sheet_id": "s-1", "viewport_id": params["viewport_id"]})
		"viewport.add":
			var added: Dictionary = (params["viewport"] as Dictionary).duplicate(true)
			added["id"] = "v%d" % int(sheet["next_viewport"])
			sheet["next_viewport"] = int(sheet["next_viewport"]) + 1
			(sheet["viewports"] as Array).append(added)
			return envelope("res", {"sheet_id": "s-1", "viewport_id": added["id"]})
		"sheet.set":
			if params.get("marks") != null:
				sheet["marks"] = (params["marks"] as Array).duplicate(true)
			return envelope("res", {"sheet_id": "s-1"})
		"viewport.delete":
			var kept: Array = []
			for entry: Dictionary in sheet["viewports"]:
				if entry["id"] != params["viewport_id"]:
					kept.append(entry)
			sheet["viewports"] = kept
			return envelope("res", {"sheet_id": "s-1"})
		"drawing.font":
			return envelope("err", {}, {"code": "E_NOT_FOUND", "message": "drawing.font"})
	return envelope("res", {})


## A page at 1280 × 800 on `suite` (a test suite: the nodes are its children, freed after the test) with `s-1` shown and composed.
func page(suite: GdUnitTestSuite) -> SheetsPage:
	var session := SheetsSession.new()
	session.set_request_override(request)
	suite.add_child(session)
	suite.auto_free(session)
	var shown := SheetsPage.new()
	shown.size = Vector2(1280, 800)
	suite.add_child(shown)
	suite.auto_free(shown)
	shown.setup(session)
	shown.viewport_tool().alignments = func() -> Array[Dictionary]: return [ALIGNMENT.duplicate()]
	shown.options_dialog().alignments = func() -> Array[Dictionary]: return [ALIGNMENT.duplicate()]
	await session.refresh_list()
	await session.refresh_templates()
	session.show_sheet("s-1")
	shown.show_sheet("s-1")
	for i in 60:
		if shown.canvas().has_sheet():
			break
		await _tree.process_frame
	shown.canvas().set_view(1.0, Vector2.ZERO)
	return shown


## The canvas pixel of the paper point `point` at zoom 1 and no pan (as [method page] leaves the view).
static func pixel(point: Vector2) -> Vector2:
	return Vector2(point.x, PAPER.y - point.y)


static func button(at: Vector2, pressed: bool, double := false, shift := false, alt := false, index := MOUSE_BUTTON_LEFT) -> InputEventMouseButton:
	var event := InputEventMouseButton.new()
	event.button_index = index
	event.pressed = pressed
	event.double_click = double
	event.position = pixel(at)
	event.shift_pressed = shift
	event.alt_pressed = alt
	return event


static func motion(at: Vector2, shift := false, alt := false) -> InputEventMouseMotion:
	var event := InputEventMouseMotion.new()
	event.position = pixel(at)
	event.shift_pressed = shift
	event.alt_pressed = alt
	return event


static func key(keycode: Key) -> InputEventKey:
	var event := InputEventKey.new()
	event.keycode = keycode
	event.pressed = true
	return event


## Waits up to 60 frames for `condition`.
func wait(condition: Callable) -> bool:
	for i in 60:
		if condition.call():
			return true
		await _tree.process_frame
	return bool(condition.call())


func frames(count: int) -> void:
	for i in count:
		await _tree.process_frame
