class_name PlaybackSignals
extends Node3D
## The main signals while a train runs (T-281): a signal the train's front has passed shows stop, one still ahead shows clear. Only the
## view changes: the objects keep the aspect they were placed with, and at the run's start, with no run, or with the switch off (the
## layer [constant LAYER_ID] in the Layers panel) every signal shows that one again.
##
## Which items are main signals is data: an item whose definition gives both aspects, `stop` and `clear`. The backend sends the mesh key
## of each aspect with the group ([code]aspect_keys[/code] of `object.instances`), so nothing here knows a lamp. A signal counts when it
## stands on the run's alignment and faces the train; the others keep their aspect, and so does the selected one, so that an aspect the
## user chooses in the Inspector is seen at once.
##
## In a service plan (T-295) a signal guards the track up to the next one that faces the same way: it shows stop while a train of its
## alignment, whichever way it runs, stands or runs between the two, and clear otherwise. After the last signal of a track it is the train that
## passed it, until that train has left.
##
## A signal that shows another aspect than its own is hidden in its group's MultiMesh and drawn by a MultiMesh of that aspect's mesh, in
## the same tile. The nodes change only when a signal's aspect does, never per frame.

const LAYER_ID := "objects.aspects"
const LAYER_NAME := "Signals follow the train"
const STOP := "stop"
const CLEAR := "clear"

var _layer: ObjectLayer
var _meshes: ObjectMeshes
var _layers: LayerState
var _playback := Callable()
var _candidates: Array = []  # [object id, alignment id, station, the way it faces: +1 or -1, the station it guards up to]
var _shown := {}  # object id -> the aspect it is drawn with in place of its own
var _drawn: Array = []  # the nodes of the other aspects
var _redraws := 0


func _init() -> void:
	name = "PlaybackSignals"


## `playback` answers the [PlaybackController] in use, or null.
func setup(layer: ObjectLayer, meshes: ObjectMeshes, layers: LayerState, playback: Callable) -> void:
	_layer = layer
	_meshes = meshes
	_layers = layers
	_playback = playback
	_layer.patched.connect(func(_changed: int) -> void: _on_patched())
	_meshes.fetched.connect(func(_key: String, _mesh: ArrayMesh) -> void:
		if not _shown.is_empty():
			_redraw())
	_layers.layer_changed.connect(func(layer_id: String) -> void:
		if layer_id == LAYER_ID:
			update())
	EventBus.playback_time_changed.connect(func(_t: float) -> void: update())
	EventBus.selection_changed.connect(update)


## The aspect `object_id` is drawn with in place of its own, or "".
func shown_aspect(object_id: String) -> String:
	return String(_shown.get(object_id, ""))


## How many times the nodes were built again: once for each change of an aspect.
func redraw_count() -> int:
	return _redraws


## Reads the train's place and draws the signals that change.
func update() -> void:
	var controller: PlaybackController = _playback.call() if _playback.is_valid() else null
	if controller == null or not controller.is_bound() or controller.time() <= 0.0:
		show_train("", 0.0, 1)
	elif controller.trains().size() > 1:
		show_plan(controller.trains(), controller.time())
	else:
		show_train(controller.alignment_id(), controller.lead_station(), controller.run_table().direction())


## The signals of `alignment_id` for a train whose front is at `lead` and runs in `direction` (+1 with the stations). An empty id gives
## every signal its own aspect back.
func show_train(alignment_id: String, lead: float, direction: int) -> void:
	var next := {}
	var selected := Session.selection().id() if Session.selection().kind() == SelectionState.KIND_OBJECT else ""
	if not alignment_id.is_empty() and _layers.is_visible(LAYER_ID):
		for candidate: Array in _candidates:
			if String(candidate[1]) == alignment_id and int(candidate[3]) == direction and String(candidate[0]) != selected:
				next[candidate[0]] = STOP if direction * (lead - float(candidate[2])) >= 0.0 else CLEAR
	if next == _shown:
		return
	_shown = next
	_redraw()


