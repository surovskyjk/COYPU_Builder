class_name ParameterGroups
extends VBoxContainer
## Parameters of a section in the named groups of [SectionParameterGroups], under a search field (T-321, contract 4): the region's parameters
## ([RegionParameters]) and the section's own ([SectionParameterForm]) are both shown in it. The owner makes the rows; this node orders
## them, opens and closes the groups, and shows the rows whose title, name in the file or group the search finds, also in a closed group.
##
## What is open and searched is in the dictionary the owner keeps ([method show_names]), so a redraw after an edit looks as before it.

const SMALL_PX := 12
const INDENT_PX := 10
const ROW_PREFIX := "Param_"
const COMPUTED := "Computed"

## `(parameter: String) -> Control`: the row of a parameter; the node names it.
var make_row := Callable()
## `(group: StringName, names: Array) -> Control`: what stands above the rows of a group, or null.
var make_head := Callable()
## `(names: Array) -> String`: what the group's line says beside its title; "" says how many parameters it has.
var count_text := Callable()

## `(parameter: String) -> bool`: a computed value the owner wants in sight with the others, since the user changed it.
var in_sight := Callable()

var _names: Array = []
var _state: Dictionary = {}
var _search: LineEdit
var _none: Label
var _rows_by_name: Dictionary = {}  # parameter -> its row
var _groups: VBoxContainer


func _init() -> void:
	add_theme_constant_override(&"separation", 4)
	_search = LineEdit.new()
	_search.name = "Search"
	_search.placeholder_text = tr("Find a parameter")
	_search.clear_button_enabled = true
	_search.tooltip_text = tr("Finds a parameter by a word of its name, its name in the file or its group.")
	_search.text_changed.connect(func(text: String) -> void:
		_state["search"] = text
		_filter())
	add_child(_search)
	_none = Label.new()
	_none.name = "NoMatch"
	_none.theme_type_variation = &"HintLabel"
	_none.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_none.visible = false
	add_child(_none)
	_groups = VBoxContainer.new()
	_groups.name = "Groups"
	_groups.add_theme_constant_override(&"separation", 2)
	add_child(_groups)


## Shows the parameters `names`. `state` is read and written: `{groups: {group: open}, computed: {group: open}, open: {parameter: open},
## search}`.
func show_names(names: Array, state: Dictionary) -> void:
	_names = names
	_state = state
	if not _state.has("groups"):
		_state["groups"] = {SectionParameterGroups.BALLAST: true}
	if not _state.has("computed"):
		_state["computed"] = {}
	if not _state.has("open"):
		_state["open"] = {}
	_search.text = String(_state.get("search", ""))
	draw_groups()


func search_field() -> LineEdit:
	return _search


## The row of `parameter`, or null.
func row(parameter: String) -> Control:
	return _rows_by_name.get(parameter) as Control if is_instance_valid(_rows_by_name.get(parameter)) else null


func set_group_open(group: StringName, open: bool) -> void:
	(_state["groups"] as Dictionary)[group] = open
	_filter()


func is_group_shown(group: StringName) -> bool:
	var body := _groups.get_node_or_null("%s/Body" % group) as Control
	return body != null and body.visible and (body.get_parent() as Control).visible


func draw_groups() -> void:
	_rows_by_name.clear()
	for child: Node in _groups.get_children():
		_groups.remove_child(child)
		child.free()
	var grouped := SectionParameterGroups.grouped(_names)
	for entry: Array in grouped:
		_groups.add_child(_group_block(entry[0], entry[1]))
	# A section with one group has nothing to choose between.
	if grouped.size() == 1:
		(_state["groups"] as Dictionary)[grouped[0][0]] = true
	_filter()


func _group_block(group: StringName, names: Array) -> Control:
	var block := VBoxContainer.new()
	block.name = String(group)
	block.add_theme_constant_override(&"separation", 2)
	var head := HBoxContainer.new()
	head.name = "Head"
	var toggle := fold_button("Toggle")
	toggle.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	toggle.pressed.connect(func() -> void: set_group_open(group, not bool((_state["groups"] as Dictionary).get(group, false))))
	head.add_child(toggle)
	var count := Label.new()
	count.name = "Count"
	count.theme_type_variation = &"MutedLabel"
	count.add_theme_font_size_override(&"font_size", SMALL_PX)
	count.text = _count_of(names)
	block.set_meta(&"names", names)
	head.add_child(count)
	block.add_child(head)
	var indent := MarginContainer.new()
	indent.name = "Body"
	indent.add_theme_constant_override(&"margin_left", INDENT_PX)
	var body := VBoxContainer.new()
	body.name = "Rows"
	body.add_theme_constant_override(&"separation", 6)
	indent.add_child(body)
	var above: Control = make_head.call(group, names) if make_head.is_valid() else null
	if above != null:
		body.add_child(above)
	var computed := names.filter(_is_computed)
	for parameter: String in names:
		if not computed.has(parameter):
			body.add_child(_named_row(parameter))
	if not computed.is_empty():
		var fold := fold_button(COMPUTED)
		fold.tooltip_text = tr("What the section works out from its other parameters. A region sets those instead.")
		fold.set_meta(&"count", computed.size())
		fold.pressed.connect(func() -> void: set_computed_open(group, not bool((_state["computed"] as Dictionary).get(group, false))))
		body.add_child(fold)
		for parameter: String in computed:
			var made := _named_row(parameter)
			made.set_meta(&"computed", true)
			body.add_child(made)
	block.add_child(indent)
	return block


