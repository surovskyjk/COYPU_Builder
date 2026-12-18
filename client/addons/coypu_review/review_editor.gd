class_name ReviewEditor
extends Node
## Review topics in the app (T-230, ADR 0028 §5): the Review tab's Topics group ([ReviewGroup]), the Review dock panel with the list and
## the topic ([ReviewPanel]), Add topic from the view ([AddTopicDialog]), Go to viewpoint and its comparison picture, Import BCF… and
## Export BCF… ([BcfExportDialog]). `main.gd` adds it beside the other editors and puts its group on the ribbon.
##
## - **Add topic** takes the view when it opens: the active camera through [ReviewCamera] (the 3D view's perspective camera, or the plan
##   view's orthogonal one when the plan view is shown), its picture through [SnapshotUpload], and the selection. OK uploads the picture
##   and sends one `review.create`, so one Ctrl+Z removes the topic.
## - **Go to viewpoint** shows a viewpoint's camera in the 3D view (the plan view for an orthogonal one), selects its first selected
##   component and shows the topic's picture over the view's corner for comparison. Escape returns to the camera before.
## - **The panel** docks under the Inspector, which keeps the top of the right column, beside the issue list; in the floating style it is
##   a card left of the Inspector's. It is a focus region of the shell: Escape in it returns the focus to where it came from.
##
## The client computes no geometry here: a camera is converted through [Origin], and a component's place is the composition root's
## ([method set_component_source]).

const PANEL_ID := &"review"
const REGION := &"review"
const REGION_ORDER := 5
## The share of the right column the Inspector keeps above the docked panel.
const DOCK_SPLIT := 0.38
const FLOATING_SIZE := Vector2(380.0, 600.0)
const FLOATING_GAP_PX := 8.0
const FLOATING_MIN_HEIGHT_PX := 240.0
const COMPARE_SHARE := 0.3
const COMPARE_MIN_W := 200.0
const COMPARE_MAX_W := 480.0
const COMPARE_MARGIN := 12.0
const COMPARE_BACKGROUND := Color(0.08, 0.09, 0.1, 0.88)
const COMPARE_BORDER := Color(0.55, 0.6, 0.7, 0.9)
const COMPONENT_KINDS: Array[StringName] = [SelectionState.KIND_OBJECT, SelectionState.KIND_ALIGNMENT, SelectionState.KIND_JUNCTION]
const BCF_PATTERNS := "*.bcf, *.bcfzip"

var _main: Node
var _world: SubViewport
var _shell: UiShell
var _session := ReviewSession.new()
var _panel := ReviewPanel.new()
var _group := ReviewGroup.new()
var _dock: DockPanel
var _add_dialog := AddTopicDialog.new()
var _export_dialog := BcfExportDialog.new()
var _import_dialog := FileDialog.new()
var _overlay := CanvasLayer.new()
var _compare := PanelContainer.new()
var _compare_image := TextureRect.new()
var _compare_caption := Label.new()
var _camera_manager: CameraManager
var _components := Callable()
var _panel_shown := false
var _view: Dictionary = {}  # the view Add topic took: {world, png, components}
var _previous: Dictionary = {}  # the camera before Go to viewpoint: {mode, world}
var _return_focus: Control
var _last_message := ""


func _init() -> void:
	name = "ReviewEditor"


## The group lives on the ribbon; one never placed there (a test's editor) goes with the editor.
func _notification(what: int) -> void:
	if what == NOTIFICATION_PREDELETE and is_instance_valid(_group) and _group.get_parent() == null:
		_group.free()


