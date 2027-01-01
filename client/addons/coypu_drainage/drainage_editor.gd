class_name DrainageEditor
extends Node
## The drainage in the app (T-330, contract 8, ADR 0033): the Drainage group on the Model tab, the Draw… tool with its card, the table,
## the meshes in the 3D view, and the section in the Inspector with its live ghost. `main.gd` adds it after the cable editor.
##
## `drainage.list` and `drainage.scene` are read again after every `document.changed`: a design the nodes follow, a corridor with a ditch
## or an undo changes them as a drainage command does. The Drainage layer exists while the project has drainage or the tool runs; what
## lies in the ground is drawn while the layer is on, and always in X-ray.

## The newest `drainage.list` was read.
signal listed_changed()
signal _refresh_ended()

## How far beside the pointer an element is still met, in pixels, the nearest first.
const PICK_RINGS_PX: Array[float] = [0.0, 3.0, 6.0]
## How far beside the pointer a node or a ditch's end takes the point, in pixels.
const SNAP_PX := 14.0
const DRAW_CARD := &"drainage_draw"
const TABLE_CARD := &"drainage_table"
const CARD_ORDER := 5
const DRAW_CARD_SIZE := Vector2(330.0, 420.0)
const TABLE_CARD_SIZE := Vector2(600.0, 540.0)
const TABLE_DOCKED_W := 560.0
const DRAW_DOCKED_W := 330.0

var _main: Node
var _world: SubViewport
var _shell: UiShell
var _request := Callable()
var _group := DrainageGroup.new()
var _meshes := DrainageMeshes.new()
var _tool := DrainageDrawTool.new()
var _table := DrainageTable.new()
var _table_dock: DockPanel
var _draw_dock: DockPanel
var _world_input: Node
var _section: DrainageInspectorSection
var _section_loop: PlacementPreviewLoop
var _listed := {}
var _culverts: Array = []
var _refreshing := false
var _refresh_again := false
var _refreshes := 0
var _table_shown := false
var _inserting := false
var _drawing := false  # the Draw… tool starts or runs, so the ends of the corridors' ditches are asked for
var _hovered_link := {}  # the link under the pointer while the tool runs: `{id, at}`
var _pointed := Vector2.INF  # where the pointer was read last, in pixels of the view
var _pick_y := 0.0
var _pick_y_held := false
var _designs_override: Variant = null
var _kind := CableForm.option()
var _part := CableForm.option()
var _culvert := CableForm.option()
var _node := CableForm.option()
var _node_part := CableForm.option()
var _last := CableForm.option()
var _last_part := CableForm.option()
var _depth := CableForm.number(1.5, -100.0, 100.0)
var _rows := {}  # a card's control -> its row, hidden where it does not apply
var _progress := CableForm.note("")
var _finish := Button.new()
var _back := Button.new()


func _init() -> void:
	name = "DrainageEditor"


func _notification(what: int) -> void:
	if what != NOTIFICATION_PREDELETE:
		return
	for part: Variant in [_group, _meshes, _tool, _table]:
		if is_instance_valid(part) and (part as Node).get_parent() == null:
			(part as Node).free()


func setup(main: Node, world: SubViewport, shell: UiShell) -> void:
	_main = main
	_world = world
	_shell = shell
	_request = Callable(Backend, "request")
	_tool.setup(_request)
	_meshes.set_request(_request)
	_section_loop = PlacementPreviewLoop.new(_request, "drainage.preview", _on_section_previewed)
	_world.add_child(_meshes)
	_world.add_child(_tool)
	_world_input = _WorldInput.new(self)
	_world.add_child(_world_input)
	_build_cards()
	_group.chosen.connect(on_command)
	_table.chosen.connect(select_element)
	_tool.created.connect(_on_path_made)
	_tool.refused.connect(func(sentence: String) -> void: EventBus.status_message.emit(sentence))
	_tool.changed.connect(_show_progress)
	_tool.previewed.connect(_on_draft_previewed)
	_tool.ended.connect(_on_tool_ended)
	if _shell == null:
		_group.visible = false
		add_child(_group)
	else:
		_shell.ribbon().add_group(Ribbon.DRAINAGE_GROUP, _group)
		_shell.side_cards().add(DRAW_CARD, _draw_dock, SideCards.Column.LEFT,
			{"order": CARD_ORDER, "size": DRAW_CARD_SIZE, "docked_width": DRAW_DOCKED_W})
		_shell.side_cards().add(TABLE_CARD, _table_dock, SideCards.Column.LEFT,
			{"order": CARD_ORDER + 1, "size": TABLE_CARD_SIZE, "docked_width": TABLE_DOCKED_W})
		_shell.inspector_panel().rebuilt.connect(_on_inspector_rebuilt)
	Backend.document_changed.connect(func(_change: Dictionary) -> void: refresh())
	EventBus.project_changed.connect(_on_project_changed)
	EventBus.tool_started.connect(_on_tool_started)
	EventBus.selection_changed.connect(_on_selection_changed)
	Session.layers().layer_changed.connect(func(_layer_id: String) -> void: _show_underground())
	Session.view().changed.connect(_show_underground)


