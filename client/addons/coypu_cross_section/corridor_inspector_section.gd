class_name CorridorInspectorSection
extends VBoxContainer
## The Inspector's section of a place picked on a corridor (T-260, contract 4): its region, its section, its station and its link code,
## then the parameters that drive that link (`corridor.section`'s `link_parameters`: a fill slope by `fill_slope`), each editable in
## place. An edit goes either to the region, as its parameter override (`section.assign` with the region's `parameter_overrides`), or
## to every region: the section's own parameter (`section.update_parameters`) when the project holds the section, else an override on
## every region of that section, since a built-in section is read only. Either is one history entry; the controller builds the corridor
## again ([signal edited]) so the surface shows the change.
##
## The place is the selection's ([SelectionState], `{design_id, station, link_code, region_id, offset, side}`); the link is the one of
## that code on that side whose middle is nearest the picked offset ([method CrossSectionView.link_for]). Every value shown is the
## backend's: the parameters' values as `corridor.section` evaluated them at the station, the expressions as the regions and the file
## hold them.
##
## [param request] is a Callable `(method, params) -> IpcEnvelope` (a coroutine): `Backend.request` in the application.

## An edit was stored: the controller builds the corridor of `design_id` again.
signal edited(design_id: String)

const SCOPE_REGION := 0
const SCOPE_ALL := 1

var _request := Callable()
var _detail: Dictionary = {}
var _section: Dictionary = {}  # the `corridor.section` reply at the place's station
var _regions: Array = []  # the design's regions, as `design.get` gives them
var _text: Dictionary = {}  # the `section.get_text` reply of the region's section
var _link := -1
var _drivers := PackedStringArray()
var _fields: Dictionary = {}  # parameter -> LineEdit
var _rows: VBoxContainer
var _parameters: VBoxContainer
var _scope: OptionButton
var _notes: Label
var _error: Label
var _sending := false
var _loads := 0
var _generation := 0


func _init() -> void:
	name = "CorridorInspectorSection"
	add_theme_constant_override(&"separation", 4)
	_rows = VBoxContainer.new()
	_rows.name = "Rows"
	add_child(_rows)
	var title := Label.new()
	title.name = "DriversTitle"
	title.theme_type_variation = &"PanelTitle"
	title.text = tr("What shapes it")
	add_child(title)
	_parameters = VBoxContainer.new()
	_parameters.name = "Parameters"
	add_child(_parameters)
	var scope_row := HBoxContainer.new()
	scope_row.name = "Scope"
	var caption := Label.new()
	caption.text = tr("Change")
	scope_row.add_child(caption)
	_scope = OptionButton.new()
	_scope.name = "ScopeChoice"
	_scope.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_scope.fit_to_longest_item = false
	_scope.clip_text = true
	_scope.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
	_scope.add_item(tr("This region only"), SCOPE_REGION)
	_scope.add_item(tr("Every region of this section"), SCOPE_ALL)
	_scope.tooltip_text = tr("This region only: the change is the region's override. Every region: the section's own value changes.")
	scope_row.add_child(_scope)
	add_child(scope_row)
	_error = Label.new()
	_error.name = "Error"
	_error.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_error.theme_type_variation = &"ErrorLabel"
	_error.visible = false
	add_child(_error)
	_notes = Label.new()
	_notes.name = "Notes"
	_notes.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_notes.theme_type_variation = &"MutedLabel"
	add_child(_notes)


func set_request(request: Callable) -> void:
	_request = request


func detail() -> Dictionary:
	return _detail


## The `corridor.section` reply shown, the link chosen in it, and the parameters that drive that link: what the tests read.
func section() -> Dictionary:
	return _section


func link_index() -> int:
	return _link


func drivers() -> PackedStringArray:
	return _drivers


func field(parameter: String) -> LineEdit:
	return _fields.get(parameter) as LineEdit


func scope_button() -> OptionButton:
	return _scope


func error_text() -> String:
	return _error.text if _error.visible else ""


func load_count() -> int:
	return _loads


## The text of the row `key` (`region`, `section`, `station`, `link`), or "".
func row_text(key: String) -> String:
	var row := _rows.get_node_or_null("Row_%s" % key)
	if row == null:
		return ""
	return (row.get_node("Value") as Label).text


