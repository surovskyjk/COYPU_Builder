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
##
## Derived parallel tracks (T-178, ADR 0015 §8): "Add parallel track…" derives one from the design in edit mode or the selected one.
## The tracks related to the design in edit mode are drawn beside it ([ParallelTracks]): those derived from it, and the design it is
## derived from. After a command, every alignment its spans name is patched through the same span path. A derived track's own handles
## are locked, its Inspector section is its spacing rule with Detach, and the readout card over its PI gives the reference's station
## there (`design.reference_station`).

## Emitted when the track chunks of a span patch are in ([method _run_track_job]).
signal track_job_done
## Emitted when a tail refresh has rebuilt its last chunk ([method _refresh_tail]); not when it was superseded.
signal tail_refresh_done

signal edit_mode_entered(design_id: String)
signal edit_mode_left()
## The design in edit mode is a junction's generated leg, or no longer is (T-188): `reason` is the sentence its locked handles show, or
## "". The composition root locks the profile's VPI handles with it.
signal leg_lock_changed(reason: String)

const SPACING_M := 1.0
## The first view of an empty project (T-299): this many of the template's radii each way from the base point, or of
## [constant EMPTY_VIEW_RADIUS_M] without a template.
const EMPTY_VIEW_RADII := 1.5
const EMPTY_VIEW_RADIUS_M := 300.0
## The most blob bytes one `alignment.track_mesh` reply of a span patch carries: half the socket's 16 MiB inbound buffer (F17).
const TRACK_PAGE_BYTES := 8 * 1024 * 1024
## The most blob bytes one reply of a tail refresh carries (T-185 round 3): a few chunks, so that decoding a reply does not stall a frame
## the way an 8 MiB one does (about 45 ms).
const TAIL_PAGE_BYTES := 1024 * 1024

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
var _entry := 0  # counts what enters and leaves edit mode, so an entry that waited knows whether it is still the last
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
var _commit_stages: Dictionary = {}
var _last_commit_stages: Dictionary = {}
var _last_polyline := PackedVector3Array()
var _ghost_updates := 0
var _patching := false
var _patch_again := false
var _track_job_busy := false
var _track_job_pages: Variant = null
var _track_job_chunk_count := -1
var _track_job_chunks: Array = []
var _track_job_fetched: Array[int] = []
var _tail_generation := 0
var _tail_busy := false
var _last_tail_ms := -1.0
var _last_tail_chunks := 0
var _pending_change: Dictionary = {}
var _hovering := -1
var _draw := DrawDesignTool.new()
var _draw_readout := DrawReadout.new()  # the length and the radius that fits, at the pointer (T-299)
var _draw_refusal := ""  # the refusal the status bar shows until the points change
var _csv: CsvDesignDialog
var _from_line := LineDesignTool.new()  # a drawn line made a design (T-283)
var _move_drawing := DrawingMoveTool.new()  # an attached drawing moved by picked points (T-283)
var _ground: TerrainOcclusion  # the shown terrain, which a click on a draped drawing meets
var _selected_vpi := -1
var _escape_handler := Callable()
var _parallel := ParallelTracks.new()
var _parallel_dialog: ParallelTrackDialog
var _derive_dialog: DeriveDialog
var _derived_section: DerivedTrackSection
var _hover_seq := 0
var _cross_reference: Dictionary = {}
var _leg_lock := ""  # the sentence of the locked handles (a junction leg's, T-188, or a derived track's, T-199), or ""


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
	EventBus.tool_started.connect(_on_tool_started)
	_handles.pressed.connect(_on_handle_pressed)
	_handles.dragged.connect(_on_dragged)
	_handles.released.connect(_on_released)
	_handles.segment_pressed.connect(_on_segment_pressed)
	_handles.hovered.connect(_on_hovered)
	_card.keep_chainage_toggled.connect(_on_keep_toggled)
	_world.add_child(_draw)
	_draw.setup(_handles, _request)
	_draw.created.connect(_on_draw_created)
	_draw.refused.connect(_on_draw_refused)
	_draw.cancelled.connect(_on_draw_cancelled)
	_draw.points_changed.connect(_on_draw_points_changed)
	_draw_readout.setup(_draw, _world, func(method: String, params: Dictionary) -> IpcEnvelope: return await _request.call(method, params))
	add_child(_draw_readout)
	_world.add_child(_from_line)
	var line_dialog := LineDesignDialog.new()
	(_shell if _shell != null else self as Node).add_child(line_dialog)
	var requester := func(method: String, params: Dictionary) -> IpcEnvelope: return await _request.call(method, params)
	var ground_t := func(from: Vector3, direction: Vector3, max_t: float) -> float: return _ground.hit_t(from, direction, max_t) if _ground != null else INF
	_from_line.setup(_handles, requester, line_dialog, ground_t)
	_world.add_child(_move_drawing)
	var move_dialog := DrawingMoveDialog.new()
	move_dialog.requester = requester
	(_shell if _shell != null else self as Node).add_child(move_dialog)
	_move_drawing.setup(_handles, move_dialog, ground_t)
	if _shell != null and _shell.layers_panel() != null:
		_shell.layers_panel().move_drawing_requested.connect(start_moving_drawing)
		_shell.layers_panel().line_design_requested.connect(start_line_design)
		_move_drawing.move_accepted.connect(func(source_id: String, placement: Array) -> void:
			_shell.layers_panel().dxf_files().refresh(source_id, {"placement": placement}))
	_from_line.created.connect(_on_line_design_made)
	_csv = CsvDesignDialog.new()
	# Under the shell, the dialog takes the preset's theme.
	(_shell if _shell != null else self as Node).add_child(_csv)
	_csv.requester = func(method: String, params: Dictionary) -> IpcEnvelope:
		return await _request.call(method, params)
	_csv.done.connect(_on_csv_done)
	_parallel.set_request(_request)
	_parallel.set_camera_source(Callable(self, "_active_camera"))
	_parallel.set_generation_source(func() -> int: return _tail_generation)
	_world.add_child(_parallel)
	_handles.locked_pressed.connect(_on_locked_pressed)
	_parallel_dialog = ParallelTrackDialog.new()
	(_shell if _shell != null else self as Node).add_child(_parallel_dialog)
	_parallel_dialog.requester = func(method: String, params: Dictionary) -> IpcEnvelope:
		return await _request.call(method, params)
	_parallel_dialog.added.connect(_on_parallel_added)
	_derive_dialog = DeriveDialog.new()
	(_shell if _shell != null else self as Node).add_child(_derive_dialog)
	_derive_dialog.requester = func(method: String, params: Dictionary) -> IpcEnvelope:
		return await _request.call(method, params)
	_derive_dialog.derived.connect(_on_derived)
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
	_parallel.set_request(_request)


