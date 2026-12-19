class_name QuantitiesEditor
extends Node
## Quantities and cost in the app (T-214 A, ADR 0027): the Review tab's Quantities group ([QuantitiesGroup]), the Quantities dock panel
## with its grouping, filters, table and estimate ([QuantitiesPanel]), and the selection both ways. `main.gd` adds it beside the other
## editors, as it adds [SystemsEditor], and puts its group on the ribbon after the Topics group.
##
## - **The panel** docks in the left column under the Layers panel, which keeps the top of it, as the library's panel does; the right
##   column is the Inspector's, the review panel's and the cross-section card's. In the floating style it is a card right of the Layers
##   card, clear of the bottom pill. It is a focus region of the shell: Tab moves between the grouping bar, the filters and the table,
##   the arrows move in the table, Enter selects in view, and Escape returns the focus to where it came from.
## - **Selection both ways.** Selecting a row selects its entities, from the records the session asks for once per result: all of them
##   are marked in the view, and the first the view knows becomes the shell's selection. "Select in view" (Enter) frames them. Selecting
##   an entity in a view highlights the rows that hold it, and the grouping stays.
##
## The client computes no quantity here: the framing reads the entities' places from the composition root ([method
## set_component_source]) and only compares them.

const PANEL_ID := &"quantities"
const REGION := &"quantities"
const REGION_ORDER := 6
## The share of the left column the Layers panel keeps above the docked panel.
const DOCK_SPLIT := 0.4
const FLOATING_SIZE := Vector2(530.0, 560.0)
const FLOATING_GAP_PX := 8.0
const FLOATING_MIN_HEIGHT_PX := 240.0
## The floating card narrows to this width, at the least, to stay clear of another card right of it (the review panel's).
const FLOATING_MIN_WIDTH_PX := 300.0
## The room the card leaves left of the Inspector's card, where the review panel's card floats, so that the two never overlap
## whichever opens first.
const FLOATING_INSPECTOR_SIDE_PX := 396.0
const PRICE_LIST_PATTERNS := "*.yaml, *.yml"
const MARK_RADIUS_PX := 9.0
const MARK_COLOUR := Color(0.95, 0.62, 0.1, 0.95)

var _main: Node
var _world: SubViewport
var _shell: UiShell
var _session := QuantitiesSession.new()
var _panel := QuantitiesPanel.new()
var _group := QuantitiesGroup.new()
var _dock: DockPanel
var _import_dialog := FileDialog.new()
var _marks := _Marks.new()
var _camera_manager: CameraManager
var _components := Callable()
var _panel_shown := false
var _entities := PackedStringArray()
var _own_selection := false
var _selection_generation := 0
var _framed: Array[PackedFloat64Array] = []
var _return_focus: Control
var _last_message := ""


func _init() -> void:
	name = "QuantitiesEditor"


## The group lives on the ribbon and the marks in the 3D view; any part never placed there (a test's editor) goes with the editor.
func _notification(what: int) -> void:
	if what != NOTIFICATION_PREDELETE:
		return
	for part: Variant in [_group, _marks]:
		if is_instance_valid(part) and (part as Node).get_parent() == null:
			(part as Node).free()


## Wires the quantities in: `main` gives the camera manager, `world` the 3D view the marks are drawn over, `shell` the dock and the
## ribbon. Any of them may be null in a test.
func setup(main: Node, world: SubViewport, shell: UiShell) -> void:
	_main = main
	_world = world
	_shell = shell
	add_child(_session)
	_group.setup(_session)
	_panel.setup(_session)
	_group.compute_requested.connect(func() -> void: compute())
	_group.panel_requested.connect(func() -> void: show_panel(not _panel_shown))
	_group.pricelist_chosen.connect(func(digest: String) -> void: choose_pricelist(digest))
	_group.import_requested.connect(func() -> void: _import_dialog.popup_centered_ratio(0.6))
	_panel.row_selected.connect(func(labels: PackedStringArray, code: String) -> void: select_row(labels, code))
	_panel.select_in_view_requested.connect(func() -> void: select_in_view())
	_import_dialog.name = "ImportPriceList"
	_import_dialog.title = tr("Import price list")
	_import_dialog.file_mode = FileDialog.FILE_MODE_OPEN_FILE
	_import_dialog.access = FileDialog.ACCESS_FILESYSTEM
	_import_dialog.filters = PackedStringArray(["%s ; %s" % [PRICE_LIST_PATTERNS, tr("Price lists")]])
	_import_dialog.file_selected.connect(func(path: String) -> void: import_file(path))
	(_shell as Node if _shell != null else self as Node).add_child(_import_dialog)
	_dock = DockPanel.create(PANEL_ID, tr("Quantities"), "")
	_dock.placeholder_label().visible = false
	_dock.body().add_child(_panel)
	_dock.visible = false
	# Parked, hidden, under the editor until the layout places it.
	add_child(_dock)
	_marks.editor = self
	if _world != null:
		_world.add_child(_marks)
	if _main != null and _main.has_method(&"camera_manager"):
		_camera_manager = _main.call(&"camera_manager")
	if _shell != null:
		_shell.preset_changed.connect(func(_id: StringName) -> void: _place_panel())
		_shell.focus_regions().register(REGION, _dock, REGION_ORDER)
	EventBus.selection_changed.connect(_on_selection_changed)
	EventBus.project_changed.connect(_on_project_changed)


