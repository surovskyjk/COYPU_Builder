class_name CrossingPlayback
extends Node3D
## The level crossings close for the trains while a run or a service plan plays (T-280, contract 2; T-295). Client only: the document's arms
## keep the angle their `closed` parameter gives them, and nothing is written.
##
## **When.** A crossing's window follows from the run's stations, once per run: the train arrives when its front reaches the deck, and
## clears it when its rear has left. The lights start `warning_time` before the arrival; the arms start down `arm_delay` later and take
## `arm_time`; `open_delay` after the train has cleared they go up again, and then the lights stop. A run that starts on the crossing
## finds it closed, and one that ends on it leaves it closed. The times are the rule's parameters. In a plan each train has its window; two
## that follow so closely that the arms would not be up in between are one, so the crossing closes for the first and opens after the last.
##
## **How.** Each arm of such a crossing is one node with the object's own mesh, turned about the item's x axis from the angle it was baked
## at; no mesh is built per angle. The [ObjectLayer] leaves those arms out meanwhile ([method ObjectLayer.set_drawn_elsewhere]). The lights
## are two glowing lenses over the item's dark ones, found by their material, and flash in turn once a second of the run's clock.

## Whether the run just bound meets a level crossing that moves.
signal crossings_found(found: bool)

const OWNER := &"crossing_playback"
const ARM_ROLE := "barrier_arm"
const LIGHT_ROLE := "light"
const DECK_PREFIX := "deck_"
const LENS_MATERIAL := "lamp_off"
const LENS_COLOUR := Color(1.0, 0.1, 0.06)
const LENS_ENERGY := 6.0
## The lenses glow this far in front of the dark ones.
const LENS_GAP_M := 0.012
const FLASH_PERIOD_S := 1.0
const DEFAULT_OPEN_ANGLE := deg_to_rad(85.0)
## What a parameter is when neither the generator nor its rule names it, as `level_crossing.DEFAULTS` has it.
const TIMES := {"warning_time": 30.0, "arm_delay": 8.0, "arm_time": 10.0, "open_delay": 3.0}

var _layer: ObjectLayer
var _meshes: ObjectMeshes
var _controller := Callable()  # () -> PlaybackController or null
var _rule_of := Callable()  # (rule sha256) -> rule.list entry
var _on := true
var _shown_run: RunTable
var _shown_patch := -1
var _crossings: Array[Dictionary] = []  # {generator, windows, times, arms: [{id, node, basis, baked}], lamps: [[left, right]]}
var _arms := {}  # object id -> MeshInstance3D
var _builds := 0


func _init() -> void:
	name = "CrossingPlayback"


func setup(layer: ObjectLayer, meshes: ObjectMeshes, controller: Callable, rule_of: Callable) -> void:
	_layer = layer
	_meshes = meshes
	_controller = controller
	_rule_of = rule_of
	if not EventBus.playback_time_changed.is_connected(_on_time):
		EventBus.playback_time_changed.connect(_on_time)


## The switch of the playback bar: off leaves the crossings as the document has them.
func set_enabled(on: bool) -> void:
	_on = on
	refresh()


func is_enabled() -> bool:
	return _on


# --- the windows (pure, unit-tested) -----------------------------------------------------------------------

## The window of a crossing whose deck spans `from`..`to` (stations) for `run` and a train `length_m` long: `{arrive, clear}` in the
## run's seconds, or empty when the run never comes to it. `arrive` is -INF for a run that starts at or on the deck, `clear` INF for one
## that ends before its rear has left.
static func window_of(run: RunTable, length_m: float, from: float, to: float) -> Dictionary:
	if run == null or run.row_count() == 0:
		return {}
	var direction := 1.0 if run.direction() >= 0 else -1.0
	var near := minf(from, to) if direction > 0.0 else maxf(from, to)
	var far := (maxf(from, to) if direction > 0.0 else minf(from, to)) + direction * length_m
	var start := run.station_at(0.0)
	var finish := run.station_at(run.duration())
	if direction * (start - far) >= 0.0 or direction * (near - finish) > 0.0:
		return {}
	var arrive := -INF if direction * (start - near) >= 0.0 else run.time_at_station(near)
	var clear := INF if direction * (far - finish) > 0.0 else run.time_at_station(far)
	return {"arrive": arrive, "clear": INF if is_nan(clear) else clear}


