class_name JunctionEditor
extends Node
## Junctions in the app (T-188): the Track and junctions tab's commands, the family picker, the tool, its ghost and readout card, the placed
## junctions, their Inspector section, their Layers rows, their plan-view marks, and the topology dialog. `main.gd` adds it beside the
## library editor and connects the ribbon to [method on_command].
##
## The tool reads the pointer in the 3D view and in the plan view alike, through the existing track pick on the designs of the family's
## mode ([JunctionPicks]); the backend solves every junction and returns what the ghost draws. Every commit is one command, so Ctrl+Z
## undoes it; the junctions layer follows `document.changed`, a main-track edit that flags a junction included.
##
## A refused preview carries no extent. Its ghost is the main track's stretch the family would cover, drawn from the frame table: from
## the station over a + b in the direction for a turnout, a crossover or a scissors, and b either side for a diamond or a slip;
## [constant FALLBACK_REACH_M] when the family gives neither.

## A click's junction is drawn: its time from the click to the patched layer [ms].
signal commit_drawn(milliseconds: float)
## An imported family file was answered: `sentence` is the refusal's text, or "" on success.
signal family_imported(sentence: String)

const LAYER_ID := JunctionLayer.LAYER_ID
const CURSOR_SOURCE := &"junctions"
const FALLBACK_REACH_M := 30.0
const OUTLINE_HALF_WIDTH_M := 2.0
const DEFAULT_MODE := "heavy_rail"
const TOOL_COMMANDS := {
	Ribbon.CMD_JUNCTION_TURNOUT: JunctionTool.TOOL_TURNOUT,
	Ribbon.CMD_JUNCTION_CROSSOVER: JunctionTool.TOOL_CROSSOVER,
	Ribbon.CMD_JUNCTION_SCISSORS: JunctionTool.TOOL_SCISSORS,
	Ribbon.CMD_JUNCTION_DIAMOND: JunctionTool.TOOL_DIAMOND,
	Ribbon.CMD_JUNCTION_SLIP: JunctionTool.TOOL_SLIP,
}
const FAMILY_FILTERS := "*.yaml, *.yml, *.json"

var _main: Node
var _world: SubViewport
var _shell: UiShell
var _request := Callable()
var _tool: JunctionTool
var _picks := JunctionPicks.new()
var _ghost := JunctionGhost.new()
var _layer := JunctionLayer.new()
var _card := ReadoutCard.new()
var _picker := FamilyPicker.new()
var _marks := JunctionPlanMarks.new()
var _topology := TopologyDialog.new()
var _file_dialog: FileDialog
var _world_input: Node
var _section: JunctionInspectorSection
var _families: Array = []
var _tracks := {}  # design id -> AlignmentTable: the designs the tool picks among
var _tracks_mode := ""
var _listed_mode := ""  # the mode the picker listed first (T-268)
var _active_tool: StringName = &""
var _pointer := Vector2.ZERO
var _pending_commit := {}  # {usec, revision, id}
var _last_commit_ms := -1.0
var _warnings: Array = []  # the topology warnings shown, as `TopologyWarningDTO` dictionaries
var _layer_defined := false  # whether `setup` defined the Junctions layer, so the editor's end takes it away again
var _warnings_mode := ""
var _import_message := ""


func _init() -> void:
	name = "JunctionEditor"


func _notification(what: int) -> void:
	if what != NOTIFICATION_PREDELETE:
		return
	# The Junctions group leaves the Layers panel with the editor that defined it: keyed on the definition, not on `_world`, which a
	# test may free first.
	if _layer_defined:
		Session.layers().undefine(LAYER_ID)
	# The parts that never joined a tree (the picker without a shell to hold it, or all of them before `setup`) go with the editor.
	for part: Variant in [_picker, _ghost, _layer, _card, _marks, _topology]:
		if is_instance_valid(part) and (part as Node).get_parent() == null:
			(part as Node).free()


