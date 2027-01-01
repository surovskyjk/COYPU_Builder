class_name RunPlansPanel
extends HBoxContainer
## The Trains tab of the bottom slot (T-295), arranged as the COYPU manual has it since T-360: on the left the followed train, how the
## lines are drawn, the places to look at and the time, and beside them the time-distance diagram. The plan and its commands stand in the
## row of the tabs ([method tab_head]). Without a plan a note says how to make one.

signal make_requested()
signal edit_requested()
signal delete_requested()
signal play_requested(plan_id: String)
signal train_chosen(index: int)
signal scrubbed(seconds: float)

enum Command { MAKE, TURN, DELETE, TRACK }

const COLUMN_WIDTH_PX := 172.0
const LINE_PX := 18.0
## The places and the services that are shown before somebody asks for all.
const MARKS_SHOWN := 3
const SERVICES_SHOWN := 4

var _view := PlanDiagramView.new()
var _head := HBoxContainer.new()
var _plan := PlanDialog._option()
var _edit := Button.new()
var _more := MenuButton.new()
var _make := Button.new()
var _hint := StateNote.new()
var _column := VBoxContainer.new()
var _train := PlanDialog._option()
var _services := HFlowContainer.new()
var _note := Label.new()
var _marks := VBoxContainer.new()
var _all := LinkButton.new()
var _clock := Label.new()
var _time_title: Label

var _trains: Array[PlanTrain] = []
var _diagrams: Array[PlanDiagram] = []
var _diagram := 0
var _found: Array[Dictionary] = []
var _headway := 120.0
var _span := 0.0
var _all_shown := false


func _init() -> void:
	name = "Trains"
	add_theme_constant_override(&"separation", 16)
	_build_head()
	_build_column()
	var main := Control.new()
	main.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	main.size_flags_vertical = Control.SIZE_EXPAND_FILL
	add_child(main)
	_view.set_anchors_preset(Control.PRESET_FULL_RECT)
	main.add_child(_view)
	var middle := CenterContainer.new()
	middle.set_anchors_preset(Control.PRESET_FULL_RECT)
	middle.mouse_filter = Control.MOUSE_FILTER_IGNORE
	main.add_child(middle)
	middle.add_child(_hint)
	_make.text = tr("Make a plan…")
	_make.tooltip_text = tr("Several trains from the project's runs")
	_make.pressed.connect(func() -> void: make_requested.emit())
	_hint.custom_minimum_size.x = 420.0
	_hint.add_action(_make)
	_view.scrubbed.connect(func(seconds: float) -> void: scrubbed.emit(seconds))
	_view.train_chosen.connect(func(index: int) -> void: train_chosen.emit(index))
	visibility_changed.connect(func() -> void:
		if is_visible_in_tree():
			_view.queue_redraw())
	show_plans([], "", false)


func _build_head() -> void:
	_head.name = "TrainsControls"
	_head.add_theme_constant_override(&"separation", 6)
	add_child(_head)
	_plan.tooltip_text = tr("The plan to play")
	_plan.item_selected.connect(func(index: int) -> void: play_requested.emit(String(_plan.get_item_metadata(index))))
	_edit.text = tr("Edit…")
	_edit.pressed.connect(func() -> void: edit_requested.emit())
	_more.text = "⋯"
	_more.flat = false
	_more.focus_mode = Control.FOCUS_ALL
	_more.tooltip_text = tr("More commands of the plan")
	_more.accessibility_name = _more.tooltip_text
	_more.about_to_popup.connect(_fill_menu)
	_more.get_popup().id_pressed.connect(_on_command)
	for control: Control in [_plan, _edit, _more]:
		_head.add_child(control)