func _build_cards() -> void:
	var form := VBoxContainer.new()
	form.add_theme_constant_override(&"separation", 6)
	form.add_child(_progress)
	var actions := HBoxContainer.new()
	actions.alignment = BoxContainer.ALIGNMENT_END
	_back.text = tr("Remove last point")
	_back.pressed.connect(_tool.remove_last)
	_finish.text = tr("Finish")
	_finish.pressed.connect(func() -> void: finish_path())
	actions.add_child(_back)
	actions.add_child(_finish)
	form.add_child(actions)
	for row: Array in [
		[_kind, tr("Draw"), tr("Click its points in the direction of flow, from the upper end to the lower one.")],
		[_part, tr("Part"), ""],
		[_culvert, tr("Culvert"), tr("The culvert that carries the water under the track.")],
		[_depth, tr("Depth [m]"), tr("The inside bottom below the track's level, or below the ground away from a track. It counts for the points you click next.")],
		[_node, tr("Points"), tr("What stands at each point you click.")],
		[_node_part, tr("Part of the points"), ""],
		[_last, tr("Last point"), tr("Where the water ends. A point of the drainage that is there already stays as it is.")],
		[_last_part, tr("Part of the last point"), ""],
	]:
		var line := CableForm.caption(String(row[1]), row[0] as Control, String(row[2]))
		_rows[row[0]] = line
		form.add_child(line)
	_draw_dock = DockPanel.create(DRAW_CARD, tr("Draw drainage"), "")
	_table_dock = DockPanel.create(TABLE_CARD, tr("Drainage"), "")
	for dock: DockPanel in [_draw_dock, _table_dock]:
		dock.placeholder_label().visible = false
		dock.visible = false
		add_child(dock)
	_draw_dock.body().add_child(form)
	_table_dock.body().add_child(_table)
	_table_dock.bound_width()
	_draw_dock.bound_width()
	_kind.item_selected.connect(func(_index: int) -> void: _fill_card())
	for option: OptionButton in [_part, _culvert, _node_part, _last_part]:
		option.item_selected.connect(func(_index: int) -> void: _take_card())
	for option: OptionButton in [_node, _last]:
		option.item_selected.connect(func(_index: int) -> void: _fill_node_parts())
	_depth.value_edited.connect(func(_value: float) -> void: _take_card())


## Test seam: the Callable `(method, params) -> IpcEnvelope` the editor sends through. Empty restores [method Backend.request].
func set_request_override(override: Callable) -> void:
	_request = override if override.is_valid() else Callable(Backend, "request")
	_tool.set_request(_request)
	_meshes.set_request(_request)
	_section_loop.set_request(_request)


## Test seam: the designs of the project, instead of [method Session.alignments].
func set_designs_override(designs: Array) -> void:
	_designs_override = designs


## The Godot height of the plane the pointer is read on (a test or the capture puts it on the track).
func set_pick_height(y: float) -> void:
	_pick_y = y
	_pick_y_held = true


func _send(method: String, params: Dictionary) -> IpcEnvelope:
	return await _request.call(method, params)


func group() -> DrainageGroup:
	return _group


func meshes() -> DrainageMeshes:
	return _meshes


func tool() -> DrainageDrawTool:
	return _tool


func table() -> DrainageTable:
	return _table


func section() -> DrainageInspectorSection:
	return _section if _section != null and is_instance_valid(_section) else null


## The newest `drainage.list` result.
func listed() -> Dictionary:
	return _listed


