class_name LabelEditor
extends Node
## The place labels in the app (T-275): the [LabelStore] that reads them, the [LabelLayer] that draws them, the Model tab's Label
## with its card, the Inspector's section and the Labels group of the Layers panel. `main.gd` adds it beside the other editors.
##
## A click on a label selects it, or what it names; a double click frames it. While a tool of another editor is on, the labels leave the
## pointer to it. "Add label" is a tool of its own: a click on the ground takes the place, and a click within [constant ON_TRACK_M] of a
## design's axis puts the label on the design, at its station, so it follows the design; with Alt it stays on the ground.

const GROUP := "labels"
const ON_TRACK_M := 3.0
const FRAME_M := 260.0
const DOUBLE_CLICK_MS := 400
const NEW_HEIGHT_M := 8.0
## Where the ring's "Add" group stands.
const RING_ADD_ORDER := 20
## The tracks' labels are chosen again when the view's centre has moved this part of its distance, at most every TRACK_EVERY_S.
const FOCUS_MOVED := 0.06
const TRACK_EVERY_S := 0.25
## From these distances of the view's centre the kilometres are drawn every 500 m, and every 1 km.
const KM_500_FROM_M := 260.0
const KM_1000_FROM_M := 1800.0
## A track's name stands this part of the view's distance beside its centre.
const NAME_ASIDE := 0.4
## How far over the rail the train's label stands on it, and what it has before a track's name near it.
const TRAIN_ROOF_M := 3.5
const TRAIN_BIAS := 0.5

var _main: Node
var _shell: UiShell
var _world: SubViewport
var _request := Callable()
var _store := LabelStore.new()
var _layer := LabelLayer.new()
var _card := LabelCard.new()
var _section: LabelInspectorSection
var _framer := Callable()
var _occlusion: TerrainOcclusion
var _adding := false
var _place: Dictionary = {}  # the anchor of the label being added
var _other_tool: WeakRef
var _layers_defined := false
var _focus_seen := PackedFloat64Array()
var _step_m := 0.0
var _track_wait := 0.0
var _items_dirty := false
## The train of the ride: a Callable that returns the [PlaybackController], or null (T-353).
var train := Callable()
var _train_shown := false
var _chrome_shown := true


func _init() -> void:
	name = "LabelEditor"


func _notification(what: int) -> void:
	if what != NOTIFICATION_PREDELETE or not _layers_defined:
		return
	Session.layers().undefine(GROUP)
	for category: String in LabelItem.CATEGORIES:
		Session.layers().undefine(LabelItem.layer_id(category))


## Wires the labels in. `layer_parent` takes the layer, so that it lies under the tools' cards; `framer(point: PackedFloat64Array,
## size_m: float)` moves the view to a place; `occlusion` is the terrain that hides what lies behind it.
func setup(main: Node, world: SubViewport, shell: UiShell, layer_parent: Node = null, framer := Callable(), occlusion: TerrainOcclusion = null) -> void:
	_main = main
	_world = world
	_shell = shell
	if _shell != null:
		_shell.command_field().place_asked.connect(_on_place_asked)
	_framer = framer
	_occlusion = occlusion
	_request = Callable(Backend, "request")
	_store.set_request(_request)
	_store.changed.connect(_on_store_changed)
	Session.layers().define(GROUP, "Labels")
	for category: String in LabelItem.CATEGORIES:
		Session.layers().define(LabelItem.layer_id(category), category)
	_layers_defined = true
	_layer.setup(active_camera)
	_layer.set_occlusion(occlusion)
	(layer_parent if layer_parent != null else world as Node).add_child(_layer)
	world.add_child(_card)
	world.add_child(_WorldInput.new(self))
	_card.submitted.connect(_on_card_submitted)
	_card.cancelled.connect(end_tool)
	EventBus.layers_changed.connect(_layer.refresh_visibility)
	EventBus.selection_changed.connect(_on_selection_changed)
	EventBus.tool_started.connect(_on_tool_started)
	EventBus.project_changed.connect(_on_project_changed)
	EventBus.alignments_changed.connect(refresh)
	EventBus.source_list_changed.connect(_store_names)
	Origin.base_point_changed.connect(_on_base_point_changed)
	Backend.document_changed.connect(_on_document_changed)
	if shell != null:
		shell.inspector_panel().rebuilt.connect(_on_inspector_rebuilt)
		_layer.theme = shell.theme
		shell.preset_changed.connect(func(_id: StringName) -> void: _layer.theme = shell.theme)
	_refresh_ribbon()


