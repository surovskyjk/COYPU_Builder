class_name XrTableSides
extends MeshInstance3D
## The closed sides of the model on VR's table (T-340): a wall along the cut from the drawn ground and earthworks down to under the lowest
## of them, and the stone of the track's bed above it, so that the model looks like a solid block. It stands in the room, on the cut itself.
##
## The heights are read ([XrTableGround]) and the wall is built on a worker thread, one at a time, always for the newest state of the model
## when the last one is done; the main thread only hands over what the ground is made of and takes the finished arrays. While the model
## moves, the wall is a frame or two behind the ground it follows.

const SHADER := preload("res://addons/coypu_xr/modes/table_sides.gdshader")
## The wall's points along the cut stand this far apart in the room.
const STEP_M := 0.006
const POINTS_MOST := 1200
## The wall goes this far below its lowest ground, and below the table's top.
const UNDER_M := 0.03
## The track chunk's surface that is the bed, and how deep it is drawn, in the world, where there is no ground under it.
const BED := "ballast"
const BED_M := 0.8

var _terrain := Callable()
var _earthworks := Callable()
var _track := Callable()
var _task := -1
var _job := {}
var _wanted := {}
var _last_key := []
var _ground: XrTableGround  # of the wall that shows
var _cells := {}
var _since_sources := INF
var _bottom := NAN
var _tiles: Array = []
var _meshes: Array = []


func _init() -> void:
	name = "Sides"
	top_level = true
	visible = false
	cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	mesh = ArrayMesh.new()
	var material := ShaderMaterial.new()
	material.shader = SHADER
	material_override = material


func _notification(what: int) -> void:
	if what == NOTIFICATION_PREDELETE:
		_finish()


## Where the ground comes from: `terrain` gives the shown [TerrainTile]s, `earthworks` `[{"node", "entity_id"}, ...]` as the pointing
## collision's sources do, and `track` the drawn tracks' chunks in the same way.
func set_sources(terrain: Callable, earthworks: Callable, track: Callable) -> void:
	_terrain = terrain
	_earthworks = earthworks
	_track = track


## The corners of the cut in the table's own frame, in metres of the room: the table's rectangle, the circle, or what both leave.
static func outline(half: Vector2, radius_m: float) -> PackedVector2Array:
	var out := PackedVector2Array()
	if radius_m >= half.length():
		var corners: Array[Vector2] = [Vector2(-half.x, half.y), Vector2(half.x, half.y), Vector2(half.x, -half.y), Vector2(-half.x, -half.y)]
		for index in 4:
			var from := corners[index]
			var to := corners[(index + 1) % 4]
			var steps := maxi(1, ceili(from.distance_to(to) / STEP_M))
			for step in steps:
				out.append(from.lerp(to, float(step) / steps))
		return out
	var count := clampi(ceili(TAU * radius_m / STEP_M), 24, POINTS_MOST)
	for index in count:
		var way := Vector2.from_angle(PI / 2.0 - TAU * index / count)
		var far := radius_m
		if absf(way.x) > 1.0e-9:
			far = minf(far, half.x / absf(way.x))
		if absf(way.y) > 1.0e-9:
			far = minf(far, half.y / absf(way.y))
		out.append(way * far)
	return out


## One frame: the wall of `gesture`'s model, cut to `half` and `radius_m` on a table turned by `table_basis`.
func follow(gesture: TableGesture, table_basis: Basis, half: Vector2, radius_m: float, delta: float) -> void:
	_take()
	_since_sources += delta
	if _since_sources >= 0.25:
		_since_sources = 0.0
		_read_sources(gesture.focus, minf(half.length(), radius_m) * gesture.denominator)
	_wanted = {
		"focus": gesture.focus, "top": gesture.table_top, "yaw": gesture.yaw, "denominator": gesture.denominator, "basis": table_basis,
		"half": half, "radius": radius_m,
	}
	var key := [_wanted, _tiles.map(func(tile: Array) -> int: return tile[3]), _meshes.map(func(one: Array) -> int: return one[1])]
	if _task >= 0 or key == _last_key:
		return
	_last_key = key
	_job = _wanted.duplicate()
	var ground := XrTableGround.new()
	for tile: Array in _tiles:
		ground.add_tile(tile[0], tile[1], tile[2])
	for one: Array in _meshes:
		ground.add_mesh(one[0], one[1], one[2], one[3])
	ground.use_cells(_cells)
	_job["ground"] = ground
	_task = WorkerThreadPool.add_task(build.bind(_job), true, "table sides")