func is_active() -> bool:
	return _active


func design_id() -> String:
	return _design_id


func session() -> DesignSession:
	return _session


func selected() -> int:
	return _selected


## Selects PI `index` of the edited design, as a click on its handle does.
func select_pi(index: int) -> void:
	if not _active or _session == null or index < 0 or index >= _session.pi_count():
		return
	_selected = index
	_selected_vpi = -1
	_handles.set_selected(index)
	_refresh_section()


## The Inspector's section of the selected PI or VPI.
func section() -> DesignInspectorSection:
	return _section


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


## The terrain a click on a draped drawing meets (T-283). Without one, a click meets the plane at the base point's height.
func set_ground(ground: TerrainOcclusion) -> void:
	_ground = ground


## Starts making a design from a line of an attached drawing (T-283): the next click picks the line.
func start_line_design(_source_id: String = "") -> void:
	_draw.cancel()
	_move_drawing.cancel()
	if _active:
		leave()
	_from_line.begin()


## Starts moving the attached drawing `source_id` by picked points (T-283).
func start_moving_drawing(source_id: String) -> void:
	_draw.cancel()
	_from_line.cancel()
	if _active:
		leave()
	_move_drawing.begin(source_id)


func drawing_move_tool() -> DrawingMoveTool:
	return _move_drawing


## The tool that makes a design from a line of an attached drawing (T-283).
func line_design_tool() -> LineDesignTool:
	return _from_line


## The read-out at the pointer while drawing (T-299).
func draw_readout() -> DrawReadout:
	return _draw_readout


## The dialog of Import CSV… and Export CSV… (T-176).
func csv_dialog() -> CsvDesignDialog:
	return _csv


## The tracks drawn beside the design in edit mode (T-178).
func parallel_tracks() -> ParallelTracks:
	return _parallel


## The dialog of Add parallel track… (T-178).
func parallel_dialog() -> ParallelTrackDialog:
	return _parallel_dialog


## The dialog of Derive design…, with its position tolerance (T-256).
func derive_dialog() -> DeriveDialog:
	return _derive_dialog


## The Inspector's section of a derived track (T-178), or null before edit mode attached one.
func derived_section() -> DerivedTrackSection:
	return _derived_section


## The station cross-reference the readout card shows (T-178): `index`, `station` (the derived track's) and `reference_station`;
## empty when the card shows none (the pointer left the handle, or edit mode ended).
func cross_reference() -> Dictionary:
	return _cross_reference


func last_commit_ms() -> float:
	return _last_commit_ms


## The stages of the last commit, each the milliseconds from the release to its end (T-185): `document_changed`, `design_get`,
## `frame_table`, `corridor` and `handles`, and beside the design and the frame table, `chunk_list` and `track_pages`. The section's
## refresh runs from `handles` to `section`, and the spans of the tracks beside the design from `section` to `parallel` (T-196), which
## ends at [method last_commit_ms].
func last_commit_stages() -> Dictionary:
	return _last_commit_stages