## Test seam: the Callable `(method, params) -> IpcEnvelope` the labels are read and changed through. Empty restores `Backend.request`.
func set_request_override(override: Callable) -> void:
	_request = override if override.is_valid() else Callable(Backend, "request")
	_store.set_request(_request)


func store() -> LabelStore:
	return _store


func layer() -> LabelLayer:
	return _layer


func card() -> LabelCard:
	return _card


func section() -> LabelInspectorSection:
	return _section if is_instance_valid(_section) else null


func is_active() -> bool:
	return _adding


func active_camera() -> Camera3D:
	if _main != null and _main.has_method("view_camera"):
		return _main.call("view_camera")
	return _world.get_camera_3d() if _world != null else null


# --- reading --------------------------------------------------------------------------------------------------------

## Coroutine. Reads the labels and the model's names again.
func refresh() -> void:
	if Session.project_id().is_empty() and _request == Callable(Backend, "request"):
		return
	await _store.refresh()


func _store_names() -> void:
	if Session.project_id().is_empty() and _request == Callable(Backend, "request"):
		return
	if _request != Callable(Backend, "request") or Backend.state() == Backend.State.READY:
		_store.refresh_names()


func _on_project_changed() -> void:
	end_tool()
	_store.clear()
	if Backend.state() == Backend.State.READY:
		refresh()
		_store_names()


func _on_base_point_changed(_easting: float, _northing: float, _height: float) -> void:
	if Backend.state() == Backend.State.READY:
		refresh()
		_store_names()


func _on_document_changed(change: Dictionary) -> void:
	if int(change.get("revision", -1)) > _store.revision() or bool(change.get("full", false)):
		refresh()


func _on_store_changed() -> void:
	if _shell != null:
		_shell.layers_panel().set_label_rows(_store.unplaced_rows())
		_shell.layers_panel().set_place_rows(_store.place_rows())
	_items_dirty = true
	_focus_seen = PackedFloat64Array()
	if section() != null:
		var entry := _store.entry(_section.label_id())
		if entry.is_empty():
			Session.selection().clear()
		else:
			_section.show_label(entry)
			_name_subject(entry)
	elif Session.selection().kind() == SelectionState.KIND_LABEL and not _store.entry(Session.selection().id()).is_empty():
		if _shell != null:
			_on_inspector_rebuilt(InspectorPanel.SUBJECT_LABEL, Session.selection().id())


func _process(delta: float) -> void:
	# The names belong to the interface: a view shown without it, as a picture of the scene alone is, has none.
	if _shell != null and _shell.is_chrome_visible() != _chrome_shown:
		_chrome_shown = not _chrome_shown
		_layer.visible = _chrome_shown
	_track_wait -= delta
	if _track_wait <= 0.0 or _items_dirty:
		_track_wait = TRACK_EVERY_S
		update_items()
	_move_train()


## The label of the train that is played, on its first vehicle. It is away where the view is in the train.
func _move_train() -> void:
	var item := train_item()
	if (item != null) != _train_shown:
		_items_dirty = true
	elif item != null:
		_layer.move(item.key, item.position, item.text)


