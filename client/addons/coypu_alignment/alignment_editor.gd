class_name AlignmentEditor
extends Node
## The controller of editing an alignment design (T-174, ADR 0013, ADR 0015). It enters and leaves edit mode, drives one PI
## drag through [PiDragTool], keeps the handles, the ghost, the readout card and the Inspector's section in step with the backend,
## and patches the frame table and the track after each change (contract item 5). It computes no geometry: every position,
## ghost and readout is the backend's. Its own arithmetic is the pointer's: the hit point on the PI's plane, the difference from
## where the drag began, and the tangent a constraint follows, all in design values the backend already gave.
##
## Keys (Esc, Delete) are read here, on the root tree, so they reach the editor before the shell. Mouse presses are read by the
## handles, which are in the 3D view's tree.

const SPACING_M := 1.0

var _main: Node
var _world: SubViewport
var _shell: UiShell
var _request := Callable()
var _handles := PiHandles.new()
var _ghost := GhostLine.new()
var _card: ReadoutCard
var _tool: PiDragTool
var _section: DesignInspectorSection
var _session: DesignSession
var _design_id := ""
var _active := false
var _table: AlignmentTable
var _frames: IpcEnvelope
var _selected := -1
var _pointer := Vector2.ZERO
var _drag_start_hit := Vector3.ZERO
var _drag_height := 0.0
var _keep := true
var _applied_revision := -1
var _commit_started_usec := -1
var _last_commit_ms := -1.0
var _last_polyline := PackedVector3Array()
var _ghost_updates := 0
var _patching := false
var _patch_again := false
var _pending_change: Dictionary = {}
var _hovering := -1
var _draw := DrawDesignTool.new()
var _csv: CsvDesignDialog


func _init() -> void:
	name = "AlignmentEditor"


## Wires the editor into the scene: the handles, the ghost and the card join the 3D view, and the Inspector and the ribbon
## report to it. `main` gives the corridor, the camera and the 3D view; `shell` gives the ribbon and the Inspector.
func setup(main: Node, world: SubViewport, shell: UiShell) -> void:
	_main = main
	_world = world
	_shell = shell
	_request = Callable(Backend, "request")
	_handles.set_camera_source(Callable(self, "_active_camera"))
	_handles.visible = false
	_world.add_child(_handles)
	_world.add_child(_ghost)
	_card = (load("res://addons/coypu_alignment/readout_card.tscn") as PackedScene).instantiate() as ReadoutCard
	_world.add_child(_card)
	_tool = PiDragTool.new(_request, Callable(self, "_on_preview_reply"))
	_handles.pressed.connect(_on_handle_pressed)
	_handles.dragged.connect(_on_dragged)
	_handles.released.connect(_on_released)
	_handles.segment_pressed.connect(_on_segment_pressed)
	_handles.hovered.connect(_on_hovered)
	_card.keep_chainage_toggled.connect(_on_keep_toggled)
	_world.add_child(_draw)
	_draw.setup(_handles, _request)
	_draw.created.connect(_on_drawn)
	_draw.refused.connect(_on_draw_refused)
	_draw.cancelled.connect(_on_draw_cancelled)
	_csv = CsvDesignDialog.new()
	# Under the shell, the dialog takes the preset's theme.
	(_shell if _shell != null else self as Node).add_child(_csv)
	_csv.requester = func(method: String, params: Dictionary) -> IpcEnvelope:
		return await _request.call(method, params)
	_csv.done.connect(_on_csv_done)
	if _shell != null:
		_shell.inspector_panel().rebuilt.connect(_on_inspector_rebuilt)
	Backend.document_changed.connect(_on_document_changed)
	EventBus.selection_changed.connect(_refresh_ribbon)
	EventBus.alignments_changed.connect(_refresh_ribbon)
	EventBus.project_changed.connect(_refresh_ribbon)
	_refresh_ribbon()


## Test seam: the Callable `(method, params) -> IpcEnvelope` the editor sends through. Empty restores `Backend.request`.
func set_request_override(override: Callable) -> void:
	_request = override if override.is_valid() else Callable(Backend, "request")
	_tool = PiDragTool.new(_request, Callable(self, "_on_preview_reply"))
	_draw.set_request(_request)


func is_active() -> bool:
	return _active


func design_id() -> String:
	return _design_id


func session() -> DesignSession:
	return _session


func selected() -> int:
	return _selected