func _mark_stage(stage: String) -> void:
	if _commit_started_usec >= 0:
		_commit_stages[stage] = float(Time.get_ticks_usec() - _commit_started_usec) / 1000.0


## Whether a tail refresh is running: the chunks between a span patch's span and its new last chunk, rebuilt after the commit when
## the length changed and the chainage is kept ([method _refresh_tail]).
func is_refreshing_tail() -> bool:
	return _tail_busy


## The milliseconds from the last committed drag's release to the end of its tail refresh; -1 before one ended.
func last_tail_ms() -> float:
	return _last_tail_ms


## How many chunks the last tail refresh that ended rebuilt.
func last_tail_chunks() -> int:
	return _last_tail_chunks


## Whether a change of the document is still being brought into the view (a span patch or a reload).
func is_patching() -> bool:
	return _patching


## The number of preview replies drawn as a new ghost. A refused preview only turns the last ghost the warning colour and is not counted.
func ghost_updates() -> int:
	return _ghost_updates


## Enters edit mode on the design `design_id`: its session, its frame table, the track drawn for it, and the handles. Returns
## false, and leaves edit mode as it was, when the backend refuses to read the design. It takes some frames, and also returns false when
## the user leaves or enters another design meanwhile: that one owns the handles then.
func enter(design_id: String) -> bool:
	if design_id.is_empty():
		return false
	leave()
	var entry := _entry
	_supersede_tail()
	var session := DesignSession.new(design_id)
	var was_read: bool = await session.refresh(_request)
	if entry != _entry:
		return false
	if not was_read:
		EventBus.status_message.emit(tr("The design could not be read."))
		return false
	var envelope: IpcEnvelope = await _request.call("alignment.frame_table", _full_params(design_id))
	if entry != _entry:
		return false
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
	if entry != _entry:
		return false
	_apply_lock()
	_handles.rebuild(_session, _table)
	_handles.visible = true
	_selected = -1
	_handles.set_selected(-1)
	_attach_section()
	_refresh_ribbon()
	edit_mode_entered.emit(design_id)
	await _sync_parallel({})
	return true


## Leaves edit mode: an edit in progress is cancelled, the handles and the ghost go, and nothing is sent. A design that is still being
## opened is not opened any more.
func leave() -> void:
	_entry += 1
	if not _active:
		return
	if _tool.is_active():
		_cancel_drag()
	_supersede_tail()
	_active = false
	_handles.visible = false
	_handles.end_press()
	_ghost.hide_ghost()
	_card.hide_card()
	_selected = -1
	_selected_vpi = -1
	_hovering = -1
	_design_id = ""
	_session = null
	_commit_started_usec = -1
	_hover_seq += 1
	_cross_reference = {}
	_parallel.clear()
	_handles.set_locked("")
	if not _leg_lock.is_empty():
		_leg_lock = ""
		leg_lock_changed.emit("")
	if _section != null and is_instance_valid(_section):
		_section.clear()
	if _derived_section != null and is_instance_valid(_derived_section):
		_derived_section.clear()
	_refresh_ribbon()
	edit_mode_left.emit()


## Esc's other owner (T-175): the profile's VPI drag. `handler` is a Callable `() -> bool` that cancels a drag of its own and returns
## true when it had one; Esc then stays in edit mode.
func set_escape_handler(handler: Callable) -> void:
	_escape_handler = handler


## Shows the VPI `index` in the Inspector (T-175: the profile selected it); -1 clears it. A PI selected in the 3D view is deselected.
func select_vpi(index: int) -> void:
	if not _active:
		return
	_selected_vpi = index
	if index >= 0:
		_selected = -1
		_handles.set_selected(-1)
	_refresh_section()


func selected_vpi() -> int:
	return _selected_vpi


## The ribbon's Edit design command. For a selected import that has no design it opens Derive design… (T-256); it leaves edit mode when
## it is on, and enters edit mode on the selected design otherwise.
func on_command(id: StringName) -> void:
	match id:
		Ribbon.CMD_DRAW_DESIGN:
			if _draw.is_active():
				_draw.cancel()
			elif Session.project_id().is_empty() and _shell != null:
				# T-299: there is nothing to draw in yet. A blank or a template start begins drawing in the new project.
				_shell.project_files().new_project()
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
		Ribbon.CMD_ADD_PARALLEL:
			var reference := _active_or_selected_design()
			if not reference.is_empty():
				await _parallel_dialog.open_for(reference)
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
		_derive_dialog.open_for(_selected_source_id())
	else:
		await enter(_selected_design_id())
	_refresh_ribbon()