## The ground's height (base-relative) under the base-relative plan point, as the wall that shows knows it, or NAN.
func height_at(x: float, z: float) -> float:
	if _ground == null:
		return NAN
	var heights := _ground.heights_at(x, z)
	return heights.x if is_nan(heights.y) else maxf(heights.y, heights.x) if not is_nan(heights.x) else heights.y


## The room height of the wall's foot, on which the model stands, or NAN without a wall.
func bottom() -> float:
	return _bottom if visible else NAN


## Whether the wall belongs to the newest state of the model.
func settled() -> bool:
	_take()
	return _task < 0


func hide_sides() -> void:
	_finish()
	visible = false
	_last_key = []
	_ground = null
	_cells = {}
	_since_sources = INF


## Notes what lies within `reach_m` of the base-relative `focus` in plan.
func _read_sources(focus: PackedFloat64Array, reach_m: float) -> void:
	_tiles = []
	_meshes = []
	if _terrain.is_valid():
		for tile: TerrainTile in _terrain.call():
			var at := tile.anchor()
			var across := Vector2(absf(at[0] + tile.edge_m * 0.5 - focus[0]), absf(at[2] - tile.edge_m * 0.5 - focus[2]))
			if tile.is_visible_in_tree() and maxf(across.x, across.y) <= reach_m + tile.edge_m * 0.5:
				_tiles.append([at, tile.edge_m, tile.heights, tile.get_instance_id()])
	_read_meshes(focus, reach_m, _earthworks, func(part: Node) -> bool: return part is MeshInstance3D, false)
	_read_meshes(focus, reach_m, _track, func(part: Node) -> bool: return part.get_parent() is TrackChunk and (part.get_parent() as TrackChunk).surface() == BED, true)


## Notes the shown meshes of `source` that `wanted` takes.
func _read_meshes(focus: PackedFloat64Array, reach_m: float, source: Callable, wanted: Callable, bed: bool) -> void:
	if not source.is_valid():
		return
	for entry: Dictionary in source.call():
		var chunk: Variant = entry.get("node")
		if not is_instance_valid(chunk) or not (chunk as Node3D).is_visible_in_tree():
			continue
		var parts := (chunk as Node3D).find_children("*", "MeshInstance3D", true, false)
		if chunk is MeshInstance3D:
			parts.append(chunk)
		for part: MeshInstance3D in parts:
			if wanted.call(part) and part.is_visible_in_tree() and not MeshFaces.kept(part.mesh).is_empty():
				var origin := Origin.render_to_base(XrPointingCollision.world_local(part).origin)
				var box := part.mesh.get_aabb()
				var across := Vector2(origin[0] + box.get_center().x - focus[0], origin[2] + box.get_center().z - focus[2])
				if across.length() > reach_m + box.size.length() * 0.5:
					continue
				_meshes.append([origin, part.mesh.get_instance_id(), MeshFaces.kept(part.mesh), bed])