func handles() -> PiHandles:
	return _handles


func ghost() -> GhostLine:
	return _ghost


func card() -> ReadoutCard:
	return _card


func tool() -> PiDragTool:
	return _tool


func table() -> AlignmentTable:
	return _table


## The Draw design tool (T-176).
func draw_tool() -> DrawDesignTool:
	return _draw


## The dialog of Import CSV… and Export CSV… (T-176).
func csv_dialog() -> CsvDesignDialog:
	return _csv


func last_commit_ms() -> float:
	return _last_commit_ms


## Whether a change of the document is still being brought into the view (a span patch or a reload).
func is_patching() -> bool:
	return _patching


## The number of preview replies drawn as a new ghost. A refused preview only turns the last ghost the warning colour and is not counted.
func ghost_updates() -> int:
	return _ghost_updates


## Enters edit mode on the design `design_id`: its session, its frame table, the track drawn for it, and the handles. Returns
## false, and leaves edit mode as it was, when the backend refuses to read the design.
func enter(design_id: String) -> bool:
	if design_id.is_empty():
		return false
	if _active:
		leave()
	var session := DesignSession.new(design_id)
	if not await session.refresh(_request):
		EventBus.status_message.emit(tr("The design could not be read."))
		return false
	var envelope: IpcEnvelope = await _request.call("alignment.frame_table", _full_params(design_id))
	if envelope == null or envelope.type != "res":
		EventBus.status_message.emit(tr("The design could not be read."))
		return false
	_session = session
	_design_id = design_id
	_frames = envelope
	_table = AlignmentTable.from_envelope(envelope)
	_keep = session.keep_chainage_default
	_card.set_keep_chainage(_keep)
	_active = true
	_applied_revision = session.revision
	await _show_design_track()
	_handles.rebuild(_session, _table)
	_handles.visible = true
	_selected = -1
	_handles.set_selected(-1)
	_attach_section()
	_refresh_ribbon()
	return true


## Leaves edit mode: an edit in progress is cancelled, the handles and the ghost go, and nothing is sent.
func leave() -> void:
	if not _active:
		return
	if _tool.is_active():
		_cancel_drag()
	_active = false
	_handles.visible = false
	_handles.end_press()
	_ghost.hide_ghost()
	_card.hide_card()
	_selected = -1
	_hovering = -1
	_design_id = ""
	_session = null
	_commit_started_usec = -1
	if _section != null and is_instance_valid(_section):
		_section.clear()
	_refresh_ribbon()


## The ribbon's Edit design command. It derives the design of a selected import that has none, leaves edit mode when it is on, and
## enters edit mode on the selected design otherwise.
func on_command(id: StringName) -> void:
	match id:
		Ribbon.CMD_DRAW_DESIGN:
			if _draw.is_active():
				_draw.cancel()
			else:
				start_drawing()
			_refresh_ribbon()
			return
		Ribbon.CMD_IMPORT_CSV:
			_csv.open_import(_active_or_selected_design())
			return
		Ribbon.CMD_EXPORT_CSV:
			var design := _active_or_selected_design()
			if not design.is_empty():
				_csv.open_export(design)
			return
		Ribbon.CMD_EDIT_DESIGN:
			pass
		_:
			return
	if _draw.is_active():
		_draw.cancel()
	if _active:
		leave()
	elif not _selected_source_id().is_empty():
		await derive_selected()
	else:
		await enter(_selected_design_id())
	_refresh_ribbon()


## Coroutine. Derives an editable design from the selected imported alignment (`design.derive`). On success the design is
## selected; on refusal a dialog lists the report's sentences.
func derive_selected() -> void:
	var source := _selected_source_id()
	if source.is_empty():
		return
	var envelope: IpcEnvelope = await _request.call("design.derive", {"alignment_id": source})
	if envelope == null or envelope.type != "res":
		EventBus.status_message.emit(String(envelope.error.get("message", "")) if envelope != null else tr("The design could not be derived."))
		return
	var result: Dictionary = envelope.result
	if not bool(result.get("stored", false)):
		_show_refusal(result.get("report", {}))
		return
	Session.selection().select(SelectionState.KIND_ALIGNMENT, String(result.get("design_id", "")))