## Coroutine. Derives an editable design from the selected imported alignment (`design.derive`) at the default tolerance, with no
## dialog (the capture driver and the tests; the ribbon opens Derive design…). On success the design is selected; on refusal a dialog lists the report's sentences.
func derive_selected() -> void:
	var source := _selected_source_id()
	if source.is_empty():
		return
	var envelope: IpcEnvelope = await _request.call("design.derive", {"alignment_id": source})
	if envelope == null or envelope.type != "res":
		EventBus.status_message.emit(Messages.of_error(envelope.error) if envelope != null else tr("The design could not be derived."))
		return
	var result: Dictionary = envelope.result
	if not bool(result.get("stored", false)):
		_show_refusal(result.get("report", {}))
		return
	Session.selection().select(SelectionState.KIND_ALIGNMENT, String(result.get("design_id", "")))


func _on_derived(design_id: String, _result: Dictionary) -> void:
	Session.selection().select(SelectionState.KIND_ALIGNMENT, design_id)
	_refresh_ribbon()


## Starts the Draw design tool (T-176): edit mode is left first, and the new design is named after the designs there are.
func start_drawing() -> void:
	_from_line.cancel()
	_move_drawing.cancel()
	leave()
	var empty := Session.alignments().is_empty()
	_draw.begin(tr("Design %s") % Fmt.count(_design_count() + 1))
	_draw_readout.begin()
	EventBus.status_message.emit(_draw_instruction())
	_refresh_ribbon()
	if empty:
		_frame_empty_project()


static func _draw_instruction() -> String:
	return TranslationServer.translate("Click the points of the design; double-click or press Enter to finish.")


## Coroutine. The first view of an empty project (T-299): from above, wide enough for a curve of the template's radius with its tangents.
func _frame_empty_project() -> void:
	if _main == null or _shell == null:
		return
	var manager: CameraManager = _main.camera_manager()
	if manager == null or manager.mode() != CameraManager.Mode.ORBIT:
		return
	var envelope: IpcEnvelope = await _request.call("design.fit_points", {})
	var radius: Variant = envelope.result.get("radius_m") if envelope != null and envelope.type == "res" else null
	if not _draw.is_active() or _draw.point_count() > 0:
		return
	var half := EMPTY_VIEW_RADII * (float(radius) if radius != null else EMPTY_VIEW_RADIUS_M)
	var orbit := manager.camera_for(CameraManager.Mode.ORBIT).get_parent() as OrbitCamera
	orbit.set_view(0.0, OrbitCamera.MAX_PITCH, orbit.distance())
	manager.fly_to_span(
		PackedFloat64Array([-half, 0.0, half]), PackedFloat64Array([half, 0.0, -half]),
		_shell.framing_offset_px(), _shell.free_view_rect().size, _shell.view_rect().size,
	)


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
	_draw_refusal = ""
	_refresh_ribbon()
	if design_id.is_empty():
		return
	Session.selection().select(SelectionState.KIND_ALIGNMENT, design_id)
	await enter(design_id)


## The Draw design tool made its design: the status bar names it and gives its length (T-299).
func _on_draw_created(design_id: String) -> void:
	var design_name := _draw.design_name()
	EventBus.status_message.emit("")
	await _on_drawn(design_id)
	if _active and _design_id == design_id and _table != null:
		EventBus.status_message.emit(tr("%s made, %s.") % [design_name, Fmt.length_m(_table.station_end() - _table.station_start(), 0)])


## A refusal goes once a point is placed or removed: its cause is gone, or the read-out says what is left of it.
func _on_draw_points_changed(_count: int) -> void:
	if not _draw_refusal.is_empty():
		_draw_refusal = ""
		EventBus.status_message.emit(_draw_instruction())


func _on_line_design_made(design_id: String, result: Dictionary) -> void:
	EventBus.status_message.emit(tr("Made the design. It lies within %s of the line.") % LineDesignDialog.deviation_text(float(result.get("deviation_m", 0.0))))
	await _on_drawn(design_id)


func _on_draw_refused(sentence: String) -> void:
	_draw_refusal = sentence
	EventBus.status_message.emit(sentence)


## A cancelled drawing takes its instruction off the status bar.
func _on_draw_cancelled() -> void:
	EventBus.status_message.emit("")
	_refresh_ribbon()


## A parallel track was added: it is selected and opened in edit mode, where its spacing rule is in the Inspector and its reference is
## drawn beside it.
func _on_parallel_added(design_id: String, _reference_id: String) -> void:
	EventBus.status_message.emit(tr("Added the parallel track."))
	if design_id.is_empty():
		return
	Session.selection().select(SelectionState.KIND_ALIGNMENT, design_id)
	await enter(design_id)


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
		EventBus.status_message.emit(Messages.of_error(envelope.error))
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
	if _from_line.handle_key(key) or _move_drawing.handle_key(key):
		get_viewport().set_input_as_handled()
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
		elif not (_escape_handler.is_valid() and bool(_escape_handler.call())):
			leave()
		get_viewport().set_input_as_handled()
	elif key.keycode == KEY_DELETE and not _tool.is_active() and _selected >= 0 and _session != null and not _session.is_locked():
		if not _session.is_end_pi(_selected):
			get_viewport().set_input_as_handled()
			_delete_selected()


