class_name RadialMenuWiring
extends Node
## The composition root's part of the radial menu (T-274): it finds what the pointer is on, selects it, and opens the ring there. It also
## gives the menu every feature's provider, and the tools in progress that keep the right click for themselves.
##
## The menu goes on a canvas layer of its own, added after every editor, so it reads the pointer and the keys first while it is open.

const MENU_LAYER := 40
## A track this near in plan gives a place on the ground its station and offset.
const NEAR_TRACK_M := 60.0
## A design this near the first imported track found under the pointer is taken instead of it: it was made from that track.
const SAME_PLACE_M := 1.5
## A corridor's surface hides the track above it only when it is this much nearer to the eye.
const TRACK_LEAD_M := 4.0
const STAND_HEIGHT_M := 1.7
const STAND_DISTANCE_M := 20.0
const FRAME_M := {
	RadialContext.OBJECT: 25.0, RadialContext.CONTEXT: 60.0, RadialContext.STRUCTURE: 80.0, RadialContext.JUNCTION: 80.0,
	RadialContext.TRACK: 80.0, RadialContext.CORRIDOR: 80.0, RadialContext.GROUND: 120.0,
}

var _main: Node
var _shell: UiShell
var _world: SubViewport
var _menu := RadialMenu.new()
var _input_node := RadialInput.new()
var _layer := CanvasLayer.new()


## Builds the menu over `shell`'s 3D view. `main` is the scene, whose editors register their items here.
func setup(main: Node, world: SubViewport, shell: UiShell) -> void:
	name = "RadialMenuWiring"
	_main = main
	_world = world
	_shell = shell
	_layer.name = "RadialMenuLayer"
	_layer.layer = MENU_LAYER
	add_child(_layer)
	_layer.add_child(_menu)
	_apply_theme()
	shell.preset_changed.connect(func(_id: StringName) -> void: _apply_theme())
	world.add_child(_input_node)
	_input_node.clicked.connect(open_at.bind(false))
	_input_node.held.connect(open_at.bind(true))
	EventBus.project_changed.connect(func(_info: Variant = null) -> void: _menu.close())
	_register()


func menu() -> RadialMenu:
	return _menu


func input() -> RadialInput:
	return _input_node


func _register() -> void:
	ShellRadialItems.register(_menu, _shell, frame, stand)
	AlignmentRadialItems.register(_menu, _main.alignment_editor(), _shell)
	CorridorRadialItems.register(_menu, _main.corridor_editor())
	LibraryRadialItems.register(_menu, _main.library_editor(), _shell)
	SystemsRadialItems.register(_menu, _main.systems_editor())
	StructureRadialItems.register(_menu, _main.structure_editor())
	JunctionRadialItems.register(_menu, _main.junction_editor(), _shell)
	MeasureRadialItems.register(_menu, _main.measure_editor())
	ReviewRadialItems.register(_menu, _main.review_editor())
	OutputRadialItems.register(_menu, _main.output_mode())
	_menu.add_guard(is_tool_in_progress)


## Whether a tool takes the pointer now: drawing, dragging, placing, picking or measuring, a camera path, or VR.
func is_tool_in_progress() -> bool:
	var alignment: AlignmentEditor = _main.alignment_editor()
	var library: LibraryEditor = _main.library_editor()
	var structures: StructureEditor = _main.structure_editor()
	return alignment.draw_tool().is_active() or alignment.tool().is_active() \
		or alignment.line_design_tool().is_active() or alignment.drawing_move_tool().is_active() \
		or _main.drainage_editor().tool().is_active() or _main.cable_editor().tool().is_active() or _main.label_editor().is_active() \
		or library.active_tool() != &"" or library.gizmo().is_dragging() \
		or structures.tool().is_active() and not structures.tool().is_editing() \
		or _main.junction_editor().active_tool() != &"" or _main.measure_editor().is_active() \
		or _main.systems_editor().pick_stage() != SystemsEditor.Pick.NONE \
		or _main.path_camera() != null or _main.xr_session() != null and _main.xr_session().is_in_vr()