## Wires the editor in: the layer, the ghost and the card join the 3D view, the picker the ribbon's family slot, and the Inspector,
## the Layers panel and the backend's changes report to it. `main` gives the camera and the plan overlay; `shell` the ribbon, the
## panels and the settings.
func setup(main: Node, world: SubViewport, shell: UiShell) -> void:
	_main = main
	_world = world
	_shell = shell
	_request = Callable(Backend, "request")
	_tool = JunctionTool.new(_request)
	_tool.preview_drawn.connect(_on_preview_drawn)
	_tool.cleared.connect(_on_cleared)
	_tool.placed.connect(_on_placed)
	_tool.refused.connect(_on_refused)
	_tool.main_fixed.connect(func(_track: String, _station: float) -> void: _hover_at(_pointer))
	_tool.state_changed.connect(func(_state: JunctionTool.State) -> void: _refresh_ribbon())
	EventBus.tool_started.connect(_on_tool_started)
	Session.layers().define(LAYER_ID, "Junctions")
	_layer_defined = true
	_layer.setup(_request)
	_world.add_child(_layer)
	_world.add_child(_ghost)
	_world.add_child(_card)
	_marks.setup(_layer, Callable(self, "active_camera"), Callable(self, "is_plan_view"), Callable(self, "_plan_label_rects"))
	_world.add_child(_marks)
	_world_input = _WorldInput.new(self)
	_world.add_child(_world_input)
	add_child(_topology)
	_topology.row_chosen.connect(go_to_warning)
	_file_dialog = FileDialog.new()
	_file_dialog.name = "ImportJunctionFamily"
	_file_dialog.title = tr("Import junction family")
	_file_dialog.file_mode = FileDialog.FILE_MODE_OPEN_FILE
	_file_dialog.access = FileDialog.ACCESS_FILESYSTEM
	_file_dialog.filters = PackedStringArray(["%s ; %s" % [FAMILY_FILTERS, tr("Junction families")]])
	_file_dialog.file_selected.connect(func(path: String) -> void: import_family_file(path))
	add_child(_file_dialog)
	_picker.family_chosen.connect(_on_family_chosen)
	if _shell != null:
		_shell.ribbon().add_group(Ribbon.JUNCTION_FAMILY_GROUP, _picker)
		_shell.inspector_panel().rebuilt.connect(_on_inspector_rebuilt)
	_layer.refreshed.connect(func(_count: int) -> void: _after_layer_refresh())
	Backend.document_changed.connect(_on_document_changed)
	EventBus.project_changed.connect(_on_project_changed)
	EventBus.selection_changed.connect(_on_selection_changed)
	EventBus.alignments_changed.connect(_on_alignments_changed)
	_refresh_ribbon()


## Test seam: the Callable `(method, params) -> IpcEnvelope` the editor sends through. Empty restores `Backend.request`.
func set_request_override(override: Callable) -> void:
	_request = override if override.is_valid() else Callable(Backend, "request")
	_tool.set_request(_request)
	_layer.set_request(_request)


func tool() -> JunctionTool:
	return _tool


func ghost() -> JunctionGhost:
	return _ghost


func layer() -> JunctionLayer:
	return _layer


func card() -> ReadoutCard:
	return _card


func picker() -> FamilyPicker:
	return _picker


func plan_marks() -> JunctionPlanMarks:
	return _marks


func topology_dialog() -> TopologyDialog:
	return _topology


func file_dialog() -> FileDialog:
	return _file_dialog


func section() -> JunctionInspectorSection:
	return _section


func active_tool() -> StringName:
	return _active_tool


func last_commit_ms() -> float:
	return _last_commit_ms


func import_message() -> String:
	return _import_message


## The topology warnings the dialog lists, as the backend gave them.
func topology_warnings() -> Array:
	return _warnings


## The designs the tool picks among, by id.
func tracks() -> Dictionary:
	return _tracks


func active_camera() -> Camera3D:
	if _main != null and _main.has_method("camera_manager"):
		var manager: Variant = _main.call("camera_manager")
		if manager != null:
			return (manager as CameraManager).active_camera()
	return _world.get_camera_3d() if _world != null else null


## Whether the plan view is on.
func is_plan_view() -> bool:
	if _main != null and _main.has_method("camera_manager"):
		var manager: Variant = _main.call("camera_manager")
		if manager != null:
			return (manager as CameraManager).mode() == CameraManager.Mode.PLAN
	return false


## The mode the junctions work in: the selected track's, else the chosen family's, else heavy rail.
func active_mode() -> String:
	var selected := _selected_track_mode()
	if not selected.is_empty():
		return selected
	var family_mode := String(_picker.chosen().get("mode", ""))
	return family_mode if not family_mode.is_empty() else DEFAULT_MODE


# --- commands -----------------------------------------------------------------------------------------------------------

func on_command(id: StringName) -> void:
	if TOOL_COMMANDS.has(id):
		var wanted: StringName = TOOL_COMMANDS[id]
		if _active_tool == wanted:
			end_tool()
		else:
			await start_tool(wanted)
		return
	match id:
		Ribbon.CMD_JUNCTION_IMPORT_FAMILY:
			_file_dialog.popup_centered_ratio(0.6)
		Ribbon.CMD_TOPOLOGY_VALIDATE:
			await validate_topology()