## Wires the topics in: `main` gives the camera manager, `world` the 3D view whose picture a topic keeps, `shell` the dock, the ribbon
## and the setting. Any of them may be null in a test.
func setup(main: Node, world: SubViewport, shell: UiShell) -> void:
	_main = main
	_world = world
	_shell = shell
	add_child(_session)
	_session.topics_changed.connect(func() -> void: _group.set_open_count(_session.open_count()))
	_session.export_changed.connect(func() -> void: _group.set_export_state(_session.is_exporting(), _session.export_progress()))
	_panel.setup(_session)
	_panel.viewpoint_requested.connect(func(guid: String) -> void: go_to_viewpoint(guid))
	_panel.component_requested.connect(go_to_component)
	_panel.issue_requested.connect(show_issue)
	_panel.comment_requested.connect(func(text: String, with_view: bool) -> void: add_comment(text, with_view))
	_panel.delete_requested.connect(func(ids: PackedStringArray) -> void: _report(await _session.delete_topics(ids)))
	_group.add_requested.connect(func() -> void: add_topic_from_view())
	_group.topics_requested.connect(func() -> void: show_panel(not _panel_shown))
	_group.import_requested.connect(func() -> void: _import_dialog.popup_centered_ratio(0.6))
	_group.export_requested.connect(_on_export_requested)
	_add_dialog.topic_confirmed.connect(func(fields: Dictionary, with_components: bool, author: String) -> void:
		_remember_author(author)
		_report(await create_topic(fields, with_components)))
	_export_dialog.export_confirmed.connect(func(path: String, selected_only: bool, issues: bool, overwrite: bool) -> void:
		export_to(path, selected_only, issues, overwrite))
	_import_dialog.name = "ImportBcf"
	_import_dialog.title = tr("Import BCF")
	_import_dialog.file_mode = FileDialog.FILE_MODE_OPEN_FILE
	_import_dialog.access = FileDialog.ACCESS_FILESYSTEM
	_import_dialog.filters = PackedStringArray(["%s ; %s" % [BCF_PATTERNS, tr("BCF files")]])
	_import_dialog.file_selected.connect(func(path: String) -> void: import_file(path))
	for dialog: Window in [_add_dialog, _export_dialog, _import_dialog]:
		(_shell as Node if _shell != null else self as Node).add_child(dialog)
	_dock = DockPanel.create(PANEL_ID, tr("Review topics"), "")
	_dock.placeholder_label().visible = false
	_dock.body().add_child(_panel)
	_dock.visible = false
	# Parked, hidden, under the editor until the layout places it.
	add_child(_dock)
	_build_compare()
	if _main != null and _main.has_method(&"camera_manager"):
		_camera_manager = _main.call(&"camera_manager")
	if _shell != null:
		_shell.preset_changed.connect(func(_id: StringName) -> void: _place_panel())
		_shell.focus_regions().register(REGION, _dock, REGION_ORDER)
		if _shell.settings() != null:
			_session.set_author(_shell.settings().review_author())
	EventBus.project_changed.connect(_on_project_changed)
	_group.set_open_count(_session.open_count())


## Test seam: the Callable `(method, params) -> IpcEnvelope` the session's requests go through.
func set_request_override(override: Callable) -> void:
	_session.set_request_override(override)


func set_camera_manager(manager: CameraManager) -> void:
	_camera_manager = manager


## `(entity_id) -> Dictionary`: a component's `kind` (a [SelectionState] kind), `name` and `position` (base-relative, float64, or
## null); empty when the project does not hold it. The composition root reads the object layer and the designs.
func set_component_source(source: Callable) -> void:
	_components = source
	_panel.set_component_source(source)


func session() -> ReviewSession:
	return _session


func panel() -> ReviewPanel:
	return _panel


func group() -> ReviewGroup:
	return _group


func dock() -> DockPanel:
	return _dock


func add_dialog() -> AddTopicDialog:
	return _add_dialog


func export_dialog() -> BcfExportDialog:
	return _export_dialog


func import_dialog() -> FileDialog:
	return _import_dialog


func compare_panel() -> PanelContainer:
	return _compare


## The windows the editor opens: while one is shown the keys are its own.
func windows() -> Array[Window]:
	var found: Array[Window] = [_add_dialog, _import_dialog]
	found.append_array(_export_dialog.windows())
	found.append_array(_panel.windows())
	return found


func is_panel_shown() -> bool:
	return _panel_shown


## The last sentence the editor put in the status bar.
func last_message() -> String:
	return _last_message


## The view Add topic took: `world` (a [ReviewCamera] world camera), `png` and `components`.
func taken_view() -> Dictionary:
	return _view


## Whether a viewpoint is shown, so that Escape returns to the camera before.
func is_comparing() -> bool:
	return not _previous.is_empty()