## Starts the Draw design tool (T-176): edit mode is left first, and the new design is named after the designs there are.
func start_drawing() -> void:
	if _active:
		leave()
	_draw.begin(tr("Design %s") % Fmt.count(_design_count() + 1))
	EventBus.status_message.emit(tr("Click the points of the design; double-click or press Enter to finish."))
	_refresh_ribbon()


## Coroutine. The first step of a scene that a New project's start made (T-176, [method Session.set_pending_start]): the Draw
## design tool for a blank or a template start, or the derived design selected and in edit mode for a COYPU or LandXML start.
func resume_start(start: Dictionary) -> void:
	match String(start.get("kind", "")):
		"draw":
			start_drawing()
		"edit":
			var design_id := String(start.get("design_id", ""))
			if design_id.is_empty():
				return
			Session.selection().select(SelectionState.KIND_ALIGNMENT, design_id)
			await enter(design_id)


func _on_drawn(design_id: String) -> void:
	_refresh_ribbon()
	if design_id.is_empty():
		return
	Session.selection().select(SelectionState.KIND_ALIGNMENT, design_id)
	await enter(design_id)


func _on_draw_refused(sentence: String) -> void:
	EventBus.status_message.emit(sentence)


## A cancelled drawing takes its instruction off the status bar.
func _on_draw_cancelled() -> void:
	EventBus.status_message.emit("")
	_refresh_ribbon()


func _on_csv_done(method: String, result: Dictionary, summary: String) -> void:
	EventBus.status_message.emit(summary)
	if method == "design.import_csv" and bool(result.get("created", false)):
		var design_id := String(result.get("design_id", ""))
		Session.selection().select(SelectionState.KIND_ALIGNMENT, design_id)
		await enter(design_id)


## The design in edit mode, else the selected design; "" when there is none.
func _active_or_selected_design() -> String:
	return _design_id if _active else _selected_design_id()


func _design_count() -> int:
	var count := 0
	for entry: Dictionary in Session.alignments():
		if bool(entry.get("design", false)):
			count += 1
	return count


## Coroutine. Sends one edit to the selected design: the Inspector's, the handles' or the keys'. Its reply is returned; a refusal
## shows the sentence in the status line.
func send_edit(edit: Dictionary) -> IpcEnvelope:
	var envelope := await send_quiet(edit)
	if envelope != null and envelope.type != "res":
		EventBus.status_message.emit(String(envelope.error.get("message", "")))
	return envelope


## Coroutine. The same as [method send_edit] without the status line: the Inspector shows its own refusal under the field.
func send_quiet(edit: Dictionary) -> IpcEnvelope:
	if _design_id.is_empty():
		return null
	return await _request.call("design.edit", {"design_id": _design_id, "edit": edit, "keep_chainage": _keep})


## Esc and Delete. Esc cancels a drag first, and otherwise leaves edit mode; Delete removes the selected inner PI. A text field that
## has the focus keeps its keys.
func _input(event: InputEvent) -> void:
	if not (event is InputEventKey):
		return
	var key := event as InputEventKey
	if not key.pressed or key.echo or _text_field_has_focus():
		return
	if _draw.is_active():
		if _draw.handle_key(key):
			get_viewport().set_input_as_handled()
			_refresh_ribbon()
		return
	if not _active:
		return
	if key.keycode == KEY_ESCAPE:
		if _tool.is_active():
			_cancel_drag()
		else:
			leave()
		get_viewport().set_input_as_handled()
	elif key.keycode == KEY_DELETE and not _tool.is_active() and _selected >= 0 and _session != null:
		if not _session.is_end_pi(_selected):
			get_viewport().set_input_as_handled()
			_delete_selected()


func _process(_delta: float) -> void:
	if _tool != null and _tool.is_active():
		_tool.pump()


func _on_handle_pressed(index: int, screen: Vector2, _ctrl: bool, _shift: bool) -> void:
	if not _active or _tool.is_active() or _session == null:
		return
	var hit: Variant = _handles.plane_point(screen, _session.world_position(index).y)
	if hit == null:
		_handles.end_press()
		return
	_selected = index
	_pointer = screen
	_drag_height = _session.world_position(index).y
	_drag_start_hit = hit
	_tool.begin(_design_id, index, _session.plan_e(index), _session.plan_n(index), _keep)
	_handles.set_selected(index)
	_refresh_section()