func _process(_delta: float) -> void:
	if _tool != null and _tool.is_active():
		_tool.pump()


## Another tool started: a drag in progress ends, as Esc would, and sends nothing (T-199 item 18).
func _on_tool_started(owner: Object) -> void:
	if owner != self and _tool != null and _tool.is_active():
		_cancel_drag()


func _on_handle_pressed(index: int, screen: Vector2, _ctrl: bool, _shift: bool) -> void:
	if not _active or _tool.is_active() or _session == null or _session.is_locked():
		return
	var height := Origin.local_of(_session.world_position64(index)).y
	var hit: Variant = _handles.plane_point(screen, height)
	if hit == null:
		_handles.end_press()
		return
	_selected = index
	_selected_vpi = -1
	_pointer = screen
	_drag_height = height
	_drag_start_hit = hit
	EventBus.tool_started.emit(self)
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
	_handles.move_marker(_selected, Origin.offset64(_session.world_position64(_selected), Vector3(moved.x, 0.0, moved.z)))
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
	_hover_seq += 1
	_cross_reference = {}
	_handles.set_hover(index)
	if _tool.is_active() or _session == null:
		return
	if index < 0:
		_card.hide_card()
		return
	if _handles.is_locked():
		await _show_derived_card(index, screen)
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


## A press on a locked handle of a derived track starts no drag: the card shows why, and the status line says it too.
func _on_locked_pressed(index: int, screen: Vector2) -> void:
	EventBus.status_message.emit(_handles.lock_reason())
	_hover_seq += 1
	await _show_derived_card(index, screen)


## Coroutine. The readout card over PI `index` of a derived track: the handle's tooltip, the PI's station, and the station of the
## reference there, which the backend maps (`design.reference_station`). A reply that arrives after the pointer moved on is dropped.
func _show_derived_card(index: int, screen: Vector2) -> void:
	var title := tr("PI %d") % index
	var lines := PackedStringArray([_handles.lock_reason()])
	var station: Variant = _session.pi_detail(index).get("station_m")
	if station != null:
		lines.append(tr("Station %s") % Fmt.station(float(station)))
	_card.show_lines(title, lines, false)
	_card.follow(screen, _world_size())
	# A junction's leg (T-188) follows its junction, not a reference: there is no reference station to read.
	if station == null or not _session.is_derived():
		return
	var seq := _hover_seq
	var envelope: IpcEnvelope = await _request.call("design.reference_station", {"design_id": _design_id, "stations": [float(station)]})
	if seq != _hover_seq or not _active or envelope == null or envelope.type != "res":
		return
	var mapped: Array = envelope.result.get("stations", [])
	if mapped.is_empty():
		return
	_cross_reference = {"index": index, "station": float(station), "reference_station": float(mapped[0])}
	lines.append(tr("Reference station %s") % Fmt.station(float(mapped[0])))
	_card.show_lines(title, lines, false)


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
	if not _touches_design(change) and not _touches_parallel(change):
		return
	if (change.get("removed", []) as Array).has(_design_id):
		leave()
		return
	if _touches_design(change):
		_supersede_tail()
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
## one span of this design, and a full reload otherwise (an undo or a redo, which the backend describes without spans). The tracks drawn
## beside it follow (T-178): each one the change names is patched by its own span, or read again. The commit counts done once the
## design's span and the span of each track beside it are drawn (T-196); the chunks after a span whose stations moved are read again
## after it, the design's by [method _refresh_tail] and a derived track's by its own refresh, both superseded by a newer change.
func _apply_change(change: Dictionary) -> void:
	_mark_stage("document_changed")
	if _session == null or not _active:
		return
	var generation := _tail_generation
	var released_usec := -1
	var tail: Array[int] = []
	var touches_design := _touches_design(change)
	var span_patch := false
	if touches_design:
		var spans := _spans_of(change)
		span_patch = spans.size() == 1 and not bool(change.get("full", false))
		if span_patch:
			_run_track_job(spans[0])
	# The span requests of the tracks beside the design go out with the design's own (T-196).
	_parallel.prefetch(change)
	if touches_design:
		var spans := _spans_of(change)
		if not await _session.refresh(_request) or not _active:
			if span_patch:
				await _track_job_result()
			return
		_mark_stage("design_get")
		var revision := int(change.get("revision", _applied_revision))
		var patched := false
		if span_patch:
			patched = await _patch_span(spans[0])
			if patched:
				tail = DesignPatch.tail_chunks(_track_job_chunks, spans[0], _keep, _track_job_fetched)
		if not patched and _active:
			patched = await _reload_all()
		if not patched or not _active:
			return
		_applied_revision = revision
		_apply_lock()
		_handles.rebuild(_session, _table)
		_mark_stage("handles")
		_refresh_section()
		_mark_stage("section")
		released_usec = _commit_started_usec
	var chunks := _track_job_chunks
	var table := _table
	await _sync_parallel(change)
	if not _active:
		return
	_mark_stage("parallel")
	# The commit ends once the tracks beside the design have their spans drawn (T-196); the refreshes after the spans follow it.
	_end_commit()
	if not tail.is_empty() and not _tail_superseded(generation):
		_refresh_tail(chunks, tail, table, released_usec)