func refresh_count() -> int:
	return _refreshes


## The controls of the Draw card by name.
func card_fields() -> Dictionary:
	return {"kind": _kind, "part": _part, "culvert": _culvert, "node": _node, "node_part": _node_part, "last": _last, "last_part": _last_part,
		"depth": _depth}


# --- commands --------------------------------------------------------------------------------------------------------

func on_command(command: StringName) -> void:
	match command:
		DrainageGroup.DRAW:
			if _tool.is_active():
				_tool.cancel()
			else:
				await start_drawing()
		DrainageGroup.SECTIONS:
			await take_sections()
		DrainageGroup.TABLE:
			show_table(not _table_shown)


## Coroutine. Starts the Draw… tool.
func start_drawing() -> void:
	EventBus.tool_started.emit(self)
	_drawing = true
	await refresh()
	var structures := await _send("structure.list", {})
	_culverts = []
	if structures != null and structures.type == "res":
		_culverts = (structures.result.get("structures", []) as Array).filter(func(row: Dictionary) -> bool: return String(row["kind"]) == "culvert")
	_tool.begin()
	_hovered_link = {}
	var kept := CableForm.chosen(_kind) if _kind.selected >= 0 else "pipe"
	CableForm.fill(_kind, DrainageText.kind_entries(DrainageText.DRAWN_KINDS), kept)
	_fill_card()
	_define_layer()
	Session.layers().set_visible(DrainageMeshes.LAYER_ID, true)
	_group.set_on(DrainageGroup.DRAW, true)
	if _shell != null:
		_shell.side_cards().set_shown(DRAW_CARD, true)
	EventBus.status_message.emit(tr("Click the points in the direction of flow. Enter finishes, Backspace removes the last point, Esc cancels."))


## The pickers that the chosen kind needs: a pipe has manholes at its points, an open ditch joints.
func _fill_card() -> void:
	var kind := CableForm.chosen(_kind)
	var parts: Array = _listed.get("parts", [])
	CableForm.fill(_part, DrainageText.part_entries(parts, kind), CableForm.chosen(_part))
	CableForm.fill(_culvert, _culverts.map(func(row: Dictionary) -> Array: return [String(row["id"]), String(row["name"])]), CableForm.chosen(_culvert))
	CableForm.fill(_node, DrainageText.kind_entries(["manhole", "inlet", "joint"] as Array[String]), "manhole" if kind in ["pipe", "drain"] else "joint")
	CableForm.fill(_last, [["outfall", DrainageText.kind_name("outfall")], ["soakaway", DrainageText.kind_name("soakaway")],
		[DrainageDrawTool.AS_THE_OTHERS, tr("As the others")]], CableForm.chosen(_last))
	(_rows[_part] as Control).visible = kind != "culvert"
	(_rows[_culvert] as Control).visible = kind == "culvert"
	_fill_node_parts()


func _fill_node_parts() -> void:
	var parts: Array = _listed.get("parts", [])
	CableForm.fill(_node_part, DrainageText.part_entries(parts, CableForm.chosen(_node)), CableForm.chosen(_node_part))
	CableForm.fill(_last_part, DrainageText.part_entries(parts, CableForm.chosen(_last)), CableForm.chosen(_last_part))
	(_rows[_node_part] as Control).visible = _node_part.item_count > 0
	(_rows[_last_part] as Control).visible = _last_part.item_count > 0
	_take_card()


func _take_card() -> void:
	_tool.link_kind = CableForm.chosen(_kind)
	_tool.link_part = CableForm.chosen(_part)
	_tool.node_kind = CableForm.chosen(_node)
	_tool.node_part = CableForm.chosen(_node_part)
	_tool.last_kind = CableForm.chosen(_last)
	_tool.last_part = CableForm.chosen(_last_part)
	_tool.structure_id = CableForm.chosen(_culvert)
	if _depth.is_valid():
		_tool.depth_m = _depth.value()
	_tool.update_ghost()
	_show_progress()