func active_camera() -> Camera3D:
	if _camera_manager != null:
		return _camera_manager.active_camera()
	return _world.get_camera_3d() if _world != null else null


# --- the panel ------------------------------------------------------------------------------------------------------

## Shows or hides the panel. Shown, it reads the topics and takes the keys; hidden, the keys return to where they came from.
func show_panel(on: bool) -> void:
	if on == _panel_shown:
		_place_panel()
		return
	_panel_shown = on
	_group.set_panel_shown(on)
	_place_panel()
	if on:
		var owner := _dock.get_viewport().gui_get_focus_owner() if _dock.is_inside_tree() else null
		_return_focus = owner if owner != null and not _dock.is_ancestor_of(owner) else null
		_session.refresh()
		_panel.tree().grab_focus.call_deferred()
	else:
		_restore_focus()


func _restore_focus() -> bool:
	if is_instance_valid(_return_focus) and _return_focus.is_visible_in_tree():
		_return_focus.grab_focus()
		return true
	if _shell != null:
		return _shell.focus_regions().focus(UiShell.REGION_VIEW)
	return false


func _place_panel() -> void:
	if _shell == null:
		_dock.visible = _panel_shown
		return
	var inspector := _shell.panel(UiShell.PANEL_INSPECTOR)
	var floating := _shell.preset().panel_mode == UiPreset.PanelMode.FLOATING
	var target := inspector.get_parent() as Control
	if _dock.get_parent() != target:
		if _dock.get_parent() != null:
			_dock.reparent(target, false)
		else:
			target.add_child(_dock)
	_dock.apply_style(floating, _shell.panel_opacity(), _shell.preset().corner_radius_px)
	_dock.visible = _panel_shown
	if not inspector.item_rect_changed.is_connected(_on_inspector_moved):
		inspector.item_rect_changed.connect(_on_inspector_moved)
	if floating:
		_place_card(inspector, target)
		return
	if not _panel_shown:
		if is_equal_approx(inspector.anchor_bottom, DOCK_SPLIT):
			inspector.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
		return
	inspector.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	inspector.anchor_bottom = DOCK_SPLIT
	inspector.offset_bottom = 0.0
	_dock.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	_dock.anchor_top = DOCK_SPLIT
	_dock.offset_top = 0.0


## The floating card: left of the Inspector's card, left of any other card already there, and clear of the bottom panel.
func _place_card(inspector: Control, target: Control) -> void:
	var card := Vector2(FLOATING_SIZE.x, minf(FLOATING_SIZE.y, inspector.size.y))
	var left := inspector.position.x
	var bottom := _shell.panel(UiShell.PANEL_TIMELINE)
	for child: Node in target.get_children():
		var other := child as DockPanel
		if other == null or other == _dock or other == inspector or other == bottom or not other.visible:
			continue
		if other.position.x < left and other.get_rect().end.x > left - card.x - FLOATING_GAP_PX:
			left = other.position.x
	var spot := Vector2(maxf(left - card.x - FLOATING_GAP_PX, FLOATING_GAP_PX), inspector.position.y)
	var below := bottom.get_rect()
	if bottom.visible and bottom.get_parent() == target and below.position.x < spot.x + card.x and below.end.x > spot.x:
		card.y = clampf(below.position.y - FLOATING_GAP_PX - spot.y, FLOATING_MIN_HEIGHT_PX, card.y)
	_dock.set_anchors_preset(Control.PRESET_TOP_LEFT)
	_dock.position = spot
	_dock.size = card


func _on_inspector_moved() -> void:
	if _panel_shown and _shell != null and _shell.preset().panel_mode == UiPreset.PanelMode.FLOATING:
		_place_panel()


# --- Add topic ------------------------------------------------------------------------------------------------------

## Coroutine. Takes the view and opens Add topic: the active camera, its picture and the selection.
func add_topic_from_view() -> void:
	if not await take_view():
		_message(tr("There is no view to take a topic from"))
		return
	var preview: Texture2D = null
	var png: PackedByteArray = _view["png"]
	if not png.is_empty():
		var image := Image.new()
		if image.load_png_from_buffer(png) == OK:
			preview = ImageTexture.create_from_image(image)
	var names := PackedStringArray()
	for entity_id: String in _view["components"]:
		names.append(component_name(entity_id))
	var orthogonal := String((_view["world"] as Dictionary).get("kind", "")) == ReviewCamera.ORTHOGONAL
	_add_dialog.open_for(names, orthogonal, preview, _session.author())