func _build_column() -> void:
	_column.custom_minimum_size.x = COLUMN_WIDTH_PX
	_column.add_theme_constant_override(&"separation", 3)
	add_child(_column)
	_column.add_child(_heading(tr("Followed train")))
	_train.item_selected.connect(func(index: int) -> void: train_chosen.emit(int(_train.get_item_metadata(index))))
	_column.add_child(_train)
	var scroll := ScrollContainer.new()
	scroll.horizontal_scroll_mode = ScrollContainer.SCROLL_MODE_DISABLED
	scroll.follow_focus = true
	scroll.size_flags_vertical = Control.SIZE_EXPAND_FILL
	_column.add_child(scroll)
	var found := VBoxContainer.new()
	found.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	found.add_theme_constant_override(&"separation", 1)
	scroll.add_child(found)
	_services.add_theme_constant_override(&"h_separation", 10)
	_services.add_theme_constant_override(&"v_separation", 0)
	found.add_child(_services)
	found.add_child(HSeparator.new())
	_note.theme_type_variation = &"RowHeading"
	_note.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	found.add_child(_note)
	_marks.add_theme_constant_override(&"separation", 0)
	found.add_child(_marks)
	_all.underline = LinkButton.UNDERLINE_MODE_ON_HOVER
	_all.focus_mode = Control.FOCUS_ALL
	_all.size_flags_horizontal = Control.SIZE_SHRINK_BEGIN
	_all.pressed.connect(func() -> void:
		_all_shown = not _all_shown
		_list_marks()
		scroll.ensure_control_visible.call_deferred(_all))
	found.add_child(_all)
	_column.add_child(HSeparator.new())
	var row := _row()
	_column.add_child(row)
	_time_title = _heading(tr("Time [min:s]"))
	_time_title.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	row.add_child(_time_title)
	_clock.theme_type_variation = &"RowValue"
	row.add_child(_clock)


static func _row() -> HBoxContainer:
	var row := HBoxContainer.new()
	row.custom_minimum_size.y = LINE_PX
	row.add_theme_constant_override(&"separation", 5)
	return row


static func _word(text: String, type: StringName) -> Label:
	var label := Label.new()
	label.theme_type_variation = type
	label.text = text
	return label


static func _heading(text: String) -> Label:
	var label := _word(text, &"RowHeading")
	label.clip_text = true
	label.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
	return label


## The controls the shell puts in the row of the tabs while this tab is open.
func tab_head() -> Control:
	return _head


func _fill_menu() -> void:
	var menu := _more.get_popup()
	menu.clear()
	menu.add_item(tr("Make a plan…"), Command.MAKE)
	menu.set_item_disabled(-1, _make.disabled)
	if _trains.is_empty():
		return
	menu.add_check_item(tr("Turn the axes"), Command.TURN)
	menu.set_item_checked(-1, _view.is_turned())
	menu.set_item_tooltip(-1, tr("Distance across and time down, as in a printed timetable"))
	if _diagrams.size() > 1:
		menu.add_separator(tr("The track the diagram shows"))
		for i in _diagrams.size():
			menu.add_radio_check_item(_diagrams[i].name, Command.TRACK + i)
			menu.set_item_auto_translate_mode(-1, Node.AUTO_TRANSLATE_MODE_DISABLED)
			menu.set_item_checked(-1, i == _diagram)
	menu.add_separator()
	menu.add_item(tr("Delete the plan"), Command.DELETE)


func _on_command(id: int) -> void:
	match id:
		Command.MAKE:
			make_requested.emit()
		Command.TURN:
			set_turned(not _view.is_turned())
		Command.DELETE:
			delete_requested.emit()
		_:
			_diagram = id - Command.TRACK
			_show_diagram()


func set_turned(on: bool) -> void:
	_view.set_turned(on)