func _on_dragged(screen: Vector2) -> void:
	if not _tool.is_active():
		return
	_pointer = screen
	var hit: Variant = _handles.plane_point(screen, _drag_height)
	if hit == null:
		return
	var moved: Vector3 = hit - _drag_start_hit
	_tool.set_pointer(Vector2(moved.x, -moved.z), _constraint_direction())
	_handles.move_marker(_selected, _session.world_position(_selected) + Vector3(moved.x, 0.0, moved.z))
	_card.follow(screen, _world_size())
	_tool.pump()


func _on_released(_screen: Vector2) -> void:
	if not _tool.is_active():
		return
	await _commit_drag()


func _on_segment_pressed(segment: int, screen: Vector2) -> void:
	if not _active or _tool.is_active() or _session == null:
		return
	var fraction := _handles.segment_fraction(segment, screen)
	var e := lerpf(_session.plan_e(segment), _session.plan_e(segment + 1), fraction)
	var n := lerpf(_session.plan_n(segment), _session.plan_n(segment + 1), fraction)
	await send_edit({
		"kind": "insert_pi",
		"index": segment + 1,
		"pi": {"e": e, "n": n, "radius": null, "entry": null, "exit": null, "locks": []},
	})


func _on_hovered(index: int, screen: Vector2) -> void:
	_hovering = index
	_handles.set_hover(index)
	if _tool.is_active() or _session == null:
		return
	if index < 0:
		_card.hide_card()
		return
	var pi := _session.pi(index)
	var detail := _session.pi_detail(index)
	var lines := PackedStringArray()
	if pi.get("radius") != null:
		lines.append(tr("R %s") % Fmt.length_m(float(pi["radius"])))
	if detail.get("deflection_rad") != null:
		lines.append(tr("Deflection %s°") % Fmt.number(rad_to_deg(float(detail["deflection_rad"])), 2))
	_card.show_lines(tr("PI %d") % index, lines)
	_card.follow(screen, _world_size())


func _on_preview_reply(_seq: int, envelope: IpcEnvelope) -> void:
	var reply: Dictionary = envelope.result
	var index := _tool.index()
	var issues: Array = reply.get("issues", [])
	if not bool(reply.get("feasible", true)):
		if _last_polyline.size() >= 2:
			_ghost.show_polyline(_last_polyline, true)
		_card.show_refusal(_first_sentence(issues))
		return
	var positions: PackedVector3Array = envelope.blobs.get("position", PackedVector3Array())
	_last_polyline = positions
	_ghost.show_polyline(positions, false)
	_ghost_updates += 1
	_card.show_preview(reply, &"pi", index)


func _on_keep_toggled(on: bool) -> void:
	_keep = on
	_card.set_keep_chainage(on)
	if _section != null and is_instance_valid(_section):
		_section.set_keep_chainage(on)


func _on_inspector_rebuilt(_kind: StringName, id: String) -> void:
	_section = null
	if not _active or _session == null or id != _design_id:
		return
	_attach_section()


func _on_document_changed(change: Dictionary) -> void:
	if not _active or _design_id.is_empty():
		return
	if not _touches_design(change):
		return
	if (change.get("removed", []) as Array).has(_design_id):
		leave()
		return
	_pending_change = change
	if _patching:
		_patch_again = true
		return
	await _run_patch()


func _run_patch() -> void:
	_patching = true
	while true:
		var change := _pending_change
		_pending_change = {}
		_patch_again = false
		await _apply_change(change)
		if not _patch_again or not _active:
			break
	_patching = false


## Coroutine. Brings the session, the frame table and the track to a change the backend made: a span patch when the change names
## one span of this design, and a full reload otherwise (an undo or a redo, which the backend describes without spans).
func _apply_change(change: Dictionary) -> void:
	if _session == null or not _active or not await _session.refresh(_request) or not _active:
		return
	var revision := int(change.get("revision", _applied_revision))
	var spans := _spans_of(change)
	var patched := false
	if spans.size() == 1 and not bool(change.get("full", false)):
		patched = await _patch_span(spans[0])
	if not patched and _active:
		patched = await _reload_all()
	if not patched or not _active:
		return
	_applied_revision = revision
	_handles.rebuild(_session, _table)
	_refresh_section()
	if _commit_started_usec >= 0:
		_last_commit_ms = float(Time.get_ticks_usec() - _commit_started_usec) / 1000.0
		_commit_started_usec = -1
		_ghost.hide_ghost()


