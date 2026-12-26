class_name RegionParameters
extends ParameterGroups
## The parameters of one section region (T-321), in their groups with a search ([ParameterGroups]). A row has the parameter's plain title and its value on one line, and its name in the file, its tags and where its value comes from on the next:
## *From the section*, *Same along the region* (the region's override) or *Changes along the track* (its table, [ProfileEditor], opened
## under the row). The same menu offers *Change from here to there…*. At the head of *Two tracks* and under the *Welded rail* switch stands
## the bed at a glance ([BedGlance]).
##
## The grey value of a row that takes the section's is what the backend works out for the station of the cursor, or for the region's start
## while the cursor is elsewhere ([method set_station_values]): the file's own value can be another one, as the track spacing's is.
##
## The node holds no state of its own: what is open and searched is in the dictionary the regions panel keeps ([param state] of [method
## show_region]), so a redraw after an edit looks as before it. An edit changes only the rows it touches ([method update_region]).

## The region's `parameter` was given one value (`text`; blank: the section's own).
signal value_set(parameter: String, text: String)
## The region's `parameter` is to hold the value it has now along the whole region, or to begin a table with it: the panel reads the value.
signal hold_wanted(parameter: String)
signal table_wanted(parameter: String)
signal change_wanted(parameter: String)
## The ballast beds are to part, or to join, from the cursor on over `over_m`.
signal turn_wanted(over_m: float)
signal station_picked(station: float)

enum Mode { SECTION, SAME, ALONG }
const ITEM_CHANGE := 10
const VALUE_W := 92.0
const SHOWN_VALUE := &"shown_value"
## On a field: the text that is stored, or on its way.
const STORED := &"stored_text"

## Coroutine `(parameter: String, op: Callable, quiet: bool) -> IpcEnvelope`: applies `op` to the table the region holds then, and sends it.
var edit_table := Callable()

var _region: Dictionary = {}
var _sources: Dictionary = {}
var _values: Dictionary = {}  # name -> the row of `section.get_text`
var _curves: Array = []
var _cursor := NAN
var _editors: Dictionary = {}  # parameter -> ProfileEditor
var _glances: Array[BedGlance] = []
var _station: Dictionary = {}  # the backend's values at the reference station, by name
var _station_state := BedGlance.State.READING


func _init() -> void:
	super()
	name = "Overrides"
	make_row = _row
	make_head = _glance_of
	count_text = _count_text
	in_sight = func(parameter: String) -> bool: return mode_of(parameter) != Mode.SECTION


## Shows the parameters `names` of the region's section: their `sources` (`section.list`), their `values` (`section.get_text`'s rows by
## name), and `state`, which this node reads and writes: `{groups, open, search}`.
func show_region(region: Dictionary, names: Array, sources: Dictionary, values: Dictionary, state: Dictionary, curves: Array, cursor: float) -> void:
	_region = region
	_sources = sources
	_values = values
	_curves = curves
	_cursor = cursor
	show_names(names, state)
	_show_station_values()


## Takes the region as an edit left it: only the rows whose value changed are made again, a table's rows not even then.
func update_region(region: Dictionary) -> void:
	var before := _region
	_region = region
	for parameter: String in _names:
		if _entry(before, parameter) == _entry(region, parameter):
			continue
		if _is_computed_name(parameter):
			draw_groups()  # it goes to, or from, the computed values
			_show_station_values()
			return
		_update_row(parameter, SectionValues.profiles_of(before).has(parameter))
	for held in _glances:
		held.show_region(_region, _values, _cursor)
	update_counts()
	_filter()
	_show_station_values()


static func _entry(region: Dictionary, parameter: String) -> Array:
	return [SectionValues.overrides_of(region).get(parameter), SectionValues.profiles_of(region).get(parameter)]


static func _is_computed_name(parameter: String) -> bool:
	return SectionParameterGroups.is_helper(parameter)


func _update_row(parameter: String, had_table: bool) -> void:
	var block := row(parameter)
	if block == null:
		return
	show_error(parameter, "")
	var held := editor(parameter)
	if had_table and mode_of(parameter) == Mode.ALONG and held != null:
		held.show_points(points_of(parameter), _from_m(), _to_m(), unit_of(parameter), plain_value(parameter))
		_name_table_button(block.get_node("Row/Table") as Button, parameter)
		return
	replace_row(parameter)