## The window of one train of a plan: a train that starts on the deck is there from its start only, and one that ends on it until its end.
static func train_window(train: PlanTrain, from: float, to: float) -> Dictionary:
	var window := window_of(train.run, train.length_m(), from, to)
	if not window.is_empty() and train.run.is_shifted():
		window["arrive"] = maxf(float(window["arrive"]), train.run.start_s())
		window["clear"] = minf(float(window["clear"]), train.run.end_s())
	return window


## `windows` in the order of their arrivals, those joined whose arms would not be up before the next one's lights start.
static func joined_windows(windows: Array, times: Dictionary) -> Array[Dictionary]:
	var sorted := windows.duplicate()
	sorted.sort_custom(func(a: Dictionary, b: Dictionary) -> bool: return float(a["arrive"]) < float(b["arrive"]))
	var out: Array[Dictionary] = []
	for window: Dictionary in sorted:
		if not out.is_empty() and float(window["arrive"]) - float(times["warning_time"]) \
				<= float(out[-1]["clear"]) + float(times["open_delay"]) + float(times["arm_time"]):
			out[-1]["clear"] = maxf(float(out[-1]["clear"]), float(window["clear"]))
		else:
			out.append(window.duplicate())
	return out


## The state at `t` over `windows`, which [method joined_windows] made: that of the one whose lights flash then, else open.
static func state_of(windows: Array[Dictionary], times: Dictionary, t: float) -> Dictionary:
	for window: Dictionary in windows:
		var state := state_at(window, times, t)
		if bool(state["lights"]):
			return state
	return state_at({}, times, t)


## A crossing's state at `t`: `closed` from 0 (open) to 1 (closed), and whether its lights flash. `times` holds the rule's times.
static func state_at(window: Dictionary, times: Dictionary, t: float) -> Dictionary:
	if window.is_empty():
		return {"closed": 0.0, "lights": false}
	var lowering := float(window["arrive"]) - float(times["warning_time"])
	var arm_time := maxf(float(times["arm_time"]), 1e-3)
	var raising := float(window["clear"]) + float(times["open_delay"])
	var down := clampf((t - lowering - float(times["arm_delay"])) / arm_time, 0.0, 1.0)
	var up := clampf((t - raising) / arm_time, 0.0, 1.0)
	return {"closed": minf(down, 1.0 - up), "lights": t >= lowering and t < raising + arm_time}


## Which of the two lamps glows at `t`: 0 or 1.
static func lamp_at(t: float) -> int:
	return 0 if fposmod(t, FLASH_PERIOD_S) < 0.5 * FLASH_PERIOD_S else 1


## The two lenses of a light's mesh, in the item's frame (x along the travel, y left, z up): each `[centre of its front, radius]`, the left
## one first. Empty when the mesh has no dark lamps.
static func lenses_of(mesh: ArrayMesh) -> Array:
	var sides := [AABB(), AABB()]
	var found := [false, false]
	for surface in mesh.get_surface_count():
		if mesh.surface_get_name(surface) != LENS_MATERIAL:
			continue
		var arrays := mesh.surface_get_arrays(surface)
		var vertices: PackedVector3Array = arrays[Mesh.ARRAY_VERTEX]
		for index: int in arrays[Mesh.ARRAY_INDEX]:
			var at := vertices[index]
			var side := 0 if at.y >= 0.0 else 1
			sides[side] = (sides[side] as AABB).expand(at) if found[side] else AABB(at, Vector3.ZERO)
			found[side] = true
	if not (found[0] and found[1]):
		return []
	var out: Array = []
	for box: AABB in sides:
		var centre := box.get_center()
		out.append([Vector3(box.position.x - LENS_GAP_M, centre.y, centre.z), 0.5 * maxf(box.size.y, box.size.z)])
	return out


# --- drawing -----------------------------------------------------------------------------------------------

func crossings() -> Array[Dictionary]:
	return _crossings


## The node that draws the arm `object_id` while the run plays, or null.
func arm_node(object_id: String) -> MeshInstance3D:
	return _arms.get(object_id)