## Ends the timing of a committed drag, when one is timed: the commit's time and stages are kept, and the ghost goes.
func _end_commit() -> void:
	if _commit_started_usec < 0:
		return
	_last_commit_ms = float(Time.get_ticks_usec() - _commit_started_usec) / 1000.0
	_last_commit_stages = _commit_stages.duplicate()
	_commit_started_usec = -1
	_ghost.hide_ghost()


## Coroutine. Patches the span `span` (a `SpanDTO` dictionary) into the frame table and refetches the track chunks it touches (ADR
## 0013 §7). The frame table is fetched for the span only, and for the tail too when the length changed, so the patched table
## equals a full fetch. The track chunks were asked for when the change arrived ([method _run_track_job]); their replies are
## awaited here, after the frame table.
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
		await _track_job_result()
		return false
	_mark_stage("frame_table")
	var patched := DesignPatch.splice(_frames, fresh, low, before_end, keep_tail)
	_frames = patched
	_table = AlignmentTable.from_envelope(patched)
	var pages: Variant = await _track_job_result()
	if pages == null:
		return false
	var corridor: Object = _main.corridor()
	corridor.rebuild_chunks(_table, pages, _track_job_chunk_count)
	_mark_stage("corridor")
	_main.camera_manager().update_table(_table)
	return true


## Coroutine, started without `await` when a change names one span (T-185): fetches the track chunks the span changed while the
## design and the frame table are fetched, so the track's round trips run beside theirs. [method _track_job_result] gives the
## replies, and `_track_job_chunk_count` the chunk count after the change. Which chunks: [method DesignPatch.span_chunks].
func _run_track_job(span: Dictionary) -> void:
	_track_job_busy = true
	_track_job_pages = null
	_track_job_chunk_count = -1
	_track_job_chunks = []
	_track_job_fetched = []
	_track_job_pages = await _span_track_pages(span)
	_track_job_busy = false
	track_job_done.emit()


## Coroutine. The replies of the last [method _run_track_job], once they are in; null when it failed or none ran.
func _track_job_result() -> Variant:
	if _track_job_busy:
		await track_job_done
	return _track_job_pages


## Coroutine. The `alignment.track_mesh` replies that carry the track chunks the span `span` changed (T-185): the chunk list, then
## the chunks [method DesignPatch.span_chunks] names by `chunk_indices`, in one request unless they outgrow
## [constant TRACK_PAGE_BYTES]. The chunk list is the backend's, so the client never counts chunks itself (F18); its count is kept in
## `_track_job_chunk_count`. An array of replies, empty when the span touches no chunk; null when a request fails.
func _span_track_pages(span: Dictionary) -> Variant:
	var params := {
		"alignment_id": _design_id, "chunk_length_m": TrackCorridor.CHUNK_LENGTH_M, "spacing_m": TrackCorridor.FRAME_SPACING_M,
	}
	var listing := params.duplicate()
	listing["metadata_only"] = true
	var listed: IpcEnvelope = await _request.call("alignment.track_mesh", listing)
	if listed == null or listed.type != "res":
		return null
	_mark_stage("chunk_list")
	var chunks: Array = listed.result.get("chunks", [])
	_track_job_chunk_count = DesignPatch.chunk_count(chunks)
	_track_job_chunks = chunks
	_track_job_fetched = DesignPatch.span_chunks(chunks, span, _keep)
	var pages: Array = []
	for batch: Array in DesignPatch.track_batches(chunks, _track_job_fetched, TRACK_PAGE_BYTES):
		var request := params.duplicate()
		request["chunk_indices"] = batch
		var page: IpcEnvelope = await _request.call("alignment.track_mesh", request)
		if page == null or page.type != "res":
			return null
		pages.append(page)
	_mark_stage("track_pages")
	return pages