## Makes the row of `parameter` again in its place; the focus stays on the control that had it, where the new row has it too.
func replace_row(parameter: String) -> void:
	var block := row(parameter)
	if block == null:
		return
	var focus := ""
	var owner_now := get_viewport().gui_get_focus_owner() if is_inside_tree() else null
	if owner_now != null and block.is_ancestor_of(owner_now):
		focus = String(block.get_path_to(owner_now))
	var typed := drafts([parameter])
	_editors.erase(parameter)
	for held: BedGlance in _glances.duplicate():
		if block.is_ancestor_of(held):
			_glances.erase(held)
	var place := block.get_index()
	var parent := block.get_parent()
	parent.remove_child(block)
	block.free()  # never from a signal of its own: the panel redraws at the end of the frame
	var made := _named_row(parameter)
	parent.add_child(made)
	parent.move_child(made, place)
	var again := made.get_node_or_null(focus) as Control if not focus.is_empty() else null
	if again != null and again.focus_mode != Control.FOCUS_NONE:
		again.grab_focus()
	restore_drafts(typed)


## What is being typed in the rows of `names` and not stored: by parameter, the field's text and caret, or the table's points. The owner
## gives it back to the rows it makes again ([method restore_drafts]).
func drafts(names: Array = _names) -> Dictionary:
	var out := {}
	for parameter: String in names:
		var block := row(parameter)
		var field := block.get_node_or_null("Row/Expression") as LineEdit if block != null else null
		if field != null and field.text.strip_edges() != String(field.get_meta(STORED)):
			out[parameter] = {"text": field.text, "caret": field.caret_column, "focus": field.has_focus()}
		elif editor(parameter) != null and not editor(parameter).drafts().is_empty():
			out[parameter] = {"points": editor(parameter).drafts()}
	return out


func restore_drafts(typed: Dictionary) -> void:
	for parameter: String in typed:
		var held: Dictionary = typed[parameter]
		var block := row(parameter)
		var field := block.get_node_or_null("Row/Expression") as LineEdit if block != null else null
		if held.has("points") and editor(parameter) != null:
			editor(parameter).restore_drafts(held["points"])
		elif held.has("text") and field != null:
			field.text = held["text"]
			if held["focus"] and field.is_visible_in_tree():
				field.grab_focus()
			field.caret_column = held["caret"]


## The sentence under the row of `parameter`; empty takes it away.
func show_error(parameter: String, sentence: String) -> void:
	var block := row(parameter)
	if block == null:
		return
	var label := block.get_node_or_null("Error") as Label
	if sentence.is_empty():
		if label != null:
			block.remove_child(label)
			label.free()
		return
	if label == null:
		label = Label.new()
		label.name = "Error"
		label.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
		label.theme_type_variation = &"ErrorLabel"
		block.add_child(label)
	label.text = sentence


## Finishes what is typed in the tables and not stored yet.
func flush() -> void:
	for held: ProfileEditor in _editors.values():
		held.flush()


func _from_m() -> float:
	return float(_region.get("station_from", 0.0))


func _to_m() -> float:
	return float(_region.get("station_to", 0.0))


func glance(group: StringName) -> BedGlance:
	for held in _glances:
		if held.group() == group:
			return held
	return null


func editor(parameter: String) -> ProfileEditor:
	return _editors.get(parameter) as ProfileEditor


func menu(parameter: String) -> MenuButton:
	var block := row(parameter)
	return block.get_node("State/Mode") as MenuButton if block != null else null


func set_cursor(station: float) -> void:
	_cursor = station
	for held: ProfileEditor in _editors.values():
		held.set_cursor(station)
	for held in _glances:
		held.set_cursor(station)


## The values of the section at the reference station (`corridor.section`'s `parameters`, with the curve's radius) for the grey values and
## the bed at a glance; `state` says whether they are the cursor's.
func set_station_values(values: Dictionary, state: BedGlance.State) -> void:
	_station_state = state
	if state != BedGlance.State.READING:
		_station = values
	_show_station_values()