## Coroutine. Patches the span `span` (a `SpanDTO` dictionary) into the frame table and refetches the track chunks it touches (ADR
## 0013 §7). The frame table is fetched for the span only, and for the tail too when the length changed, so the patched table
## equals a full fetch.
func _patch_span(span: Dictionary) -> bool:
	var low := float(span.get("after_start", span.get("before_start", 0.0)))
	var before_end := float(span.get("before_end", 0.0))
	var after_end := float(span.get("after_end", 0.0))
	var delta := float(span.get("delta", 0.0))
	var keep_tail := not DesignPatch.changes_length(delta)
	var params := {"alignment_id": _design_id, "spacing_m": SPACING_M, "station_from": low}
	if keep_tail:
		params["station_to"] = after_end
	var fresh: IpcEnvelope = await _request.call("alignment.frame_table", params)
	if fresh == null or fresh.type != "res" or _frames == null:
		return false
	var patched := DesignPatch.splice(_frames, fresh, low, before_end, keep_tail)
	_frames = patched
	_table = AlignmentTable.from_envelope(patched)
	var after := INF
	if not keep_tail and not _keep:
		after = before_end
	var chunks: Array = await Session.fetch_track_mesh_chunks(_design_id)
	var pages: Array = []
	for index in DesignPatch.chunks_overlapping(chunks, low, after_end, after):
		var page := await Session.fetch_track_mesh(_design_id, index)
		if page == null:
			return false
		pages.append(page)
	var corridor: Object = _main.corridor()
	corridor.rebuild_chunks(_table, pages)
	_main.camera_manager().update_table(_table)
	return true


## Coroutine. Reads the whole frame table again and builds the track for it: the fallback when a change names no span.
func _reload_all() -> bool:
	var envelope: IpcEnvelope = await _request.call("alignment.frame_table", _full_params(_design_id))
	if envelope == null or envelope.type != "res":
		return false
	_frames = envelope
	_table = AlignmentTable.from_envelope(envelope)
	await _show_design_track(false)
	return _active


## Coroutine. Builds the track of the design. Entering edit mode binds the cameras to it (`bind`); a reload after an undo gives them the
## new table only, so the view stays where the user put it.
func _show_design_track(bind: bool = true) -> void:
	var corridor: Object = _main.corridor()
	await corridor.build(_design_id, _table)
	if bind:
		_main.camera_manager().bind_corridor(corridor, _table)
	else:
		_main.camera_manager().update_table(_table)


## Coroutine. The drag's release: one `design.edit` at the newest pointer state. A refusal removes the ghost and shows the
## sentence; a success is patched when its `document.changed` arrives.
func _commit_drag() -> void:
	_commit_started_usec = Time.get_ticks_usec()
	var envelope := await _tool.release()
	_handles.end_press()
	_card.hide_card()
	if envelope == null:
		_ghost.hide_ghost()
		_commit_started_usec = -1
		return
	if envelope.type != "res":
		_ghost.hide_ghost()
		_commit_started_usec = -1
		EventBus.status_message.emit(String(envelope.error.get("message", "")))


func _cancel_drag() -> void:
	_tool.cancel()
	_ghost.hide_ghost()
	_card.hide_card()
	_handles.end_press()
	_handles.reset_marker(_selected)
	_commit_started_usec = -1


## Coroutine. Deletes the selected inner PI; the end PIs cannot be deleted (their Delete is disabled in the Inspector).
func _delete_selected() -> void:
	if _session != null and _selected >= 0 and not _session.is_end_pi(_selected):
		await send_edit({"kind": "delete_pi", "index": _selected})


func _attach_section() -> void:
	if not _active or _session == null or _shell == null:
		return
	var content := _shell.inspector_panel().content()
	if content == null:
		return
	_section = DesignInspectorSection.new()
	_section.bind(Callable(self, "send_quiet"))
	_section.keep_chainage_toggled.connect(_on_keep_toggled)
	content.add_child(_section)
	_refresh_section()


func _refresh_section() -> void:
	if _section == null or not is_instance_valid(_section) or _session == null:
		return
	if _selected < 0:
		_section.clear()
	else:
		_section.show_pi(_session, _selected)
	_section.set_keep_chainage(_keep)


func _constraint_direction() -> Vector2:
	if _session == null or _selected < 0:
		return Vector2.ZERO
	var count := _session.pi_count()
	if Input.is_key_pressed(KEY_SHIFT) and _selected > 0:
		return _session.plan_offset(_selected - 1, _selected)
	if Input.is_key_pressed(KEY_CTRL) and _selected < count - 1:
		return _session.plan_offset(_selected, _selected + 1)
	return Vector2.ZERO


