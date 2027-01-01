class_name LabelStore
extends RefCounted
## What the view may label (T-275): the stored place labels (`label.list`), the names the model carries (`label.model`: the tracks with a
## row at every whole 100 m, the structures, platforms, crossings and junctions) and the named context features (`label.names`). It asks the
## backend, keeps the replies as [LabelItem]s and computes no place: every position is the backend's, float64, relative to the base point.
##
## The names nearest the user are picked here from the tracks' rows: [method track_items] gives each track's name at its row nearest a
## point, and the kilometres of the track nearest that point.

signal changed()

const NAME_HEIGHT_M := 16.0
const KM_HEIGHT_M := 5.0
const STRUCTURE_HEIGHT_M := 12.0
const PLACE_HEIGHT_M := 9.0
const KM_BIAS := -1.5
const KM_ROUND_BIAS := 0.6
const BUILDING_HEIGHT_M := 14.0
const WATER_HEIGHT_M := 3.0
## At most so many kilometre rows are candidates at once, the ones nearest the view's centre.
const MAX_KM_ITEMS := 48
## The nearest row of a track is looked for in steps of this many rows first.
const COARSE_ROWS := 5
## The layer each kind of place is drawn on, for the eye of the Layers panel (T-349).
const PLACE_LAYERS := {"structure": "structures", "platform": "objects.structure_part", "crossing": "objects.level_crossings"}

var _request := Callable()
var _entries: Array[Dictionary] = []  # `label.list`'s labels
var _stored: Array[LabelItem] = []
var _model: Array[LabelItem] = []
var _context: Array[LabelItem] = []
var _places: Array[Dictionary] = []
var _tracks: Array[Dictionary] = []  # {id, name, first, count, design}
var _stations := PackedFloat64Array()
var _points := PackedFloat64Array()  # x, y, z of every row
var _revision := -1
var _asked := 0
var _names_asked := 0


func set_request(request: Callable) -> void:
	_request = request


func clear() -> void:
	_asked += 1
	_names_asked += 1
	_entries.clear()
	_stored.clear()
	_model.clear()
	_context.clear()
	_places.clear()
	_tracks.clear()
	_stations.clear()
	_points.clear()
	_revision = -1
	changed.emit()


## The document's revision the labels shown are of, or -1.
func revision() -> int:
	return _revision


## Coroutine. Reads the stored labels and the model's names again. A newer call drops this one's replies.
func refresh() -> void:
	_asked += 1
	var asked := _asked
	var listed: IpcEnvelope = await _request.call("label.list", {})
	if asked != _asked:
		return
	var model: IpcEnvelope = await _request.call("label.model", {})
	if asked != _asked:
		return
	if listed != null and listed.type == "res":
		set_labels(listed.result.get("labels", []), int(listed.result.get("revision", -1)))
	if model != null and model.type == "res":
		set_model(model.result, _floats(model, "station"), _floats(model, "point"))
	changed.emit()


## Coroutine. Reads the context data's names again.
func refresh_names() -> void:
	_names_asked += 1
	var asked := _names_asked
	var reply: IpcEnvelope = await _request.call("label.names", {})
	if asked != _names_asked or reply == null or reply.type != "res":
		return
	set_names(reply.result.get("names", []))
	changed.emit()


static func _floats(envelope: IpcEnvelope, blob: String) -> PackedFloat64Array:
	var value: Variant = envelope.blobs.get(blob)
	return value if value is PackedFloat64Array else PackedFloat64Array()


func set_labels(entries: Array, at_revision := -1) -> void:
	_entries.assign(entries)
	_revision = at_revision
	_stored.clear()
	for entry: Dictionary in _entries:
		if entry.get("position") == null:
			continue
		var label: Dictionary = entry["label"]
		var item := LabelItem.new()
		item.key = "label:" + String(entry["id"])
		item.category = String(label.get("category", LabelItem.PLACE))
		item.text = String(label.get("text", ""))
		item.detail = String(label.get("detail", ""))
		item.position = Origin.anchor_of(entry["position"])
		item.height_m = float(label.get("height_m", 8.0))
		item.importance = int(label.get("importance", 2))
		var own: Variant = label.get("colour")
		item.colour = Color(String(own)) if own != null else LabelItem.COLOURS.get(item.category, Color.WHITE)
		item.select_kind = SelectionState.KIND_LABEL
		item.select_id = String(entry["id"])
		_stored.append(item)