func train_item() -> LabelItem:
	var ride: PlaybackController = train.call() if train.is_valid() else null
	if ride == null or not ride.is_train_shown() or ride.alignment_table() == null or _view_in_train():
		return null
	var at := ride.alignment_table().position64_at(ride.lead_station())
	at[1] += TRAIN_ROOF_M
	var item := LabelItem.new()
	item.key = "train"
	item.category = LabelItem.TRAIN
	item.text = tr("Train, %s") % Fmt.station(ride.lead_station())
	item.position = at
	item.importance = 3
	item.bias = TRAIN_BIAS
	return item


func _view_in_train() -> bool:
	var manager := _main.call("camera_manager") as CameraManager if _main != null and _main.has_method("camera_manager") else null
	return manager != null and manager.mode() in [CameraManager.Mode.CAB, CameraManager.Mode.FRONT]


## Gives the layer its candidates again when the view's centre moved or the labels changed.
func update_items() -> void:
	var camera := active_camera()
	var focus := focus_point()
	if camera == null or focus.size() != 3:
		return
	var distance := focus_distance(camera, focus)
	var moved := _focus_seen.size() != 3 or Origin.length64(Origin.diff64(focus, _focus_seen)) > FOCUS_MOVED * distance
	var step := km_step(distance, _step_m)
	if not _items_dirty and not moved and step == _step_m:
		return
	_items_dirty = false
	_focus_seen = focus
	_step_m = step
	var items := _store.placed_items()
	items.append_array(_store.track_items(focus, step, NAME_ASIDE * distance))
	var moving := train_item()
	_train_shown = moving != null
	if _train_shown:
		items.append(moving)
	_layer.set_items(items)


## The kilometres' step for a view whose centre is `distance` away: 100 m, 500 m or 1 km. `current` holds on for a tenth past its limit.
static func km_step(distance: float, current: float) -> float:
	var near := KM_500_FROM_M * (1.1 if current == 100.0 else 1.0)
	var middle := KM_1000_FROM_M * (1.1 if current == 100.0 or current == 500.0 else 1.0)
	if distance < near:
		return 100.0
	return 500.0 if distance < middle else 1000.0


## The view's centre, base-relative: what its camera turns around.
func focus_point() -> PackedFloat64Array:
	if _main != null and _main.has_method("camera_manager"):
		var manager := _main.call("camera_manager") as CameraManager
		if manager != null:
			return manager.focus_point64()
	return PackedFloat64Array([0.0, 0.0, 0.0])


static func focus_distance(camera: Camera3D, focus: PackedFloat64Array) -> float:
	if camera.projection == Camera3D.PROJECTION_ORTHOGONAL:
		return camera.size
	return camera.global_position.distance_to(Origin.local_of(focus))


# --- picking --------------------------------------------------------------------------------------------------------

## A pointer event of the view. True when the labels used it.
func handle_world_event(event: InputEvent) -> bool:
	var button := event as InputEventMouseButton
	if button == null or button.button_index != MOUSE_BUTTON_LEFT or not button.pressed:
		return false
	if _adding:
		if _card.visible:
			if _card.get_global_rect().has_point(button.position):
				return false
			_card.close()
		take_place(button.position, button.alt_pressed)
		return true
	if other_tool_active():
		return false
	var item := _layer.pick(button.position)
	if item == null:
		return false
	select_item(item)
	if button.double_click:
		frame_item(item)
	return true


## Selects the label, or what it names. A kilometre and a name of the context data select nothing.
func select_item(item: LabelItem) -> void:
	if item.select_kind != SelectionState.KIND_NONE:
		Session.selection().select(item.select_kind, item.select_id)


## Shows the place of an object chosen in the command field (T-352).
func _on_place_asked(_kind: StringName, id: String) -> void:
	for item: LabelItem in _store.placed_items() + _store.stored_items():
		if item.select_id == id:
			frame_item(item)
			return


func frame_item(item: LabelItem) -> void:
	if _framer.is_valid():
		_framer.call(item.position, FRAME_M)