func _apply_theme() -> void:
	_menu.theme = _shell.preset().theme


# --- opening ----------------------------------------------------------------------------------------------------------

## Opens the ring on what lies under `screen` (the view's pixels). What can be selected there is.
func open_at(screen: Vector2, held := false) -> bool:
	if _menu.is_guarded() or not _view_shown():
		return false
	var context := context_at(screen)
	_select(context)
	return _open(context, screen, held, false)


## Opens the ring on the selection, with the keyboard's focus on its first item (the Menu key, Shift+F10): at its place in the view, or in
## the middle of the view when it lies outside.
func open_for_selection() -> bool:
	if _menu.is_guarded() or not _view_shown():
		return false
	var context := selection_context()
	var middle := Vector2(_world.size) * 0.5
	var screen := middle
	var camera: Camera3D = _main.view_camera()
	if context != null and context.has_position() and camera != null:
		var at := Origin.local_of(context.position)
		if not camera.is_position_behind(at) and Rect2(Vector2.ZERO, Vector2(_world.size)).has_point(camera.unproject_position(at)):
			screen = camera.unproject_position(at)
	if context == null:
		context = context_at(middle)
	return _open(context, screen, false, true)


func _open(context: RadialContext, screen: Vector2, held: bool, from_keys: bool) -> bool:
	var rect := _shell.view_rect()
	var stretch := rect.size / Vector2(maxi(_world.size.x, 1), maxi(_world.size.y, 1))
	return _menu.open_at(rect.position + screen * stretch, rect, context, held, from_keys)


func _view_shown() -> bool:
	return _shell.view_container().is_visible_in_tree()


func _input(event: InputEvent) -> void:
	var key := event as InputEventKey
	if key == null or not key.pressed or key.echo or _menu.is_open():
		return
	if key.keycode != KEY_MENU and not (key.keycode == KEY_F10 and key.shift_pressed):
		return
	var region := _shell.focus_regions().current()
	if not _shell.shortcuts_allowed() or region != &"" and region != UiShell.REGION_VIEW:
		return
	if open_for_selection():
		get_viewport().set_input_as_handled()


## Selects what was hit, as a click does. The ground leaves the selection as it is.
func _select(context: RadialContext) -> void:
	match context.kind:
		RadialContext.OBJECT:
			Session.selection().select(SelectionState.KIND_OBJECT, context.id)
		RadialContext.STRUCTURE:
			Session.selection().select(SelectionState.KIND_STRUCTURE, context.id)
		RadialContext.JUNCTION:
			Session.selection().select(SelectionState.KIND_JUNCTION, context.id)
		RadialContext.TRACK, RadialContext.CORRIDOR:
			Session.selection().select(SelectionState.KIND_ALIGNMENT, context.track_id)
		RadialContext.CONTEXT:
			Session.select_context_object(context.record)
	context.selection_kind = Session.selection().kind()
	context.selection_id = Session.selection().id()


# --- what lies under the pointer ----------------------------------------------------------------------------------------