## Coroutine, started without `await` once a span patch has committed (T-185 round 3): rebuilds the chunks `indices` of the chunk
## list `chunks` against `table`. These are the chunks between the span and the new last chunk when the length changed and the
## chainage is kept: their stations moved, so until they are rebuilt each meets its rebuilt neighbours with a gap or an overlap of the
## change in length. They are asked for in `alignment.track_mesh` requests of at most [constant TAIL_PAGE_BYTES], sent one after
## another while the replies already in are applied ([method _fetch_tail_pages]). A reply is applied from the frame after it arrived,
## chunk by chunk, within the frame budget all track builds share ([method TrackCorridor.frame_budget_left], T-196): a chunk takes
## about 3 ms to build, so a frame builds one or two. A newer change, a reload or leaving edit mode supersedes the refresh
## ([method _supersede_tail]); a superseded refresh applies nothing more. `released_usec` is the committed drag's release, or -1.
func _refresh_tail(chunks: Array, indices: Array[int], table: AlignmentTable, released_usec: int) -> void:
	# The generation is the change's: [method _on_document_changed] moved it on when the change arrived (T-196), and the tracks beside
	# the design refresh under the same one.
	var generation := _tail_generation
	_tail_busy = true
	var batches := DesignPatch.track_batches(chunks, indices, TAIL_PAGE_BYTES)
	var pages: Array = []
	_fetch_tail_pages(batches, pages, generation)
	for b in batches.size():
		while pages.size() <= b:
			await get_tree().process_frame
			if _tail_superseded(generation):
				return
		var page: IpcEnvelope = pages[b]
		if page == null or page.type != "res":
			break
		for chunk_index: int in batches[b]:
			while not TrackCorridor.frame_budget_left():
				await get_tree().process_frame
				if _tail_superseded(generation):
					return
			var started := Time.get_ticks_usec()
			_main.corridor().rebuild_chunk(table, page, chunk_index)
			TrackCorridor.charge_frame_budget(Time.get_ticks_usec() - started)
	if _tail_superseded(generation):
		return
	_tail_busy = false
	_last_tail_chunks = indices.size()
	if released_usec >= 0:
		_last_tail_ms = float(Time.get_ticks_usec() - released_usec) / 1000.0
	tail_refresh_done.emit()


## Coroutine, started without `await` by [method _refresh_tail]: sends the requests of `batches` one after another and appends each
## reply to `pages`, null for none; it stops at a failed reply, and when the refresh of `generation` is superseded.
func _fetch_tail_pages(batches: Array, pages: Array, generation: int) -> void:
	var params := {
		"alignment_id": _design_id, "chunk_length_m": TrackCorridor.CHUNK_LENGTH_M, "spacing_m": TrackCorridor.FRAME_SPACING_M,
	}
	for batch: Array in batches:
		var request := params.duplicate()
		request["chunk_indices"] = batch
		var page: IpcEnvelope = await _request.call("alignment.track_mesh", request)
		if _tail_superseded(generation):
			return
		pages.append(page)
		if page == null or page.type != "res":
			return


## Whether the tail refresh of `generation` was superseded since it started.
func _tail_superseded(generation: int) -> bool:
	return generation != _tail_generation


## Ends the running tail refresh, if any: a newer change of the design, a reload or leaving edit mode makes its chunks stale.
func _supersede_tail() -> void:
	_tail_generation += 1
	_tail_busy = false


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
	_commit_stages = {}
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
		EventBus.status_message.emit(Messages.of_error(envelope.error))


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
	_derived_section = DerivedTrackSection.new()
	_derived_section.bind(func(method: String, params: Dictionary) -> IpcEnvelope: return await _request.call(method, params))
	content.add_child(_derived_section)
	# Right after the heading, before Status, Stage and Properties: it decides whether the design can be edited (T-199 item 4).
	content.move_child(_derived_section, 0)
	_section = DesignInspectorSection.new()
	_section.bind(Callable(self, "send_quiet"))
	_section.keep_chainage_toggled.connect(_on_keep_toggled)
	content.add_child(_section)
	_refresh_section()


func _refresh_section() -> void:
	if _derived_section != null and is_instance_valid(_derived_section) and _session != null:
		if _session.is_derived():
			_derived_section.show_track(_session, _reference_name())
		else:
			_derived_section.clear()
	if _section == null or not is_instance_valid(_section) or _session == null:
		return
	if _session.is_locked():
		_section.clear()
	elif _selected >= 0:
		_section.show_pi(_session, _selected)
	elif _selected_vpi >= 0 and _selected_vpi < _session.vpis.size():
		_section.show_vpi(_session, _selected_vpi)
	else:
		_section.clear()
	_section.set_keep_chainage(_keep)


