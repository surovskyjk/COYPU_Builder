class_name RunPlansPanel
extends HBoxContainer
## The Trains tab of the bottom slot (T-295): the time-distance diagram, and beside it the plan with its commands, the train that is
## followed and what the diagram marks. Without a plan it says how to make one.

signal make_requested()
signal edit_requested()
signal delete_requested()
signal play_requested(plan_id: String)
signal train_chosen(index: int)
signal scrubbed(seconds: float)

const SIDE_PX := 214.0

var _view := PlanDiagramView.new()
var _plan := PlanDialog._option()
var _diagram := PlanDialog._option()
var _train := PlanDialog._option()
var _make := Button.new()
var _edit := Button.new()
var _delete := Button.new()
var _turn := Button.new()
var _marks := ItemList.new()
var _note := Label.new()
var _hint := Label.new()

var _trains: Array[PlanTrain] = []
var _diagrams: Array[PlanDiagram] = []
var _found: Array[Dictionary] = []
var _headway := 120.0
var _span := 0.0


func _init() -> void:
	name = "Trains"
	add_theme_constant_override(&"separation", 8)
	var main := Control.new()
	main.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	main.size_flags_vertical = Control.SIZE_EXPAND_FILL
	add_child(main)
	_view.set_anchors_preset(Control.PRESET_FULL_RECT)
	main.add_child(_view)
	_hint.set_anchors_preset(Control.PRESET_FULL_RECT)
	_hint.theme_type_variation = &"MutedLabel"
	_hint.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	_hint.vertical_alignment = VERTICAL_ALIGNMENT_CENTER
	_hint.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_hint.mouse_filter = Control.MOUSE_FILTER_IGNORE
	main.add_child(_hint)
	var side := VBoxContainer.new()
	side.custom_minimum_size.x = SIDE_PX
	side.add_theme_constant_override(&"separation", 4)
	add_child(side)
	_plan.tooltip_text = tr("The plan to play")
	_plan.item_selected.connect(func(index: int) -> void: play_requested.emit(String(_plan.get_item_metadata(index))))
	side.add_child(_plan)
	var row := HBoxContainer.new()
	row.add_theme_constant_override(&"separation", 4)
	side.add_child(row)
	_make.text = tr("Make a plan…")
	_make.tooltip_text = tr("Several trains from the project's runs")
	_make.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_make.pressed.connect(func() -> void: make_requested.emit())
	_edit.text = tr("Edit…")
	_edit.pressed.connect(func() -> void: edit_requested.emit())
	_delete.text = tr("Delete")
	_delete.pressed.connect(func() -> void: delete_requested.emit())
	for button: Button in [_make, _edit]:
		row.add_child(button)
	_diagram.tooltip_text = tr("The track the diagram shows")
	_diagram.item_selected.connect(func(_index: int) -> void: _show_diagram())
	side.add_child(_diagram)
	_train.item_selected.connect(func(index: int) -> void: train_chosen.emit(int(_train.get_item_metadata(index))))
	side.add_child(_train)
	_note.theme_type_variation = &"MutedLabel"
	_note.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_note.custom_minimum_size.x = SIDE_PX
	side.add_child(_note)
	_marks.size_flags_vertical = Control.SIZE_EXPAND_FILL
	_marks.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
	_marks.item_selected.connect(_on_mark_chosen)
	side.add_child(_marks)
	var last := HBoxContainer.new()
	last.add_theme_constant_override(&"separation", 4)
	side.add_child(last)
	_turn.text = tr("Turn the axes")
	_turn.tooltip_text = tr("Distance across and time down, as in a printed timetable")
	_turn.toggle_mode = true
	_turn.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_turn.toggled.connect(func(on: bool) -> void: _view.set_turned(on))
	last.add_child(_turn)
	last.add_child(_delete)
	_view.scrubbed.connect(func(seconds: float) -> void: scrubbed.emit(seconds))
	_view.train_chosen.connect(func(index: int) -> void: train_chosen.emit(index))
	visibility_changed.connect(func() -> void:
		if is_visible_in_tree():
			_view.queue_redraw())
	show_plans([], "", false)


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
	_plan.visible = _plan.item_count > 0
	_make.disabled = not can_make
	_edit.disabled = shown.is_empty()
	_delete.disabled = shown.is_empty()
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
	_train.clear()
	for i in trains.size():
		_train.add_item(tr("Follow %s") % trains[i].name)
		_train.set_item_metadata(i, i)
	_train.visible = not trains.is_empty()
	_diagram.clear()
	for diagram: PlanDiagram in diagrams:
		DataText.add_item(_diagram, diagram.name)
	_diagram.visible = diagrams.size() > 1
	for control: Control in [_turn, _delete, _marks, _note]:
		control.visible = not trains.is_empty()
	_hint.visible = trains.is_empty()
	_show_diagram()


func _show_diagram() -> void:
	_marks.clear()
	_found = []
	var diagram: PlanDiagram = _diagrams[maxi(_diagram.selected, 0)] if not _diagrams.is_empty() else null
	if diagram != null:
		_found = diagram.marks(_trains, _headway)
	for mark: Dictionary in _found:
		var item := _marks.add_item(PlanText.mark_line(mark))
		_marks.set_item_tooltip(item, PlanText.mark_tip(mark, _trains))
	_note.text = tr("Nothing to mark: no trains meet on one track, and none follows too closely.") if _found.is_empty() \
		else tr_n("%s place to look at:", "%s places to look at:", _found.size()) % Fmt.count(_found.size())
	_marks.visible = not _found.is_empty()
	_view.show_diagram(diagram, _trains, _found, _span)


func _on_mark_chosen(index: int) -> void:
	scrubbed.emit(float(_found[index]["t"]))


## The followed train and the clock, which move with every tick and repaint nothing.
func set_followed(index: int) -> void:
	_view.set_followed(index)
	if index >= 0 and index < _train.item_count:
		_train.select(index)


func set_time(seconds: float) -> void:
	_view.set_time(seconds)


func view() -> PlanDiagramView:
	return _view


func marks() -> Array[Dictionary]:
	return _found


func turn_button() -> Button:
	return _turn


func make_button() -> Button:
	return _make


func hint_text() -> String:
	return _hint.text if _hint.visible else ""