## Coroutine. Shows the place `detail` of a corridor: reads its section at the station, the design's regions and the region's section.
func show_place(detail: Dictionary) -> void:
	_generation += 1
	var generation := _generation
	_detail = detail.duplicate()
	var design := String(detail.get("design_id", ""))
	var got: IpcEnvelope = await _send("corridor.section", {"design_id": design, "station": float(detail.get("station", 0.0))})
	if generation != _generation or not is_instance_valid(self):
		return
	var record: IpcEnvelope = await _send("design.get", {"design_id": design})
	if generation != _generation or not is_instance_valid(self):
		return
	_section = got.result if got != null and got.type == "res" else {}
	_regions = (record.result.get("section_regions", []) as Array).duplicate(true) if record != null and record.type == "res" else []
	_text = {}
	var ref := String(_section.get("section_ref", ""))
	if not ref.is_empty():
		var text: IpcEnvelope = await _send("section.get_text", {"section_ref": ref})
		if generation != _generation or not is_instance_valid(self):
			return
		_text = text.result if text != null and text.type == "res" else {}
	_loads += 1
	_link = CrossSectionView.link_for(_section, String(detail.get("link_code", "")), int(detail.get("side", 0)),
		float(detail.get("offset", NAN)))
	_drivers = PackedStringArray()
	var listed: Array = _section.get("link_parameters", [])
	if _link >= 0 and _link < listed.size():
		for parameter: Variant in listed[_link]:
			_drivers.append(String(parameter))
	_draw()
	if got != null and got.type != "res":
		_show_error(Messages.of_error(got.error))


## The region index of the place: the backend's, from the section at the station.
func region_index() -> int:
	return int(_section.get("region", int(_detail.get("region_id", 0))))


## The expression the place's region gives `parameter`: its override, else the section file's.
func expression_of(parameter: String) -> String:
	var index := region_index()
	if index >= 0 and index < _regions.size():
		var overrides: Dictionary = (_regions[index] as Dictionary).get("parameter_overrides", {})
		if overrides.has(parameter):
			return String(overrides[parameter])
	return file_expression(parameter)


## Whether the place's region gives `parameter` a table along the track (T-321): its value here is shown, and edited in the table.
func changes_along(parameter: String) -> bool:
	var index := region_index()
	return index >= 0 and index < _regions.size() and SectionValues.profiles_of(_regions[index]).has(parameter)


func file_expression(parameter: String) -> String:
	for row: Dictionary in _text.get("parameters", []):
		if String(row.get("name", "")) == parameter:
			return String(row.get("expression", ""))
	return ""


## Coroutine. Stores `expression` for `parameter`, in the scope the scope choice names. Returns the reply, or null when nothing was sent.
func commit(parameter: String, expression: String) -> IpcEnvelope:
	if _sending or _section.is_empty() or not _drivers.has(parameter) or changes_along(parameter):
		return null
	var text := expression.strip_edges()
	if text.is_empty() or text == expression_of(parameter).strip_edges():
		return null
	var design := String(_detail.get("design_id", ""))
	var envelope: IpcEnvelope
	_sending = true
	if _scope.get_selected_id() == SCOPE_ALL and not bool(_text.get("read_only", true)):
		envelope = await _send("section.update_parameters", {"section_ref": String(_section.get("section_ref", "")), "values": {parameter: text}})
	else:
		envelope = await _send("section.assign", {"design_id": design, "regions": overridden(parameter, text)})
	_sending = false
	if not is_instance_valid(self):
		return envelope
	if envelope == null or envelope.type != "res":
		_show_error(SectionParameterForm.refusal_text(envelope.error) if envelope != null else tr("The change could not be stored."))
		var line_edit := field(parameter)
		if line_edit != null:
			line_edit.text = expression_of(parameter)
		return envelope
	_show_error("")
	edited.emit(design)
	await show_place(_detail)
	return envelope


## The design's regions with `parameter` set to `expression` as an override: on the place's region, or, with the scope "every region",
## on every region of the same section. An expression equal to the file's removes the override instead.
func overridden(parameter: String, expression: String) -> Array:
	var out := _regions.duplicate(true)
	var index := region_index()
	var ref := String(_section.get("section_ref", ""))
	var everywhere := _scope.get_selected_id() == SCOPE_ALL
	for i in out.size():
		var region: Dictionary = out[i]
		if not (i == index or everywhere and String(region.get("section_ref", "")) == ref):
			continue
		var overrides: Dictionary = (region.get("parameter_overrides", {}) as Dictionary).duplicate()
		if SectionValues.profiles_of(region).has(parameter):
			continue  # T-321: a table along the track is edited in the region's parameters, and is not replaced from here
		if expression == file_expression(parameter):
			overrides.erase(parameter)
		else:
			overrides[parameter] = expression
		region["parameter_overrides"] = overrides
	return out