func _show_station_values() -> void:
	for held in _glances:
		held.set_station_values(_station, _station_state)
	for parameter: String in _names:
		if mode_of(parameter) != Mode.SECTION:
			continue
		var block := row(parameter)
		var now: Variant = _station.get(parameter)
		if block == null or block.get_meta(SHOWN_VALUE, NAN) == now and now != null:
			continue
		block.set_meta(SHOWN_VALUE, now)
		var field := block.get_node_or_null("Row/Expression") as LineEdit
		if field != null:
			field.placeholder_text = _own_text(parameter)
		elif block.has_node("Row/Switch"):
			_press_switch(block.get_node("Row/Switch"), parameter)


func mode_of(parameter: String) -> Mode:
	if SectionValues.profiles_of(_region).has(parameter):
		return Mode.ALONG
	return Mode.SAME if SectionValues.overrides_of(_region).has(parameter) else Mode.SECTION


## The value the region gives `parameter` where it has no table: its override, else what the section gives at the reference station; "" while
## that is not known.
func plain_value(parameter: String) -> String:
	var own := String(SectionValues.overrides_of(_region).get(parameter, ""))
	if not own.is_empty():
		return own
	return section_value(_values.get(parameter, {}), parameter, _station)


## What the section gives `parameter` for the values `at` of a station, as an expression in the form of its file; "" when it is not known.
## `held` is the row of `section.get_text`. Where nothing was read, a plain value of the file stands for itself, but for the spacing: the
## second track sets that one.
static func section_value(held: Dictionary, parameter: String, at: Dictionary) -> String:
	if held.is_empty():
		return ""
	var expression := String(held.get("expression", ""))
	if SectionParameterGroups.TYPES.has(parameter):
		return expression
	var own := SectionValues.number_of(expression)
	if not at.has(parameter):
		return SectionValues.stored(expression) if not is_nan(own) and parameter != SectionParameterGroups.TRACK_SPACING else ""
	var now := float(at[parameter])
	if absf(own - now) < ChangeAlong.EPS:
		return SectionValues.stored(expression)
	return SectionValues.text_like(now, expression, String(held.get("unit", "")))


func _own_text(parameter: String) -> String:
	if not _values.has(parameter):
		return tr("inherit")
	var own := section_value(_values[parameter], parameter, _station)
	return SectionValues.shown(own) if not own.is_empty() else "…"


func unit_of(parameter: String) -> String:
	return String((_values.get(parameter, {}) as Dictionary).get("unit", ""))


func points_of(parameter: String) -> Array:
	var held: Variant = SectionValues.profiles_of(_region).get(parameter)
	return Array(held) if held is Array else []


## Whether `parameter` can have a table: a name cannot change gradually, and the spacing is the second track's.
static func can_change(parameter: String) -> bool:
	return not SectionParameterGroups.TYPES.has(parameter) and parameter != SectionParameterGroups.TRACK_SPACING


static func mode_text(mode: Mode) -> String:
	match mode:
		Mode.SAME:
			return TranslationServer.translate("Same along the region")
		Mode.ALONG:
			return TranslationServer.translate("Changes along the track")
	return TranslationServer.translate("From the section")


## Takes the choice `mode` of the row's menu.
func choose(parameter: String, mode: Mode) -> void:
	if mode == mode_of(parameter):
		return
	match mode:
		Mode.SECTION:
			value_set.emit(parameter, "")
		Mode.SAME:
			hold_wanted.emit(parameter)
		Mode.ALONG:
			_open_editors()[parameter] = true
			table_wanted.emit(parameter)


func _open_editors() -> Dictionary:
	return _state["open"]


func draw_groups() -> void:
	var typed := drafts(_rows_by_name.keys())
	_editors.clear()
	_glances.clear()
	super()
	restore_drafts(typed)


func _count_text(names: Array) -> String:
	var changed := names.filter(func(parameter: String) -> bool: return mode_of(parameter) != Mode.SECTION).size()
	return tr_n("%s changed", "%s changed", changed) % Fmt.count(changed) if changed > 0 else ""


func _glance_of(group: StringName, names: Array) -> Control:
	if group != SectionParameterGroups.TWO_TRACKS or not names.has(SectionParameterGroups.BED_SPLIT):
		return null
	return _glance_made(group)


func _glance_made(group: StringName) -> BedGlance:
	var made := BedGlance.of(group)
	made.show_region(_region, _values, _cursor)
	made.set_station_values(_station, _station_state)
	made.value_set.connect(func(parameter: String, text: String) -> void:
		flush()
		value_set.emit(parameter, text))
	made.table_wanted.connect(func() -> void: choose(made.parameter(), Mode.ALONG))
	made.turn_wanted.connect(func(over_m: float) -> void:
		flush()
		turn_wanted.emit(over_m))
	_glances.append(made)
	return made


