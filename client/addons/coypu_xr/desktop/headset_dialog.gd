class_name XrHeadsetDialog
extends AcceptDialog
## The window *Connect a headset* (T-324, contract 1): the one thing to do next, five steps with a mark each, and Enter VR. It shows what
## [XrHeadsetHelper] gives it and tells what was pressed; it knows neither the system nor the session. The sentence at the top is not said again in its
## step, and the blue button is the one that does it.

signal enter_requested()
signal check_requested()
signal test_requested()
signal copy_requested()
signal choice_changed()

const SIZE := Vector2i(760, 660)
const MARK_PX := 18.0
const LABELS := {
	XrHeadsetAdvice.DONE: &"SuccessLabel", XrHeadsetAdvice.TODO: &"WarningLabel", XrHeadsetAdvice.FAULT: &"ErrorLabel",
	XrHeadsetAdvice.UNKNOWN: &"MutedLabel",
}

## The choice lasts as long as the app.
static var _headset_kept := String(XrHeadsetNames.HEADSETS[0]["id"])
static var _way_kept := XrHeadsetAdvice.CABLE

var _next := Label.new()
var _scroll := ScrollContainer.new()
var _enter: Button
var _check: Button
var _copy: Button
var _test: Button
var _test_hint := Label.new()
var _headset := OptionButton.new()
var _way := OptionButton.new()
var _boxes := {}  # step id -> {mark, state, title, lines}
var _how := Button.new()
var _how_lines := VBoxContainer.new()
var _how_indent := MarginContainer.new()
## Whether the list of what to press is folded: by itself once it has done its work, else as the user left it.
var _folded := false
var _done_its_work := false


func _init() -> void:
	name = "HeadsetDialog"
	title = tr("Connect a headset")
	visible = false
	exclusive = false
	min_size = Vector2i(560, 420)
	ok_button_text = tr("Close")
	_test = add_button(tr("Test the connection"), true)
	_enter = add_button(tr("Enter VR"), true)
	_check = add_button(tr("Check again"))
	_copy = add_button(tr("Copy the report"))
	_test.name = "Test"
	_enter.name = "EnterVr"
	_check.name = "Check"
	_copy.name = "Copy"
	_copy.tooltip_text = tr("Copies what this window knows as plain text, without your name, your folders or serial numbers.")
	_test.pressed.connect(test_requested.emit)
	_enter.pressed.connect(enter_requested.emit)
	_check.pressed.connect(check_requested.emit)
	_copy.pressed.connect(copy_requested.emit)
	_build()


func open() -> void:
	_copy.text = tr("Copy the report")
	popup_centered(SIZE.min(get_parent().get_window().size - Vector2i(40, 60)) if get_parent() != null else SIZE)
	_scroll.scroll_vertical = 0
	_focus_blue()


## What the user chose: `{headset, way}`, as [method XrHeadsetAdvice.steps] reads it.
func choice() -> Dictionary:
	return {"headset": _headset_kept, "way": _way_kept}


func choose(headset: String, way: String) -> void:
	_headset_kept = headset
	_way_kept = way
	_headset.select(_ids().find(headset))
	_way.select(1 if way == XrHeadsetAdvice.WIRELESS else 0)
	choice_changed.emit()


