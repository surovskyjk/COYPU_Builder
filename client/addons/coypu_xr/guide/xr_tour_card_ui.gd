class_name XrTourCardUi
extends Control
## The controls of the tour's card (T-325, contract 2): where the user is in the tour, the step's title and text, its button as it lies on
## the controller, a note, up to two buttons of the step's own, and *Back*, *Skip*, *End* and *Leave VR*. It owns no behaviour.

signal back_pressed()
signal skip_pressed()
signal end_pressed()
signal leave_pressed()
signal action_pressed(id: StringName)
signal hovered()
signal pressed_any()
## Something on the card looks different now: it is drawn again.
signal changed()

const TEXT_PX := 34
const SIDE_PX := 54
const ACTIONS_MOST := 2
const FOOT_PX := Vector2(190, 76)
const ARROW_PX := Vector2(34, 90)

var _count: Label
var _title: Label
var _text: Label
var _note: Label
var _body: HBoxContainer
var _button_column: VBoxContainer
var _glyph := XrButtonGlyph.new()
var _caption: Label
var _actions: HBoxContainer
var _buttons := {}  # node name -> Button
var _action_ids: Array[StringName] = []
var _arrow := Arrow.new()


## The arrow at the card's edge: which way to look.
class Arrow extends Control:
	var way := Vector2.ZERO

	func _draw() -> void:
		if way == Vector2.ZERO:
			return
		var middle := Vector2(size.x * 0.5 + way.x * (size.x * 0.5 - ARROW_PX.x * 0.5 - 8.0), size.y * 0.5)
		if way.x == 0.0:
			middle = Vector2(size.x * 0.75, ARROW_PX.x * 0.5 + 12.0)
		var ahead := Vector2(way.x, -way.y) * ARROW_PX.x * 0.5
		var across := Vector2(-ahead.y, ahead.x).normalized() * ARROW_PX.y * 0.5
		draw_colored_polygon(PackedVector2Array([middle + ahead, middle - ahead + across, middle - ahead - across]), XrTourMarks.COLOUR)


func _init() -> void:
	name = "TourCardUi"
	size = Vector2(XrTourCard.SIZE_PX)
	mouse_filter = Control.MOUSE_FILTER_STOP
	theme = XrPanelStyle.theme()
	var background := Panel.new()
	background.name = "Background"
	var plate := XrPanelStyle.block(XrPanelStyle.BACKGROUND, XrPanelStyle.NORMAL, 4)
	plate.set_corner_radius_all(26)
	background.add_theme_stylebox_override(&"panel", plate)
	background.set_anchors_preset(Control.PRESET_FULL_RECT)
	background.mouse_filter = Control.MOUSE_FILTER_IGNORE
	add_child(background)
	var rows := VBoxContainer.new()
	rows.name = "Rows"
	rows.set_anchors_preset(Control.PRESET_FULL_RECT)
	rows.offset_left = SIDE_PX
	rows.offset_right = -SIDE_PX
	rows.offset_top = XrPanelStyle.MARGIN_PX
	rows.offset_bottom = -XrPanelStyle.MARGIN_PX
	rows.add_theme_constant_override(&"separation", XrPanelStyle.GAP_PX)
	add_child(rows)
	_count = _label(rows, "Count", XrPanelStyle.NOTE_PX)
	_count.add_theme_color_override(&"font_color", XrPanelStyle.HIGHLIGHT)
	_title = _label(rows, "Title", XrPanelStyle.TITLE_PX)
	_body = HBoxContainer.new()
	_body.name = "Body"
	_body.size_flags_vertical = Control.SIZE_EXPAND_FILL
	_body.add_theme_constant_override(&"separation", 22)
	rows.add_child(_body)
	_button_column = VBoxContainer.new()
	_button_column.name = "Button"
	_button_column.custom_minimum_size = Vector2(190, 0)
	_body.add_child(_button_column)
	_button_column.add_child(_glyph)
	_caption = _label(_button_column, "Caption", XrPanelStyle.NOTE_PX)
	_caption.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	_caption.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_caption.add_theme_constant_override(&"line_spacing", -4)
	var words := VBoxContainer.new()
	words.name = "Words"
	words.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_body.add_child(words)
	_text = _label(words, "Text", TEXT_PX)
	_text.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_note = _label(words, "Note", XrPanelStyle.NOTE_PX)
	_note.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_note.add_theme_color_override(&"font_color", XrPanelStyle.WARNING)
	_actions = _strip(rows, "Actions")
	for index in ACTIONS_MOST:
		_button(_actions, "Action%d" % index, "", func() -> void: _act(index), XrPanelStyle.BUTTON_PX)
	var foot := _strip(rows, "Foot")
	_button(foot, "TourBack", tr("Back"), back_pressed.emit, FOOT_PX)
	_button(foot, "TourSkip", tr("Skip"), skip_pressed.emit, FOOT_PX)
	_button(foot, "TourEnd", tr("End"), end_pressed.emit, FOOT_PX)
	_button(foot, "TourLeave", tr("Leave VR"), leave_pressed.emit, Vector2(230, FOOT_PX.y))
	_arrow.name = "Arrow"
	_arrow.set_anchors_preset(Control.PRESET_FULL_RECT)
	_arrow.mouse_filter = Control.MOUSE_FILTER_IGNORE
	add_child(_arrow)
	set_actions([])
	set_button({}, XrInput.RIGHT)