## What the ray through `screen` meets first: a track, its corridor, an object, a structure, a junction, a context object, the ground, or
## nothing. The terrain hides what lies behind it.
func context_at(screen: Vector2) -> RadialContext:
	var out := RadialContext.new()
	out.view = RadialContext.VIEW_PLAN if _main.camera_manager().mode() == CameraManager.Mode.PLAN else RadialContext.VIEW_3D
	var camera: Camera3D = _main.view_camera()
	if camera == null:
		out.title = TranslationServer.translate("Nothing here")
		return out
	var from := camera.project_ray_origin(screen)
	var direction := camera.project_ray_normal(screen)
	var hits: Array[Dictionary] = []
	var loose := _object_hit(from, direction, hits)
	_track_hit(from, direction, camera, hits)
	_entity_hits(from, direction, hits)
	var ground_t := _ground_t(from, direction, camera, screen)
	var best := _first_hit(hits, from, direction)
	if not loose.is_empty() and (best.is_empty() or best["kind"] == RadialContext.CONTEXT) and _is_seen(float(loose["t"]), from, direction):
		best = loose
	if best.is_empty() and is_finite(ground_t):
		best = {"kind": RadialContext.GROUND, "t": ground_t}
	if best.is_empty():
		out.title = TranslationServer.translate("Nothing here")
		return out
	out.kind = best["kind"]
	out.position = best.get("position", PackedFloat64Array())
	if out.position.is_empty():
		out.position = Origin.offset64(Origin.render_to_base(from), direction, float(best["t"]))
	_describe(out, best)
	return out


## The nearest hit the terrain does not hide. A track wins over its corridor's surface at the same place, and over anything a little
## nearer that belongs to its own bed.
func _first_hit(hits: Array[Dictionary], from: Vector3, direction: Vector3) -> Dictionary:
	var best := {}
	var track := {}
	for hit in hits:
		if not _is_seen(float(hit["t"]), from, direction):
			continue
		if hit["kind"] == RadialContext.TRACK:
			track = hit
		if best.is_empty() or float(hit["t"]) < float(best["t"]):
			best = hit
	if not track.is_empty() and best["kind"] == RadialContext.CORRIDOR and float(track["t"]) - float(best["t"]) < TRACK_LEAD_M:
		return track
	return best


func _is_seen(t: float, from: Vector3, direction: Vector3) -> bool:
	var occluder: Callable = _main.context_field().occluder()
	if not occluder.is_valid():
		return true
	return not TerrainOcclusion.behind(t, float(occluder.call(from, direction, t + TerrainOcclusion.BEHIND_SLACK_M)))


## The placed object under the ray goes to `hits` when a triangle of it is met. When only its bounds are, which a mast's bracket makes wide,
## it is returned, for the caller to take when nothing else is there.
func _object_hit(from: Vector3, direction: Vector3, hits: Array[Dictionary]) -> Dictionary:
	var layer: ObjectLayer = _main.library_editor().layer()
	var swept: SweptMeshes = _main.systems_editor().swept()
	for id: Variant in swept.object_ids():
		var t := RadialPick.node_hit_t(swept.node_of(String(id)), from, direction)
		if is_finite(t):
			hits.append({"kind": RadialContext.OBJECT, "id": String(id), "t": t})
	var picked := layer.pick_ray(from, direction)
	if picked.is_empty():
		return {}
	var hit := {"kind": RadialContext.OBJECT, "id": String(picked["id"]), "t": from.distance_to(picked["point"])}
	if layer.is_hit_exactly(hit["id"], from, direction):
		hits.append(hit)
		return {}
	return hit


func _entity_hits(from: Vector3, direction: Vector3, hits: Array[Dictionary]) -> void:
	var context: Dictionary = _main.context_field().pick_ray(from, direction)
	if not context.is_empty():
		hits.append({"kind": RadialContext.CONTEXT, "id": String((context["info"] as Dictionary).get("id", "")), "t": float(context["t"]),
			"record": context["info"]})
	var structure: Dictionary = _main.structure_editor().meshes().pick_ray(from, direction)
	if not structure.is_empty():
		hits.append({"kind": RadialContext.STRUCTURE, "id": String(structure["id"]), "t": float(structure["t"])})
	var junctions: JunctionLayer = _main.junction_editor().layer()
	for record: Dictionary in junctions.junctions():
		var id := String(record.get("id", ""))
		var t := RadialPick.node_hit_t(junctions.mesh_node(id), from, direction)
		if is_finite(t):
			hits.append({"kind": RadialContext.JUNCTION, "id": id, "t": t, "record": record})
	var editor: CorridorEditor = _main.corridor_editor()
	var surface := editor.surfaces().pick_ray(from, direction)
	if not surface.is_empty():
		var place := editor.place_of(surface)
		hits.append({"kind": RadialContext.CORRIDOR, "id": String(place["design_id"]), "t": float(surface["t"]), "record": place,
			"station": float(place["station"]), "offset": float(place["offset"])})