## Worker: reads the ground along the cut and builds the wall's arrays into `job`.
static func build(job: Dictionary) -> void:
	var gesture := TableGesture.new(job["focus"], job["top"], job["yaw"], job["denominator"])
	gesture.denominator = job["denominator"]
	var ground: XrTableGround = job["ground"]
	var table_basis: Basis = job["basis"]
	var top := Vector3(gesture.table_top[0], gesture.table_top[1], gesture.table_top[2])
	var line := outline(job["half"], job["radius"])
	var ground_line := PackedFloat32Array()
	var bed_line := PackedFloat32Array()
	var places := PackedVector3Array()
	var lowest := top.y
	for at in line:
		var room := top + table_basis * Vector3(at.x, 0.0, at.y)
		var world := gesture.room_to_world64(PackedFloat64Array([room.x, room.y, room.z]))
		var heights := ground.heights_at(world[0], world[2])
		var low := top.y + float((heights.x - gesture.focus[1]) / gesture.denominator)
		var bed := top.y + float((heights.y - gesture.focus[1]) / gesture.denominator)
		if is_nan(low) and not is_nan(bed):
			low = bed - BED_M / gesture.denominator
		if not is_nan(low):
			lowest = minf(lowest, low)
		places.append(room)
		ground_line.append(low)
		bed_line.append(bed)
	var bottom := PackedFloat32Array()
	bottom.resize(places.size())
	bottom.fill(lowest - UNDER_M)
	var wall := Strip.new()
	wall.add(places, ground_line, bottom, 0.0)
	wall.add(places, bed_line, ground_line, 1.0)
	job["arrays"] = wall.arrays()
	job["bottom"] = lowest - UNDER_M


## Walls under a closed line in plan; a wall is open where one of its heights is missing or it has none.
class Strip:
	var _vertices := PackedVector3Array()
	var _normals := PackedVector3Array()
	var _uvs := PackedVector2Array()
	var _kinds := PackedVector2Array()
	var _indices := PackedInt32Array()

	## The wall over `places` from the heights `high` down to `low`; `kind` is 0 for earth and 1 for the bed's stone.
	func add(places: PackedVector3Array, high: PackedFloat32Array, low: PackedFloat32Array, kind: float) -> void:
		var along := 0.0
		for index in places.size():
			var next := (index + 1) % places.size()
			var a := places[index]
			var b := places[next]
			var span := Vector2(b.x - a.x, b.z - a.z).length()
			var tall := high[index] - low[index]
			var tall_next := high[next] - low[next]
			if span > 0.0 and not is_nan(tall) and not is_nan(tall_next) and maxf(tall, tall_next) > 0.0:
				var out := Vector3(a.z - b.z, 0.0, b.x - a.x) / span
				var first := _vertices.size()
				for corner: Array in [[a, high[index], low[index], along], [b, high[next], low[next], along + span]]:
					var at: Vector3 = corner[0]
					var foot := minf(corner[1], corner[2])
					_vertices.append_array([Vector3(at.x, corner[1], at.z), Vector3(at.x, foot, at.z)])
					_uvs.append_array([Vector2(corner[3], 0.0), Vector2(corner[3], corner[1] - foot)])
					_normals.append_array([out, out])
					_kinds.append_array([Vector2(kind, 0.0), Vector2(kind, 0.0)])
				_indices.append_array([first, first + 2, first + 1, first + 1, first + 2, first + 3])
			along += span

	func arrays() -> Array:
		if _vertices.is_empty():
			return []
		var out := []
		out.resize(Mesh.ARRAY_MAX)
		out[Mesh.ARRAY_VERTEX] = _vertices
		out[Mesh.ARRAY_NORMAL] = _normals
		out[Mesh.ARRAY_TEX_UV] = _uvs
		out[Mesh.ARRAY_TEX_UV2] = _kinds
		out[Mesh.ARRAY_INDEX] = _indices
		return out


## Takes a finished wall.
func _take() -> void:
	if _task < 0 or not WorkerThreadPool.is_task_completed(_task):
		return
	WorkerThreadPool.wait_for_task_completion(_task)
	_task = -1
	var arrays: Array = _job.get("arrays", [])
	_ground = _job["ground"]
	_cells = _ground.cells()
	var wall := mesh as ArrayMesh
	wall.clear_surfaces()
	if not arrays.is_empty():
		wall.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arrays)
	visible = not arrays.is_empty()
	_bottom = _job["bottom"]
	transform = Transform3D.IDENTITY


func _finish() -> void:
	if _task >= 0:
		WorkerThreadPool.wait_for_task_completion(_task)
		_task = -1