func _row(parameter: String) -> Control:
	var block := VBoxContainer.new()
	block.name = "Param_%s" % parameter
	block.add_theme_constant_override(&"separation", 0)
	var mode := mode_of(parameter)
	var source: Dictionary = _sources.get(parameter, {})
	var tooltip := tooltip_of(parameter, source, mode != Mode.SECTION)
	var line := HBoxContainer.new()
	line.name = "Row"
	var caption := caption_label(parameter, tooltip)
	caption.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	line.add_child(caption)
	line.add_child(_value_control(parameter, mode))
	block.add_child(line)
	var state := HFlowContainer.new()  # in a narrow card the menu goes under the name
	state.name = "State"
	state.add_theme_constant_override(&"v_separation", 0)
	var file_name := name_label(parameter, tooltip)
	file_name.clip_text = false
	file_name.text_overrun_behavior = TextServer.OVERRUN_NO_TRIMMING
	state.add_child(file_name)
	# T-266: a small tag for a typical value, and the mark of a value that replaces a sourced one
	if bool(source.get("typical", false)):
		state.add_child(SourceText.tag("Typical", tr("typical"), tooltip))
	if mode != Mode.SECTION and not source.is_empty():
		state.add_child(SourceText.tag("Overridden", tr("overridden"), tooltip))
	state.add_child(_mode_menu(parameter, mode))
	block.add_child(state)
	if parameter == SectionParameterGroups.WELDED_RAIL:
		block.add_child(_glance_made(SectionParameterGroups.BALLAST))
	if mode == Mode.ALONG and bool(_open_editors().get(parameter, false)):
		block.add_child(_editor_of(parameter))
	return block


## The value of a row: a field, empty with the section's own value in grey while it comes from there, or the ends of the table.
func _value_control(parameter: String, mode: Mode) -> Control:
	if mode == Mode.ALONG:
		var open := bool(_open_editors().get(parameter, false))
		var button := Button.new()
		button.name = "Table"
		button.custom_minimum_size = Vector2(VALUE_W, 0.0)
		button.add_theme_font_size_override(&"font_size", SMALL_PX)
		_name_table_button(button, parameter)
		button.pressed.connect(func() -> void:
			flush()
			_open_editors()[parameter] = not open
			_reopen.call_deferred(parameter))
		return button
	if SectionParameterGroups.SWITCHES.has(parameter):
		return _switch_of(parameter)
	var field := LineEdit.new()
	field.name = "Expression"
	field.custom_minimum_size = Vector2(VALUE_W, 0.0)
	field.placeholder_text = _own_text(parameter)
	field.text = SectionValues.shown(String(SectionValues.overrides_of(_region).get(parameter, "")))
	field.tooltip_text = tr("Type a value with its unit, such as 1.7 m, or 1:1.5 for a slope: it holds along the whole region. Empty: the section's own value.")
	field.set_meta(STORED, field.text)
	var store := func(text: String) -> void:
		if text.strip_edges() != String(field.get_meta(STORED)):
			field.set_meta(STORED, text.strip_edges())
			value_set.emit(parameter, SectionValues.stored(text))
	field.text_submitted.connect(store)
	when_left(field, store)
	return field


func _reopen(parameter: String) -> void:
	replace_row(parameter)
	_filter()


func _name_table_button(button: Button, parameter: String) -> void:
	button.text = folded_text(range_text(points_of(parameter), unit_of(parameter)), bool(_open_editors().get(parameter, false)))
	button.tooltip_text = "\n".join(PackedStringArray([button.text.substr(2), tr("Show or hide the table of this parameter.")]))