## Coroutine. Deletes the junction `id` and its legs: one `junction.delete`, one history entry (T-274: the radial menu's Delete).
func delete_junction(id: String) -> void:
	var envelope: IpcEnvelope = await _request.call("junction.delete", {"id": id})
	if envelope == null or envelope.type != "res":
		var message := Messages.of_error(envelope.error) if envelope != null else ""
		EventBus.status_message.emit(message if not message.is_empty() else tr("The junction could not be deleted."))


## Coroutine. Reads the families of every mode and lists those of the selected track's mode, or all of them when no track is selected;
## the family kept in the user settings is chosen again.
func refresh_families() -> void:
	var envelope: IpcEnvelope = await _request.call("junction.families", {})
	if envelope == null or envelope.type != "res":
		return
	_families = envelope.result.get("families", [])
	_list_families()


## Coroutine. Starts the tool `tool_id` with the chosen family. A family of another kind gives way to the one the tool used last, else
## the first listed one of its kind (T-347). False when there is none.
func start_tool(tool_id: StringName) -> bool:
	var fits := func(kind: String) -> bool: return JunctionTool.tool_of(kind) == tool_id
	if not fits.call(String(_picker.chosen().get("kind", ""))):
		_picker.choose_for(fits)
	var family := _picker.chosen()
	if family.is_empty() or JunctionTool.tool_of(String(family.get("kind", ""))) != tool_id:
		return false
	EventBus.tool_started.emit(self)
	if _tool.is_active():
		end_tool()
	await load_tracks(String(family.get("mode", "")))
	_tool.start(family)
	_active_tool = tool_id
	_show_tracks()
	_card.hide_card()
	_refresh_ribbon()
	return true


## Another tool started: this one ends, as Esc would (T-199 item 18).
func _on_tool_started(owner: Object) -> void:
	if owner != self and _active_tool != &"":
		end_tool()


## Esc: the tool goes to idle, and its ghost and card go.
func end_tool() -> void:
	_tool.cancel()
	_active_tool = &""
	_ghost.hide_ghost()
	_card.hide_card()
	_refresh_ribbon()


## Coroutine. The designs of `mode` (every design when empty) become the tracks the tool picks among; their frame tables are fetched.
func load_tracks(mode: String) -> void:
	_tracks_mode = mode
	var tracks := {}
	for entry: Dictionary in Session.alignments():
		if not bool(entry.get("design", false)):
			continue
		if not mode.is_empty() and String(entry.get("mode", "")) != mode:
			continue
		var id := String(entry.get("alignment_id", ""))
		var table := await Session.fetch_alignment_table(id)
		if table != null:
			tracks[id] = table
	_tracks = tracks
	_picks.forget()


## Coroutine. Imports the family file at `path`: its text is sent as `junction.family_import`. A refusal shows its translated sentence
## in the status line; an import chooses the family.
func import_family_file(path: String) -> void:
	var text := FileAccess.get_file_as_string(path)
	if text.is_empty() and FileAccess.get_open_error() != OK:
		_import_message = tr("The file could not be read.")
		EventBus.status_message.emit(_import_message)
		family_imported.emit(_import_message)
		return
	var envelope: IpcEnvelope = await _request.call("junction.family_import", {"text": text})
	if envelope == null or envelope.type != "res":
		_import_message = JunctionMessages.text_of(envelope.error) if envelope != null else tr("The family could not be imported.")
		EventBus.status_message.emit(_import_message)
		family_imported.emit(_import_message)
		return
	_import_message = ""
	var sha := String(envelope.result.get("sha256", ""))
	if _shell != null and _shell.settings() != null:
		_shell.settings().set_junction_family(sha)
		_shell.settings().save()
	await refresh_families()
	_picker.choose(sha)
	EventBus.status_message.emit(tr("Imported the junction family “%s”.") % String(envelope.result.get("name", "")))
	family_imported.emit("")


## Coroutine. `topology.validate` for the active mode: the dialog lists its warnings.
func validate_topology() -> void:
	var mode := active_mode()
	var envelope: IpcEnvelope = await _request.call("topology.validate", {"mode": mode})
	if envelope == null or envelope.type != "res":
		EventBus.status_message.emit(JunctionMessages.text_of(envelope.error) if envelope != null else tr("The topology could not be checked."))
		return
	_warnings = envelope.result.get("warning_refs", [])
	_warnings_mode = mode
	var rows := PackedStringArray()
	for warning: Dictionary in _warnings:
		rows.append(warning_text(warning))
	_topology.show_rows(JunctionMessages.mode_title(mode), rows)


