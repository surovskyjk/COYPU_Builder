class_name SystemsEditor
extends Node
## Systems by rule in the app (T-198): the Systems group on the Model tab, the dialog of each rule kind, the ghost while a range is picked
## or a parameter edited, the swept meshes of the platforms, and the rule generator's section in the Inspector. `main.gd` adds it after the
## library editor, whose object layer and meshes it shares, and connects [signal go_requested] to its framing.
##
## A range is picked in the 3D view or the plan view: the pointer's hit is the horizontal plane at the camera's focus height, snapped to a
## track by `object.preview`; the first click takes the track and the start station, the second the end, and the dialog comes back with
## the range. Esc cancels the picking. The ghost previews the dialog's inputs as they change, and OK commits one `generator.create`, so one
## Ctrl+Z undoes it. The rule list is read when a project opens and when a dialog opens.

## "Go to" of a place a rule could not fill: the station cursor moves to `s` on `design_id`, and the views frame it.
signal go_requested(design_id: String, s: float)
## The newest `rule.list` was read.
signal rules_changed()

enum Pick { NONE, START, END }

## The previews [method backend_request] resumes as their reply arrives.
const PREVIEW_METHODS: Array[String] = ["object.preview", "generator.preview"]

var _main: Node
var _world: SubViewport
var _shell: UiShell
var _library: LibraryEditor
var _request := Callable()
var _group := SystemsGroup.new()
var _dialog := RuleDialog.new()
var _ghost := RuleGhost.new()
var _swept := SweptMeshes.new()
var _section: RuleInspectorSection
var _world_input: Node
var _rules: Array = []
var _pick := Pick.NONE
var _pick_track := ""
var _pick_s := 0.0
var _pick_y := 0.0
var _pick_y_known := false
var _checks: ChecksSession
var _designs_override: Array = []
var _has_designs_override := false


func _init() -> void:
	name = "SystemsEditor"


func _notification(what: int) -> void:
	# The parts that never joined a parent (no shell, or no setup) leave with the editor.
	if what != NOTIFICATION_PREDELETE:
		return
	for part: Variant in [_group, _dialog, _ghost, _swept]:
		if is_instance_valid(part) and (part as Node).get_parent() == null:
			(part as Node).free()


## Wires the editor in: the group joins the Model tab, the ghost and the swept meshes the 3D view, the dialog the editor, and the
## Inspector and the backend's changes report to it. `library` gives the object layer and its meshes.
func setup(main: Node, world: SubViewport, shell: UiShell, library: LibraryEditor) -> void:
	_main = main
	_world = world
	_shell = shell
	_library = library
	_request = Callable(self, "backend_request")
	_ghost.set_request(_request)
	_ghost.set_meshes(library.meshes())
	_world.add_child(_ghost)
	_swept.setup(_request, library.layer(), library.meshes(), Callable(self, "rule_kind"), Session.layers())
	_world.add_child(_swept)
	_world_input = _WorldInput.new(self)
	_world.add_child(_world_input)
	add_child(_dialog)
	_dialog.visible = false
	_dialog.requester = func(method: String, params: Dictionary) -> IpcEnvelope: return await _request.call(method, params)
	_dialog.pick_requested.connect(start_pick)
	_dialog.spec_changed.connect(_on_spec_changed)
	_dialog.example_chosen.connect(_on_example_chosen)
	_dialog.created.connect(_on_created)
	_dialog.canceled.connect(_end_dialog)
	_group.kind_chosen.connect(open_dialog)
	if _shell == null:
		# No ribbon to join: the group waits, hidden, under the editor.
		_group.visible = false
		add_child(_group)
	else:
		_shell.ribbon().add_group(Ribbon.SYSTEMS_GROUP, Ribbon.TAB_MODEL, _group)
		_shell.inspector_panel().rebuilt.connect(_on_inspector_rebuilt)
		_checks = _shell.checks()
		_checks.packs_changed.connect(_update_pack)
	library.layer().patched.connect(_on_layer_patched)
	EventBus.project_changed.connect(_on_project_changed)