func build_count() -> int:
	return _builds


func _process(_delta: float) -> void:
	_check()


func _on_time(_seconds: float) -> void:
	_check()
	_pose()


## Builds the crossings again when the run or the placed objects changed.
func _check() -> void:
	var controller := _bound()
	var run := _first_run(controller)
	if run != _shown_run or (run != null and _layer != null and _layer.patch_count() != _shown_patch):
		refresh()


func _bound() -> PlaybackController:
	if not _on or not _controller.is_valid():
		return null
	var controller: Variant = _controller.call()
	if controller == null or not (controller as PlaybackController).is_bound():
		return null
	return controller as PlaybackController


## The run of the first train on the clock, which another bind changes and following another train of the plan does not.
static func _first_run(controller: PlaybackController) -> RunTable:
	return controller.trains()[0].run if controller != null and not controller.trains().is_empty() else null


## Finds the crossings of the trains on the clock and their arms and lights again; without a run, or switched off, the document's own are shown.
func refresh() -> void:
	for node: Node in get_children():
		(node as Node3D).visible = false
		node.queue_free()
	_arms.clear()
	_crossings.clear()
	var controller := _bound()
	_shown_run = _first_run(controller)
	if _layer == null:
		return
	if controller != null:
		for generator_id: String in _layer.generator_ids():
			_build(generator_id, controller.trains())
		_builds += 1
		crossings_found.emit(not _crossings.is_empty())
	_layer.set_drawn_elsewhere(_arms.keys(), OWNER)
	_shown_patch = _layer.patch_count()
	_pose()


func _build(generator_id: String, trains: Array[PlanTrain]) -> void:
	var arms: Array = []
	var lights: Array = []
	var tracks := {}
	for train: PlanTrain in trains:
		tracks[train.alignment_id()] = []
	for object_id: String in _layer.object_ids():
		var object := _layer.object(object_id)
		if String(object.get("generator", "") if object.get("generator") != null else "") != generator_id:
			continue
		var role := String(object.get("slot", "")).get_slice("@", 0)
		if role == ARM_ROLE:
			arms.append(object_id)
		elif role == LIGHT_ROLE:
			lights.append(object_id)
		elif role.begins_with(DECK_PREFIX):
			for alignment_id: String in tracks:
				var span := deck_span(object, alignment_id)
				var held: Array = tracks[alignment_id]
				if not span.is_empty():
					tracks[alignment_id] = span if held.is_empty() else [minf(held[0], span[0]), maxf(held[1], span[1])]
	if arms.is_empty() and lights.is_empty():
		return
	var windows: Array = []
	for train: PlanTrain in trains:
		var deck: Array = tracks[train.alignment_id()]
		var window := train_window(train, float(deck[0]), float(deck[1])) if not deck.is_empty() else {}
		if not window.is_empty():
			windows.append(window)
	if windows.is_empty():
		return
	var times := times_of(generator_id)
	var crossing := {"generator": generator_id, "windows": joined_windows(windows, times), "times": times, "arms": [], "lamps": [],
		"kind": _layer.kind_of(String((arms + lights)[0]))}
	for object_id: String in arms:
		_add_arm(object_id, crossing["arms"])
	for object_id: String in lights:
		_add_lamps(object_id, crossing["lamps"])
	_crossings.append(crossing)


## The stations a deck object covers on `alignment_id`, `[from, to]` with the skew of its ends, or empty when it lies on another track.
static func deck_span(object: Dictionary, alignment_id: String) -> Array:
	var placement: Dictionary = object.get("placement", {}) if object.get("placement") is Dictionary else {}
	if String(placement.get("alignment_id", "")) != alignment_id:
		return []
	var parameters: Dictionary = object.get("parameters", {})
	var half := 0.5 * float(parameters.get("length", 0.0)) + absf(float(parameters.get("skew", 0.0))) * float(parameters.get("half_width", 0.0))
	return [float(placement["s"]) - half, float(placement["s"]) + half]