## The sentence of a topology warning. A flagged junction the layer holds is named by its label (family and station) and its reason
## is the client's own sentence of the junction's reason, rather than the ids and the backend's English the warning carries.
func warning_text(warning: Dictionary) -> String:
	var args: Dictionary = warning.get("args", {}) if warning.get("args") is Dictionary else {}
	var record := _layer.junction(String(args.get("junction", "")))
	if String(warning.get("key", "")) == "topology.junction_flagged" and not record.is_empty():
		var reason: Dictionary = record.get("reason", {}) if record.get("reason") is Dictionary else {}
		var shown := args.duplicate()
		shown["junction"] = JunctionPlanMarks.label_of(record)
		if not reason.is_empty():
			shown["reason"] = JunctionMessages.text_of(reason)
		return JunctionMessages.text("topology.junction_flagged", shown, Messages.of_error(warning))
	return JunctionMessages.text_of(warning)


## Coroutine. Goes to the topology warning at `index`: its junction or its link is selected, and the station cursor moves there.
func go_to_warning(index: int) -> void:
	if index < 0 or index >= _warnings.size():
		return
	var warning: Dictionary = _warnings[index]
	var args: Dictionary = warning.get("args", {}) if warning.get("args") is Dictionary else {}
	var junction_id := String(args.get("junction", ""))
	if not junction_id.is_empty() and not _layer.junction(junction_id).is_empty():
		_go_to_junction(junction_id)
		return
	var node_id: Variant = warning.get("node_id")
	var link_id: Variant = warning.get("link_id")
	if node_id == null and link_id == null:
		return
	var envelope: IpcEnvelope = await _request.call("network.get", {"mode": _warnings_mode})
	if envelope == null or envelope.type != "res":
		return
	if node_id != null:
		for node: Dictionary in envelope.result.get("nodes", []):
			if String(node.get("id", "")) == String(node_id) and node.get("junction") != null and not _layer.junction(String(node["junction"])).is_empty():
				_go_to_junction(String(node["junction"]))
				return
		for link: Dictionary in envelope.result.get("links", []):
			if String(link.get("start_node", "")) == String(node_id):
				_go_to_link(link, float(link.get("s_start", 0.0)))
				return
			if String(link.get("end_node", "")) == String(node_id):
				_go_to_link(link, float(link.get("s_end", 0.0)))
				return
	if link_id != null:
		for link: Dictionary in envelope.result.get("links", []):
			if String(link.get("id", "")) == String(link_id):
				_go_to_link(link, float(link.get("s_start", 0.0)))
				return


func _go_to_junction(id: String) -> void:
	Session.selection().select(SelectionState.KIND_JUNCTION, id)
	var placement: Dictionary = _layer.junction(id).get("placement", {})
	EventBus.station_hovered.emit(String(placement.get("main", "")), float(placement.get("station", 0.0)), CURSOR_SOURCE)


func _go_to_link(link: Dictionary, station: float) -> void:
	var alignment := String(link.get("alignment_id", ""))
	Session.selection().select(SelectionState.KIND_ALIGNMENT, alignment)
	EventBus.station_hovered.emit(alignment, station, CURSOR_SOURCE)


# --- the pointer ------------------------------------------------------------------------------------------------------

## A pointer event of the 3D view (or the plan view), from the view's own input. True when the editor used it.
func handle_world_event(event: InputEvent) -> bool:
	if event is InputEventMouseMotion:
		var motion := event as InputEventMouseMotion
		if not _tool.is_active():
			return false
		_hover_at(motion.position, motion.shift_pressed, motion.alt_pressed)
		return false
	if event is InputEventMouseButton:
		var button := event as InputEventMouseButton
		if button.button_index != MOUSE_BUTTON_LEFT or not button.pressed:
			return false
		return _on_press(button.position)
	return false


## A key, from the app's input before the GUI. Tab flips the direction and Esc ends the tool. True when the editor used it.
func handle_key(key: InputEventKey) -> bool:
	if not key.pressed or key.echo or not _tool.is_active():
		return false
	match key.keycode:
		KEY_TAB:
			_tool.flip_direction()
			_update_card()
			return true
		KEY_ESCAPE:
			end_tool()
			return true
	return false


func _input(event: InputEvent) -> void:
	if not (event is InputEventKey) or _text_field_has_focus():
		return
	if handle_key(event as InputEventKey):
		get_viewport().set_input_as_handled()