## Coroutine. Takes the view a topic or a comment keeps: the active camera, its picture after the frame is drawn, and `components`, or
## the selection when none are given. False when there is no camera.
func take_view(components: PackedStringArray = PackedStringArray()) -> bool:
	var camera := active_camera()
	if camera == null:
		return false
	var world := ReviewCamera.from_godot(camera)
	var png := await SnapshotUpload.capture(_world if _world != null else get_viewport())
	var chosen := components
	if chosen.is_empty() and COMPONENT_KINDS.has(Session.selection().kind()) and not Session.selection().id().is_empty():
		chosen = PackedStringArray([Session.selection().id()])
	_view = {"world": world, "png": png, "components": chosen}
	return true


## Coroutine. Sends `review.create` with `fields` and the view taken ([method take_view]): its picture is uploaded first, and the topic's
## one viewpoint keeps the camera, the components (with `with_components`) and the picture.
func create_topic(fields: Dictionary, with_components := true) -> IpcEnvelope:
	if _view.is_empty():
		return null
	var params := fields.duplicate(true)
	var components: Array = Array(_view["components"]) if with_components else []
	params["components"] = components
	params["viewpoint"] = await _viewpoint_in(_view, components)
	var envelope := await _session.create(params)
	if envelope != null and envelope.type == "res":
		_message(tr("Topic added: %s. Ctrl+Z removes it.") % String(fields.get("title", "")))
		show_panel(true)
	return envelope


## Coroutine. The `ViewpointInDTO` of a taken view: its picture is uploaded; one that cannot be leaves the viewpoint without it.
func _viewpoint_in(view: Dictionary, selected: Array) -> Dictionary:
	var sha := ""
	var png: PackedByteArray = view["png"]
	if not png.is_empty():
		sha = await SnapshotUpload.upload(png)
	return {"camera": ReviewCamera.to_wire(view["world"]), "selected": selected, "snapshot": null if sha.is_empty() else sha}


## Coroutine. Adds a comment to the open topic; with `with_view` the current view is its viewpoint.
func add_comment(text: String, with_view: bool) -> IpcEnvelope:
	var viewpoint := {}
	if with_view and await take_view():
		viewpoint = await _viewpoint_in(_view, Array(_view["components"]))
	var envelope := await _session.comment(text, viewpoint)
	if envelope != null and envelope.type == "res":
		_panel.clear_comment()
	_report(envelope)
	return envelope


func _remember_author(author: String) -> void:
	_session.set_author(author)
	if _shell != null and _shell.settings() != null and _shell.settings().review_author() != author.strip_edges():
		_shell.settings().set_review_author(author)
		_shell.settings().save()


# --- Go to viewpoint ------------------------------------------------------------------------------------------------

## Coroutine. Shows the open topic's viewpoint `guid`: its camera (the plan view for an orthogonal one), its first selected component
## selected, and its picture beside the view for comparison. The camera before is kept for [method return_from_viewpoint].
func go_to_viewpoint(guid: String) -> bool:
	var viewpoint := _session.viewpoint(guid)
	if viewpoint.is_empty() or _camera_manager == null:
		return false
	if _previous.is_empty():
		_previous = {"mode": _camera_manager.mode(), "world": ReviewCamera.from_godot(_camera_manager.active_camera())}
	ReviewCamera.apply_viewpoint(ReviewCamera.from_wire(viewpoint.get("camera", {})), _camera_manager)
	var selected: Array = viewpoint.get("selected", [])
	if not selected.is_empty():
		_select(String(selected[0]))
	var sha: Variant = viewpoint.get("snapshot")
	var texture: Texture2D = null
	if sha != null:
		texture = await _session.snapshot_texture(String(sha))
	_show_compare(texture)
	return true


