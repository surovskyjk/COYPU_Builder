class_name SectionRegionsPanel
extends VBoxContainer
## The section regions of a design (T-180, contract 3): one block per region of `design.get`'s `section_regions`, with its range, its
## section, the alignment bound to each role the section names, and its transition length. "Add region", "Split at cursor", "Merge with
## next" and "Delete" each send the whole new list with `section.assign`, one history entry; so does a change of a section, a binding or a
## transition. The `other_track` role offers the design's derived tracks (those whose `design.get` names this design as their reference).
##
## The target picker (T-260, contract 3) offers by name what `section.targets` lists ([method set_targets]): a role, every alignment
## after the derived tracks; a line the section's points follow (its `point_targets` and `level_targets`), every alignment and every
## source with lines; and the region's "Daylight to", the terrain stack, a terrain source or another design's finished surface.
##
## The list edits are plain list operations on the backend's own regions ([method split], [method merge], [method removed],
## [method added]): the stations come from the regions and the cursor, never from geometry. The backend checks the result, and a refusal
## leaves the regions as they were and shows its sentence.
##
## T-257: "Parameter overrides" opens a field per parameter of the region's section (the names `section.list` gives). An empty field
## is "inherit": the section file's own expression. A typed expression is the region's `parameter_overrides` entry, sent with the
## whole list as every other edit is; clearing it removes the entry.
##
## [param request] is a Callable `(method, params) -> IpcEnvelope` (a coroutine): `Backend.request` in the application.

## A region was chosen: the parameter form shows its section.
signal region_selected(index: int)
## `section.assign` answered (`envelope`): the controller reads the design again.
signal assigned(envelope: IpcEnvelope)

## The role a double-track section binds to the other track: a key of `bindings`, never shown (its caption is "Other track").
const OTHER_TRACK_ROLE := "other_track"
const MIN_LENGTH_M := 1.0
const SELECTED_COLOUR := Color(0.16, 0.42, 0.75)
## A target picker's width: it lists every alignment, and a long name is cut with an ellipsis rather than widening the Inspector.
const PICKER_W := 140.0

var _request := Callable()
var _design_id := ""
var _regions: Array = []
var _sections: Array = []
var _derived: Array = []
var _targets: Dictionary = {}  # the `section.targets` reply: alignments, lines and surfaces
var _range := Vector2.ZERO
var _ends := PackedFloat64Array()  # the design's first and last station in 64 bits, where the editor gave them
var _cursor := NAN
var _selected := 0
var _list: VBoxContainer
var _error: Label
var _notes: Label
var _add: Button
var _sending := false
var _sent: Array = []
## Region index -> true while its parameter overrides are open.
var _overrides_open: Dictionary = {}


func _init() -> void:
	name = "SectionRegionsPanel"
	add_theme_constant_override(&"separation", 4)
	var head := HBoxContainer.new()
	head.name = "Head"
	var title := Label.new()
	title.theme_type_variation = &"PanelTitle"
	title.text = tr("Section regions")
	title.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	head.add_child(title)
	_add = Button.new()
	_add.name = "AddRegion"
	_add.text = tr("Add region")
	_add.tooltip_text = tr("Add a region after the last one, to the design's end; with none, one over the whole design.")
	_add.pressed.connect(func() -> void: add_region())
	head.add_child(_add)
	add_child(head)
	_list = VBoxContainer.new()
	_list.name = "Regions"
	_list.add_theme_constant_override(&"separation", 6)
	add_child(_list)
	_error = Label.new()
	_error.name = "Error"
	_error.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_error.theme_type_variation = &"ErrorLabel"
	_error.visible = false
	add_child(_error)
	_notes = Label.new()
	_notes.name = "Notes"
	_notes.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_notes.theme_type_variation = ThemeText.WARNING
	_notes.visible = false
	add_child(_notes)


func set_request(request: Callable) -> void:
	_request = request


## Shows the regions of `design_id`: `regions` as `design.get` gives them, `sections` the rows of `section.list`, `derived` the design's
## derived tracks (`{id, name}` each), `station_range` the design's first and last station, `cursor` the shared cursor's station (NaN: none).
func show_regions(design_id: String, regions: Array, sections: Array, derived: Array, station_range: Vector2, cursor: float = NAN) -> void:
	if design_id != _design_id:
		_show_notes([])
	_design_id = design_id
	_regions = regions.duplicate(true)
	_sections = sections
	_derived = derived
	_range = station_range
	_cursor = cursor
	_selected = clampi(_selected, 0, maxi(_regions.size() - 1, 0))
	_draw_rows()