func _on_press(screen: Vector2) -> bool:
	_pointer = screen
	if _tool.is_active():
		if _tool.state() == JunctionTool.State.COMMIT:
			return true
		var commits := not (_tool.state() == JunctionTool.State.HOVER and JunctionTool.is_two_track(_tool.kind()))
		if commits and not _tool.placement().is_empty():
			_pending_commit = {"usec": Time.get_ticks_usec(), "revision": -1}
		_tool.click()
		return true
	var camera := active_camera()
	if camera == null:
		return false
	var picked := _layer.junction_at(camera, screen)
	if picked.is_empty():
		return false
	Session.selection().select(SelectionState.KIND_JUNCTION, picked)
	return true


## The pointer at the view pixel `at`: the tool is told what it is over.
func _hover_at(at: Vector2, shift: bool = false, alt: bool = false) -> void:
	_pointer = at
	var camera := active_camera()
	if camera == null or not _tool.is_active():
		return
	var view_size := _world_size()
	var kind := _tool.kind()
	match _tool.state():
		JunctionTool.State.SECOND:
			var others := _tracks.duplicate()
			others.erase(_tool.main())
			var pick := _picks.track_under(camera, view_size, at, others)
			var main_table: AlignmentTable = _tracks.get(_tool.main())
			if not pick.is_empty() and main_table != null:
				pick["side"] = JunctionPicks.side_of(camera, main_table, _tool.station(), at)
			_tool.hover(pick, shift, alt)
		JunctionTool.State.HOVER:
			if JunctionTool.is_crossing(kind):
				var under := _picks.track_under(camera, view_size, at, _tracks, JunctionPicks.PICK_RADIUS_PX * 4.0)
				var height := float((under["position"] as PackedFloat64Array)[1]) if not under.is_empty() else _focus_height()
				var world: Variant = JunctionPicks.ray_plane_hit(camera, at, Origin.local_y(height))
				var crossing := {}
				if world != null:
					crossing = JunctionPicks.crossing_near(world, _tracks, JunctionTool.INTERSECTION_RADIUS_M, String(under.get("track", "")))
				_tool.hover(crossing)
			else:
				_tool.hover(_picks.track_under(camera, view_size, at, _tracks), shift, alt)
			if JunctionTool.is_two_track(kind) and not _tool.main().is_empty():
				var table: AlignmentTable = _tracks.get(_tool.main())
				if table != null:
					var sample := table.sample(_tool.station())
					_ghost.show_marker(sample.position, Basis(sample.rotation).x)
					_update_card()
	_card.follow(at, view_size)


## The height of the focus, base-relative: the plane a pointer is read on until a track gives one.
func _focus_height() -> float:
	if _main != null and _main.has_method("camera_manager"):
		var manager: Variant = _main.call("camera_manager")
		if manager != null:
			return float((manager as CameraManager).focus_point64()[1])
	return 0.0


# --- the tool's replies -----------------------------------------------------------------------------------------------

func _on_preview_drawn(reply: Dictionary, envelope: IpcEnvelope) -> void:
	if bool(reply.get("feasible", false)):
		_ghost.show_preview(reply, envelope)
	else:
		_ghost.show_refused(refused_extent(_tool.placement(), _tool.family()))
	_update_card()


func _on_cleared() -> void:
	_ghost.clear_preview()
	_card.hide_card()


func _on_placed(junction_id: String, envelope: IpcEnvelope) -> void:
	_active_tool = &""
	_ghost.hide_ghost()
	_card.hide_card()
	if _pending_commit.is_empty():
		_pending_commit = {"usec": Time.get_ticks_usec()}
	_pending_commit["revision"] = int(envelope.result.get("revision", 0))
	_pending_commit["id"] = junction_id
	var warnings := PackedStringArray()
	for ref: Dictionary in envelope.result.get("warning_refs", []):
		warnings.append(JunctionMessages.text_of(ref))
	if not warnings.is_empty():
		EventBus.status_message.emit("\n".join(warnings))
	Session.selection().select(SelectionState.KIND_JUNCTION, junction_id)
	_refresh_ribbon()
	_check_commit_drawn()


func _on_refused(sentence: String) -> void:
	_pending_commit = {}
	_update_card()
	_card.show_issues(PackedStringArray([sentence]), true)
	_card.follow(_pointer, _world_size())


## The extent line of a refused preview: the main track's stretch the family would cover, from its frame table.
func refused_extent(placement: Dictionary, family: Dictionary) -> PackedVector3Array:
	var table: AlignmentTable = _tracks.get(String(placement.get("main", "")))
	if table == null:
		table = Session.alignment_table(String(placement.get("main", "")))
	if table == null or placement.is_empty():
		return PackedVector3Array()
	var station := float(placement.get("station", 0.0))
	var direction := float(int(placement.get("direction", 1)))
	var a: Variant = family.get("a_m")
	var b: Variant = family.get("b_m")
	if JunctionTool.is_crossing(String(family.get("kind", ""))):
		var half := float(b) if b != null else FALLBACK_REACH_M
		return JunctionLayer.extent_outline(table, station - half, station + half, OUTLINE_HALF_WIDTH_M)
	var reach := float(a) + float(b) if a != null and b != null else FALLBACK_REACH_M
	return JunctionLayer.extent_outline(table, station, station + direction * reach, OUTLINE_HALF_WIDTH_M)