## Whether a tool of another editor is on: the one that last said it started, asked whether it still runs.
func other_tool_active() -> bool:
	var owner: Object = _other_tool.get_ref() if _other_tool != null else null
	if owner == null:
		return false
	if owner.has_method(&"active_tool"):
		return not String(owner.call(&"active_tool")).is_empty()
	if owner.has_method(&"is_active"):
		return bool(owner.call(&"is_active"))
	if owner.has_method(&"tool"):
		var tool: Variant = owner.call(&"tool")
		return tool is Object and (tool as Object).has_method(&"is_active") and bool((tool as Object).call(&"is_active"))
	return false


func _on_tool_started(owner: Object) -> void:
	if owner == self:
		return
	_other_tool = weakref(owner)
	end_tool()


# --- adding ---------------------------------------------------------------------------------------------------------

func on_command(id: StringName) -> void:
	if id != Ribbon.CMD_ADD_LABEL:
		return
	if _adding:
		end_tool()
	else:
		start()


## Starts "Add label": the next click in the view takes the place.
func start() -> void:
	EventBus.tool_started.emit(self)
	_adding = true
	_place = {}
	EventBus.status_message.emit(tr("Add label: click the place. On a track the label follows the design, with Alt it stays on the ground. Esc ends."))
	_refresh_ribbon()


func end_tool() -> void:
	_card.close()
	_place = {}
	if not _adding:
		return
	_adding = false
	EventBus.status_message.emit("")
	_refresh_ribbon()


## Coroutine. Takes the place under the view pixel `screen` and asks for the text there.
func take_place(screen: Vector2, on_ground := false) -> void:
	if not _adding:
		start()
	var hit := ground_hit(screen)
	if hit.size() != 3:
		EventBus.status_message.emit(tr("The pointer meets no ground here. Click another place."))
		return
	await ask_at(hit, screen, on_ground)


## Coroutine. Opens the card at the view pixel `screen` for a label at `hit` (E, N, H), and looks whether a design is there to stand on.
func ask_at(hit: PackedFloat64Array, screen: Vector2, on_ground := false) -> void:
	if not _adding:
		start()
	_place = {"kind": "world", "e": hit[0], "n": hit[1], "h": hit[2], "height_ref": "ground"}
	_card.open(screen, Vector2(_world.size))
	if on_ground:
		return
	var place := _place
	var reply: IpcEnvelope = await _request.call("measure.points", {"points": [{"e": hit[0], "n": hit[1], "h": hit[2]}]})
	if reply == null or reply.type != "res" or place != _place:
		return
	var points: Array = reply.result.get("points", [])
	if points.is_empty():
		return
	var point: Dictionary = points[0]
	if point.get("design_id") == null or point.get("y") == null or bool(point.get("outside", false)) or absf(float(point["y"])) > ON_TRACK_M:
		return
	if _is_design(String(point["design_id"])):
		_place = {"kind": "lrs", "alignment_id": String(point["design_id"]), "s": float(point["s"]), "y": 0.0, "z": 0.0}


static func _is_design(alignment_id: String) -> bool:
	for entry: Dictionary in Session.alignments():
		if String(entry.get("alignment_id", "")) == alignment_id:
			return bool(entry.get("design", false))
	return false


## Where the ray through the view pixel `screen` meets the terrain, or the level of the view's centre where none is shown: (E, N, H) in
## float64, or empty.
func ground_hit(screen: Vector2) -> PackedFloat64Array:
	var camera := active_camera()
	if camera == null:
		return PackedFloat64Array()
	var from := camera.project_ray_origin(screen)
	var direction := camera.project_ray_normal(screen)
	var t := _occlusion.hit_t(from, direction, camera.far) if _occlusion != null else INF
	if t != INF:
		return Origin.from_render(from + direction * t)
	var focus := focus_point()
	var at: Variant = PointerRay.plane_hit(camera, screen, Origin.local_y(focus[1]))
	return Origin.from_render(at as Vector3) if at != null else PackedFloat64Array()