## The design's first and last station as the project holds them: `station_range` is a `Vector2`, whose 32 bits can lie past the
## design's end (F464).
func set_ends(ends: PackedFloat64Array) -> void:
	_ends = ends


func set_cursor(station: float) -> void:
	_cursor = station


## The choices of the target picker: a `section.targets` reply (T-260). Shown at the next [method show_regions].
func set_targets(targets: Dictionary) -> void:
	_targets = targets


func regions() -> Array:
	return _regions


func selected() -> int:
	return _selected if not _regions.is_empty() else -1


## The regions of the last `section.assign` this panel sent: what the tests read.
func last_sent() -> Array:
	return _sent


func error_text() -> String:
	return _error.text if _error.visible else ""


func select(index: int) -> void:
	if index < 0 or index >= _regions.size():
		return
	_selected = index
	_draw_rows()
	region_selected.emit(index)


## The section name `section.list` gives for `section_ref`, else a short form of the reference.
func section_name(section_ref: String) -> String:
	for row: Dictionary in _sections:
		if String(row.get("section_ref", "")) == section_ref:
			return String(row.get("title", "")) if not String(row.get("title", "")).is_empty() else String(row.get("name", ""))
	return section_ref.left(8)


func _roles_of(section_ref: String) -> Array:
	for row: Dictionary in _sections:
		if String(row.get("section_ref", "")) == section_ref:
			return row.get("roles", [])
	return []


## The parameter names of the section `section_ref`, in its file's order (`section.list`).
func parameters_of(section_ref: String) -> Array:
	for row: Dictionary in _sections:
		if String(row.get("section_ref", "")) == section_ref:
			return row.get("parameters", [])
	return []


## Where the parameters of the section `section_ref` come from (T-266): `section.list`'s `sources`, by parameter name, each
## `{ref, typical, note}`.
func sources_of(section_ref: String) -> Dictionary:
	for row: Dictionary in _sections:
		if String(row.get("section_ref", "")) == section_ref:
			return row.get("sources", {})
	return {}


## `regions` with region `index`'s override of `parameter` set to the expression `text`; an empty (blank) text removes the override, so
## the region inherits the section's own value. Empty when `index` names no region.
static func with_override(regions: Array, index: int, parameter: String, text: String) -> Array:
	if index < 0 or index >= regions.size():
		return []
	var out := regions.duplicate(true)
	var overrides: Dictionary = ((out[index] as Dictionary).get("parameter_overrides", {}) as Dictionary).duplicate()
	if text.strip_edges().is_empty():
		overrides.erase(parameter)
	else:
		overrides[parameter] = text.strip_edges()
	(out[index] as Dictionary)["parameter_overrides"] = overrides
	return out


## Opens or closes region `index`'s parameter overrides.
func set_overrides_open(index: int, open: bool) -> void:
	_overrides_open[index] = open
	_draw_rows()


## The field of region `index`'s override of `parameter`, or null while its overrides are closed.
func override_field(index: int, parameter: String) -> LineEdit:
	var block := _list.get_node_or_null("Region%d/Overrides/Param_%s/Expression" % [index, parameter])
	return block as LineEdit


## Coroutine. Sets region `index`'s override of `parameter` to `text` (blank: inherit), as the field does.
func set_override(index: int, parameter: String, text: String) -> IpcEnvelope:
	var current := String(((_regions[index] as Dictionary).get("parameter_overrides", {}) as Dictionary).get(parameter, "")) \
		if index >= 0 and index < _regions.size() else ""
	if text.strip_edges() == current:
		return null
	var next := with_override(_regions, index, parameter, text)
	if next.is_empty():
		return null
	return await assign(next)


## The names of the lines the section's points follow (its point and level targets), sorted, without its roles (T-260).
func _lines_of(section_ref: String) -> Array:
	var names: Array = []
	var roles := _roles_of(section_ref)
	for row: Dictionary in _sections:
		if String(row.get("section_ref", "")) != section_ref:
			continue
		for key: String in ["point_targets", "level_targets"]:
			for name: Variant in row.get(key, []):
				if not names.has(String(name)) and not roles.has(String(name)):
					names.append(String(name))
	names.sort()
	return names