## The readout card of the placement now: the family, the station, the hand, the direction, R and 1:n, and a crossover's measured
## spacing; a preview's warnings in amber, and a refused preview's sentence in red.
func _update_card() -> void:
	if not _tool.is_active():
		return
	var family := _tool.family()
	if _tool.main().is_empty() or is_nan(_tool.station()):
		_card.hide_card()
		return
	var lines := readout_lines()
	_card.show_lines(tr("%s · %s") % [String(family.get("name", "")), JunctionMessages.kind_title(_tool.kind())], lines, false)
	var reply := _tool.last_reply()
	if _tool.placement().is_empty() or reply.is_empty():
		return
	if not bool(reply.get("feasible", false)):
		_card.show_issues(PackedStringArray([JunctionMessages.text_of(reply)]), true)
		return
	var warnings := PackedStringArray()
	for ref: Dictionary in reply.get("warning_refs", []):
		warnings.append(JunctionMessages.text_of(ref))
	if not warnings.is_empty():
		_card.show_issues(warnings, false)


## The card's lines for the placement now.
func readout_lines() -> PackedStringArray:
	var family := _tool.family()
	var lines := PackedStringArray()
	lines.append(tr("Station %s") % Fmt.station(_tool.station()))
	if not JunctionTool.is_crossing(_tool.kind()) and _tool.kind() != "symmetrical_turnout":
		lines.append(tr("Hand: %s") % JunctionInspectorSection.hand_text(_tool.hand()))
	lines.append(tr("Direction: %s") % JunctionInspectorSection.direction_text(_tool.direction()))
	if family.get("radius_m") != null:
		lines.append(tr("R %s") % Fmt.length_m(float(family["radius_m"]), 0))
	if family.get("crossing_ratio") != null:
		lines.append(tr("Crossing 1:%s") % Fmt.number(float(family["crossing_ratio"]), -1))
	if JunctionTool.is_two_track(_tool.kind()) and not _tool.second().is_empty():
		var spacing := measured_spacing(_tool.main(), _tool.station(), _tool.second())
		if not is_nan(spacing):
			lines.append(tr("Track spacing %s") % Fmt.length_m(spacing, 3))
	return lines


## The spacing of a crossover's two tracks as measured on their frame tables: the plan distance from the main track's position at
## `station` to the nearest point of the second track's polyline. NaN without both tables.
func measured_spacing(main: String, station: float, second: String) -> float:
	var main_table: AlignmentTable = _tracks.get(main)
	var second_table: AlignmentTable = _tracks.get(second)
	if main_table == null or second_table == null or second_table.row_count() < 2:
		return NAN
	var at := main_table.position_at(station)
	var here := Vector2(at.x, at.z)
	var positions := second_table.positions()
	var best := INF
	for i in positions.size() - 1:
		var a := Vector2(positions[i].x, positions[i].z)
		var b := Vector2(positions[i + 1].x, positions[i + 1].z)
		best = minf(best, Geometry2D.get_closest_point_to_segment(here, a, b).distance_to(here))
	return best


# --- the document -----------------------------------------------------------------------------------------------------

func _on_document_changed(change: Dictionary) -> void:
	if _tool.is_active():
		await load_tracks(_tracks_mode)
		_show_tracks()
	await _layer.refresh(change)


func _on_project_changed(_info: Variant = null) -> void:
	end_tool()
	_layer.clear()
	_tracks = {}
	if Backend.state() == Backend.State.READY:
		await refresh()


## Coroutine. Reads the families and the junctions again.
func refresh() -> void:
	await refresh_families()
	await _layer.refresh({"full": true})


func _after_layer_refresh() -> void:
	_sync_rows()
	var selected := Session.selection().id() if Session.selection().kind() == SelectionState.KIND_JUNCTION else ""
	_layer.set_selected(selected)
	if _section != null and is_instance_valid(_section):
		var record := _layer.junction(_section.junction_id())
		if record.is_empty():
			Session.selection().clear()
		else:
			_section.show_junction(record, _leg_names(record))
			if _shell != null:
				_shell.inspector_panel().set_subject_title(_section.heading_text())
	elif not selected.is_empty() and _shell != null and _shell.inspector_panel().subject() == InspectorPanel.SUBJECT_JUNCTION \
			and _shell.inspector_panel().subject_id() == selected:
		# A junction selected as it was placed: the Inspector rebuilt before the layer held it, so its section is added now.
		_add_section(selected)
	_check_commit_drawn()