## Calls `store` with the text of `field` when the person leaves it, but not when the field itself goes: a redraw stores nothing.
static func when_left(field: LineEdit, store: Callable) -> void:
	field.tree_entered.connect(func() -> void: field.remove_meta(&"going"))
	field.tree_exiting.connect(func() -> void: field.set_meta(&"going", true))
	field.focus_exited.connect(func() -> void:
		if field.is_inside_tree() and not field.has_meta(&"going"):
			store.call(field.text))


func _count_of(names: Array) -> String:
	var said := String(count_text.call(names)) if count_text.is_valid() else ""
	return said if not said.is_empty() else Fmt.count(names.size())


## Writes the groups' counts again, after an edit that made no group again.
func update_counts() -> void:
	for block: Node in _groups.get_children():
		(block.get_node("Head/Count") as Label).text = _count_of(block.get_meta(&"names"))


func _named_row(parameter: String) -> Control:
	var made: Control = make_row.call(parameter)
	made.name = ROW_PREFIX + parameter
	_rows_by_name[parameter] = made
	return made


func _is_computed(parameter: String) -> bool:
	return SectionParameterGroups.is_helper(parameter) and not (in_sight.is_valid() and bool(in_sight.call(parameter)))


func set_computed_open(group: StringName, open: bool) -> void:
	(_state["computed"] as Dictionary)[group] = open
	_filter()


## Shows the groups and rows the search and the open groups leave.
func _filter() -> void:
	var words := _search.text.strip_edges()
	var found := 0
	for block: Node in _groups.get_children():
		var group := StringName(block.name)
		var hits := 0
		var all := bool((_state["computed"] as Dictionary).get(group, false))
		for held: Node in block.get_node("Body/Rows").get_children():
			if held.name == COMPUTED:
				(held as Button).text = folded_text(tr("Computed values (%s)") % Fmt.count(int(held.get_meta(&"count"))), all)
			if not String(held.name).begins_with(ROW_PREFIX):
				(held as Control).visible = words.is_empty()
				continue
			var hit := SectionParameterGroups.matches(String(held.name).trim_prefix(ROW_PREFIX), words)
			(held as Control).visible = hit and (all or not words.is_empty() or not held.has_meta(&"computed"))
			hits += int(hit)
		found += hits
		var open := bool((_state["groups"] as Dictionary).get(group, false)) if words.is_empty() else true
		(block as Control).visible = hits > 0
		(block.get_node("Body") as Control).visible = open
		(block.get_node("Head/Toggle") as Button).text = folded_text(SectionParameterGroups.group_title(group), open)
	_none.visible = found == 0 and not words.is_empty()
	if _none.visible:
		_none.text = tr("No parameter is called “%s”.") % words


## A line that opens and closes what is under it: its arrow stands at the panel's edge, in line with the captions.
static func fold_button(node_name: String) -> Button:
	var button := Button.new()
	button.name = node_name
	button.flat = true
	button.alignment = HORIZONTAL_ALIGNMENT_LEFT
	strip_margins(button)
	return button


## Takes the side margins of a flat button, so its text stands in line with the texts above and below it.
static func strip_margins(button: Button) -> void:
	var box := StyleBoxEmpty.new()
	box.content_margin_top = 4.0
	box.content_margin_bottom = 4.0
	for state: StringName in [&"normal", &"hover", &"pressed", &"hover_pressed"]:
		button.add_theme_stylebox_override(state, box)


## `text` with the arrow of a line that opens what is under it.
static func folded_text(text: String, open: bool) -> String:
	return ("▾ %s" if open else "▸ %s") % text


# --- what a row is made of -----------------------------------------------------------------------------------------

## The tooltip of a parameter's row: its plain title, its name in the file, and its source.
static func tooltip_of(parameter: String, source: Dictionary, overridden := false) -> String:
	var lines := PackedStringArray([SectionParameterGroups.title_of(parameter)])
	if SectionParameterGroups.is_known(parameter):
		lines.append(parameter)
	var tip := SourceText.tooltip(source, overridden)
	if not tip.is_empty():
		lines.append(tip)
	return "\n".join(lines)


## The title of a parameter, on two lines where the panel is narrow. A parameter the table does not know shows its name in the file, one
## long word, cut with an ellipsis.
static func caption_label(parameter: String, tooltip: String) -> Label:
	var label := _label("Caption", SectionParameterGroups.title_of(parameter), tooltip)
	if SectionParameterGroups.is_known(parameter):
		label.clip_text = false
		label.text_overrun_behavior = TextServer.OVERRUN_NO_TRIMMING
		label.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
		label.add_theme_constant_override(&"line_spacing", 0)
	else:
		DataText.show(label, parameter)
	return label


## The small line under the title: the name in the file, or nothing where the title is that name.
static func name_label(parameter: String, tooltip: String) -> Label:
	var label := _label("Name", "", tooltip)
	DataText.show(label, parameter if SectionParameterGroups.is_known(parameter) else "")
	label.theme_type_variation = &"MutedLabel"
	label.add_theme_font_size_override(&"font_size", SMALL_PX)
	return label


static func _label(node_name: String, text: String, tooltip: String) -> Label:
	var label := Label.new()
	label.name = node_name
	label.text = text
	label.clip_text = true
	label.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
	label.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	label.tooltip_text = tooltip
	label.mouse_filter = Control.MOUSE_FILTER_PASS
	return label