## `regions` with region `index` split at `station` into two of the same content; the second starts with no transition. Empty when the
## station does not lie inside the region by more than [constant MIN_LENGTH_M] on each side.
static func split(regions: Array, index: int, station: float) -> Array:
	if index < 0 or index >= regions.size() or is_nan(station):
		return []
	var region: Dictionary = regions[index]
	if station <= float(region["station_from"]) + MIN_LENGTH_M or station >= float(region["station_to"]) - MIN_LENGTH_M:
		return []
	var first := region.duplicate(true)
	var second := region.duplicate(true)
	first["station_to"] = station
	second["station_from"] = station
	second["transition_m"] = 0.0
	var out := regions.duplicate(true)
	out[index] = first
	out.insert(index + 1, second)
	return out


## `regions` with region `index` and the next one as one region: the first's content over both ranges. Empty when there is no next.
static func merge(regions: Array, index: int) -> Array:
	if index < 0 or index + 1 >= regions.size():
		return []
	var out := regions.duplicate(true)
	var joined: Dictionary = out[index]
	joined["station_to"] = float((out[index + 1] as Dictionary)["station_to"])
	out.remove_at(index + 1)
	return out


static func removed(regions: Array, index: int) -> Array:
	var out := regions.duplicate(true)
	if index >= 0 and index < out.size():
		out.remove_at(index)
	return out


## `regions` with a region of `section_ref` added after the last, to `station_end`; with none, from `station_start`. Empty when the last
## region already reaches the end.
static func added(regions: Array, section_ref: String, station_start: float, station_end: float) -> Array:
	var start := station_start
	if not regions.is_empty():
		start = float((regions[regions.size() - 1] as Dictionary)["station_to"])
	if station_end - start < MIN_LENGTH_M:
		return []
	var out := regions.duplicate(true)
	out.append({"station_from": start, "station_to": station_end, "section_ref": section_ref, "bindings": {}, "parameter_overrides": {},
		"transition_m": 0.0})
	return out


## Coroutine. Adds a region with the first section of the design's mode, or of the region before.
func add_region() -> void:
	var section_ref := ""
	if not _regions.is_empty():
		section_ref = String((_regions[_regions.size() - 1] as Dictionary).get("section_ref", ""))
	elif not _sections.is_empty():
		section_ref = String((_sections[0] as Dictionary).get("section_ref", ""))
	var exact := _ends.size() == 2
	var next := added(_regions, section_ref, _ends[0] if exact else float(_range.x), _ends[1] if exact else float(_range.y))
	if next.is_empty():
		_show_error(tr("The regions reach the design's end: split one at the cursor to add another."))
		return
	await assign(next)


func split_at_cursor(index: int) -> void:
	var next := split(_regions, index, _cursor)
	if next.is_empty():
		_show_error(tr("Put the cursor inside this region first: hover the profile or step the cross-section to the station."))
		return
	await assign(next)


func merge_with_next(index: int) -> void:
	var next := merge(_regions, index)
	if next.is_empty():
		return
	await assign(next)


func delete_region(index: int) -> void:
	await assign(removed(_regions, index))


## Coroutine. Sends `regions` as the design's regions (`section.assign`). A refusal shows its sentence and keeps the regions shown.
func assign(regions: Array) -> IpcEnvelope:
	if _design_id.is_empty() or _sending:
		return null
	_sending = true
	_sent = regions
	var request := _request if _request.is_valid() else Callable(Backend, "request")
	var envelope: IpcEnvelope = await request.call("section.assign", {"design_id": _design_id, "regions": regions})
	_sending = false
	if not is_instance_valid(self):
		return envelope
	if envelope != null and envelope.type == "res":
		_error.visible = false
		_show_notes(envelope.result.get("notes", []))
		_regions = (envelope.result.get("regions", regions) as Array).duplicate(true)
		_selected = clampi(_selected, 0, maxi(_regions.size() - 1, 0))
		# Deferred: the edit may have come from a control of the rows, whose signal can still be on the stack.
		_draw_rows.call_deferred()
	elif envelope != null:
		_show_error(Messages.of_error(envelope.error))
	assigned.emit(envelope)
	return envelope


## Says where a second track is missing or lies elsewhere than its section declares, as the assignment found it (T-317).
func _show_notes(notes: Array) -> void:
	_notes.text = Messages.ref_lines(notes)
	_notes.visible = not _notes.text.is_empty()


func notes_text() -> String:
	return _notes.text if _notes.visible else ""


func _show_error(text: String) -> void:
	_error.text = text
	_error.visible = not text.is_empty()