func _check_commit_drawn() -> void:
	if _pending_commit.is_empty() or int(_pending_commit.get("revision", -1)) < 0:
		return
	if _layer.revision() < int(_pending_commit["revision"]):
		return
	var id := String(_pending_commit.get("id", ""))
	if not id.is_empty() and _layer.mesh_node(id) == null and not _layer.is_flagged(id):
		return
	_last_commit_ms = float(Time.get_ticks_usec() - int(_pending_commit["usec"])) / 1000.0
	_pending_commit = {}
	commit_drawn.emit(_last_commit_ms)


## The Layers panel's rows of the junctions: a flagged one has the warning icon, and its tooltip gives the reason.
func layer_rows() -> Array[Dictionary]:
	var rows: Array[Dictionary] = []
	for record: Dictionary in _layer.junctions():
		rows.append({
			"id": String(record.get("id", "")),
			"text": row_text(record),
			"flagged": String(record.get("status", "")) == "flagged",
			"tooltip": JunctionInspectorSection.status_sentence(record),
		})
	return rows


## A junction as its row in the Layers panel, which is narrow (T-349): "Crossover 1:9-300, km 13.300".
static func row_text(record: Dictionary) -> String:
	var title := JunctionMessages.family_title(record)
	if String(record.get("kind", "")) == "crossover":
		title = title.replace(JunctionMessages.kind_title("crossover"), TranslationServer.translate("Crossover", "ribbon command"))
	var placement: Dictionary = record.get("placement", {})
	return TranslationServer.translate("%s, %s", "a place and its chainage") % [title, Fmt.station(float(placement.get("station", 0.0)))]


## The name each leg's design is listed by (T-264): its junction's kind and number among the junctions of that kind, in the list's order,
## and the leg's role, as "Turnout 1 · diverging". By the leg's design id.
static func leg_names(junctions: Array) -> Dictionary:
	var counts := {}
	var names := {}
	for record: Variant in junctions:
		if not record is Dictionary:
			continue
		var kind := String((record as Dictionary).get("kind", ""))
		counts[kind] = int(counts.get(kind, 0)) + 1
		var title := TranslationServer.translate("%s %d") % [JunctionMessages.kind_title(kind), int(counts[kind])]
		var legs: Dictionary = (record as Dictionary).get("legs", {}) if (record as Dictionary).get("legs") is Dictionary else {}
		var roles := legs.keys()
		roles.sort()
		for role: Variant in roles:
			names[String(legs[role])] = TranslationServer.translate("%s · %s") % [title, leg_role_title(String(role))]
	return names


## A leg's role as the Layers panel names it: "diverging", "connecting", "second connecting", "slip route".
static func leg_role_title(role: String) -> String:
	match role:
		"diverging":
			return TranslationServer.translate("diverging")
		"diverging_2":
			return TranslationServer.translate("second diverging")
		"connecting":
			return TranslationServer.translate("connecting")
		"connecting_2":
			return TranslationServer.translate("second connecting")
		"slip_route":
			return TranslationServer.translate("slip route")
	if role.begins_with("slip_route_"):
		return TranslationServer.translate("slip route %s") % role.trim_prefix("slip_route_").to_upper()
	return role.replace("_", " ")


func _sync_rows() -> void:
	if _shell != null:
		_shell.layers_panel().set_junction_rows(layer_rows())
		_shell.layers_panel().set_leg_names(leg_names(_layer.junctions()))


# --- selection and the Inspector --------------------------------------------------------------------------------------

func _on_selection_changed() -> void:
	var selection := Session.selection()
	_layer.set_selected(selection.id() if selection.kind() == SelectionState.KIND_JUNCTION else "")
	if selection.kind() == SelectionState.KIND_ALIGNMENT or selection.kind() == SelectionState.KIND_NONE:
		_list_families()


func _on_inspector_rebuilt(kind: StringName, id: String) -> void:
	_section = null
	if kind != InspectorPanel.SUBJECT_JUNCTION or _shell == null:
		return
	_add_section(id)


func _add_section(id: String) -> void:
	var content := _shell.inspector_panel().content()
	var record := _layer.junction(id)
	if content == null or record.is_empty():
		return
	_section = JunctionInspectorSection.new()
	_section.bind(func(method: String, params: Dictionary) -> IpcEnvelope: return await _request.call(method, params))
	content.add_child(_section)
	_section.show_junction(record, _leg_names(record))
	_shell.inspector_panel().set_subject_title(_section.heading_text())


