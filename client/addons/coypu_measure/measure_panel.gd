class_name MeasurePanel
extends PanelContainer
## The measure tool's panel (T-202), in a free corner of the view, near its top left (the plan view's compass is at the top right,
## and in Sandbox the panels float over the view): the mode (Distance, Path, Area, Offset), the design Offset measures against, the
## snap settings (track, axis, structure ends, attach points, the height and the station step) and the results; the prompt is the
## status bar's. A result stays until Clear, and copies as text. Measurements are not saved in the document. The panel
## lives in the 3D view, which has no theme of the app's, so it draws its own dark card.
##
## The panel writes the settings into its [MeasureTool] and says so with [signal settings_changed]; it owns no other behaviour.

signal mode_chosen(mode: StringName)
signal settings_changed()
signal clear_requested()

const WIDTH_PX := 280.0
const RESULTS_HEIGHT_PX := 104.0
const MARGIN_PX := 12.0
static var CARD_COLOUR := CoypuLook.dark(&"surface", 0.92)
static var BORDER_COLOUR := CoypuLook.dark(&"line")
## The app's own check icons, white, so an unticked box shows on the dark card.
const CHECK_ON := preload("res://addons/coypu_shell/assets/icons/check_on.svg")
const CHECK_OFF := preload("res://addons/coypu_shell/assets/icons/check_off.svg")

var _tool: MeasureTool
var _modes := {}  # mode -> Button
var _mode_group := ButtonGroup.new()
var _design_row := HBoxContainer.new()
var _design := OptionButton.new()
var _design_ids: Array[String] = []
var _snap_track := CheckBox.new()
var _snap_axis := CheckBox.new()
var _snap_ends := CheckBox.new()
var _snap_attach := CheckBox.new()
var _points_row := HBoxContainer.new()  # T-314: shown while a scan is in the view
var _snap_points := CheckBox.new()
var _height := OptionButton.new()
var _step := NumberField.new()
var _results := VBoxContainer.new()
var _results_box := VBoxContainer.new()
var _copy_all := Button.new()
var _clear := Button.new()
var _texts: Array[String] = []
var _copy_seam := Callable()