func _show_progress() -> void:
	var count := _tool.stops().size()
	var lines := PackedStringArray([tr_n("%d point", "%d points", count) % count])
	var pointer := _tool.pointer()
	if not _hovered_link.is_empty():
		lines.append(tr("A click puts a point on %s here.") % name_of(String(_hovered_link["id"])))
	elif not String(pointer.get("id", "")).is_empty():
		lines.append(tr("At %s") % name_of(String(pointer["id"])))
	elif bool(pointer.get("ditch", false)):
		lines.append(tr("At the end of a ditch, %s") % Fmt.station(float(pointer["s"])))
	elif not String(pointer.get("track", "")).is_empty():
		lines.append(tr("Beside the track, %s, %s from its centre") % [Fmt.station(float(pointer["s"])), Fmt.length_m(float(pointer["y"]), 1)])
	elif not pointer.is_empty():
		lines.append(tr("On open ground"))
	var drawn: Array = _tool.rows()["links"].filter(func(row: Dictionary) -> bool: return String(row["id"]).begins_with("path-"))
	if not drawn.is_empty():
		var last: Dictionary = drawn[-1]
		lines.append(tr("Last stretch: %s, fall %s") % [DrainageText.length(last.get("length_m")), DrainageText.gradient(last.get("gradient"))])
	if not _tool.error_text().is_empty():
		lines.append(_tool.error_text())
	if CableForm.chosen(_kind) == "culvert" and _culverts.is_empty():
		lines.append(tr("The project has no culvert. Place one with Structure… on the Model tab."))
	_progress.text = "\n".join(lines)
	_finish.disabled = count < 2
	_back.disabled = count == 0


## Coroutine. Finishes the path.
func finish_path() -> IpcEnvelope:
	return await _tool.finish()


func _on_path_made(_node_ids: Array, link_ids: Array) -> void:
	EventBus.status_message.emit(tr_n("%d link added to the drainage.", "%d links added to the drainage.", link_ids.size()) % link_ids.size())
	await refresh()
	if not link_ids.is_empty():
		select_element(String(link_ids[0]))


func _on_draft_previewed(envelope: IpcEnvelope) -> void:
	if envelope == null:
		_meshes.clear_ghost()
	else:
		_meshes.show_ghost(envelope.result.get("groups", []) as Array, envelope.blobs)


func _on_tool_ended() -> void:
	_drawing = false
	_hovered_link = {}
	_group.set_on(DrainageGroup.DRAW, false)
	if _shell != null:
		_shell.side_cards().set_shown(DRAW_CARD, false)
	_define_layer()


## Another tool started: this one ends, as Esc would (T-199 item 18).
func _on_tool_started(owner: Object) -> void:
	if owner != self and _tool.is_active():
		_tool.cancel()


## Coroutine. Takes the ditches of the selected design's corridor, or of the only design there is.
func take_sections() -> void:
	var design := _chosen_design()
	if design.is_empty():
		EventBus.status_message.emit(tr("Select the track whose ditches you want first."))
		return
	var envelope := await _send("drainage.from_sections", {"alignment_id": design})
	if envelope == null or envelope.type != "res":
		EventBus.status_message.emit(Messages.of_error(envelope.error) if envelope != null else tr("The ditches could not be taken."))
		return
	var ids: Array = envelope.result.get("ids", [])
	if ids.is_empty():
		EventBus.status_message.emit(tr("The drainage has every ditch of this corridor already."))
		return
	EventBus.status_message.emit(tr("The ditches of the corridor are in the drainage now."))
	await refresh()
	Session.layers().set_visible(DrainageMeshes.LAYER_ID, true)
	show_table(true)


func _chosen_design() -> String:
	var designs: Array = _designs_override if _designs_override != null else Session.alignments().filter(
		func(entry: Dictionary) -> bool: return bool(entry.get("design", false)))
	var selection := Session.selection()
	var wanted := selection.id()
	if selection.kind() == SelectionState.KIND_CORRIDOR:
		wanted = String(selection.detail().get("design_id", ""))
	for entry: Dictionary in designs:
		if String(entry["alignment_id"]) == wanted:
			return wanted
	return String((designs[0] as Dictionary)["alignment_id"]) if designs.size() == 1 else ""


func show_table(shown: bool) -> void:
	_table_shown = shown
	_group.set_on(DrainageGroup.TABLE, shown)
	if _shell != null:
		_shell.side_cards().set_shown(TABLE_CARD, shown)


func is_table_shown() -> bool:
	return _table_shown


## Selects the node or the link `id`: the Inspector shows it.
func select_element(id: String) -> void:
	Session.selection().select(SelectionState.KIND_DRAINAGE, id)