## Returns to the camera before Go to viewpoint (Escape). False when no viewpoint is shown.
func return_from_viewpoint() -> bool:
	if _previous.is_empty() or _camera_manager == null:
		_hide_compare()
		return false
	var previous := _previous
	_previous = {}
	ReviewCamera.apply_viewpoint(previous["world"], _camera_manager)
	var mode: CameraManager.Mode = previous["mode"]
	if mode != _camera_manager.mode() and _camera_manager.has_mode(mode):
		_camera_manager.set_mode(mode)
	_hide_compare()
	return true


func _build_compare() -> void:
	_overlay.name = "ReviewOverlay"
	_overlay.layer = 1
	add_child(_overlay)
	_compare.name = "Compare"
	_compare.visible = false
	_compare.mouse_filter = Control.MOUSE_FILTER_IGNORE
	var frame := StyleBoxFlat.new()
	frame.bg_color = COMPARE_BACKGROUND
	frame.border_color = COMPARE_BORDER
	frame.set_border_width_all(1)
	frame.set_corner_radius_all(6)
	frame.set_content_margin_all(6.0)
	_compare.add_theme_stylebox_override(&"panel", frame)
	_overlay.add_child(_compare)
	var column := VBoxContainer.new()
	column.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_compare.add_child(column)
	_compare_image.expand_mode = TextureRect.EXPAND_IGNORE_SIZE
	_compare_image.stretch_mode = TextureRect.STRETCH_KEEP_ASPECT_CENTERED
	_compare_image.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_compare_image.size_flags_vertical = Control.SIZE_EXPAND_FILL
	column.add_child(_compare_image)
	_compare_caption.text = tr("The topic's picture. Esc returns to the view before.")
	_compare_caption.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_compare_caption.mouse_filter = Control.MOUSE_FILTER_IGNORE
	column.add_child(_compare_caption)


## The picture over the view's free corner, at about a third of its width; the caption alone when the viewpoint has no picture.
func _show_compare(texture: Texture2D) -> void:
	_compare_image.texture = texture
	_compare_image.visible = texture != null
	var view := Rect2(Vector2.ZERO, Vector2(1280.0, 720.0))
	if _shell != null:
		var container := _shell.view_container().get_global_rect()
		var free := _shell.free_view_rect()
		view = Rect2(container.position + free.position, free.size) if free.has_area() else container
	var width := clampf(view.size.x * COMPARE_SHARE, COMPARE_MIN_W, COMPARE_MAX_W)
	var aspect := float(texture.get_height()) / float(texture.get_width()) if texture != null and texture.get_width() > 0 else 0.0
	_compare_caption.custom_minimum_size.x = width
	_compare_image.custom_minimum_size = Vector2(width, width * aspect)
	_compare.position = view.position + Vector2(COMPARE_MARGIN, COMPARE_MARGIN)
	_compare.size = Vector2.ZERO
	_compare.visible = true
	_fit_compare()


## A wrapped caption is measured at its width only after a layout, so the card is shrunk to its content once that has run.
func _fit_compare() -> void:
	if not is_inside_tree():
		return
	await get_tree().process_frame
	_compare.reset_size()


func _hide_compare() -> void:
	_compare.visible = false
	_compare_image.texture = null


# --- components and issues ------------------------------------------------------------------------------------------

## A component's name for the user: the composition root's, else the first eight digits of its id.
func component_name(entity_id: String) -> String:
	var info: Dictionary = _components.call(entity_id) if _components.is_valid() else {}
	var shown := String(info.get("name", ""))
	return shown if not shown.is_empty() else entity_id.left(8)


## Selects the component `entity_id` and frames it in the view.
func go_to_component(entity_id: String) -> void:
	_select(entity_id)
	var info: Dictionary = _components.call(entity_id) if _components.is_valid() else {}
	var position: Variant = info.get("position")
	if position is PackedFloat64Array and _shell != null:
		_shell.frame_point(position)


func _select(entity_id: String) -> void:
	var info: Dictionary = _components.call(entity_id) if _components.is_valid() else {}
	var kind: StringName = info.get("kind", SelectionState.KIND_OBJECT)
	Session.selection().select(kind, entity_id)