## A parameter that is on or off: Yes and No, the one that holds pressed.
func _switch_of(parameter: String) -> Control:
	var box := HBoxContainer.new()
	box.name = "Switch"
	box.add_theme_constant_override(&"separation", 4)
	var buttons := ButtonGroup.new()
	for entry: Array in [["Yes", tr("Yes"), "1"], ["No", tr("No"), "0"]]:
		var button := Button.new()
		button.name = entry[0]
		button.text = entry[1]
		button.toggle_mode = true
		button.button_group = buttons
		button.pressed.connect(_switch.bind(parameter, String(entry[2])))
		box.add_child(button)
	if parameter == SectionParameterGroups.WELDED_RAIL:
		(box.get_node("Yes") as Button).tooltip_text = tr("Rail welded without joints: the bed is widened and raised in tight curves.")
		(box.get_node("No") as Button).tooltip_text = tr("Jointed track: the bed keeps its basic shape in curves.")
	_press_switch(box, parameter)
	return box


func _press_switch(box: Node, parameter: String) -> void:
	var now := SectionValues.number_of(plain_value(parameter))
	(box.get_node("Yes") as Button).set_pressed_no_signal(now >= 0.5)
	(box.get_node("No") as Button).set_pressed_no_signal(now < 0.5)


## A switch set to what the section says already comes from the section again.
func _switch(parameter: String, text: String) -> void:
	var own := SectionValues.number_of(section_value(_values.get(parameter, {}), parameter, {}))
	if own == text.to_float():
		text = ""
	if text != String(SectionValues.overrides_of(_region).get(parameter, "")):
		value_set.emit(parameter, text)
	else:
		_press_switch(row(parameter).get_node("Row/Switch"), parameter)


func switch_button(parameter: String, node_name: String) -> Button:
	return row(parameter).get_node_or_null("Row/Switch/%s" % node_name) as Button


## The least and the greatest value of a table, as a row shows them: "1.7–1.75 m"; the number of points when one is a formula.
static func range_text(points: Array, unit: String) -> String:
	var pairs := SectionValues.numbers(points)
	if pairs.is_empty():
		return TranslationServer.translate_plural("%s point", "%s points", points.size()) % Fmt.count(points.size())
	var low := 0
	var high := 0
	for i in pairs.size():
		low = i if float(pairs[i][1]) < float(pairs[low][1]) else low
		high = i if float(pairs[i][1]) > float(pairs[high][1]) else high
	var like := String((points[0] as Dictionary)["value"])
	var least := SectionValues.label(float(pairs[low][1]), like, unit)
	if float(pairs[low][1]) == float(pairs[high][1]):
		return least
	var greatest := SectionValues.label(float(pairs[high][1]), like, unit)
	var symbol := greatest.get_slice(" ", 1) if greatest.contains(" ") else ""
	return "%s–%s" % [least.trim_suffix(" " + symbol) if not symbol.is_empty() else least, greatest]


func _mode_menu(parameter: String, mode: Mode) -> MenuButton:
	var button := MenuButton.new()
	button.name = "Mode"
	button.text = _menu_text(mode)
	strip_margins(button)
	button.add_theme_font_size_override(&"font_size", SMALL_PX)
	button.tooltip_text = tr("Where this parameter's value comes from in this region.")
	var popup := button.get_popup()
	var modes: Array[Mode] = [Mode.SECTION, Mode.SAME]
	if can_change(parameter):
		modes.append(Mode.ALONG)
	for choice in modes:
		popup.add_radio_check_item(mode_text(choice), choice)
		popup.set_item_checked(popup.item_count - 1, choice == mode)
	if can_change(parameter):
		popup.add_separator()
		popup.add_item(tr("Change from here to there…"), ITEM_CHANGE)
	popup.id_pressed.connect(func(id: int) -> void:
		if id == ITEM_CHANGE:
			flush()
			change_wanted.emit(parameter)
		else:
			flush()
			choose(parameter, id as Mode))
	return button


static func _menu_text(mode: Mode) -> String:
	return "%s ▾" % mode_text(mode)


func _editor_of(parameter: String) -> ProfileEditor:
	var made := ProfileEditor.new()
	var views: Dictionary = _state.get_or_add("views", {})
	made.keep_view(views.get_or_add(parameter, {}))
	made.submit = func(op: Callable, quiet: bool) -> IpcEnvelope: return await edit_table.call(parameter, op, quiet)
	made.show_points(points_of(parameter), _from_m(), _to_m(), unit_of(parameter), plain_value(parameter))
	made.set_curves(_curves)
	made.set_cursor(_cursor)
	made.change_wanted.connect(func() -> void: change_wanted.emit(parameter))
	made.station_picked.connect(func(station: float) -> void: station_picked.emit(station))
	_editors[parameter] = made
	return made