## The words: where in the tour, the title, what to do, and a note, empty for none.
func set_words(count: String, title: String, text: String, note: String) -> void:
	for pair: Array in [[_count, count], [_title, title], [_text, text], [_note, note]]:
		var label: Label = pair[0]
		if label.text != String(pair[1]):
			label.text = pair[1]
			changed.emit()
	if _note.visible == note.is_empty():
		_note.visible = not note.is_empty()
		changed.emit()


## The button the step waits for, as [method XrTour.wanted] gives it, for the hand `pointing`; empty hides it.
func set_button(wanted: Dictionary, pointing: StringName) -> void:
	var shown := not wanted.is_empty() and _action_ids.is_empty()
	if _button_column.visible != shown:
		_button_column.visible = shown
		changed.emit()
	if not shown:
		return
	var side := pointing if XrActions.on_side({"hand": wanted["hand"]}, pointing, pointing) else _other(pointing)
	var control := XrActions.control_name(wanted["control"], side)
	var caption := tr("Both controllers: %s") % control if wanted["hand"] == XrActions.BOTH \
			else tr("%s: %s") % [XrActions.side_name(side), control]
	if _caption.text != caption or _glyph.control() != wanted["control"] or _glyph.side() != side:
		_caption.text = caption
		_glyph.set_button(wanted["control"], side)
		changed.emit()


## The step's own buttons, each `[id, caption]`, at most [constant ACTIONS_MOST].
func set_actions(actions: Array) -> void:
	_action_ids.clear()
	for index in ACTIONS_MOST:
		var shown := index < actions.size()
		var made: Button = _buttons["Action%d" % index]
		if made.visible != shown or shown and made.text != String(actions[index][1]):
			made.visible = shown
			made.text = String(actions[index][1]) if shown else ""
			changed.emit()
		if shown:
			_action_ids.append(actions[index][0])
	_actions.visible = not actions.is_empty()


## Whether there is a step to go back to and one to skip.
func set_ways(can_go_back: bool, can_skip: bool) -> void:
	for pair: Array in [["TourBack", can_go_back], ["TourSkip", can_skip]]:
		var made: Button = _buttons[pair[0]]
		if made.disabled == bool(pair[1]):
			made.disabled = not bool(pair[1])
			changed.emit()


## The arrow at the edge, towards `way` ([method XrTourCard.way_to]); zero for none.
func set_way(way: Vector2) -> void:
	if _arrow.way != way:
		_arrow.way = way
		_arrow.queue_redraw()
		changed.emit()


func way() -> Vector2:
	return _arrow.way


func button(button_name: String) -> Button:
	return _buttons.get(button_name)


func buttons() -> Array:
	return _buttons.values()


## The button of the action `id`, or null while the step has none.
func action_button(id: StringName) -> Button:
	var index := _action_ids.find(id)
	return _buttons["Action%d" % index] if index >= 0 else null


func title_text() -> String:
	return _title.text


func text() -> String:
	return _text.text


func note_text() -> String:
	return _note.text if _note.visible else ""


func glyph() -> XrButtonGlyph:
	return _glyph if _button_column.visible else null


func labels() -> Array[Label]:
	return [_count, _title, _text, _note, _caption]


func _act(index: int) -> void:
	if index < _action_ids.size():
		action_pressed.emit(_action_ids[index])


func _label(parent: Control, label_name: String, font_px: int) -> Label:
	var made := Label.new()
	made.name = label_name
	made.add_theme_font_size_override(&"font_size", font_px)
	parent.add_child(made)
	return made


func _strip(parent: Control, row_name: String) -> HBoxContainer:
	var row := HBoxContainer.new()
	row.name = row_name
	row.add_theme_constant_override(&"separation", XrPanelStyle.GAP_PX)
	parent.add_child(row)
	return row


func _button(parent: Control, button_name: String, caption: String, action: Callable, least: Vector2) -> void:
	var made := XrPanelStyle.PanelButton.new()
	made.name = button_name
	made.text = caption
	made.custom_minimum_size = least
	made.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	made.focus_mode = Control.FOCUS_NONE
	made.clip_text = true
	made.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
	made.pressed.connect(action)
	made.pressed.connect(pressed_any.emit)
	made.mouse_entered.connect(func() -> void:
		if not made.disabled:
			hovered.emit())
	parent.add_child(made)
	_buttons[button_name] = made


static func _other(side: StringName) -> StringName:
	return XrInput.LEFT if side == XrInput.RIGHT else XrInput.RIGHT