## Locks the handles of a derived track, whose PIs follow its reference, with the sentence of their tooltip; unlocks any other.
## Locks the PI handles and, through [signal leg_lock_changed], the VPI handles of the profile (T-199 item 5): a junction's leg
## names its junction, a derived track names its reference, and any other design is unlocked.
func _apply_lock() -> void:
	var reason := _lock_sentence()
	if reason != _leg_lock:
		_leg_lock = reason
		leg_lock_changed.emit(reason)
	_handles.set_locked(reason)


func _lock_sentence() -> String:
	var leg_reason := leg_lock_reason()
	if not leg_reason.is_empty():
		return leg_reason
	if _session == null or not _session.is_derived():
		return ""
	return tr("Derived from “%s”; detach it to edit.") % _reference_name()


## The sentence of a junction leg's locked handles (T-188): `design.locked_by_junction`'s, the same template the Junctions addon shows for
## the key. "" when the design in edit mode is not a generated leg.
func leg_lock_reason() -> String:
	if _session == null or not _session.is_generated():
		return ""
	var template := tr("This design is a leg of the junction “{junction}”: edit the junction instead.")
	return Messages.fill(template, {"junction": String(_session.generated.get("junction", "")), "design": _design_id})


## The name of the design the derived track in edit mode follows, as the Layers panel shows it.
func _reference_name() -> String:
	var id := _session.reference_id() if _session != null else ""
	for entry: Dictionary in Session.alignments():
		if String(entry.get("alignment_id", "")) == id and not id.is_empty():
			var found := String(entry.get("name", "")).strip_edges()
			if not found.is_empty():
				return found
	return tr("its reference")


## Coroutine. Shows the tracks related to the design in edit mode beside it and brings them to `change` ([ParallelTracks]): the designs
## derived from it, and the one it is derived from. Which designs are related is read from each design's `design.get`, unless the change
## only moved designs (T-196): then the tracks shown are still the related ones, and only follow it.
func _sync_parallel(change: Dictionary) -> void:
	if not _active or _session == null:
		return
	if _only_moves_designs(change):
		await _parallel.apply_change(change)
		return
	var design_id := _design_id
	var references := {design_id: _session.reference_id()}
	var removed: Array = change.get("removed", [])
	var candidates: Array[String] = []
	for entry: Dictionary in Session.alignments():
		if bool(entry.get("design", false)):
			candidates.append(String(entry.get("alignment_id", "")))
	for id: Variant in change.get("added", []):
		candidates.append(String(id))
	candidates.append_array(_parallel.ids())
	for id in candidates:
		if id.is_empty() or references.has(id) or removed.has(id):
			continue
		var envelope: IpcEnvelope = await _request.call("design.get", {"design_id": id})
		if not _active or _design_id != design_id:
			return
		if envelope == null or envelope.type != "res":
			continue
		var record: Variant = envelope.result.get("derived")
		var reference: Variant = record.get("reference_id") if record is Dictionary else null
		references[id] = String(reference) if reference != null else ""
	var built := await _parallel.show_only(ParallelTracks.companions_of(design_id, references))
	if _active and _design_id == design_id and not change.is_empty():
		await _parallel.apply_change(change, built)


## Whether `change` adds and removes nothing and names every design it changed by a span: an edit of the geometry, which cannot change
## which designs follow which (a detach or a new rule changes a design without a span).
func _only_moves_designs(change: Dictionary) -> bool:
	if change.is_empty() or bool(change.get("full", false)):
		return false
	if not (change.get("added", []) as Array).is_empty() or not (change.get("removed", []) as Array).is_empty():
		return false
	var designs := {_design_id: true}
	for entry: Dictionary in Session.alignments():
		if bool(entry.get("design", false)):
			designs[String(entry.get("alignment_id", ""))] = true
	for id in _parallel.ids():
		designs[id] = true
	var spanned := {}
	for span: Dictionary in change.get("spans", []):
		spanned[String(span.get("alignment_id", ""))] = true
	for id: Variant in change.get("changed", []):
		if designs.has(String(id)) and not spanned.has(String(id)):
			return false
	return true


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
	var parallel := ribbon.button(Ribbon.CMD_ADD_PARALLEL)
	if parallel != null:
		parallel.disabled = _active_or_selected_design().is_empty()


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
		var source: Variant = entry.get("source_alignment_id")
		if source is String and source == id:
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


## Whether `change` adds a design, or names a track drawn beside the design in edit mode (T-178).
func _touches_parallel(change: Dictionary) -> bool:
	if not (change.get("added", []) as Array).is_empty():
		return true
	for key in ["changed", "removed"]:
		for id: Variant in change.get(key, []):
			if _parallel.has_track(String(id)):
				return true
	for span: Dictionary in change.get("spans", []):
		if _parallel.has_track(String(span.get("alignment_id", ""))):
			return true
	return false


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
		return Messages.sentence_of(issue)
	return tr("The edit is not possible.")