## Test seam: the Callable `(method, params) -> IpcEnvelope` the session's requests go through.
func set_request_override(override: Callable) -> void:
	_session.set_request_override(override)


func set_camera_manager(manager: CameraManager) -> void:
	_camera_manager = manager


## `(entity_id) -> Dictionary`: an entity's `kind` (a [SelectionState] kind), `name` and `position` (base-relative, float64, or null);
## empty when the views do not hold it. The composition root reads the object layer and the designs.
func set_component_source(source: Callable) -> void:
	_components = source


func session() -> QuantitiesSession:
	return _session


func panel() -> QuantitiesPanel:
	return _panel


func group() -> QuantitiesGroup:
	return _group


func dock() -> DockPanel:
	return _dock


func import_dialog() -> FileDialog:
	return _import_dialog


func marks() -> Control:
	return _marks


## The windows the editor opens: while one is shown the keys are its own.
func windows() -> Array[Window]:
	var found: Array[Window] = [_import_dialog]
	found.append_array(_group.windows())
	found.append_array(_panel.windows())
	return found


func is_panel_shown() -> bool:
	return _panel_shown


## The entities selected through the panel, or the one the view selected: what the marks show.
func selected_entities() -> PackedStringArray:
	return _entities


## The last framing "Select in view" asked for: the corners of the entities' places, one point for one entity.
func last_framed() -> Array[PackedFloat64Array]:
	return _framed


## The last sentence the editor put in the status bar.
func last_message() -> String:
	return _last_message


func active_camera() -> Camera3D:
	if _main != null and _main.has_method(&"view_camera"):
		return _main.call(&"view_camera")
	if _camera_manager != null:
		return _camera_manager.active_camera()
	return _world.get_camera_3d() if _world != null else null


# --- the panel ------------------------------------------------------------------------------------------------------

## Shows or hides the panel. Shown, it reads the lists and the quantities and takes the keys; hidden, the keys return to where they
## came from.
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
		_panel.table().grab_focus.call_deferred()
		await _session.refresh_all()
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
	var layers := _shell.panel(UiShell.PANEL_LAYERS)
	var floating := _shell.preset().panel_mode == UiPreset.PanelMode.FLOATING
	var target := layers.get_parent() as Control
	if _dock.get_parent() != target:
		if _dock.get_parent() != null:
			_dock.reparent(target, false)
		else:
			target.add_child(_dock)
	_dock.apply_style(floating, _shell.panel_opacity(), _shell.preset().corner_radius_px)
	_dock.visible = _panel_shown
	if not layers.item_rect_changed.is_connected(_on_layers_moved):
		layers.item_rect_changed.connect(_on_layers_moved)
	if floating:
		_place_card(layers, target)
		return
	if not _panel_shown:
		if is_equal_approx(layers.anchor_bottom, DOCK_SPLIT):
			layers.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
		return
	layers.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	layers.anchor_bottom = DOCK_SPLIT
	layers.offset_bottom = 0.0
	_dock.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	_dock.anchor_top = DOCK_SPLIT
	_dock.offset_top = 0.0