## Test seam: the Callable `(method, params) -> IpcEnvelope` the editor sends through. Empty restores [method backend_request].
func set_request_override(override: Callable) -> void:
	_request = override if override.is_valid() else Callable(self, "backend_request")
	_ghost.set_request(_request)
	_swept.set_request(_request)


## Test seam: the designs the dialog and the Inspector list (`alignment_id`, `name`, `mode`) instead of [method Session.alignments].
func set_designs_override(designs: Array) -> void:
	_designs_override = designs.duplicate(true)
	_has_designs_override = true


func group() -> SystemsGroup:
	return _group


func dialog() -> RuleDialog:
	return _dialog


func ghost() -> RuleGhost:
	return _ghost


func swept() -> SweptMeshes:
	return _swept


func section() -> RuleInspectorSection:
	return _section


func rules() -> Array:
	return _rules


func pick_stage() -> Pick:
	return _pick


## Coroutine. Sends `method` to the backend. A preview (`object.preview`, `generator.preview`) resumes as its reply arrives:
## [method Backend.request] looks for its reply every 20 ms, and the ghost's two previews follow each other (the pointer's snap names the
## station the rule's preview runs to), so the waits would hold the ghost near 30 updates a second. The reply is the one whose `seq` is
## the request's, seen on [signal Backend.reply_received]; a refusal, which carries no `seq`, comes through the request itself.
func backend_request(method: String, params: Dictionary) -> IpcEnvelope:
	if not PREVIEW_METHODS.has(method) or not params.has("seq"):
		return await Backend.request(method, params)
	var waiter := _Waiter.new()
	var seq := int(params["seq"])
	var listener := func(replied: String, envelope: IpcEnvelope) -> void:
		if replied == method and envelope.type == "res" and envelope.result is Dictionary \
				and int((envelope.result as Dictionary).get("seq", -1)) == seq:
			waiter.finish(envelope)
	Backend.reply_received.connect(listener)
	var polled := func() -> void:
		waiter.finish(await Backend.request(method, params))
	polled.call()
	if waiter.envelope == null:
		await waiter.finished
	Backend.reply_received.disconnect(listener)
	return waiter.envelope


## The kind of the rule `sha256`, or "".
func rule_kind(sha256: String) -> String:
	return String(rule_of(sha256).get("kind", ""))


## The `rule.list` entry of `sha256`, or an empty dictionary.
func rule_of(sha256: String) -> Dictionary:
	for rule: Dictionary in _rules:
		if String(rule.get("sha256", "")) == sha256:
			return rule
	return {}


func designs() -> Array:
	return _designs_override if _has_designs_override else Session.alignments()


## The Godot height of the plane the pointer is read on (a test or the capture puts it on the track).
func set_pick_height(y: float) -> void:
	_pick_y = y
	_pick_y_known = true


## Coroutine. Reads `rule.list` and gives it to the group.
func refresh_rules() -> void:
	var envelope: IpcEnvelope = await _request.call("rule.list", {})
	if envelope == null or envelope.type != "res":
		return
	var listed: Array = (envelope.result.get("rules", []) as Array).duplicate(true)
	var changed := listed != _rules
	_rules = listed
	_group.set_rules(_rules)
	rules_changed.emit()
	if changed and _swept.is_inside_tree():
		_swept.refresh()


## Coroutine. Reads the rules and then the swept meshes.
func refresh() -> void:
	await refresh_rules()
	if not _swept.is_refreshing():
		await _swept.refresh()


## Coroutine. Opens the dialog of `kind` for the selected design, with the rules read again.
func open_dialog(kind: String) -> void:
	await refresh_rules()
	if not _group.is_kind_enabled(kind):
		return
	var selected := Session.selection().id() if Session.selection().kind() == SelectionState.KIND_ALIGNMENT else ""
	_ghost.end()
	_ghost.begin()
	_dialog.open_for(kind, _rules, designs(), selected)
	_update_pack()