## The `label.list` entry of the label `id`, or empty.
func entry(id: String) -> Dictionary:
	for found: Dictionary in _entries:
		if String(found["id"]) == id:
			return found
	return {}


## The stored labels that have no place, since their design was deleted (F407): `{id, text, tooltip}` each, for the Layers panel.
func unplaced_rows() -> Array[Dictionary]:
	var out: Array[Dictionary] = []
	for found in _entries:
		if found.get("position") == null:
			var sentences := PackedStringArray()
			for flag: Variant in found.get("flags", []):
				sentences.append(LabelInspectorSection.flag_sentence(String(flag)))
			out.append({"id": String(found["id"]), "text": String((found["label"] as Dictionary).get("text", "")), "tooltip": "\n".join(sentences)})
	return out


func set_model(result: Dictionary, stations: PackedFloat64Array, points: PackedFloat64Array) -> void:
	_tracks.assign(result.get("tracks", []))
	_stations = stations
	_points = points
	_model.clear()
	_places.clear()
	for place: Dictionary in result.get("places", []):
		var item := LabelItem.new()
		var kind := String(place["kind"])
		item.key = "%s:%s" % [kind, String(place["id"])]
		item.position = Origin.anchor_of(place["position"])
		item.select_id = String(place["id"])
		item.height_m = PLACE_HEIGHT_M
		var name := String(place["name"]).strip_edges()
		var detail := Fmt.station(float(place["station"]))
		match kind:
			"structure":
				item.category = LabelItem.STRUCTURE
				item.select_kind = SelectionState.KIND_STRUCTURE
				item.height_m = STRUCTURE_HEIGHT_M
				item.text = name if not name.is_empty() else _structure_name(String(place.get("structure_kind", "")))
			"junction":
				item.category = LabelItem.JUNCTION
				item.select_kind = SelectionState.KIND_JUNCTION
				item.importance = 1
				item.text = TranslationServer.translate("Junction", "place label")
			"platform":
				item.category = LabelItem.STOP
				item.select_kind = SelectionState.KIND_OBJECT
				item.text = name if not name.is_empty() else TranslationServer.translate("Platform", "place label")
			"crossing":
				item.category = LabelItem.ROAD
				item.select_kind = SelectionState.KIND_OBJECT
				item.text = name if not name.is_empty() else TranslationServer.translate("Crossing", "place label")
			_:
				continue
		item.detail = detail
		item.colour = LabelItem.COLOURS[item.category]
		_model.append(item)
		if kind != "junction":
			var line := item.text if kind == "platform" else TranslationServer.translate("%s, %s", "a place and its chainage") % [item.text, detail]
			_places.append({"id": item.select_id, "select": item.select_kind, "layer": PLACE_LAYERS[kind], "text": line, "tooltip": "\n".join([item.text, detail]),
				"at": [kind != "platform", float(place["station"])]})
	_places.sort_custom(func(a: Dictionary, b: Dictionary) -> bool: return a["at"] < b["at"])


## The platforms, the structures and the crossings for the Layers panel (T-349): `{id, select, layer, text, tooltip}` each, the platforms first, by chainage.
func place_rows() -> Array[Dictionary]:
	return _places.duplicate()


## What a structure without a name of its own is called.
static func _structure_name(kind: String) -> String:
	match kind:
		"bridge":
			return TranslationServer.translate("Bridge")
		"tunnel":
			return TranslationServer.translate("Tunnel")
		"culvert":
			return TranslationServer.translate("Culvert")
		"wall":
			return TranslationServer.translate("Wall")
	return TranslationServer.translate("Structure", "place label")


func set_names(names: Array) -> void:
	_context.clear()
	for named: Dictionary in names:
		var item := LabelItem.new()
		var building := String(named["kind"]) == "buildings"
		item.key = "context:" + String(named["id"])
		item.category = LabelItem.BUILDING if building else LabelItem.WATER
		item.text = String(named["name"])
		item.position = Origin.anchor_of(named["position"])
		item.height_m = BUILDING_HEIGHT_M if building else WATER_HEIGHT_M
		item.importance = 1
		item.colour = LabelItem.COLOURS[item.category]
		_context.append(item)


## The labels with a place of their own: the stored ones, the model's and the context data's, without the tracks'.
func placed_items() -> Array[LabelItem]:
	var out: Array[LabelItem] = []
	out.append_array(_stored)
	out.append_array(_model)
	out.append_array(_context)
	return out


func stored_items() -> Array[LabelItem]:
	return _stored