## Shows the steps, with `next` ([method XrHeadsetAdvice.next_of]) at the top. `now` is what goes on beside them: `{reading, looking, testing, held,
## in_vr, outcome}`; `looking` says that the user waits for the reading, and `outcome` is the last answer's.
func show_steps(steps: Array[Dictionary], next: Dictionary, now: Dictionary) -> void:
	var hidden: Array[String] = [next["key"]]
	if bool(now["testing"]):
		hidden.append("headset.untested")
	for step in steps:
		_show_step(step, hidden)
		if step["id"] == XrHeadsetAdvice.CONNECTION:
			_fold_when_done(step["state"] == XrHeadsetAdvice.DONE)
	if not bool(now["testing"]):
		_next.text = tr("Looking at this PC…") if bool(now["looking"]) else String(next["text"])
	var tested := not String(now["outcome"]).is_empty()
	_test.text = tr("Stop the test") if bool(now["testing"]) else (tr("Test again") if tested else tr("Test the connection"))
	_test.disabled = bool(now["held"])
	_test.tooltip_text = tr("Builder holds the headset itself now, so there is nothing to test.") if bool(now["held"]) else ""
	_check.disabled = bool(now["reading"])
	var action: StringName = next["action"]
	_enter.text = tr("Restart in VR mode") if action == XrHeadsetAdvice.RESTART else tr("Enter VR")
	_enter.disabled = bool(now["in_vr"])
	for pair: Array in [[_test, action == XrHeadsetAdvice.TEST], [_check, action == XrHeadsetAdvice.CHECK],
			[_enter, action in [XrHeadsetAdvice.ENTER, XrHeadsetAdvice.RESTART]]]:
		(pair[0] as Button).theme_type_variation = &"PrimaryButton" if bool(pair[1]) and not bool(now["testing"]) else &""
	if gui_get_focus_owner() in [_test, _check, _enter, get_ok_button()]:
		_focus_blue()


## The keyboard goes to the button of the next thing to do, so Enter does it.
func _focus_blue() -> void:
	for button: Button in [_test, _check, _enter]:
		if button.theme_type_variation == &"PrimaryButton" and not button.disabled and button.is_visible_in_tree():
			button.grab_focus()


## What the running test waits for: the headset's software, then the wearer, then the controllers. `heard` is what it has told so far
## ([method XrHeadsetProbe.heard]).
func show_progress(elapsed_s: float, heard: Dictionary) -> void:
	if heard.is_empty():
		_next.text = tr("The headset's software starts. Have the headset ready. %s s of at most %s s.") % [
			Fmt.count(int(elapsed_s)), Fmt.count(XrHeadsetProbe.HARD_END_S)]
	elif not bool(heard.get("worn", false)):
		_next.text = tr("Put the headset on now. %s s left.") % Fmt.count(ceili(float(heard.get("left_s", 0.0))))
	else:
		_next.text = tr("The headset answers. Keep it on, and hold both controllers in front of you.")


## Folds the list once it has done its work, and opens it when there is work again. In between the user's own choice stays.
func _fold_when_done(done: bool) -> void:
	if done != _done_its_work:
		_done_its_work = done
		_folded = done
	_show_fold()


func _show_fold() -> void:
	_how.visible = _how_lines.get_child_count() > 0
	_how.text = tr("What to press") + (" ▸" if _folded else " ▾")
	_how_indent.visible = _how.visible and not _folded


## The button that folds the list of what to press, and the list.
func how_button() -> Button:
	return _how


func how_lines() -> VBoxContainer:
	return _how_lines


func say_copied() -> void:
	_copy.text = tr("Copied")


func next_text() -> String:
	return _next.text


func test_button() -> Button:
	return _test


func check_button() -> Button:
	return _check


func enter_button() -> Button:
	return _enter


func copy_button() -> Button:
	return _copy


## The step's block, `{mark, state, title, lines}`: its controls.
func block(id: StringName) -> Dictionary:
	return _boxes[id]


func scroll() -> ScrollContainer:
	return _scroll