## "Label here" for the ring of the view's right click, in its "Add" group. `context` is the ring's own; only its `position` is read
## (base-relative, empty where the pointer met nothing), and its `kind`: a placed object's ring is full with the object's own items.
func ring_items(context: Object) -> Array:
	if context.get(&"kind") == &"object":
		return []
	var at: Variant = context.get(&"position")
	if not (at is PackedFloat64Array) or (at as PackedFloat64Array).size() != 3:
		return []
	return [{
		"id": "add", "text": tr("Add"), "icon": "add_label", "order": RING_ADD_ORDER,
		"children": [{"id": "label_here", "text": tr("Label here"), "icon": "add_label", "order": 90, "action": label_here.bind(at)}],
	}]


func label_here(at: PackedFloat64Array) -> void:
	var camera := active_camera()
	if camera != null:
		var place := Origin.local_of(at)
		ask_at(Origin.from_render(place), camera.unproject_position(place))


## Gives [method ring_items] to the view's ring, when the scene has one: it is looked for by its name, so nothing here needs it.
func register_in_ring(root: Node) -> bool:
	for ring: Node in root.find_children("*", "RadialMenu", true, false):
		if ring.has_method(&"register"):
			ring.call(&"register", ring_items)
			return true
	return false


## Coroutine. Adds the label at the place taken: one `label.add`, and the new label is selected.
func _on_card_submitted(text: String, category: String) -> void:
	if _place.is_empty():
		return
	var label := {"text": text, "anchor": _place, "category": category, "height_m": NEW_HEIGHT_M}
	var reply: IpcEnvelope = await _request.call("label.add", {"label": label})
	if reply == null:
		return
	if reply.type != "res":
		_card.show_message(Messages.of_error(reply.error))
		return
	end_tool()
	await _store.refresh()
	Session.selection().select(SelectionState.KIND_LABEL, String(reply.result["id"]))


func _input(event: InputEvent) -> void:
	var key := event as InputEventKey
	if _adding and not _card.visible and key != null and key.pressed and key.keycode == KEY_ESCAPE:
		get_viewport().set_input_as_handled()
		end_tool()


func _refresh_ribbon() -> void:
	if _shell != null and _shell.ribbon() != null:
		_shell.ribbon().set_checked(Ribbon.CMD_ADD_LABEL, _adding)


# --- the Inspector --------------------------------------------------------------------------------------------------

func _on_selection_changed() -> void:
	var selection := Session.selection()
	var key := ""
	for item: LabelItem in _store.placed_items():
		if item.select_kind != SelectionState.KIND_NONE and selection.is_selected(item.select_kind, item.select_id):
			key = item.key
			break
	_layer.set_selected(key)


func _on_inspector_rebuilt(kind: StringName, id: String) -> void:
	_section = null
	if kind != InspectorPanel.SUBJECT_LABEL or _store.entry(id).is_empty():
		return
	var content := _shell.inspector_panel().content()
	if content == null:
		return
	_section = LabelInspectorSection.new()
	_section.bind(func(method: String, params: Dictionary) -> IpcEnvelope: return await _request.call(method, params))
	content.add_child(_section)
	_section.show_label(_store.entry(id))
	_name_subject(_store.entry(id))


func _name_subject(entry: Dictionary) -> void:
	if _shell != null:
		_shell.inspector_panel().set_subject_title(InspectorPanel.titled(tr("Place label"), String((entry.get("label", {}) as Dictionary).get("text", ""))))


## Reads the pointer in the view's own tree, as the other editors do. It is added last, so it sees a press first.
class _WorldInput:
	extends Node

	var _editor: LabelEditor

	func _init(editor: LabelEditor) -> void:
		name = "LabelWorldInput"
		_editor = editor

	func _input(event: InputEvent) -> void:
		if _editor.handle_world_event(event):
			get_viewport().set_input_as_handled()