## Lists the plans, `{id, name}` each, `shown` the one that plays. `can_make` is whether the project has a run to make one from.
func show_plans(plans: Array[Dictionary], shown: String, can_make: bool) -> void:
	_plan.clear()
	for plan: Dictionary in plans:
		DataText.add_item(_plan, String(plan["name"]))
		_plan.set_item_metadata(_plan.item_count - 1, plan["id"])
		if String(plan["id"]) == shown:
			_plan.select(_plan.item_count - 1)
	if shown.is_empty() and _plan.item_count > 0:
		_plan.select(-1)
		_plan.text = tr("Choose a plan")
	for control: Control in [_plan, _edit, _more]:
		control.visible = not plans.is_empty()
	_make.visible = plans.is_empty()
	_make.disabled = not can_make
	_edit.disabled = shown.is_empty()
	if plans.is_empty():
		_hint.text = tr("A plan runs several trains at once. Make one from the project's runs.") if can_make \
			else tr("A plan runs several trains at once. Import or compute a run first.")
	else:
		_hint.text = tr("Choose a plan to see its trains here.")
	if shown.is_empty():
		show_trains([], [], 120.0, 0.0)


## Shows the trains of the plan that plays on its diagrams.
func show_trains(trains: Array[PlanTrain], diagrams: Array[PlanDiagram], headway_s: float, span_s: float) -> void:
	_trains = trains
	_diagrams = diagrams
	_headway = headway_s
	_span = span_s
	_diagram = 0
	_all_shown = false
	_train.clear()
	for i in trains.size():
		DataText.add_item(_train, trains[i].name)
		_train.set_item_metadata(i, i)
	_column.visible = not trains.is_empty()
	_time_title.text = tr("Time [h:min:s]") if span_s >= 3600.0 else tr("Time [min:s]")
	_hint.visible = trains.is_empty()
	_show_diagram()


## How the line of each service on the diagram is drawn, with its name.
func _list_services(diagram: PlanDiagram) -> void:
	_clear(_services)
	var seen := {}
	for index: int in diagram.trains_on(_trains) if diagram != null else []:
		var train := _trains[index]
		if not seen.has(train.service):
			seen[train.service] = train
	var services := seen.keys()
	services.sort()
	for index in mini(services.size(), SERVICES_SHOWN):
		var train: PlanTrain = seen[services[index]]
		var row := _row()
		row.tooltip_auto_translate_mode = Node.AUTO_TRANSLATE_MODE_DISABLED
		row.tooltip_text = train.service_name
		row.mouse_filter = Control.MOUSE_FILTER_PASS
		row.add_child(_Mark.new(train))
		var label := _word(train.service_name, &"RowName")
		label.auto_translate_mode = Node.AUTO_TRANSLATE_MODE_DISABLED
		label.mouse_filter = Control.MOUSE_FILTER_IGNORE
		row.add_child(label)
		_services.add_child(row)
		if row.get_combined_minimum_size().x > COLUMN_WIDTH_PX - 12.0:
			label.clip_text = true
			label.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
			label.custom_minimum_size.x = COLUMN_WIDTH_PX - 12.0 - _Mark.WIDTH_PX - 5.0
	if services.size() > SERVICES_SHOWN:
		var more := services.size() - SERVICES_SHOWN
		var rest := _word(tr_n("and %s more", "and %s more", more) % Fmt.count(more), &"RowUnit")
		rest.mouse_filter = Control.MOUSE_FILTER_PASS
		rest.tooltip_auto_translate_mode = Node.AUTO_TRANSLATE_MODE_DISABLED
		rest.tooltip_text = "\n".join(services.slice(SERVICES_SHOWN).map(func(index: int) -> String: return (seen[index] as PlanTrain).service_name))
		_services.add_child(rest)


func _show_diagram() -> void:
	_found = []
	var diagram: PlanDiagram = _diagrams[_diagram] if _diagram < _diagrams.size() else null
	if diagram != null:
		_found = diagram.marks(_trains, _headway)
	_list_services(diagram)
	_list_marks()
	_view.show_diagram(diagram, _trains, _found, _span)