## The track under the ray: of tracks at the same place, the one edited, then the one selected, then a design before an import.
func _track_hit(from: Vector3, direction: Vector3, camera: Camera3D, hits: Array[Dictionary]) -> void:
	var from64 := Origin.render_to_base(from)
	var per_px := func(t: float) -> float: return metres_per_pixel(camera, t)
	var best := {}
	for entry: Dictionary in Session.alignments():
		var id := String(entry.get("alignment_id", ""))
		if not Session.layers().is_visible(layer_of_mode(String(entry.get("mode", "")))):
			continue
		var hit := RadialPick.on_track(_table_of(id), from64, direction, per_px)
		if hit.is_empty():
			continue
		hit.merge({"kind": RadialContext.TRACK, "id": id, "rank": _rank(entry)})
		if best.is_empty() or _is_better_track(hit, best):
			best = hit
	if not best.is_empty():
		hits.append(best)


static func _is_better_track(hit: Dictionary, than: Dictionary) -> bool:
	var gap := Origin.vector_of(Origin.diff64(hit["position"], than["position"])).length()
	if gap <= SAME_PLACE_M and int(hit["rank"]) != int(than["rank"]):
		return int(hit["rank"]) > int(than["rank"])
	return absf(float(hit["offset"])) < absf(float(than["offset"])) if gap <= SAME_PLACE_M else float(hit["t"]) < float(than["t"])


func _rank(entry: Dictionary) -> int:
	var id := String(entry.get("alignment_id", ""))
	var editor: AlignmentEditor = _main.alignment_editor()
	if editor.is_active() and editor.design_id() == id:
		return 3
	if Session.selection().kind() == SelectionState.KIND_ALIGNMENT and Session.selection().id() == id and bool(entry.get("design", false)):
		return 2
	return 1 if bool(entry.get("design", false)) else 0


func _table_of(id: String) -> AlignmentTable:
	return _main.drawn_table(id)


static func layer_of_mode(mode: String) -> String:
	return RoadStrips.LAYER_ID if mode == "trolleybus" or mode == "road_service" else TrackCorridor.LAYER_ID


## The metres a pixel of `camera`'s view covers at the distance `t`.
static func metres_per_pixel(camera: Camera3D, t: float) -> float:
	var height_px := maxf(float(camera.get_viewport().get_visible_rect().size.y), 1.0)
	if camera.projection == Camera3D.PROJECTION_ORTHOGONAL:
		return camera.size / height_px
	return 2.0 * maxf(t, 0.0) * tan(deg_to_rad(camera.fov) * 0.5) / height_px


## The distance to the terrain shown under the ray, or to the level of the view's focus where there is none; INF when the ray meets neither.
func _ground_t(from: Vector3, direction: Vector3, camera: Camera3D, screen: Vector2) -> float:
	var best := INF
	if Session.layers().is_visible(TerrainField.LAYER_ID):
		for tile: TerrainTile in _main._shown_terrain_tiles():
			best = minf(best, TerrainOcclusion.tile_hit_t(tile, from, direction, best))
	if is_finite(best):
		return best
	var level: PackedFloat64Array = _main.camera_manager().focus_point64()
	var hit: Variant = PointerRay.plane_hit(camera, screen, Origin.local_y(level[1]))
	return from.distance_to(hit) if hit is Vector3 else INF


# --- the hub's words and the station ------------------------------------------------------------------------------------