func _build() -> void:
	var root := VBoxContainer.new()
	root.add_theme_constant_override(&"separation", 10)
	add_child(root)
	_next.name = "Next"
	_next.theme_type_variation = &"PanelTitle"
	_next.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_next.custom_minimum_size = Vector2(400, 0)
	root.add_child(_next)
	root.add_child(HSeparator.new())
	_scroll.horizontal_scroll_mode = ScrollContainer.SCROLL_MODE_DISABLED
	_scroll.size_flags_vertical = Control.SIZE_EXPAND_FILL
	_scroll.follow_focus = true
	root.add_child(_scroll)
	var list := VBoxContainer.new()
	list.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	list.add_theme_constant_override(&"separation", 14)
	var margin := MarginContainer.new()
	margin.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	margin.add_theme_constant_override(&"margin_right", 14)  # the scrollbar's own strip
	margin.add_child(list)
	_scroll.add_child(margin)
	for id: StringName in [XrHeadsetAdvice.SOFTWARE, XrHeadsetAdvice.CONNECTION, XrHeadsetAdvice.HEADSET, XrHeadsetAdvice.CONTROLLERS, XrHeadsetAdvice.COMPUTER]:
		_add_block(list, id)
	_build_choice((_boxes[XrHeadsetAdvice.CONNECTION] as Dictionary)["extra"])
	_build_how(((_boxes[XrHeadsetAdvice.CONNECTION] as Dictionary)["lines"] as Control).get_parent())
	_build_test((_boxes[XrHeadsetAdvice.HEADSET] as Dictionary)["extra"])


func _add_block(list: VBoxContainer, id: StringName) -> void:
	var row := HBoxContainer.new()
	row.name = String(id).to_pascal_case()
	row.add_theme_constant_override(&"separation", 10)
	list.add_child(row)
	var mark := Mark.new()
	row.add_child(mark)
	var column := VBoxContainer.new()
	column.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	column.add_theme_constant_override(&"separation", 4)
	row.add_child(column)
	var head := HBoxContainer.new()
	column.add_child(head)
	var heading := Label.new()
	heading.theme_type_variation = &"PanelTitle"
	heading.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	head.add_child(heading)
	var state := Label.new()
	head.add_child(state)
	var extra := VBoxContainer.new()
	extra.add_theme_constant_override(&"separation", 6)
	column.add_child(extra)
	var lines := VBoxContainer.new()
	lines.add_theme_constant_override(&"separation", 4)
	column.add_child(lines)
	_boxes[id] = {"mark": mark, "state": state, "title": heading, "extra": extra, "lines": lines}


func _build_choice(column: VBoxContainer) -> void:
	var row := HFlowContainer.new()
	row.add_theme_constant_override(&"h_separation", 10)
	column.add_child(row)
	_headset.name = "Headset"
	_way.name = "Way"
	_headset.auto_translate_mode = Node.AUTO_TRANSLATE_MODE_DISABLED
	for entry in XrHeadsetNames.HEADSETS:
		DataText.add_item(_headset, entry["name"])
	_headset.add_item(tr("Another headset"))
	_way.add_item(tr("By cable"))
	_way.add_item(tr("Wireless"))
	_headset.select(_ids().find(_headset_kept))
	_way.select(1 if _way_kept == XrHeadsetAdvice.WIRELESS else 0)
	for pair: Array in [[tr("Headset:"), _headset], [tr("Connected:"), _way]]:
		var group := HBoxContainer.new()
		var caption := Label.new()
		caption.text = pair[0]
		group.add_child(caption)
		group.add_child(pair[1])
		row.add_child(group)
		(pair[1] as OptionButton).item_selected.connect(func(_index: int) -> void:
			choose(_ids()[_headset.selected], XrHeadsetAdvice.WIRELESS if _way.selected == 1 else XrHeadsetAdvice.CABLE))


func _build_how(column: Node) -> void:
	_how.name = "WhatToPress"
	_how.flat = true
	_how.size_flags_horizontal = Control.SIZE_SHRINK_BEGIN
	_how.auto_translate_mode = Node.AUTO_TRANSLATE_MODE_DISABLED
	_how.pressed.connect(func() -> void:
		_folded = not _folded
		_show_fold())
	column.add_child(_how)
	_how_indent.add_theme_constant_override(&"margin_left", 16)
	_how_lines.add_theme_constant_override(&"separation", 4)
	_how_indent.add_child(_how_lines)
	column.add_child(_how_indent)