## Starts picking a range: the dialog hides until the second click or Esc.
func start_pick() -> void:
	_pick = Pick.START
	_pick_track = ""
	if not _pick_y_known:
		_pick_y = _focus_height()
	_dialog.hide()
	EventBus.status_message.emit(tr("Click the start of the range on a track. Esc cancels."))


func cancel_pick() -> void:
	if _pick == Pick.NONE:
		return
	_pick = Pick.NONE
	EventBus.status_message.emit(tr("Picking the range cancelled."))
	_dialog.popup_centered(Vector2i(560, 0))
	var params := _dialog.params()
	if not params.is_empty():
		_ghost.set_spec(params)


## A pointer event of the 3D view, from the view's own input. True when the editor used it.
func handle_world_event(event: InputEvent) -> bool:
	if _pick == Pick.NONE:
		return false
	if event is InputEventMouseMotion:
		_on_motion((event as InputEventMouseMotion).position)
		return false
	if event is InputEventMouseButton:
		var button := event as InputEventMouseButton
		if button.button_index == MOUSE_BUTTON_LEFT and button.pressed:
			_on_click(button.position)
			return true
	return false


## A key from the app's input. True when the editor used it.
func handle_key(key: InputEventKey) -> bool:
	if not key.pressed or key.echo or _pick == Pick.NONE:
		return false
	if key.keycode == KEY_ESCAPE:
		cancel_pick()
		return true
	return false


func _input(event: InputEvent) -> void:
	if event is InputEventKey and handle_key(event as InputEventKey):
		get_viewport().set_input_as_handled()


## The hit of the pointer at `screen` (3D view pixels): (E, N, H) in 64 bits, or an empty array.
func pointer_hit(screen: Vector2) -> PackedFloat64Array:
	var camera := _library.active_camera() if _library != null else null
	if camera == null:
		return PackedFloat64Array()
	var at: Variant = LibraryEditor.ray_plane_hit(camera, screen, _pick_y)
	if at == null:
		return PackedFloat64Array()
	var plan := Origin.plan_of(float(at.x), float(at.z))
	return PackedFloat64Array([plan[0], plan[1], float(at.y) + float(Origin.base_point().z)])


func _on_motion(screen: Vector2) -> void:
	var hit := pointer_hit(screen)
	if hit.size() == 3:
		_ghost.set_pointer(hit[0], hit[1], hit[2], _dialog.snap_ref())


func _on_click(_screen: Vector2) -> void:
	var snap := _ghost.snap()
	if snap.get("track_id") == null or snap.get("s") == null:
		EventBus.status_message.emit(tr("Click on a track."))
		return
	match _pick:
		Pick.START:
			_pick_track = String(snap["track_id"])
			_pick_s = float(snap["s"])
			_pick = Pick.END
			EventBus.status_message.emit(tr("Click the end of the range on the same track."))
		Pick.END:
			if String(snap["track_id"]) != _pick_track:
				EventBus.status_message.emit(tr("Click the end of the range on the same track."))
				return
			_pick = Pick.NONE
			_dialog.popup_centered(Vector2i(560, 0))
			_dialog.add_range(_pick_track, _pick_s, float(snap["s"]))
			EventBus.status_message.emit(tr("Range picked: %s to %s.") % [Fmt.station(minf(_pick_s, float(snap["s"]))),
				Fmt.station(maxf(_pick_s, float(snap["s"])))])


## The pointer was snapped: while the end is picked, the ghost previews the range up to the pointer.
func _on_snapped(reply: Dictionary) -> void:
	if _pick != Pick.END or String(reply.get("track_id", "")) != _pick_track or reply.get("s") == null:
		return
	var tracks := _dialog.tracks().duplicate(true)
	tracks.append({"design": _pick_track, "s_from": minf(_pick_s, float(reply["s"])), "s_to": maxf(_pick_s, float(reply["s"]))})
	if _dialog.rule().is_empty() or float(tracks[-1]["s_to"]) <= float(tracks[-1]["s_from"]):
		return
	_ghost.set_spec(RuleDialog.create_params(String(_dialog.rule().get("sha256", "")), tracks, _dialog.side(), _dialog.road(),
		_dialog.parameters()))