## The node or the link that `ids`, the objects of an issue, name: the last of them that is in the project, or "".
func element_in(ids: Array) -> String:
	for index in range(ids.size() - 1, -1, -1):
		var id := String(ids[index])
		if not _link_row(id).is_empty() or not _node_row(id).is_empty():
			return id
	return ""


## Where the element `id` is, `{at, size_m}`: a node's point, or the middle between a link's ends and the distance between them. A node
## that lost its place is looked for where its links go on, a link that lost one end at the other. Empty when no place is known.
func place_of(id: String) -> Dictionary:
	var link := _link_row(id)
	if link.is_empty():
		var own := _anchor_of(id)
		if not own.is_empty():
			return {"at": own, "size_m": 0.0}
		for row: Dictionary in _listed.get("links", []):
			var ends: Array = [String(row["link"]["from_id"]), String(row["link"]["to_id"])]
			if ends.has(id):
				var other := _anchor_of(ends[1 - ends.find(id)])
				if not other.is_empty():
					return {"at": other, "size_m": 0.0}
		return {}
	var from := _anchor_of(String(link["link"]["from_id"]))
	var to := _anchor_of(String(link["link"]["to_id"]))
	if from.is_empty() or to.is_empty():
		return {} if from.is_empty() and to.is_empty() else {"at": to if from.is_empty() else from, "size_m": 0.0}
	return {"at": PackedFloat64Array([(from[0] + to[0]) * 0.5, (from[1] + to[1]) * 0.5, (from[2] + to[2]) * 0.5]),
		"size_m": Origin.length64(Origin.diff64(to, from))}


func _anchor_of(node_id: String) -> PackedFloat64Array:
	var stop := _node_stop(node_id)
	return PackedFloat64Array() if stop.is_empty() else DrainageDrawTool.anchor_of(stop)


## Coroutine. Deletes a node or a link; `join` makes one link of the two at a node.
func delete_element(id: String, join: bool) -> void:
	var envelope: IpcEnvelope = await _send("drainage.delete", {"ids": [id], "join": join})
	if envelope == null or envelope.type != "res":
		EventBus.status_message.emit(Messages.of_error(envelope.error) if envelope != null else tr("It could not be deleted."))
		return
	var straightened: Array = envelope.result.get("straightened", [])
	if straightened.is_empty():
		EventBus.status_message.emit(tr("Deleted. Undo brings it back."))
	else:
		EventBus.status_message.emit(tr("Deleted. %s runs directly between its ends now and no longer passes this point. Undo brings it back.")
			% name_of(String(straightened[0])))


func name_of(id: String) -> String:
	for kind: Array in [["nodes", "node"], ["links", "link"]]:
		for row: Dictionary in _listed.get(kind[0], []):
			if String(row["id"]) == id:
				return String((row[kind[1]] as Dictionary)["name"])
	return ""


# --- a node put on a link ----------------------------------------------------------------------------------------------

## Coroutine. Puts a node of the card's kind on the hovered link, and goes on drawing from it. The backend finds the place on the link
## that is nearest to the point of the click. False when the link refused it.
func insert_on_link() -> bool:
	if _hovered_link.is_empty() or _inserting:
		return false
	var row := _link_row(String(_hovered_link["id"]))
	if row.is_empty():
		return false
	var hit := Origin.from_render(_hovered_link["at"] as Vector3)
	var node := {"kind": "joint", "part": ""}
	if String((row["link"] as Dictionary)["kind"]) in ["pipe", "drain"] and _tool.node_kind != "joint":
		node = {"kind": _tool.node_kind, "part": _tool.node_part}
	_inserting = true
	var envelope := await _send("drainage.insert_node", {"link_id": row["id"], "e": hit[0], "n": hit[1], "node": node})
	_inserting = false
	if envelope == null or envelope.type != "res":
		EventBus.status_message.emit(Messages.of_error(envelope.error) if envelope != null else tr("The point could not be put there."))
		return false
	_hovered_link = {}
	EventBus.status_message.emit(tr("A point was put on the link. Go on from it, or press Esc."))
	await refresh()
	var made := _node_stop(String(envelope.result["node_id"]))
	if not made.is_empty():
		_tool.add_stop(made)
	return true