func _init() -> void:
	name = "MeasurePanel"
	# Under the running value's card, which follows the pointer over it.
	z_index = 5
	mouse_filter = Control.MOUSE_FILTER_STOP
	custom_minimum_size = Vector2(WIDTH_PX, 0.0)
	add_theme_stylebox_override(&"panel", card_style())
	var column := VBoxContainer.new()
	column.name = "Column"
	column.add_theme_constant_override(&"separation", 4)
	add_child(column)
	var title := Label.new()
	title.name = "Title"
	title.theme_type_variation = &"PanelTitle"
	title.text = tr("Measure")
	column.add_child(title)

	var modes := HBoxContainer.new()
	modes.name = "Modes"
	column.add_child(modes)
	for mode in MeasureText.MODES:
		var button := Button.new()
		button.name = "Mode_" + String(mode)
		button.text = MeasureText.mode_name(mode)
		button.toggle_mode = true
		button.button_group = _mode_group
		button.focus_mode = Control.FOCUS_NONE
		button.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		button.tooltip_text = _mode_tip(mode)
		button.pressed.connect(func() -> void: mode_chosen.emit(mode))
		modes.add_child(button)
		_modes[mode] = button

	_design_row.name = "DesignRow"
	var design_label := Label.new()
	design_label.text = tr("Design")
	_design_row.add_child(design_label)
	_design.name = "Design"
	_design.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_design.tooltip_text = tr("The design Offset reads the station, offset and height on.")
	_design.item_selected.connect(_on_design_selected)
	_design_row.add_child(_design)
	column.add_child(_design_row)

	var snaps := HBoxContainer.new()
	snaps.name = "Snaps"
	column.add_child(snaps)
	_add_check(snaps, _snap_track, "SnapTrack", tr("Track"), tr("Snap to the nearest track within 20 m, its station rounded to the step."))
	_add_check(snaps, _snap_axis, "SnapAxis", tr("Axis"), tr("Put the point on the track's axis: offset 0."))
	_add_check(snaps, _snap_ends, "SnapEnds", tr("Ends"), tr("Snap to the end of a bridge, tunnel, culvert or wall within 3 m."))
	_add_check(snaps, _snap_attach, "SnapAttach", tr("Attach"), tr("Snap to an attach point of a placed object within 0.5 m."))
	_points_row.name = "PointsRow"
	_points_row.visible = false
	column.add_child(_points_row)
	_add_check(_points_row, _snap_points, "SnapPoints", tr("Scans and meshes"), tr("Take the point of a scan, or of a photogrammetric mesh, under the pointer, with its own coordinates. Where there is none, the other snaps are used."))

	var height_row := HBoxContainer.new()
	height_row.name = "HeightRow"
	var height_label := Label.new()
	height_label.text = tr("Height")
	height_row.add_child(height_label)
	column.add_child(height_row)
	_height.name = "Height"
	_height.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_height.tooltip_text = tr("The height a snapped point takes: the pointer's, the top of rail (cant included), the formation or the ground.")
	for reference in MeasureTool.HEIGHT_REFS:
		_height.add_item(height_text(reference))
	_height.item_selected.connect(_on_height_selected)
	height_row.add_child(_height)
	var step_label := Label.new()
	step_label.text = tr("Step [m]")
	step_label.tooltip_text = tr("A track snap rounds the station to this step; 0 keeps the station under the pointer.")
	step_label.mouse_filter = Control.MOUSE_FILTER_PASS
	height_row.add_child(step_label)
	_step.name = "StationStep"
	_step.minimum = 0.0
	_step.custom_minimum_size = Vector2(52.0, 0.0)
	_step.tooltip_text = step_label.tooltip_text
	_step.value_edited.connect(_on_step_edited)
	height_row.add_child(_step)

	# The results, shown once there is one.
	_results_box.name = "ResultsBox"
	column.add_child(_results_box)
	_results_box.add_child(HSeparator.new())
	var scroll := ScrollContainer.new()
	scroll.name = "ResultsScroll"
	scroll.custom_minimum_size = Vector2(0.0, RESULTS_HEIGHT_PX)
	scroll.horizontal_scroll_mode = ScrollContainer.SCROLL_MODE_DISABLED
	_results_box.add_child(scroll)
	_results.name = "Results"
	_results.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	scroll.add_child(_results)

	var buttons := HBoxContainer.new()
	buttons.name = "Buttons"
	_results_box.add_child(buttons)
	_copy_all.name = "CopyAll"
	_copy_all.text = tr("Copy all")
	_copy_all.tooltip_text = tr("Copy every result as text.")
	_copy_all.pressed.connect(func() -> void: copy_all())
	buttons.add_child(_copy_all)
	_clear.name = "Clear"
	_clear.text = tr("Clear")
	_clear.tooltip_text = tr("Remove every result. Measurements are not saved in the project.")
	_clear.pressed.connect(func() -> void: clear_requested.emit())
	buttons.add_child(_clear)
	_sync_buttons()
	visible = false


func _add_check(row: HBoxContainer, box: CheckBox, box_name: String, text: String, tip: String) -> void:
	box.name = box_name
	box.text = text
	box.tooltip_text = tip
	box.focus_mode = Control.FOCUS_NONE
	box.add_theme_icon_override(&"checked", CHECK_ON)
	box.add_theme_icon_override(&"unchecked", CHECK_OFF)
	box.toggled.connect(func(_on: bool) -> void: _on_snap_toggled())
	row.add_child(box)


## The tool the panel's settings are written into; the panel shows the tool's settings.
func bind(tool: MeasureTool) -> void:
	_tool = tool
	sync_from_tool()