func _show_refusal(report: Dictionary) -> void:
	var sentences := PackedStringArray()
	for line in report.get("unrepresented", []):
		sentences.append(String(line))
	for line in report.get("element_report", []):
		sentences.append(String(line))
	var dialog := AcceptDialog.new()
	dialog.title = tr("Derive design")
	dialog.dialog_text = "\n".join(sentences) if not sentences.is_empty() else tr("This alignment cannot be expressed as a design.")
	_main.add_child(dialog)
	dialog.confirmed.connect(dialog.queue_free)
	dialog.canceled.connect(dialog.queue_free)
	dialog.popup_centered()


## The Edit design command follows the selection: it reads Derive design… for an import with no design, and is enabled when the
## selection is a design, an import that has one, or an import with none.
func _refresh_ribbon() -> void:
	if _shell == null or _shell.ribbon() == null:
		return
	var ribbon := _shell.ribbon()
	var edit := ribbon.button(Ribbon.CMD_EDIT_DESIGN)
	if edit == null:
		return
	var deriving := not _active and not _selected_source_id().is_empty()
	if deriving:
		ribbon.relabel(Ribbon.CMD_EDIT_DESIGN, tr("Derive design…"), tr("Make an editable design from the selected imported alignment. The import itself is kept."))
	else:
		ribbon.relabel(Ribbon.CMD_EDIT_DESIGN, tr("Edit design"), tr("Edit the selected alignment design: drag a PI in the 3D view, or type its values in the Inspector. Esc leaves."))
	ribbon.set_checked(Ribbon.CMD_EDIT_DESIGN, _active)
	edit.disabled = not _active and _selected_design_id().is_empty() and _selected_source_id().is_empty()
	if ribbon.button(Ribbon.CMD_DRAW_DESIGN) != null:
		ribbon.set_checked(Ribbon.CMD_DRAW_DESIGN, _draw.is_active())
	var export := ribbon.button(Ribbon.CMD_EXPORT_CSV)
	if export != null:
		export.disabled = _active_or_selected_design().is_empty()


## The design the selection names: the selected design itself, or the design derived from the selected import; "" when there is none.
func _selected_design_id() -> String:
	var id := _selected_id()
	if id.is_empty():
		return ""
	for entry: Dictionary in Session.alignments():
		if not bool(entry.get("design", false)):
			continue
		if String(entry.get("alignment_id", "")) == id:
			return id
		if String(entry.get("source_alignment_id", "")) == id:
			return String(entry.get("alignment_id", ""))
	return ""


## The imported alignment the selection names, when it has no design yet; "" otherwise.
func _selected_source_id() -> String:
	var id := _selected_id()
	if id.is_empty() or not _is_import(id):
		return ""
	return "" if not _selected_design_id().is_empty() else id


func _selected_id() -> String:
	if Session.selection().kind() != SelectionState.KIND_ALIGNMENT:
		return ""
	return Session.selection().id()


func _is_import(id: String) -> bool:
	for entry: Dictionary in Session.alignments():
		if String(entry.get("alignment_id", "")) == id:
			return not bool(entry.get("design", false))
	return false


func _spans_of(change: Dictionary) -> Array:
	var found: Array = []
	for span: Dictionary in change.get("spans", []):
		if String(span.get("alignment_id", "")) == _design_id:
			found.append(span)
	return found


func _touches_design(change: Dictionary) -> bool:
	for key in ["added", "changed", "removed"]:
		if (change.get(key, []) as Array).has(_design_id):
			return true
	return bool(change.get("full", false))


func _full_params(design_id: String) -> Dictionary:
	return {"alignment_id": design_id, "spacing_m": SPACING_M}


func _active_camera() -> Camera3D:
	return _main.camera_manager().active_camera() if _main != null else null


func _world_size() -> Vector2:
	return Vector2(_world.size) if _world != null else Vector2.ZERO


func _text_field_has_focus() -> bool:
	var focus := get_viewport().gui_get_focus_owner()
	return focus is LineEdit


func _first_sentence(issues: Array) -> String:
	for issue: Dictionary in issues:
		return String(issue.get("sentence", ""))
	return tr("The edit is not possible.")