func _draw_rows() -> void:
	for child: Node in _list.get_children():
		_list.remove_child(child)
		child.free()
	if _regions.is_empty():
		var none := Label.new()
		none.name = "None"
		none.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
		none.text = tr("No section region on this design. Add one to build its corridor.")
		_list.add_child(none)
		return
	for index in _regions.size():
		_list.add_child(_region_block(index, _regions[index]))


func _region_block(index: int, region: Dictionary) -> Control:
	var block := VBoxContainer.new()
	block.name = "Region%d" % index
	var head := HBoxContainer.new()
	var pick := Button.new()
	pick.name = "Pick"
	pick.flat = true
	pick.toggle_mode = true
	pick.button_pressed = index == _selected
	pick.text = tr("%s  %s – %s", "a section region: its number, its first and its last station") % [
		Fmt.count(index + 1), Fmt.station(float(region["station_from"])), Fmt.station(float(region["station_to"]))]
	pick.tooltip_text = tr("Show this region's section in the form below.")
	pick.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	pick.alignment = HORIZONTAL_ALIGNMENT_LEFT
	if index == _selected:
		pick.add_theme_color_override(&"font_color", SELECTED_COLOUR)
		pick.add_theme_color_override(&"font_pressed_color", SELECTED_COLOUR)
	pick.pressed.connect(select.bind(index))
	head.add_child(pick)
	block.add_child(head)
	var section := OptionButton.new()
	section.name = "Section"
	section.tooltip_text = tr("The section this region uses.")
	section.fit_to_longest_item = false
	section.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	var current := String(region.get("section_ref", ""))
	var found := false
	for row: Dictionary in _sections:
		var ref: Variant = row.get("section_ref")
		if ref == null:
			continue
		DataText.add_item(section, section_name(String(ref)))
		section.set_item_metadata(section.item_count - 1, String(ref))
		if String(ref) == current:
			section.select(section.item_count - 1)
			found = true
	if not found:
		DataText.add_item(section, section_name(current))
		section.set_item_metadata(section.item_count - 1, current)
		section.select(section.item_count - 1)
	# T-268 (F376): a long section name is cut with an ellipsis rather than widening the Inspector; the tooltip names it whole.
	section.clip_text = true
	section.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
	section.tooltip_text = "\n".join(PackedStringArray([section_name(current), tr("The section this region uses.")]))
	section.item_selected.connect(func(item: int) -> void: _set_field(index, "section_ref", String(section.get_item_metadata(item))))
	block.add_child(section)
	var bindings: Dictionary = region.get("bindings", {})
	for role: Variant in _roles_of(current):
		block.add_child(_binding_row(index, String(role), String(bindings.get(String(role), ""))))
	for line_name: Variant in _lines_of(current):
		block.add_child(_line_row(index, String(line_name), String(bindings.get(String(line_name), ""))))
	block.add_child(_daylight_row(index, String(region.get("daylight_surface", "stack"))))
	var names := parameters_of(current)
	if not names.is_empty():
		var overrides: Dictionary = region.get("parameter_overrides", {})
		var open := bool(_overrides_open.get(index, false))
		var toggle := Button.new()
		toggle.name = "OverridesToggle"
		toggle.flat = true
		toggle.alignment = HORIZONTAL_ALIGNMENT_LEFT
		toggle.text = (tr("▾ Parameter overrides (%s)") if open else tr("▸ Parameter overrides (%s)")) % Fmt.count(overrides.size())
		toggle.tooltip_text = tr("Give this region its own value of a section parameter. An empty field inherits the section's.")
		# Deferred: the rows, with this button, are drawn again, and a node must not be freed inside its own signal (T-323).
		toggle.pressed.connect(func() -> void: set_overrides_open(index, not open), CONNECT_DEFERRED)
		block.add_child(toggle)
		if open:
			var rows := VBoxContainer.new()
			rows.name = "Overrides"
			var sources := sources_of(current)
			for parameter: Variant in names:
				var source: Dictionary = sources.get(String(parameter), {})
				rows.add_child(_override_row(index, String(parameter), String(overrides.get(String(parameter), "")), source))
			block.add_child(rows)
	var transition := HBoxContainer.new()
	transition.name = "Transition"
	var caption := Label.new()
	caption.text = tr("Transition")
	caption.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	transition.add_child(caption)
	var field := NumberField.new()
	field.name = "Length"
	field.minimum = 0.0
	field.custom_minimum_size = Vector2(72.0, 0.0)
	field.set_value(float(region.get("transition_m", 0.0)))
	field.tooltip_text = tr("Over this length at the region's start the section before blends into this one.")
	field.text_submitted.connect(func(_text: String) -> void: _commit_transition(index, field))
	field.focus_exited.connect(func() -> void: _commit_transition(index, field))
	transition.add_child(field)
	var unit := Label.new()
	unit.text = tr("m")
	transition.add_child(unit)
	block.add_child(transition)
	var actions := HFlowContainer.new()
	actions.name = "Actions"
	actions.add_child(_action(tr("Split at cursor"), tr("Split this region in two at the cursor's station."), split_at_cursor.bind(index)))
	var merge_button := _action(tr("Merge with next"), tr("Join this region and the next one: this region's section over both."),
		merge_with_next.bind(index))
	merge_button.disabled = index + 1 >= _regions.size()
	actions.add_child(merge_button)
	actions.add_child(_action(tr("Delete"), tr("Delete this region. Undo brings it back."), delete_region.bind(index)))
	block.add_child(actions)
	return block