## Shows the tool's mode and settings, without emitting.
func sync_from_tool() -> void:
	if _tool == null:
		return
	for mode: StringName in _modes:
		(_modes[mode] as Button).set_pressed_no_signal(mode == _tool.mode())
	_snap_track.set_pressed_no_signal(_tool.snap_track)
	_snap_axis.set_pressed_no_signal(_tool.snap_axis)
	_snap_ends.set_pressed_no_signal(_tool.snap_structure_ends)
	_snap_attach.set_pressed_no_signal(_tool.snap_attach)
	_snap_points.set_pressed_no_signal(_tool.snap_points)
	_height.select(maxi(MeasureTool.HEIGHT_REFS.find(_tool.height_ref), 0))
	_step.set_value(_tool.station_step)
	_design_row.visible = _tool.mode() == MeasureText.OFFSET


## Offers the scan's points to snap to, or takes the choice away (T-314).
func set_points_offered(offered: bool) -> void:
	_points_row.visible = offered


## The designs Offset can measure against: `designs` is `[{id, name}]`. The tool's design stays chosen when it is still there; else
## `preferred`, else the first.
func set_designs(designs: Array, preferred: String = "") -> void:
	_design.clear()
	_design_ids.clear()
	for entry: Dictionary in designs:
		DataText.add_item(_design, String(entry.get("name", entry.get("id", ""))))
		_design_ids.append(String(entry.get("id", "")))
	if _tool == null:
		return
	var wanted := _tool.design_id if _design_ids.has(_tool.design_id) else preferred
	if not _design_ids.has(wanted):
		wanted = _design_ids[0] if not _design_ids.is_empty() else ""
	_tool.design_id = wanted
	if not wanted.is_empty():
		_design.select(_design_ids.find(wanted))


func design_ids() -> Array[String]:
	return _design_ids.duplicate()


## The panel's dark card, which the running value's card shares.
static func card_style() -> StyleBoxFlat:
	var box := StyleBoxFlat.new()
	box.bg_color = CARD_COLOUR
	box.border_color = BORDER_COLOUR
	box.set_border_width_all(1)
	box.set_corner_radius_all(6)
	box.set_content_margin_all(10)
	return box


## Adds a finished measurement: its title and lines, and a Copy button.
func add_result(mode: StringName, reply: Dictionary, design_names: Dictionary = {}) -> void:
	var text := MeasureText.copy_text(mode, reply, design_names)
	var index := _texts.size()
	_texts.append(text)
	var row := HBoxContainer.new()
	row.name = "Result_%d" % index
	var label := Label.new()
	label.name = "Text"
	label.text = text
	label.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	label.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	label.custom_minimum_size = Vector2(WIDTH_PX - 96.0, 0.0)
	row.add_child(label)
	var copy := Button.new()
	copy.name = "Copy"
	copy.text = tr("Copy")
	copy.tooltip_text = tr("Copy this result as text.")
	copy.focus_mode = Control.FOCUS_NONE
	copy.size_flags_vertical = Control.SIZE_SHRINK_BEGIN
	copy.pressed.connect(func() -> void: copy_result(index))
	row.add_child(copy)
	_results.add_child(row)
	_results.move_child(row, 0)
	_sync_buttons()


func result_count() -> int:
	return _texts.size()


## The text of result `index` (0 is the first measured).
func result_text(index: int) -> String:
	return _texts[index] if index >= 0 and index < _texts.size() else ""


func all_text() -> String:
	return "\n\n".join(_texts)


func clear_results() -> void:
	_texts.clear()
	for row in _results.get_children():
		row.queue_free()
	_sync_buttons()


## Test seam: `(text) -> void` replaces the clipboard. Empty restores it.
func set_copy_seam(seam: Callable) -> void:
	_copy_seam = seam


func copy_result(index: int) -> void:
	_copy(result_text(index))


func copy_all() -> void:
	_copy(all_text())


## Puts the panel in a view of `bounds` where it covers none of `blocked` (the floating panels and ribbon over the view, in its
## pixels): as near the top left as it can.
func place_in(bounds: Vector2, blocked: Array[Rect2] = []) -> void:
	reset_size()
	position = free_corner(bounds, get_combined_minimum_size(), blocked)