func _link_row(id: String) -> Dictionary:
	for row: Dictionary in _listed.get("links", []):
		if String(row["id"]) == id:
			return row
	return {}


## The stop of the node `id`, or an empty dictionary when its place is not known.
func _node_stop(id: String) -> Dictionary:
	var row := _node_row(id)
	return {} if row.get("e") == null else _stop_of(row)


func _node_row(id: String) -> Dictionary:
	for row: Dictionary in _listed.get("nodes", []):
		if String(row["id"]) == id:
			return row
	return {}


static func _stop_of(row: Dictionary) -> Dictionary:
	var node: Dictionary = row["node"]
	return DrainageDrawTool.stop_at(float(row["e"]), float(row["n"]), _height_of(row), String(node["alignment_id"]), float(node["s"]),
		float(node["y"]), String(row["id"]))


static func _height_of(row: Dictionary) -> float:
	for key: String in ["top", "surface", "invert", "datum"]:
		if row.get(key) != null:
			return float(row[key])
	return 0.0


# --- picking ---------------------------------------------------------------------------------------------------------

## The pick of a click in the 3D view, as [method ContextPicker.add_source] takes it: the element under the ray, or the nearest one
## within a few pixels of it, since a pipe seen from afar is thinner than a pixel.
func pick(from: Vector3, direction: Vector3) -> Dictionary:
	var best := _hit(from, direction)
	if best.is_empty():
		return {}
	var id := String(best["id"])
	return {"t": best["t"], "on_top": best["on_top"], "select": func() -> void: select_element(id)}


func _hit(from: Vector3, direction: Vector3) -> Dictionary:
	for ring: float in PICK_RINGS_PX:
		var best := {}
		for ray: Array in _rays(from, direction, ring):
			var hit := _meshes.pick_ray(ray[0], ray[1])
			if not hit.is_empty() and (best.is_empty() or float(hit["t"]) < float(best["t"])):
				best = hit
		if not best.is_empty():
			return best
	return {}


## The ray itself for a ring of nought pixels, else eight around it. A perspective camera turns them, an orthogonal one moves them.
func _rays(from: Vector3, direction: Vector3, ring_px: float) -> Array:
	var camera := active_camera()
	if ring_px <= 0.0 or camera == null:
		return [[from, direction]] if ring_px <= 0.0 else []
	var height_px := maxf(float(_world.size.y), 1.0)
	var flat := camera.projection == Camera3D.PROJECTION_ORTHOGONAL
	var step := ring_px * (camera.size if flat else 2.0 * tan(deg_to_rad(camera.fov) * 0.5)) / height_px
	var out: Array = []
	for index in 8:
		var turn := index * TAU / 8.0
		var aside := (camera.global_basis.x * cos(turn) + camera.global_basis.y * sin(turn)) * step
		out.append([from + aside, direction] if flat else [from, (direction + aside).normalized()])
	return out


## The node or the end of a ditch within [constant SNAP_PX] of `screen`, as a stop of the tool; empty when there is none.
func snap_at(screen: Vector2) -> Dictionary:
	var camera := active_camera()
	if camera == null:
		return {}
	var best := SNAP_PX
	var found := {}
	for row: Dictionary in _listed.get("nodes", []):
		if row.get("e") == null:
			continue
		var stop := _stop_of(row)
		var away := _pixels_to(camera, stop, screen)
		if away < best:
			best = away
			found = stop
	if not found.is_empty():
		return found
	for end: Dictionary in _listed.get("ditch_ends", []):
		var stop := DrainageDrawTool.stop_at(float(end["e"]), float(end["n"]), float(end["invert"]), String(end["alignment_id"]), float(end["s"]),
			float(end["y"]), "", true)
		var away := _pixels_to(camera, stop, screen)
		if away < best:
			best = away
			found = stop
	return found


static func _pixels_to(camera: Camera3D, stop: Dictionary, screen: Vector2) -> float:
	var at := Origin.local_of(DrainageDrawTool.anchor_of(stop))
	return INF if camera.is_position_behind(at) else camera.unproject_position(at).distance_to(screen)


# --- the state read from the backend ---------------------------------------------------------------------------------