## The times the generator's crossing runs by: its own, else its rule's, else [constant TIMES].
func times_of(generator_id: String) -> Dictionary:
	var out := TIMES.duplicate()
	var generator := _layer.generator(generator_id)
	if _rule_of.is_valid():
		for parameter: Dictionary in (_rule_of.call(SystemsText.rule_sha(generator)) as Dictionary).get("parameters", []):
			if out.has(String(parameter.get("name", ""))):
				out[String(parameter["name"])] = float(parameter.get("default", 0.0))
	var own: Dictionary = generator.get("parameters", {}) if generator.get("parameters") is Dictionary else {}
	for name_key: String in own:
		if out.has(name_key):
			out[name_key] = float(own[name_key])
	return out


func _add_arm(object_id: String, arms: Array) -> void:
	var rows := _layer.base_rows_of(object_id)
	if rows.is_empty():
		return
	var parameters: Dictionary = _layer.object(object_id).get("parameters", {})
	var open := float(parameters.get("open_angle", DEFAULT_OPEN_ANGLE))
	var node := MeshInstance3D.new()
	node.name = "Arm_%s" % object_id.left(12)
	add_child(node)
	_place(node, rows[0])
	_arms[object_id] = node
	arms.append({"id": object_id, "node": node, "basis": node.basis, "open": open,
		"baked": (1.0 - float(parameters.get("closed", 0.0))) * open})
	_attach(node, String(rows[0][0]))


func _add_lamps(object_id: String, lamps: Array) -> void:
	var rows := _layer.base_rows_of(object_id)
	if rows.is_empty():
		return
	var holder := Node3D.new()
	holder.name = "Lamps_%s" % object_id.left(12)
	add_child(holder)
	_place(holder, rows[0])
	var pair: Array = []
	for index in 2:
		var lens := MeshInstance3D.new()
		lens.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		lens.visible = false
		holder.add_child(lens)
		pair.append(lens)
	lamps.append(pair)
	var mesh := await _meshes.mesh(String(rows[0][0]))
	if mesh == null or not is_instance_valid(holder):
		return
	var lenses := lenses_of(mesh)
	for index in lenses.size():
		var disc := SphereMesh.new()
		disc.radius = float(lenses[index][1])
		disc.height = 2.0 * disc.radius
		disc.radial_segments = 16
		disc.rings = 6
		disc.material = lens_material()
		(pair[index] as MeshInstance3D).mesh = disc
		(pair[index] as MeshInstance3D).position = lenses[index][0]
		(pair[index] as MeshInstance3D).scale = Vector3(0.15, 1.0, 1.0)


static func lens_material() -> StandardMaterial3D:
	var made := StandardMaterial3D.new()
	made.albedo_color = LENS_COLOUR
	made.emission_enabled = true
	made.emission = LENS_COLOUR
	made.emission_energy_multiplier = LENS_ENERGY
	return made


func _attach(node: MeshInstance3D, key: String) -> void:
	node.mesh = _meshes.cached(key)
	if node.mesh == null:
		var fetched := await _meshes.mesh(key)
		if is_instance_valid(node):
			node.mesh = fetched


## Places `node` at an instance's base-relative row (`[mesh key, 12 floats]`).
static func _place(node: Node3D, pair: Array) -> void:
	var row: PackedFloat64Array = pair[1]
	node.basis = Basis(Vector3(row[0], row[4], row[8]), Vector3(row[1], row[5], row[9]), Vector3(row[2], row[6], row[10]))
	Origin.place(node, PackedFloat64Array([row[3], row[7], row[11]]))


## Turns the arms and lights the lamps for the run's time now.
func _pose() -> void:
	if _crossings.is_empty():
		return
	var controller := _bound()
	if controller == null:
		return
	visible = _layer.is_visible_in_tree() and _layer.shows(String(_crossings[0]["kind"]))
	var t := controller.time()
	var lamp := lamp_at(t)
	for crossing: Dictionary in _crossings:
		var state := state_of(crossing["windows"], crossing["times"], t)
		for arm: Dictionary in crossing["arms"]:
			var raised := (1.0 - float(state["closed"])) * float(arm["open"])
			(arm["node"] as Node3D).basis = (arm["basis"] as Basis) * Basis(Vector3.RIGHT, raised - float(arm["baked"]))
		for pair: Array in crossing["lamps"]:
			for index in 2:
				(pair[index] as Node3D).visible = bool(state["lights"]) and index == lamp