func _leg_names(record: Dictionary) -> Dictionary:
	var names := {}
	var listed := leg_names(_layer.junctions())  # T-264: the names the Layers panel lists the legs by
	var legs: Dictionary = record.get("legs", {})
	for entry: Dictionary in Session.alignments():
		var id := String(entry.get("alignment_id", ""))
		for key: String in legs:
			if String(legs[key]) == id:
				var shown := String(entry.get("name", "")).strip_edges()
				names[id] = String(listed.get(id, shown if not shown.is_empty() else key))
	return names


# --- families ---------------------------------------------------------------------------------------------------------

func _list_families() -> void:
	var keep := _shell.settings().junction_family() if _shell != null and _shell.settings() != null else ""
	_listed_mode = edited_mode()
	_picker.set_families(_families, _listed_mode, keep)
	_refresh_ribbon()


## The designs changed: the families are listed again when the edited design's mode is another now (a project's designs arrive after
## its families, T-268).
func _on_alignments_changed() -> void:
	if not _families.is_empty() and edited_mode() != _listed_mode:
		_list_families()


## The edited design's mode, whose families the picker lists first (T-268, contract 8): the selected track's, else the mode most of the
## project's designs have (the first of them in the design list on a tie), else empty: no mode comes first.
func edited_mode() -> String:
	var selected := _selected_track_mode()
	return selected if not selected.is_empty() else project_mode(Session.alignments())


## The mode most of `designs` (`Session.alignments()` entries) have, the first met on a tie; empty for none.
static func project_mode(designs: Array) -> String:
	var counts := {}
	var order: Array[String] = []
	for entry: Variant in designs:
		if not (entry is Dictionary):
			continue
		var mode := String((entry as Dictionary).get("mode", ""))
		if mode.is_empty():
			continue
		if not counts.has(mode):
			counts[mode] = 0
			order.append(mode)
		counts[mode] = int(counts[mode]) + 1
	var best := ""
	for mode: String in order:
		if best.is_empty() or int(counts[mode]) > int(counts[best]):
			best = mode
	return best


func _on_family_chosen(family: Dictionary) -> void:
	if _shell != null and _shell.settings() != null:
		var before := _shell.settings().junction_family()
		_shell.settings().set_junction_family(String(family.get("sha256", "")))
		if before != _shell.settings().junction_family():
			_shell.settings().save()
	if _tool.is_active() and JunctionTool.tool_of(String(family.get("kind", ""))) != _active_tool:
		end_tool()
	_refresh_ribbon()


func _selected_track_mode() -> String:
	var selection := Session.selection()
	if selection.kind() != SelectionState.KIND_ALIGNMENT:
		return ""
	for entry: Dictionary in Session.alignments():
		if String(entry.get("alignment_id", "")) == selection.id():
			return String(entry.get("mode", ""))
	return ""


# --- the view ---------------------------------------------------------------------------------------------------------

func _show_tracks() -> void:
	var lines: Array[PackedVector3Array] = []
	for id: String in _tracks:
		var table: AlignmentTable = _tracks[id]
		lines.append(table.positions())
	_ghost.show_tracks(lines)


func _refresh_ribbon() -> void:
	if _shell == null:
		return
	var ribbon := _shell.ribbon()
	for command: StringName in TOOL_COMMANDS:
		var tool_id: StringName = TOOL_COMMANDS[command]
		ribbon.set_command_enabled(command, _picker.has_family_for(func(kind: String) -> bool: return JunctionTool.tool_of(kind) == tool_id))
		ribbon.set_checked(command, _tool != null and _tool.is_active() and _active_tool == tool_id)


func _plan_label_rects() -> Array[Rect2]:
	if _main != null and _main.has_method("plan_annotations"):
		var annotations: Variant = _main.call("plan_annotations")
		if annotations != null:
			return (annotations as PlanAnnotations).drawn_label_rects()
	var none: Array[Rect2] = []
	return none


func _world_size() -> Vector2:
	return Vector2(_world.size) if _world != null else Vector2.ZERO


func _text_field_has_focus() -> bool:
	var focus := get_viewport().gui_get_focus_owner()
	return focus is LineEdit


## Reads the pointer in the 3D view's own tree, as the PI handles do, and hands it to the editor.
class _WorldInput:
	extends Node

	var _editor: JunctionEditor

	func _init(editor: JunctionEditor) -> void:
		name = "JunctionWorldInput"
		_editor = editor

	func _input(event: InputEvent) -> void:
		if _editor.handle_world_event(event):
			get_viewport().set_input_as_handled()