func _build_test(column: VBoxContainer) -> void:
	_test_hint.text = tr("The test starts the headset's own software on this PC, if it is not running yet, and shows a greeting in the headset. Your project stays open.")
	_test_hint.theme_type_variation = &"MutedLabel"
	_test_hint.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	column.add_child(_test_hint)


static func _ids() -> Array:
	return XrHeadsetNames.HEADSETS.map(func(entry: Dictionary) -> String: return entry["id"]) + [XrHeadsetNames.OTHER_HEADSET]


## `hidden` are the keys of the lines that are said at the top.
func _show_step(step: Dictionary, hidden: Array[String]) -> void:
	var box: Dictionary = _boxes[step["id"]]
	(box["mark"] as Mark).show_state(step["state"])
	(box["title"] as Label).text = tr("%s. %s", "a numbered instruction") % [Fmt.count(_boxes.keys().find(step["id"]) + 1), step["title"]]
	var state: Label = box["state"]
	state.text = XrHeadsetAdvice.state_text(step["state"])
	state.theme_type_variation = LABELS[step["state"]]
	state.add_theme_stylebox_override(&"normal", StyleBoxEmpty.new())  # the round mark beside it is its sign
	var lines: Array = (step["lines"] as Array).filter(func(line: Dictionary) -> bool: return not line["key"] in hidden and line["key"] != XrHeadsetAdvice.HOW)
	_fill(box["lines"], lines)
	(box["lines"] as Control).visible = not lines.is_empty()
	if step["id"] == XrHeadsetAdvice.CONNECTION:
		_fill(_how_lines, (step["lines"] as Array).filter(func(line: Dictionary) -> bool: return line["key"] == XrHeadsetAdvice.HOW))


static func _fill(column: VBoxContainer, lines: Array) -> void:
	while column.get_child_count() > lines.size():
		var spare := column.get_child(column.get_child_count() - 1)
		column.remove_child(spare)
		spare.queue_free()
	while column.get_child_count() < lines.size():
		var fresh := Label.new()
		fresh.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
		fresh.auto_translate_mode = Node.AUTO_TRANSLATE_MODE_DISABLED
		column.add_child(fresh)
	for index in lines.size():
		var label := column.get_child(index) as Label
		label.text = lines[index]["text"]
		label.theme_type_variation = LABELS[lines[index]["state"]] if lines[index]["state"] in [XrHeadsetAdvice.TODO, XrHeadsetAdvice.FAULT] else &"Label"


## A step's mark: a filled circle with a tick, a dot, a cross or a question mark's place left hollow. The word beside the title says the same.
class Mark extends Control:
	var _state := XrHeadsetAdvice.UNKNOWN

	func _init() -> void:
		custom_minimum_size = Vector2(MARK_PX, MARK_PX + 4.0)
		size_flags_vertical = Control.SIZE_SHRINK_BEGIN
		mouse_filter = Control.MOUSE_FILTER_IGNORE

	func show_state(state: StringName) -> void:
		_state = state
		queue_redraw()

	func _draw() -> void:
		var colour := ThemeText.colour(self, LABELS[_state])
		var centre := Vector2(MARK_PX * 0.5, MARK_PX * 0.5 + 3.0)
		var r := MARK_PX * 0.5
		draw_arc(centre, r - 1.0, 0.0, TAU, 32, colour, 2.0, true)
		match _state:
			XrHeadsetAdvice.DONE:
				draw_polyline([centre + Vector2(-0.45, 0.0) * r, centre + Vector2(-0.1, 0.38) * r, centre + Vector2(0.48, -0.35) * r], colour, 2.0, true)
			XrHeadsetAdvice.TODO:
				draw_circle(centre, r * 0.38, colour)
			XrHeadsetAdvice.FAULT:
				draw_line(centre + Vector2(-0.36, -0.36) * r, centre + Vector2(0.36, 0.36) * r, colour, 2.0, true)
				draw_line(centre + Vector2(0.36, -0.36) * r, centre + Vector2(-0.36, 0.36) * r, colour, 2.0, true)