## Shows the check issue `issue_id` in the issue list: the list opens with its row selected, its filters cleared when they hid it.
func show_issue(issue_id: String) -> bool:
	if _shell == null:
		return false
	_shell.show_issue_list(true)
	var list := _shell.issue_list()
	var index := _issue_row(list, issue_id)
	if index < 0:
		for kind: String in list.filters():
			list.set_filter(kind, IssueList.ANY)
		index = _issue_row(list, issue_id)
	if index < 0:
		_message(tr("The issue is not in the newest check run: run the checks again to see it"))
		return false
	list.select_row(index)
	return true


static func _issue_row(list: IssueList, issue_id: String) -> int:
	var shown := list.shown()
	for index in shown.size():
		if String(shown[index].get("id", "")) == issue_id:
			return index
	return -1


# --- import and export ----------------------------------------------------------------------------------------------

## Coroutine. Imports the BCF file at `path` as one history entry, and says what it did.
func import_file(path: String) -> IpcEnvelope:
	var envelope := await _session.import_bcf(path)
	if envelope != null and envelope.type == "res":
		_message(import_summary(envelope.result))
		show_panel(true)
	else:
		_report(envelope)
	return envelope


## The import's counts as one sentence.
static func import_summary(result: Dictionary) -> String:
	var text := TranslationServer.translate("BCF imported: %s topics added, %s updated, %s unchanged; %s comments and %s viewpoints added.") % [
		Fmt.count(int(result.get("topics_added", 0))), Fmt.count(int(result.get("topics_updated", 0))),
		Fmt.count(int(result.get("topics_unchanged", 0))), Fmt.count(int(result.get("comments_added", 0))),
		Fmt.count(int(result.get("viewpoints_added", 0)))]
	var unresolved := int(result.get("unresolved_components", 0))
	var dropped := int(result.get("snapshots_dropped", 0))
	if unresolved > 0:
		text += " " + TranslationServer.translate("%s components name no object of this project.") % Fmt.count(unresolved)
	if dropped > 0:
		text += " " + TranslationServer.translate("%s pictures were not PNG files of at most 15 MiB and were left out.") % Fmt.count(dropped)
	return text


func _on_export_requested() -> void:
	if _session.is_exporting():
		await _session.cancel_export()
		return
	_export_dialog.open_for(_panel.selected_ids().size(), _session.topics().size())


## Coroutine. The export as a job: the selected topics or all of them, with the open check issues when asked. Its progress and Cancel
## are on the Export button.
func export_to(path: String, selected_only: bool, include_open_issues: bool, overwrite: bool) -> IpcEnvelope:
	var topics: Variant = Array(_panel.selected_ids()) if selected_only else null
	var envelope := await _session.export_bcf(path, topics, include_open_issues, overwrite)
	if envelope == null:
		return null
	if envelope.type == "res":
		var result := envelope.result
		_message(tr("BCF written: %s topics and %s check issues, %s pictures, to %s") % [Fmt.count(int(result.get("topics", 0))),
			Fmt.count(int(result.get("issue_topics", 0))), Fmt.count(int(result.get("snapshots", 0))), path.get_file()])
	elif Backend.is_cancelled(envelope):
		_message(tr("The BCF export was cancelled; no file was written"))
	else:
		_report(envelope)
	return envelope


# --- keys and events ------------------------------------------------------------------------------------------------

## Escape: from a viewpoint shown, back to the camera before; else, from the panel, the focus goes back to where it came from.
func _input(event: InputEvent) -> void:
	var key := event as InputEventKey
	if key == null or not key.pressed or key.echo or key.keycode != KEY_ESCAPE or key.shift_pressed or key.ctrl_pressed:
		return
	for window: Window in windows():
		if window.visible:
			return
	if is_comparing():
		return_from_viewpoint()
		get_viewport().set_input_as_handled()
		return
	var owner := get_viewport().gui_get_focus_owner()
	if _panel_shown and owner != null and _dock.is_ancestor_of(owner) and is_instance_valid(_return_focus) \
			and _return_focus.is_visible_in_tree():
		_return_focus.grab_focus()
		get_viewport().set_input_as_handled()


func _on_project_changed() -> void:
	_previous = {}
	_view = {}
	_hide_compare()


func _report(envelope: IpcEnvelope) -> void:
	if envelope != null and envelope.type != "res":
		_message(Messages.of_error(envelope.error))


func _message(text: String) -> void:
	_last_message = text
	EventBus.status_message.emit(text)