func _describe(out: RadialContext, hit: Dictionary) -> void:
	out.id = String(hit.get("id", ""))
	out.record = hit.get("record", {})
	match out.kind:
		RadialContext.TRACK, RadialContext.CORRIDOR:
			_set_track(out, out.id, float(hit["station"]), float(hit["offset"]))
			out.title = out.track_name
			out.layer_id = layer_of_mode(out.track_mode) if out.kind == RadialContext.TRACK else CorridorSurfaces.LAYER_ID
			out.detail = place_text(out.station, out.offset)
			return
		RadialContext.OBJECT:
			var object: Dictionary = _main.library_editor().layer().object(out.id)
			out.record = object
			out.title = _main.library_editor().title_of_object(object)
			if out.title.is_empty():
				out.title = TranslationServer.translate("Object")
			var by_kind := "%s.%s" % [ObjectLayer.LAYER_ID, _main.library_editor().kind_of(String(object.get("ref", "")))]
			out.layer_id = by_kind if not ShellRadialItems.layer_entry(by_kind).is_empty() else ObjectLayer.LAYER_ID
		RadialContext.STRUCTURE:
			for row: Dictionary in _main.structure_editor().rows():
				if String(row.get("id", "")) == out.id:
					out.record = row
			out.title = String(out.record.get("name", ""))
			if out.title.is_empty():
				out.title = StructureInspectorSection.kind_text(String(out.record.get("kind", "")))
			out.layer_id = StructureMeshes.LAYER_ID
		RadialContext.JUNCTION:
			out.title = String(out.record.get("name", ""))
			if out.title.is_empty():
				out.title = TranslationServer.translate("Junction")
			out.layer_id = JunctionLayer.LAYER_ID
		RadialContext.CONTEXT:
			out.title = context_title(out.record)
			out.layer_id = String(out.record.get("kind", ""))
		_:
			out.title = TranslationServer.translate("Ground")
			out.layer_id = TerrainField.LAYER_ID
	_find_track(out)
	if out.has_station():
		out.detail = Fmt.station(out.station)


static func context_title(info: Dictionary) -> String:
	var own := String(info.get("name", "")) if info.get("name") is String else ""
	if not own.is_empty():
		return own
	match String(info.get("kind", "")):
		"buildings":
			return TranslationServer.translate("Building")
		"vegetation":
			return TranslationServer.translate("Vegetation")
		"water":
			return TranslationServer.translate("Water")
	return TranslationServer.translate("Model")


## A place on a track in words: "km 12.345", and under it how far from the axis when the pointer was not on it.
static func place_text(station: float, offset: float) -> String:
	var text := Fmt.station(station)
	if absf(offset) < 1.0:
		return text
	var beside := TranslationServer.translate("%s left") if offset > 0.0 else TranslationServer.translate("%s right")
	return "%s\n%s" % [text, beside % Fmt.length_m(absf(offset), 1)]


func _set_track(out: RadialContext, id: String, station: float, offset: float) -> void:
	for entry: Dictionary in Session.alignments():
		if String(entry.get("alignment_id", "")) == id:
			out.track_id = id
			out.track_name = String(entry.get("name", ""))
			out.track_mode = String(entry.get("mode", ""))
			out.is_design = bool(entry.get("design", false))
			out.station = station
			out.offset = offset


## The nearest track within [constant NEAR_TRACK_M] of the hit, a design before an import at the same place.
func _find_track(out: RadialContext) -> void:
	if not out.has_position():
		return
	var best := {}
	var own := String(out.record.get("alignment_id", ""))
	for entry: Dictionary in Session.alignments():
		var id := String(entry.get("alignment_id", ""))
		if not own.is_empty() and id != own:
			continue
		var found := RadialPick.beside_track(_table_of(id), out.position)
		if found.is_empty() or absf(float(found["offset"])) > NEAR_TRACK_M:
			continue
		found.merge({"id": id, "rank": _rank(entry)})
		var closer := best.is_empty() or absf(float(found["offset"])) < absf(float(best["offset"])) - SAME_PLACE_M
		var same := not best.is_empty() and absf(absf(float(found["offset"])) - absf(float(best["offset"]))) <= SAME_PLACE_M
		if closer or same and int(found["rank"]) > int(best["rank"]):
			best = found
	if not best.is_empty():
		_set_track(out, String(best["id"]), float(best["station"]), float(best["offset"]))