## Coroutine. Reads `drainage.list`, and the meshes when there is drainage. A project without drainage is answered at once, and with the
## ends of the corridors' ditches only while the tool runs, which snaps to them. While another refresh runs, that one reads again and this
## one waits for it, so the caller always goes on with a list that holds its own change.
func refresh() -> void:
	if _refreshing:
		_refresh_again = true
		await _refresh_ended
		return
	_refreshing = true
	while true:
		_refresh_again = false
		await _refresh_once()
		if not is_instance_valid(self) or not _refresh_again:
			break
	_refreshing = false
	_refresh_ended.emit()


func _refresh_once() -> void:
	var envelope: IpcEnvelope = await _send("drainage.list", {"ditch_ends": true} if _drawing else {})
	if not is_instance_valid(self) or envelope == null or envelope.type != "res":
		return
	_refreshes += 1
	_listed = envelope.result
	_define_layer()
	_table.show_list(_listed)
	if section() != null:
		_section_loop.stop()
		_meshes.clear_ghost()
		_fill_section()
	listed_changed.emit()
	if (_listed.get("nodes", []) as Array).is_empty():
		_meshes.clear()
	else:
		await _meshes.refresh()
	_on_selection_changed()
	_show_underground()


func _define_layer() -> void:
	var wanted := _tool.is_active() or not (_listed.get("nodes", []) as Array).is_empty()
	var there := false
	for layer: Dictionary in Session.layers().layers():
		there = there or String(layer.get("layer_id", "")) == DrainageMeshes.LAYER_ID
	if wanted and not there:
		Session.layers().define(DrainageMeshes.LAYER_ID, "Drainage", false)
	elif there and not wanted:
		Session.layers().undefine(DrainageMeshes.LAYER_ID)


func _show_underground() -> void:
	var on := false
	for layer: Dictionary in Session.layers().layers():
		if String(layer.get("layer_id", "")) == DrainageMeshes.LAYER_ID:
			on = bool(layer.get("visible", false))
	_meshes.set_underground(on or Session.view().mode() == ViewState.XRAY)


## Whether the view is taken inside the train. The meshes and the tool's line, drawn without a depth test, are left out there; the layer
## keeps its state.
func set_inside_train(inside: bool) -> void:
	_meshes.set_inside_train(inside)
	_tool.visible = _tool.is_active() and not inside


func _on_project_changed(_info: Variant = null) -> void:
	_tool.cancel()
	_listed = {}
	_table.show_list(_listed)
	_meshes.clear()
	_define_layer()
	if Backend.state() == Backend.State.READY:
		await refresh()


func _on_selection_changed(_selection: Variant = null) -> void:
	var id := Session.selection().id() if Session.selection().kind() == SelectionState.KIND_DRAINAGE else ""
	_table.select(id)
	_meshes.highlight(id)
	if section() != null and section().subject_id() != id:
		_section_loop.stop()
		_meshes.clear_ghost()


func _on_inspector_rebuilt(kind: StringName, id: String) -> void:
	_section = null
	if kind != InspectorPanel.SUBJECT_DRAINAGE or _shell == null or _shell.inspector_panel().content() == null:
		return
	show_section(_shell.inspector_panel().content(), id)


## Shows the section of `id` in `parent` (the Inspector's column, or a test's).
func show_section(parent: Node, id: String) -> DrainageInspectorSection:
	_section = DrainageInspectorSection.new()
	_section.requester = _send
	_section.set_meta(&"drainage", id)
	_section.delete_requested.connect(delete_element)
	_section.select_requested.connect(select_element)
	_section.drafted.connect(_on_section_drafted)
	parent.add_child(_section)
	_fill_section()
	return _section


func _fill_section() -> void:
	var id := String(_section.get_meta(&"drainage"))
	if not _section.show_subject(id, _listed) and not _listed.is_empty() and Session.selection().is_selected(SelectionState.KIND_DRAINAGE, id):
		Session.selection().clear()
	if _shell != null and not _section.title.is_empty():
		_shell.inspector_panel().set_subject_title(_section.title)


## The Inspector's edit as a ghost, before it is applied.
func _on_section_drafted(params: Dictionary) -> void:
	if params.is_empty():
		_section_loop.stop()
		_meshes.clear_ghost()
		return
	if not _section_loop.is_active():
		_section_loop.begin()
	_section_loop.set_params(params)
	_section_loop.pump()