## The floating card: right of the Layers card, at its top, narrowed to stay clear of any other card shown right of it, and clear of
## the bottom panel.
func _place_card(layers: Control, target: Control) -> void:
	var card := Vector2(FLOATING_SIZE.x, minf(FLOATING_SIZE.y, layers.size.y))
	var spot := Vector2(layers.position.x + layers.size.x + FLOATING_GAP_PX, layers.position.y)
	var bottom := _shell.panel(UiShell.PANEL_TIMELINE)
	var inspector := _shell.panel(UiShell.PANEL_INSPECTOR)
	if inspector.visible and inspector.get_parent() == target and inspector.position.x > spot.x:
		card.x = clampf(inspector.position.x - FLOATING_INSPECTOR_SIDE_PX - FLOATING_GAP_PX - spot.x, FLOATING_MIN_WIDTH_PX, card.x)
	for child: Node in target.get_children():
		var other := child as DockPanel
		if other == null or other == _dock or other == layers or other == bottom or other == inspector or not other.visible:
			continue
		if other.position.x > spot.x and other.position.x < spot.x + card.x + FLOATING_GAP_PX:
			card.x = maxf(other.position.x - FLOATING_GAP_PX - spot.x, FLOATING_MIN_WIDTH_PX)
	var below := bottom.get_rect()
	if bottom.visible and bottom.get_parent() == target and below.position.x < spot.x + card.x and below.end.x > spot.x:
		card.y = clampf(below.position.y - FLOATING_GAP_PX - spot.y, FLOATING_MIN_HEIGHT_PX, card.y)
	_dock.set_anchors_preset(Control.PRESET_TOP_LEFT)
	_dock.position = spot
	_dock.size = card


## Only the floating card follows the Layers card: docked, the split is anchored and moves by itself.
func _on_layers_moved() -> void:
	if _panel_shown and _shell != null and _shell.preset().panel_mode == UiPreset.PanelMode.FLOATING:
		_place_panel()


# --- the group's commands -------------------------------------------------------------------------------------------

## Coroutine. "Compute quantities": the panel opens and the job runs; pressed again while it runs, it cancels.
func compute() -> IpcEnvelope:
	if _session.is_computing():
		await _session.cancel_compute()
		return null
	if not _panel_shown:
		show_panel(true)
	var envelope := await _session.compute()
	if envelope == null:
		return null
	if envelope.type == "res":
		_message(tr("Quantities computed: %s records") % Fmt.count(int(envelope.result.get("record_count", 0))))
	elif Backend.is_cancelled(envelope):
		_message(tr("The computation was cancelled; the previous quantities stay"))
	else:
		_report(envelope)
	return envelope


## Coroutine. Makes `digest` the active price list ("" for none), one undoable command.
func choose_pricelist(digest: String) -> IpcEnvelope:
	var envelope := await _session.set_active_pricelist(digest)
	_report(envelope)
	_group.refresh()
	return envelope


## Coroutine. Imports the price list at `path` and makes it active.
func import_file(path: String) -> IpcEnvelope:
	var envelope := await _session.import_pricelist(path)
	if envelope != null and envelope.type == "res":
		_message(tr("Price list imported: %s") % String(envelope.result.get("name", "")))
	else:
		_report(envelope)
	_group.refresh()
	return envelope


# --- selection both ways --------------------------------------------------------------------------------------------

## Coroutine. Selects the entities of the row `labels` and `code` (contract A4): they are marked in the view, and the first the views
## know becomes the shell's selection.
func select_row(labels: PackedStringArray, code: String) -> PackedStringArray:
	_selection_generation += 1
	var generation := _selection_generation
	var found := await _session.entities_of(labels, code)
	if generation != _selection_generation:
		return found
	_entities = found
	_panel.highlight_rows([])
	for entity_id: String in found:
		var info := _component(entity_id)
		if info.is_empty():
			continue
		_own_selection = true
		Session.selection().select(info.get("kind", SelectionState.KIND_OBJECT), entity_id)
		_own_selection = false
		break
	_marks.queue_redraw()
	return found