func _send(method: String, params: Dictionary) -> IpcEnvelope:
	var request := _request if _request.is_valid() else Callable(Backend, "request")
	return await request.call(method, params)


func _show_error(text: String) -> void:
	_error.text = text
	_error.visible = not text.is_empty()


func _draw() -> void:
	for box: Node in [_rows, _parameters]:
		for child: Node in box.get_children():
			box.remove_child(child)
			child.free()
	_fields.clear()
	if _section.is_empty():
		_add_row(&"station", tr("Station"), Fmt.station(float(_detail.get("station", 0.0))))
		return
	var index := region_index()
	var region: Dictionary = _regions[index] if index >= 0 and index < _regions.size() else {}
	var region_text := Fmt.count(index + 1)
	if not region.is_empty():
		region_text = tr("%s  %s – %s", "a section region: its number, its first and its last station") % [Fmt.count(index + 1),
			Fmt.station(float(region.get("station_from", 0.0))), Fmt.station(float(region.get("station_to", 0.0)))]
	_add_row(&"region", tr("Region"), region_text)
	var title := String(_text.get("title", ""))
	_add_row(&"section", tr("Section"), title if not title.is_empty() else String(_text.get("name", "")))
	_add_row(&"station", tr("Station"), Fmt.station(float(_section.get("station", 0.0))))
	var side := int(_detail.get("side", 0))
	var link_text := String(_detail.get("link_code", ""))
	if side != 0:
		link_text = (tr("%s, left") if side > 0 else tr("%s, right")) % link_text
	_add_row(&"link", tr("Link"), link_text)
	if _drivers.is_empty():
		var none := Label.new()
		none.name = "NoDriver"
		none.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
		none.text = tr("No parameter of the section shapes this link: its points are fixed values.")
		_parameters.add_child(none)
	for parameter in _drivers:
		_add_parameter(parameter)
	var notes := PackedStringArray()
	for note: Variant in _section.get("notes", []):
		if note is Dictionary:
			notes.append(Messages.ref_text(note as Dictionary))
	_notes.text = "\n".join(notes)
	_notes.visible = not notes.is_empty()


func _add_row(key: StringName, caption_text: String, value_text: String) -> void:
	var row := HBoxContainer.new()
	row.name = "Row_%s" % key
	var caption := Label.new()
	caption.text = caption_text
	caption.custom_minimum_size = Vector2(90.0, 0.0)
	row.add_child(caption)
	var value := Label.new()
	value.name = "Value"
	value.text = value_text
	value.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	value.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	row.add_child(value)
	_rows.add_child(row)


func _add_parameter(parameter: String) -> void:
	var row := HBoxContainer.new()
	row.name = "Parameter_%s" % parameter
	var caption := Label.new()
	caption.text = parameter
	caption.custom_minimum_size = Vector2(90.0, 0.0)
	caption.clip_text = true
	caption.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
	caption.mouse_filter = Control.MOUSE_FILTER_PASS
	caption.tooltip_text = parameter
	row.add_child(caption)
	var line_edit := LineEdit.new()
	line_edit.name = "Expression"
	line_edit.text = expression_of(parameter)
	line_edit.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	line_edit.tooltip_text = tr("A number with its unit, or a formula of the section's parameters: the region's override when it has one.")
	if changes_along(parameter):
		line_edit.editable = false
		line_edit.text = tr("changes along the track")
		line_edit.tooltip_text = tr("This region changes the parameter along the track: edit its table in the region's parameters.")
	row.add_child(line_edit)
	var value := Label.new()
	value.name = "Value"
	var values: Dictionary = _section.get("parameters", {})
	value.text = SectionParameterForm.value_text(float(values.get(parameter, 0.0)), _unit_of(parameter))
	value.tooltip_text = value.text
	value.mouse_filter = Control.MOUSE_FILTER_PASS
	value.custom_minimum_size = Vector2(SectionParameterForm.VALUE_MIN_W_PX, 0.0)
	value.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	value.size_flags_stretch_ratio = 0.7
	value.clip_text = true
	value.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
	value.theme_type_variation = &"MutedLabel"
	row.add_child(value)
	_parameters.add_child(row)
	_fields[parameter] = line_edit
	line_edit.text_submitted.connect(func(text: String) -> void: commit(parameter, text))
	line_edit.focus_exited.connect(func() -> void:
		if line_edit.is_inside_tree():
			commit(parameter, line_edit.text))


func _unit_of(parameter: String) -> String:
	for row: Dictionary in _text.get("parameters", []):
		if String(row.get("name", "")) == parameter:
			return String(row.get("unit", ""))
	return ""