## The signals for the trains of a plan at `t`: every one that faces the way some train of its alignment runs.
func show_plan(trains: Array[PlanTrain], t: float) -> void:
	var next := {}
	var selected := Session.selection().id() if Session.selection().kind() == SelectionState.KIND_OBJECT else ""
	if _layers.is_visible(LAYER_ID):
		var used := {}  # alignment id -> {the ways its trains run}
		var spans := {}  # alignment id -> the [rear, front] of each train on it now, the lower station first
		for train: PlanTrain in trains:
			var id := train.alignment_id()
			if not used.has(id):
				used[id] = {}
				spans[id] = []
			used[id][train.direction()] = true
			if train.is_under_way(t):
				var lead := train.run.station_at(t)
				var rear := lead - train.direction() * train.length_m()
				(spans[id] as Array).append(Vector2(minf(lead, rear), maxf(lead, rear)))
		for candidate: Array in _candidates:
			if (used.get(candidate[1], {}) as Dictionary).has(candidate[3]) and String(candidate[0]) != selected:
				next[candidate[0]] = STOP if is_guarded(spans[candidate[1]], float(candidate[2]), float(candidate[4])) else CLEAR
	if next == _shown:
		return
	_shown = next
	_redraw()


## Whether one of `spans` ([rear, front] stations) reaches between a signal at `at` and the end `to` of what it guards.
static func is_guarded(spans: Array, at: float, to: float) -> bool:
	for span: Vector2 in spans:
		if span.y > minf(at, to) and span.x < maxf(at, to):
			return true
	return false


## Gives each candidate the station of the next one ahead that faces the same way on its alignment, or an infinite one after the last.
func _guard() -> void:
	for candidate: Array in _candidates:
		var way := int(candidate[3])
		var to := INF
		for other: Array in _candidates:
			if other[1] == candidate[1] and other[3] == candidate[3]:
				var ahead := way * (float(other[2]) - float(candidate[2]))
				if ahead > 0.0:
					to = minf(to, ahead)
		candidate.append(float(candidate[2]) + way * to)


## Which way a signal at `heading_offset` [rad] faces: +1 for a train that runs with the stations, which its lamps look at, else -1.
static func facing(heading_offset: float) -> int:
	return 1 if cos(heading_offset) >= 0.0 else -1


func _on_patched() -> void:
	_candidates.clear()
	for group: Dictionary in _layer.groups():
		if not _is_main(group):
			continue
		for object_id: String in group["ids"]:
			var placement: Dictionary = _layer.object(object_id).get("placement", {})
			if String(placement.get("kind", "")) == "lrs":
				_candidates.append([object_id, String(placement.get("alignment_id", "")), float(placement.get("s", 0.0)),
						facing(float(placement.get("heading_offset", 0.0)))])
	_guard()
	if not _candidates.is_empty() and not _layers.layers().any(func(held: Dictionary) -> bool: return String(held["layer_id"]) == LAYER_ID):
		_layers.define(LAYER_ID, LAYER_NAME)
	# The patch drew the changed groups whole, so what is hidden in them is set again.
	_shown = {}
	_redraw()
	update()


static func _is_main(group: Dictionary) -> bool:
	var aspects: Dictionary = group.get("aspects", {})
	return aspects.has(STOP) and aspects.has(CLEAR)


func _redraw() -> void:
	_redraws += 1
	for node: Node in _drawn:
		if is_instance_valid(node):
			node.queue_free()
	_drawn.clear()
	for group: Dictionary in _layer.groups():
		if _is_main(group):
			_draw_group(group)


## Shows or hides each instance of `group` in its own MultiMesh and draws the hidden ones with their aspect's mesh. One whose mesh is not
## in yet keeps its own aspect until it is.
func _draw_group(group: Dictionary) -> void:
	var own := (group["node"] as MultiMeshInstance3D).multimesh
	var ids: PackedStringArray = group["ids"]
	var buffer: PackedFloat32Array = group["buffer"]
	var shown := buffer.duplicate()
	var rows := {}  # mesh key -> the rows drawn with it
	for index in ids.size():
		var key := String((group["aspects"] as Dictionary).get(shown_aspect(ids[index]), group["mesh_key"]))
		var other := key != String(group["mesh_key"])
		if other and _meshes.cached(key) == null:
			_meshes.mesh(key)
			other = false
		if other:
			for cell in range(12 * index, 12 * index + 12):  # no size: another MultiMesh draws it
				shown[cell] = 0.0
			var held: PackedFloat32Array = rows.get(key, PackedFloat32Array())
			held.append_array(buffer.slice(12 * index, 12 * index + 12))
			rows[key] = held
	own.buffer = shown
	for key: String in rows:
		var multimesh := MultiMesh.new()
		multimesh.transform_format = MultiMesh.TRANSFORM_3D
		multimesh.mesh = _meshes.cached(key)
		multimesh.instance_count = (rows[key] as PackedFloat32Array).size() / 12
		multimesh.buffer = rows[key]
		var node := MultiMeshInstance3D.new()
		node.multimesh = multimesh
		Origin.place(node, group["origin"])
		_layer.kind_root(String(group["kind"])).add_child(node)
		_drawn.append(node)