## The top-left corner for a box of `box` in a view of `bounds` that keeps a margin from the view's edges and from each of `blocked`:
## the highest, then the leftmost, of the corners beside or under them. The view's top left when none is free.
static func free_corner(bounds: Vector2, box: Vector2, blocked: Array[Rect2]) -> Vector2:
	var xs: Array[float] = [MARGIN_PX, bounds.x - box.x - MARGIN_PX]
	var ys: Array[float] = [MARGIN_PX]
	for rect in blocked:
		xs.append_array([rect.end.x + MARGIN_PX, rect.position.x - box.x - MARGIN_PX])
		ys.append(rect.end.y + MARGIN_PX)
	ys.sort()
	xs.sort()
	for y in ys:
		for x in xs:
			var at := Rect2(Vector2(x, y), box)
			if x < MARGIN_PX - 0.5 or y < MARGIN_PX - 0.5 or at.end.x > bounds.x - MARGIN_PX + 0.5 or at.end.y > bounds.y - MARGIN_PX + 0.5:
				continue
			if blocked.all(func(rect: Rect2) -> bool: return not rect.grow(MARGIN_PX - 1.0).intersects(at)):
				return at.position
	return Vector2(MARGIN_PX, MARGIN_PX)


func mode_button(mode: StringName) -> Button:
	return _modes.get(mode)


func check(box_name: StringName) -> CheckBox:
	match box_name:
		&"track":
			return _snap_track
		&"axis":
			return _snap_axis
		&"structure_ends":
			return _snap_ends
		&"attach":
			return _snap_attach
		&"points":
			return _snap_points
	return null


func height_button() -> OptionButton:
	return _height


func step_field() -> NumberField:
	return _step


func design_button() -> OptionButton:
	return _design


static func height_text(reference: String) -> String:
	match reference:
		"top_of_rail":
			return TranslationServer.translate("Top of rail")
		"formation":
			return TranslationServer.translate("Formation")
		"ground":
			return TranslationServer.translate("Ground")
	return TranslationServer.translate("Pointer")


static func _mode_tip(mode: StringName) -> String:
	match mode:
		MeasureText.DISTANCE:
			return TranslationServer.translate("The distance between two points: its length, horizontal length, rise and grade.")
		MeasureText.PATH:
			return TranslationServer.translate("The length of a polyline: click its points, Enter or a double click ends it.")
		MeasureText.AREA:
			return TranslationServer.translate("The horizontal area of a polygon: click its corners, Enter or a double click closes it.")
		MeasureText.OFFSET:
			return TranslationServer.translate("One point's station, offset and height above the top of rail, cant included, on the chosen design.")
	return ""


func _copy(text: String) -> void:
	if _copy_seam.is_valid():
		_copy_seam.call(text)
	else:
		DisplayServer.clipboard_set(text.replace(Fmt.MINUS, "-"))


func _sync_buttons() -> void:
	_copy_all.disabled = _texts.is_empty()
	_clear.disabled = _texts.is_empty()
	_results_box.visible = not _texts.is_empty()
	# Once the new rows have wrapped: the panel shrinks to them.
	reset_size.call_deferred()


func _on_design_selected(index: int) -> void:
	if _tool == null or index < 0 or index >= _design_ids.size():
		return
	_tool.design_id = _design_ids[index]
	settings_changed.emit()


func _on_height_selected(index: int) -> void:
	if _tool == null or index < 0 or index >= MeasureTool.HEIGHT_REFS.size():
		return
	_tool.height_ref = MeasureTool.HEIGHT_REFS[index]
	settings_changed.emit()


func _on_step_edited(value: float) -> void:
	if _tool == null:
		return
	_tool.station_step = maxf(value, 0.0)
	settings_changed.emit()


func _on_snap_toggled() -> void:
	if _tool == null:
		return
	_tool.snap_track = _snap_track.button_pressed
	_tool.snap_axis = _snap_axis.button_pressed
	_tool.snap_structure_ends = _snap_ends.button_pressed
	_tool.snap_attach = _snap_attach.button_pressed
	_tool.snap_points = _snap_points.button_pressed
	settings_changed.emit()