## The context of what is selected, or null when nothing the menu knows is, or its place is not known.
func selection_context() -> RadialContext:
	var selection := Session.selection()
	var out := RadialContext.new()
	out.view = RadialContext.VIEW_PLAN if _main.camera_manager().mode() == CameraManager.Mode.PLAN else RadialContext.VIEW_3D
	out.selection_kind = selection.kind()
	out.selection_id = selection.id()
	var focus: PackedFloat64Array = _main.camera_manager().focus_point64()
	match selection.kind():
		SelectionState.KIND_OBJECT:
			var centre: Variant = _main.library_editor().layer().centre_of(selection.id())
			if not centre is PackedFloat64Array:
				return null
			out.kind = RadialContext.OBJECT
			out.position = centre
			_describe(out, {"id": selection.id()})
			return out
		SelectionState.KIND_ALIGNMENT:
			var table := _table_of(selection.id())
			var beside := RadialPick.beside_track(table, focus)
			if beside.is_empty():
				return null
			out.kind = RadialContext.TRACK
			out.position = table.position64_at(float(beside["station"]))
			_describe(out, {"id": selection.id(), "station": beside["station"], "offset": 0.0})
			return out
		SelectionState.KIND_JUNCTION:
			var anchor: Variant = _main.junction_editor().layer().anchor_of(selection.id())
			if not anchor is PackedFloat64Array:
				return null
			out.kind = RadialContext.JUNCTION
			out.position = anchor
			_describe(out, {"id": selection.id(), "record": _main.junction_editor().layer().junction(selection.id())})
			return out
		SelectionState.KIND_STRUCTURE:
			for row: Dictionary in _main.structure_editor().rows():
				if String(row.get("id", "")) != selection.id():
					continue
				var on := _table_of(String(row.get("alignment_id", "")))
				if on == null:
					return null
				out.kind = RadialContext.STRUCTURE
				out.position = on.position64_at((float(row.get("s_from", 0.0)) + float(row.get("s_to", 0.0))) * 0.5)
				_describe(out, {"id": selection.id(), "record": row})
				return out
	return null


# --- the camera ---------------------------------------------------------------------------------------------------------

## Frames the hit in the view shown.
func frame(context: RadialContext) -> void:
	if not context.has_position():
		return
	var size := float(FRAME_M.get(context.kind, 120.0))
	if context.view == RadialContext.VIEW_PLAN and _main.plan_view() != null:
		_main.plan_view().frame_point(context.position, size)
		return
	var orbit := _orbit()
	if orbit != null:
		orbit.set_view(orbit.yaw(), orbit.pitch(), size)
	_shell.frame_point(context.position)


## Stands the 3D view on the hit at eye height, looking the way the view looked.
func stand(context: RadialContext) -> void:
	var orbit := _orbit()
	if orbit == null or not context.has_position():
		return
	var yaw := orbit.yaw()
	if _main.camera_manager().mode() != CameraManager.Mode.ORBIT:
		_main.camera_manager().set_mode(CameraManager.Mode.ORBIT)
	orbit.set_view(yaw, OrbitCamera.MIN_ELEVATION, STAND_DISTANCE_M)
	orbit.look_from(Origin.offset64(context.position, Vector3.UP, STAND_HEIGHT_M), Vector3(-sin(yaw), 0.0, -cos(yaw)))


func _orbit() -> OrbitCamera:
	return _main.camera_manager().camera_for(CameraManager.Mode.ORBIT).get_parent() as OrbitCamera