## The caption of a binding role: "Other track" for the double-track role, else the role's key as the section file names it.
static func role_title(role: String) -> String:
	if role == OTHER_TRACK_ROLE:
		return TranslationServer.translate("Other track")
	return role


func _binding_row(index: int, role: String, bound: String) -> Control:
	var row := HBoxContainer.new()
	row.name = "Role_%s" % role
	var caption := Label.new()
	caption.text = role_title(role)
	caption.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	row.add_child(caption)
	var picker := OptionButton.new()
	picker.name = "Binding"
	picker.tooltip_text = tr("The track this role follows: one of the design's derived tracks, or any other alignment.")
	_narrow(picker)
	picker.add_item(tr("(none)"))
	picker.set_item_metadata(0, "")
	var found := bound.is_empty()
	var listed := {}
	for track: Dictionary in _derived:
		DataText.add_item(picker, String(track.get("name", "")))
		picker.set_item_metadata(picker.item_count - 1, String(track.get("id", "")))
		listed[String(track.get("id", ""))] = true
		if String(track.get("id", "")) == bound:
			picker.select(picker.item_count - 1)
			found = true
	for choice: Dictionary in _targets.get("alignments", []):
		var choice_id := String(choice.get("id", ""))
		if choice_id == _design_id or listed.has(choice_id):
			continue
		DataText.add_item(picker, String(choice.get("name", choice_id)))
		picker.set_item_metadata(picker.item_count - 1, choice_id)
		if choice_id == bound:
			picker.select(picker.item_count - 1)
			found = true
	if not found:
		picker.add_item(bound.left(8))
		picker.set_item_metadata(picker.item_count - 1, bound)
		picker.select(picker.item_count - 1)
	picker.item_selected.connect(func(item: int) -> void: _set_binding(index, role, String(picker.get_item_metadata(item))))
	row.add_child(picker)
	return row


func _override_row(index: int, parameter: String, expression: String, source: Dictionary = {}) -> Control:
	var row := HBoxContainer.new()
	row.name = "Param_%s" % parameter
	var caption := Label.new()
	caption.name = "Caption"
	caption.text = parameter
	caption.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	# A long name is cut with an ellipsis rather than widening the Inspector; the tooltip names it whole, with its source (T-266).
	caption.clip_text = true
	caption.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
	var overridden := not expression.strip_edges().is_empty()
	var tip := SourceText.tooltip(source, overridden)
	caption.tooltip_text = parameter if tip.is_empty() else "\n".join(PackedStringArray([parameter, tip]))
	caption.mouse_filter = Control.MOUSE_FILTER_PASS
	row.add_child(caption)
	# T-266: a small tag for a typical value, and the mark of an override that replaces a sourced value
	if bool(source.get("typical", false)):
		row.add_child(SourceText.tag("Typical", tr("typical"), caption.tooltip_text))
	if overridden and not source.is_empty():
		row.add_child(SourceText.tag("Overridden", tr("overridden"), caption.tooltip_text))
	var field := LineEdit.new()
	field.name = "Expression"
	field.custom_minimum_size = Vector2(96.0, 0.0)
	field.placeholder_text = tr("inherit")
	field.text = expression
	field.tooltip_text = tr("An expression, as in the section file, such as 1:1.5. Empty: the section's own value.")
	field.text_submitted.connect(func(text: String) -> void: set_override(index, parameter, text))
	field.focus_exited.connect(func() -> void:
		if field.is_inside_tree():
			set_override(index, parameter, field.text))
	row.add_child(field)
	return row