## The row of each track nearest `focus` (float64, base-relative), in plan: `{track, row, distance}`, nearest track first. A design and the
## imported alignment it was derived from share a name, and the design keeps it.
func nearest_rows(focus: PackedFloat64Array) -> Array[Dictionary]:
	var designs := {}
	for track: Dictionary in _tracks:
		if bool(track["design"]):
			designs[String(track["name"])] = true
	var out: Array[Dictionary] = []
	for track: Dictionary in _tracks:
		if not bool(track["design"]) and designs.has(String(track["name"])):
			continue
		var first := int(track["first"])
		var end := first + int(track["count"])
		# Every COARSE_ROWS-th row first, then the rows around the best of them: a long line costs a few rows, not all of them.
		var near := _nearest_in(first, end, COARSE_ROWS, focus)
		if near < 0:
			continue
		var row := _nearest_in(maxi(first, near - COARSE_ROWS), mini(end, near + COARSE_ROWS + 1), 1, focus)
		out.append({"track": track, "row": row, "distance": sqrt(_plan_distance_sq(row, focus))})
	out.sort_custom(func(a: Dictionary, b: Dictionary) -> bool: return a["distance"] < b["distance"])
	return out


func _nearest_in(first: int, end: int, every: int, focus: PackedFloat64Array) -> int:
	var best := INF
	var row := -1
	for i in range(first, end, every):
		var d := _plan_distance_sq(i, focus)
		if d < best:
			best = d
			row = i
	return row


func _plan_distance_sq(row: int, focus: PackedFloat64Array) -> float:
	var dx := _points[3 * row] - focus[0]
	var dz := _points[3 * row + 2] - focus[2]
	return dx * dx + dz * dz


## The tracks' own labels around `focus`: every track's name at its row nearest `focus`, and the kilometres of the nearest track, one each
## `step_m` (100, 500 or 1000 m). The names stand `name_aside_m` further along, so that what the view is turned to keeps its middle.
func track_items(focus: PackedFloat64Array, step_m: float, name_aside_m := 0.0) -> Array[LabelItem]:
	var out: Array[LabelItem] = []
	var nearest := nearest_rows(focus)
	for i in nearest.size():
		var track: Dictionary = nearest[i]["track"]
		var row := int(nearest[i]["row"])
		var name := String(track["name"]).strip_edges()
		if not name.is_empty():
			var item := LabelItem.new()
			item.key = "design:" + String(track["id"])
			item.category = LabelItem.DESIGN
			item.text = name
			var aside := row + roundi(name_aside_m / 100.0)
			item.position = _point(mini(aside, int(track["first"]) + int(track["count"]) - 1))
			item.height_m = NAME_HEIGHT_M
			item.importance = 3 if i == 0 else 2
			item.colour = LabelItem.COLOURS[LabelItem.DESIGN]
			item.select_kind = SelectionState.KIND_ALIGNMENT
			item.select_id = String(track["id"])
			out.append(item)
		if i == 0:
			out.append_array(_km_items(track, row, step_m))
	return out


func _km_items(track: Dictionary, near_row: int, step_m: float) -> Array[LabelItem]:
	var out: Array[LabelItem] = []
	var first := int(track["first"])
	var last := first + int(track["count"]) - 1
	var every := maxi(roundi(step_m / 100.0), 1)
	var round_m := roundi(step_m) * (2 if every == 5 else 5)  # 500 m, 1 km or 5 km
	# The rows are 100 m apart, so the row of a whole multiple of the step is found from the station of the nearest one.
	var phase := posmod(roundi(_stations[near_row] / 100.0), every)
	for n in range(-MAX_KM_ITEMS / 2, MAX_KM_ITEMS / 2 + 1):
		var row := near_row - phase + n * every
		if row < first or row > last:
			continue
		var item := LabelItem.new()
		item.key = "km:%s:%d" % [String(track["id"]), roundi(_stations[row])]
		item.category = LabelItem.KM
		item.text = Fmt.station(_stations[row], 0 if step_m >= 1000.0 else 1)
		item.position = _point(row)
		item.height_m = KM_HEIGHT_M
		# A kilometre gives way to every name; among them the round ones stay, so what is left is as regular as it can be.
		item.bias = KM_BIAS + (KM_ROUND_BIAS if posmod(roundi(_stations[row]), round_m) == 0 else 0.0)
		item.colour = LabelItem.COLOURS[LabelItem.KM]
		out.append(item)
	return out


func _point(row: int) -> PackedFloat64Array:
	return _points.slice(3 * row, 3 * row + 3)