func _ready() -> void:
	_ghost.snapped.connect(_on_snapped)


func _on_spec_changed(params: Dictionary) -> void:
	_update_pack()
	if not params.is_empty() and _ghost.is_active():
		_ghost.set_spec(params)


func _update_pack() -> void:
	if _checks == null:
		return
	var mode := _dialog.rule_mode()
	var examples: Array = []
	for pack: Dictionary in _checks.example_packs():
		if (pack.get("modes", []) as Array).has(mode):
			examples.append({"name": String(pack.get("name", "")), "hash": String(pack.get("hash", ""))})
	_dialog.set_pack(_checks.active_name(mode) if not _checks.active_hash(mode).is_empty() else "", examples)


func _on_example_chosen(mode: String, digest: String) -> void:
	if _checks != null:
		await _checks.set_active_pack(mode, digest)
	_update_pack()
	_ghost.set_spec(_dialog.params())


func _on_created(_generator_id: String, _envelope: IpcEnvelope) -> void:
	_end_dialog()


func _end_dialog() -> void:
	_pick = Pick.NONE
	_ghost.end()


func _focus_height() -> float:
	if _main != null and _main.has_method("camera_manager"):
		var manager: Variant = _main.call("camera_manager")
		if manager != null:
			return float((manager as CameraManager).focus_point().y)
	return 0.0


func _on_project_changed(_info: Variant = null) -> void:
	_end_dialog()
	_dialog.hide()
	if Backend.state() == Backend.State.READY:
		await refresh_rules()


func _on_layer_patched(_changed: int) -> void:
	if _section == null or not is_instance_valid(_section):
		return
	var generator := _library.layer().generator(_section.generator_id())
	if generator.is_empty():
		return
	_section.show_generator(generator, rule_of(SystemsText.rule_sha(generator)), designs())
	_section.refresh_status()


func _on_inspector_rebuilt(kind: StringName, id: String) -> void:
	_section = null
	if kind != InspectorPanel.SUBJECT_OBJECT or _shell == null:
		return
	var object := _library.layer().object(id)
	if object.get("generator") == null:
		return
	var generator := _library.layer().generator(String(object["generator"]))
	if not SystemsText.is_rule_generator(generator):
		return
	var content := _shell.inspector_panel().content()
	if content == null:
		return
	if _rules.is_empty():
		await refresh_rules()
	show_section(content, generator)


## Shows the rule section of `generator` in `parent` (the Inspector's column, or a test's).
func show_section(parent: Node, generator: Dictionary) -> RuleInspectorSection:
	_section = RuleInspectorSection.new()
	_section.bind(func(method: String, params: Dictionary) -> IpcEnvelope: return await _request.call(method, params))
	_section.go_requested.connect(func(design_id: String, s: float) -> void: go_requested.emit(design_id, s))
	parent.add_child(_section)
	_section.show_generator(generator, rule_of(SystemsText.rule_sha(generator)), designs())
	_section.refresh_status()
	return _section


## The first reply of one preview, from whichever path brings it first.
class _Waiter:
	extends RefCounted

	signal finished()

	var envelope: IpcEnvelope = null

	func finish(reply: IpcEnvelope) -> void:
		if envelope == null:
			envelope = reply
			finished.emit()


## Reads the pointer in the 3D view's own tree, as the library's tools do, and hands it to the editor.
class _WorldInput:
	extends Node

	var _editor: SystemsEditor

	func _init(editor: SystemsEditor) -> void:
		name = "SystemsWorldInput"
		_editor = editor

	func _input(event: InputEvent) -> void:
		if _editor.handle_world_event(event):
			get_viewport().set_input_as_handled()