func _on_section_previewed(_seq: int, envelope: IpcEnvelope) -> void:
	if section() == null:
		return
	if envelope.type != "res":
		section().show_draft({"error": envelope.error})
		return
	section().show_draft(envelope.result)
	_meshes.show_ghost(envelope.result.get("groups", []) as Array, envelope.blobs)


# --- the pointer -----------------------------------------------------------------------------------------------------

func active_camera() -> Camera3D:
	if _main != null and _main.has_method("camera_manager"):
		var manager: Variant = _main.call("camera_manager")
		if manager != null:
			return (manager as CameraManager).active_camera()
	return _world.get_camera_3d() if _world != null else null


## The pointer's hit at `screen` (pixels of the view) on the plane at the camera focus' height: (E, N, H) in 64 bits, or empty.
func pointer_hit(screen: Vector2) -> PackedFloat64Array:
	var camera := active_camera()
	if camera == null:
		return PackedFloat64Array()
	if not _pick_y_held:
		_pick_y = _focus_height()
	var at: Variant = PointerRay.plane_hit(camera, screen, Origin.local_y(_pick_y))
	return PackedFloat64Array() if at == null else Origin.from_render(at as Vector3)


func _focus_height() -> float:
	if _main != null and _main.has_method("camera_manager"):
		var manager: Variant = _main.call("camera_manager")
		if manager != null:
			return float((manager as CameraManager).focus_point64()[1])
	return 0.0


## Moves the tool's pointer to `screen`: a node, a ditch's end, a link, or the place under it.
func move_pointer(screen: Vector2) -> void:
	_pointed = screen
	_hovered_link = {}
	var snapped := snap_at(screen)
	if not snapped.is_empty():
		_tool.set_pointer(0.0, 0.0, 0.0, snapped)
		return
	var hit := pointer_hit(screen)
	var camera := active_camera()
	if camera != null:
		var met := _hit(camera.project_ray_origin(screen), camera.project_ray_normal(screen))
		if not met.is_empty() and not _link_row(String(met["id"])).is_empty():
			_hovered_link = {"id": met["id"], "at": met["at"]}
			hit = Origin.from_render(met["at"] as Vector3)
	if hit.size() == 3:
		_tool.set_pointer(hit[0], hit[1], hit[2])


## A pointer event of the 3D view. True when the tool used it.
func handle_world_event(event: InputEvent) -> bool:
	if not _tool.is_active() or not event is InputEventMouse:
		return false
	if event is InputEventMouseMotion:
		move_pointer((event as InputEventMouse).position)
		return false
	var button := event as InputEventMouseButton
	if button == null or button.button_index != MOUSE_BUTTON_LEFT or not button.pressed:
		return false
	if button.position != _pointed:  # a press after a quick move may come without a motion before it
		move_pointer(button.position)
	if button.double_click:
		finish_path()
	elif not _hovered_link.is_empty():
		insert_on_link()
	else:
		_tool.click()
	return true


## A key from the app's input. True when the tool used it.
func handle_key(key: InputEventKey) -> bool:
	if not key.pressed or key.echo or not _tool.is_active():
		return false
	match key.keycode:
		KEY_ESCAPE:
			_tool.cancel()
			return true
		KEY_ENTER, KEY_KP_ENTER:
			finish_path()
			return true
		KEY_BACKSPACE:
			_tool.remove_last()
			return true
	return false


func _input(event: InputEvent) -> void:
	if not event is InputEventKey or not is_inside_tree():
		return
	var owner_control := get_viewport().gui_get_focus_owner()
	var typing := owner_control is LineEdit or owner_control is TextEdit
	var pressing := owner_control is BaseButton and (event as InputEventKey).keycode in [KEY_ENTER, KEY_KP_ENTER]
	if pressing or typing and (event as InputEventKey).keycode != KEY_ESCAPE:
		return
	if handle_key(event as InputEventKey):
		get_viewport().set_input_as_handled()


## Reads the pointer in the 3D view's own tree, as the library's tools do, and hands it to the editor.
class _WorldInput:
	extends Node

	var _editor: DrainageEditor

	func _init(editor: DrainageEditor) -> void:
		name = "DrainageWorldInput"
		_editor = editor

	func _input(event: InputEvent) -> void:
		if _editor.handle_world_event(event):
			get_viewport().set_input_as_handled()