## Coroutine. "Select in view" (Enter): the selected row's entities are selected and framed; one place is held, several are framed
## from corner to corner.
func select_in_view() -> bool:
	var row := _panel.selected_row()
	if not row.is_empty():
		await select_row(PackedStringArray(row.get("labels", [])), String(row.get("code", "")))
	var places: Array[PackedFloat64Array] = []
	for entity_id: String in _entities:
		var place: Variant = _component(entity_id).get("position")
		if place is PackedFloat64Array and (place as PackedFloat64Array).size() == 3:
			places.append(place)
	if places.is_empty():
		_message(tr("The row's objects have no place in the view"))
		return false
	_framed = corners(places)
	if _shell != null and _framed.size() == 1:
		_shell.frame_point(_framed[0])
	elif _shell != null and _camera_manager != null:
		_camera_manager.fly_to_span(_framed[0], _framed[1], _shell.framing_offset_px(), _shell.free_view_rect().size, _shell.view_rect().size)
	elif _camera_manager != null:
		_camera_manager.fly_to(_framed[0])
	return true


## The corners of the box around `places`, by comparison only: one point when there is one place.
static func corners(places: Array[PackedFloat64Array]) -> Array[PackedFloat64Array]:
	if places.size() == 1:
		return [places[0]]
	var low := places[0].duplicate()
	var high := places[0].duplicate()
	for place: PackedFloat64Array in places:
		for axis in 3:
			low[axis] = minf(low[axis], place[axis])
			high[axis] = maxf(high[axis], place[axis])
	return [low, high]


func _component(entity_id: String) -> Dictionary:
	var info: Variant = _components.call(entity_id) if _components.is_valid() else {}
	return info if info is Dictionary else {}


## A selection in a view: the rows that hold the entity are highlighted, and the grouping stays.
func _on_selection_changed() -> void:
	if _own_selection:
		return
	_selection_generation += 1
	var generation := _selection_generation
	var selected := Session.selection().id()
	_entities = PackedStringArray() if selected.is_empty() else PackedStringArray([selected])
	_marks.queue_redraw()
	if selected.is_empty() or not _panel_shown or not _session.has_result():
		_panel.highlight_rows([])
		return
	var rows := await _session.rows_holding(selected)
	if generation == _selection_generation:
		_panel.highlight_rows(rows)


# --- keys and events ------------------------------------------------------------------------------------------------

## Escape in the panel returns the focus to where it came from.
func _input(event: InputEvent) -> void:
	var key := event as InputEventKey
	if key == null or not key.pressed or key.echo or key.keycode != KEY_ESCAPE or key.shift_pressed or key.ctrl_pressed:
		return
	for window: Window in windows():
		if window.visible:
			return
	var owner := get_viewport().gui_get_focus_owner()
	if _panel_shown and owner != null and _dock.is_ancestor_of(owner):
		if _restore_focus():
			get_viewport().set_input_as_handled()


func _on_project_changed() -> void:
	_entities = PackedStringArray()
	_framed = []
	_panel.highlight_rows([])
	_marks.queue_redraw()


func _report(envelope: IpcEnvelope) -> void:
	if envelope != null and envelope.type != "res":
		_message(Messages.of_error(envelope.error))


func _message(text: String) -> void:
	_last_message = text
	EventBus.status_message.emit(text)


## The marks of the selected entities over the 3D view: a ring at each place the composition root gives, drawn while the panel is shown
## and only when the editing overlays are.
class _Marks extends Control:
	var editor: QuantitiesEditor
	var _drawn := PackedVector2Array()

	func _init() -> void:
		name = "QuantitiesMarks"
		mouse_filter = Control.MOUSE_FILTER_IGNORE
		set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)

	## The view pixels the last draw marked.
	func drawn() -> PackedVector2Array:
		return _drawn

	func _process(_delta: float) -> void:
		if editor != null and not editor.selected_entities().is_empty():
			queue_redraw()

	func _draw() -> void:
		_drawn = PackedVector2Array()
		if editor == null or not editor.is_panel_shown() or not Session.view().overlays_shown():
			return
		var camera := editor.active_camera()
		if camera == null:
			return
		for entity_id: String in editor.selected_entities():
			var place: Variant = editor._component(entity_id).get("position")
			if not (place is PackedFloat64Array and (place as PackedFloat64Array).size() == 3):
				continue
			var render := Origin.local_of(place)
			if camera.is_position_behind(render):
				continue
			var at := camera.unproject_position(render)
			_drawn.append(at)
			draw_arc(at, QuantitiesEditor.MARK_RADIUS_PX, 0.0, TAU, 24, QuantitiesEditor.MARK_COLOUR, 2.0, true)