func _list_marks() -> void:
	_clear(_marks)
	_note.text = tr("Nothing to mark: no trains meet on one track, and none follows too closely.") if _found.is_empty() \
		else tr_n("%s place to look at", "%s places to look at", _found.size()) % Fmt.count(_found.size())
	_note.theme_type_variation = &"RowUnit" if _found.is_empty() else &"RowHeading"
	for index in _found.size() if _all_shown else mini(_found.size(), MARKS_SHOWN):
		var mark := _found[index]
		var row := _row()
		row.add_child(_Mark.new(null))
		var at := LinkButton.new()
		at.text = Fmt.duration(float(mark["t"]), true)
		at.tooltip_text = PlanText.mark_tip(mark, _trains)
		at.underline = LinkButton.UNDERLINE_MODE_ON_HOVER
		at.focus_mode = Control.FOCUS_ALL
		at.size_flags_vertical = Control.SIZE_SHRINK_CENTER
		at.pressed.connect(_on_mark_chosen.bind(index))
		row.add_child(at)
		var words := _word(PlanText.mark_words(mark), &"RowName")
		words.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		words.clip_text = true
		words.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
		words.mouse_filter = Control.MOUSE_FILTER_PASS
		words.tooltip_text = at.tooltip_text
		row.add_child(words)
		_marks.add_child(row)
	_all.visible = _found.size() > MARKS_SHOWN
	_all.text = tr("Show fewer") if _all_shown else tr("Show all (%s)") % Fmt.count(_found.size())


static func _clear(box: Container) -> void:
	for child in box.get_children():
		child.free()


func _on_mark_chosen(index: int) -> void:
	scrubbed.emit(float(_found[index]["t"]))


## The followed train and the clock, which move with every tick and repaint nothing.
func set_followed(index: int) -> void:
	_view.set_followed(index)
	if index >= 0 and index < _train.item_count:
		_train.select(index)


func set_time(seconds: float) -> void:
	_view.set_time(seconds)
	# In a plan of an hour or more every time has its hours, as the heading says.
	_clock.text = ("0:0" if seconds < 600.0 else "0:") + Fmt.duration(seconds, true) if _span >= 3600.0 and seconds < 3600.0 else Fmt.duration(seconds, true)


func view() -> PlanDiagramView:
	return _view


func marks() -> Array[Dictionary]:
	return _found


func make_button() -> Button:
	return _make


func hint_text() -> String:
	return _hint.text if _hint.visible else ""


func edit_button() -> Button:
	return _edit


func more_button() -> MenuButton:
	return _more


func marks_box() -> VBoxContainer:
	return _marks


func services_box() -> HFlowContainer:
	return _services


func all_button() -> LinkButton:
	return _all


func clock_text() -> String:
	return _clock.text


## How the line of a service is drawn, or the sign of a place to look at where there is no train.
class _Mark:
	extends Control

	const WIDTH_PX := 18.0

	var _of: PlanTrain

	func _init(of: PlanTrain) -> void:
		_of = of
		custom_minimum_size = Vector2(WIDTH_PX if of != null else PlanDiagramView.MARK_PX, PlanDiagramView.MARK_PX)
		size_flags_vertical = Control.SIZE_SHRINK_CENTER
		mouse_filter = Control.MOUSE_FILTER_IGNORE

	func _draw() -> void:
		if _of == null:
			draw_texture_rect(CoypuLook.sign_of(&"warning"), Rect2(Vector2.ZERO, Vector2.ONE * PlanDiagramView.MARK_PX), false, CoypuLook.of(self, &"warning"))
			return
		var y := roundf(size.y * 0.5)
		var colour := PlanDiagramView.colour_of(self, _of.colour)
		if PlanDiagramView.is_dashed(_of):
			draw_multiline(CoypuLook.dashes(PackedVector2Array([Vector2(0.0, y), Vector2(WIDTH_PX, y)]), 6.0, 3.0), colour, 2.0)
		else:
			draw_line(Vector2(0.0, y), Vector2(WIDTH_PX, y), colour, 2.0)