## The row of a line a point follows (T-260): every alignment, then every source with lines, by name. Bound in the region's bindings.
func _line_row(index: int, line_name: String, bound: String) -> Control:
	var choices: Array = []
	for choice: Dictionary in _targets.get("alignments", []):
		if String(choice.get("id", "")) != _design_id:
			choices.append(choice)
	choices.append_array(_targets.get("lines", []))
	var row := _choice_row("Line_%s" % line_name, tr("Line “%s”") % line_name,
		tr("The line this name's points follow: an alignment, or a base map's or a GIS source's lines."), choices, bound, tr("(none)"))
	var picker := row.get_node("Choice") as OptionButton
	picker.item_selected.connect(func(item: int) -> void: _set_binding(index, line_name, String(picker.get_item_metadata(item))))
	return row


## The region's "Daylight to" row (T-260): the terrain stack, each terrain source, each other design's finished surface.
func _daylight_row(index: int, surface: String) -> Control:
	var choices: Array = []
	for choice: Dictionary in _targets.get("surfaces", []):
		var shown := choice.duplicate()
		if String(choice.get("id", "")) == "stack":
			shown["name"] = tr("Terrain (every source)")
		elif not bool(choice.get("built", true)):
			shown["name"] = tr("%s (not built yet)") % String(choice.get("name", ""))
		choices.append(shown)
	if choices.is_empty():
		choices.append({"id": "stack", "name": tr("Terrain (every source)")})
	var row := _choice_row("DaylightSurface", tr("Daylight to"),
		tr("The surface this region's slopes run to: the terrain, one terrain source, or another design's built corridor."), choices,
		surface, "")
	var picker := row.get_node("Choice") as OptionButton
	picker.item_selected.connect(func(item: int) -> void: _set_field(index, "daylight_surface", String(picker.get_item_metadata(item))))
	return row


## A caption and a picker of `choices` (`{id, name}` each), `bound` selected; `none` (when not empty) is a first item that names nothing.
## An id bound but not offered is kept as an item of its own, so the row shows what the region holds.
func _choice_row(node_name: String, caption_text: String, tip: String, choices: Array, bound: String, none: String) -> Control:
	var row := HBoxContainer.new()
	row.name = node_name
	var caption := Label.new()
	caption.text = caption_text
	caption.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	row.add_child(caption)
	var picker := OptionButton.new()
	picker.name = "Choice"
	picker.tooltip_text = tip
	_narrow(picker)
	var found := false
	if not none.is_empty():
		picker.add_item(none)
		picker.set_item_metadata(0, "")
		found = bound.is_empty()
	for choice: Dictionary in choices:
		var choice_id := String(choice.get("id", ""))
		DataText.add_item(picker, String(choice.get("name", choice_id)))
		picker.set_item_metadata(picker.item_count - 1, choice_id)
		if choice_id == bound:
			picker.select(picker.item_count - 1)
			found = true
	if not found:
		picker.add_item(bound.left(8))
		picker.set_item_metadata(picker.item_count - 1, bound)
		picker.select(picker.item_count - 1)
	row.add_child(picker)
	return row


## A target picker as wide as [constant PICKER_W] whatever it lists: not fitted to its longest item, its text cut with an ellipsis.
static func _narrow(picker: OptionButton) -> void:
	picker.fit_to_longest_item = false
	picker.clip_text = true
	picker.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
	picker.custom_minimum_size = Vector2(PICKER_W, 0.0)


func _action(label: String, tip: String, call: Callable) -> Button:
	var button := Button.new()
	button.text = label
	button.tooltip_text = tip
	button.pressed.connect(func() -> void: call.call())
	return button


func _set_field(index: int, key: String, value: Variant) -> void:
	var next := _regions.duplicate(true)
	(next[index] as Dictionary)[key] = value
	assign(next)


func _set_binding(index: int, role: String, alignment_id: String) -> void:
	var next := _regions.duplicate(true)
	var bindings: Dictionary = ((next[index] as Dictionary).get("bindings", {}) as Dictionary).duplicate()
	if alignment_id.is_empty():
		bindings.erase(role)
	else:
		bindings[role] = alignment_id
	(next[index] as Dictionary)["bindings"] = bindings
	assign(next)


func _commit_transition(index: int, field: NumberField) -> void:
	if not field.is_inside_tree() or not field.is_valid() or index >= _regions.size():
		return
	if field.value() == float((_regions[index] as Dictionary).get("transition_m", 0.0)):
		return
	_set_field(index, "transition_m", field.value())
