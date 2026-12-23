class_name DesignSections
extends VBoxContainer
## The Inspector's sections for a design object (T-182, D52, D53): its Status, its Stage with a "Stages…" button, and its Properties
## form. They read the object's columns with `entity.get`, the kind's property sets with `entity.props_schema` and the stages with
## `stage.list`; every change is one command (`entity.set_status`, `entity.set_stage`, `entity.set_props`), so it is one history entry.
## A refused change puts the stored value back and shows the refusal beside its field. A context object has none of these, so the
## Inspector never shows the sections for one.
##
## The form's fields follow the schema: a set's declared keys, then the free user properties the object holds. A field's control
## follows its spec when the schema gives one (`{"type": "text" | "number" | "choice" | "yes_no", "unit", "choices"}`), and otherwise
## its stored value: a yes/no value is a check box, a number a number field (its unit read from the key's suffix), anything else
## text. A text or number field commits on Enter or when the focus leaves it; a check box or a choice at once.
##
## An alignment design also shows its Line speed (T-190): the speed in km/h every check of the design takes, read with `design.get`
## and set with `design.set_line_speed`, one history entry. An empty field means none: the checks take each curve's speed from the
## rule pack. A rail design shows its Track category and its Stations below it ([TrackUseSection], T-285).

## Emitted when "Stages…" is pressed: the shell opens the Stages dialog.
signal stages_requested()
## Emitted when a property field's edit ends (Enter or the focus leaving): the Inspector runs a rebuild that waited for it.
signal edit_finished()

const STATUSES := ["existing", "new", "modified", "to_be_removed"]
const ALIGNMENT_DESIGN_KIND := "alignment_design"
## The line speed the backend accepts (T-190): above 0, at most this.
const MAX_LINE_SPEED_KMH := 400.0
## The unit a number field shows for a key that ends with the suffix.
const UNIT_SUFFIXES := {"_mm": "mm", "_m2": "m²", "_m3": "m³", "_m": "m", "_kg": "kg", "_t": "t", "_kn": "kN", "_deg": "°",
	"_pct": "%"}
const ERROR_COLOUR := Color(0.7059, 0.1373, 0.0941)
const CAPTION_COLOUR := Color(0.3569, 0.4039, 0.451)

var _object_id := ""
var _object: Dictionary = {}
var _schema: Dictionary = {}
var _stages: Array[Dictionary] = []
var _status: OptionButton
var _status_error: Label
var _stage: OptionButton
var _stage_error: Label
var _stages_button: Button
var _props_box: VBoxContainer
var _line_speed: NumberField
var _line_speed_error: Label
var _line_speed_section: Control
var _line_speed_value: Variant = null
var _track_use: TrackUseSection
## "set.key" -> {"control": Control, "error": Label, "type": String}
var _prop_fields := {}
var _loading := false
var _pending := 0
var _generation := 0


static func status_names() -> Dictionary:
	return {
		"existing": TranslationServer.translate("Existing"),
		"new": TranslationServer.translate("New"),
		"modified": TranslationServer.translate("Modified"),
		"to_be_removed": TranslationServer.translate("To be removed"),
	}


static func _stage_hint() -> String:
	return TranslationServer.translate("The construction stage the object is built or removed in.")


## Selects the stage `index`, with its whole name in the tooltip.
func _select_stage(index: int) -> void:
	_stage.select(index)
	_stage.tooltip_text = "\n".join(PackedStringArray([_stage.text, _stage_hint()])) if not _stage.text.is_empty() else _stage_hint()


static func set_names() -> Dictionary:
	return {
		"classification": TranslationServer.translate("Classification"),
		"material": TranslationServer.translate("Material"),
		"manufacturer": TranslationServer.translate("Manufacturer"),
		"product_type": TranslationServer.translate("Product type"),
		"user": TranslationServer.translate("User properties"),
	}


func _ready() -> void:
	name = "DesignSections"
	size_flags_horizontal = Control.SIZE_EXPAND_FILL
	add_theme_constant_override(&"separation", 6)
	_status = OptionButton.new()
	_status.name = "Status"
	_status.focus_mode = Control.FOCUS_ALL
	_status.tooltip_text = tr("Whether the object exists, is new, is modified or is to be removed.")
	for status: String in STATUSES:
		_status.add_item(String(status_names()[status]))
	_status.item_selected.connect(_on_status_selected)
	_status_error = _error_label()
	_add_section(&"status", tr("Status"), _status, _status_error)
	var stage_row := HBoxContainer.new()
	stage_row.name = "StageRow"
	_stage = OptionButton.new()
	_stage.name = "Stage"
	_stage.focus_mode = Control.FOCUS_ALL
	_stage.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	# A stage's name is clipped, its whole text the tooltip: the row's width must not grow with the longest name (T-207 A, F119 Stages button).
	_stage.fit_to_longest_item = false
	_stage.clip_text = true
	_stage.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
	_stage.tooltip_text = _stage_hint()
	_stage.item_selected.connect(_on_stage_selected)
	stage_row.add_child(_stage)
	_stages_button = Button.new()
	_stages_button.name = "StagesButton"
	_stages_button.text = tr("Stages…")
	_stages_button.tooltip_text = tr("Create, rename, reorder and delete the construction stages.")
	_stages_button.focus_mode = Control.FOCUS_ALL
	_stages_button.pressed.connect(stages_requested.emit)
	stage_row.add_child(_stages_button)
	_stage_error = _error_label()
	_add_section(&"stage", tr("Stage"), stage_row, _stage_error)
	var speed_row := HBoxContainer.new()
	speed_row.name = "LineSpeedRow"
	_line_speed = NumberField.new()
	_line_speed.name = "LineSpeed"
	_line_speed.minimum = 0.0
	_line_speed.minimum_exclusive = true
	_line_speed.maximum = MAX_LINE_SPEED_KMH
	_line_speed.arrow_step = 10.0
	_line_speed.focus_mode = Control.FOCUS_ALL
	_line_speed.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_line_speed.placeholder_text = tr("None")
	_line_speed.tooltip_text = tr("The speed every check of this design takes. Empty: each curve's speed comes from the rule pack.")
	_line_speed.text_submitted.connect(func(_text: String) -> void: _commit_line_speed())
	_line_speed.focus_exited.connect(_commit_line_speed)
	speed_row.add_child(_line_speed)
	var speed_unit := Label.new()
	speed_unit.name = "Unit"
	speed_unit.text = tr("km/h")
	speed_row.add_child(speed_unit)
	_line_speed_error = _error_label()
	_add_section(&"line_speed", tr("Line speed"), speed_row, _line_speed_error)
	_line_speed_section = get_node("Section_line_speed")
	_line_speed_section.visible = false
	_track_use = TrackUseSection.new()
	_track_use.edit_finished.connect(edit_finished.emit)
	add_child(_track_use)
	var heading := Label.new()
	heading.name = "PropertiesHeading"
	heading.text = tr("Properties")
	heading.theme_type_variation = &"PanelTitle"
	add_child(heading)
	_props_box = VBoxContainer.new()
	_props_box.name = "Properties"
	_props_box.add_theme_constant_override(&"separation", 4)
	add_child(_props_box)
	Backend.document_changed.connect(_on_document_changed)


## An undo, a redo or another client's change may have changed the object: it is read again, unless a field is being edited or a
## change of the sections' own is in flight (its reply draws it).
func _on_document_changed(_change: Dictionary) -> void:
	if _object_id.is_empty() or not is_visible_in_tree() or has_field_focus() or _pending > 0:
		return
	reload()


## The id of the object shown, or "".
func object_id() -> String:
	return _object_id


## The object's columns, as `entity.get` gave them.
func object() -> Dictionary:
	return _object


func status_picker() -> OptionButton:
	return _status


func stage_picker() -> OptionButton:
	return _stage


func stages_button() -> Button:
	return _stages_button


func status_error() -> Label:
	return _status_error


func line_speed_field() -> NumberField:
	return _line_speed


func track_use() -> TrackUseSection:
	return _track_use


func line_speed_error() -> Label:
	return _line_speed_error


## Whether the Line speed section shows: for an alignment design only.
func shows_line_speed() -> bool:
	return _line_speed_section.visible


func stage_error() -> Label:
	return _stage_error


## The control of the property `set_name`.`key`, or null.
func prop_field(set_name: String, key: String) -> Control:
	return (_prop_fields.get("%s.%s" % [set_name, key], {}) as Dictionary).get("control") as Control


## The error Label beside the property `set_name`.`key`, or null.
func prop_error(set_name: String, key: String) -> Label:
	return (_prop_fields.get("%s.%s" % [set_name, key], {}) as Dictionary).get("error") as Label


func is_loading() -> bool:
	return _loading


## Whether a change is in flight.
func is_pending() -> bool:
	return _pending > 0


## Whether one of the sections' fields has the focus: the Inspector waits with its rebuild until it leaves.
func has_field_focus() -> bool:
	if not is_inside_tree():
		return false
	var owner := get_viewport().gui_get_focus_owner()
	return owner is LineEdit and is_ancestor_of(owner)


## Coroutine. Shows the design object `object_id`: its columns, its kind's schema and the stages.
func show_object(object_id: String) -> void:
	_object_id = object_id
	await reload()


## Coroutine. Reads the shown object, its schema and the stages again and draws them.
func reload() -> void:
	_generation += 1
	var generation := _generation
	var object_id := _object_id
	_loading = true
	var got := await Session.design_request("entity.get", {"id": object_id})
	if generation != _generation:
		return
	if got.type != "res":
		_loading = false
		_track_use.show_design(object_id, {})
		_object = {}
		_show_columns()
		return
	var kind := String(got.result.get("kind", ""))
	var schema := await Session.design_request("entity.props_schema", {"kind": kind})
	if generation != _generation:
		return
	var listed := await Session.design_request("stage.list", {})
	if generation != _generation:
		return
	_line_speed_value = null
	var track_use := {}
	if kind == ALIGNMENT_DESIGN_KIND:
		var design := await Session.design_request("design.get", {"design_id": object_id})
		if generation != _generation:
			return
		if design.type == "res":
			_line_speed_value = design.result.get("line_speed_kmh")
			track_use = design.result
	_loading = false
	_track_use.show_design(object_id, track_use)
	_object = got.result
	_schema = schema.result if schema.type == "res" else {}
	_stages.clear()
	if listed.type == "res":
		for stage: Variant in listed.result.get("stages", []):
			if stage is Dictionary:
				_stages.append(stage)
	_show_columns()


## Abandons the edit of a property field: its stored value comes back and its error goes.
func cancel_edit(control: Control) -> void:
	for path: String in _prop_fields:
		var entry: Dictionary = _prop_fields[path]
		if entry["control"] == control:
			_put_stored(path)
			(entry["error"] as Label).visible = false


## The control a property field uses for `spec` (from the schema) and `value` (stored): "text", "number", "choice" or "yes_no".
static func field_type(spec: Dictionary, value: Variant) -> String:
	var declared := String(spec.get("type", ""))
	if declared in ["text", "number", "choice", "yes_no"]:
		return declared
	if value is bool:
		return "yes_no"
	if value is int or value is float:
		return "number"
	return "text"


## The unit a number field shows: the spec's, else the one the key's suffix names, else none.
static func unit_of(spec: Dictionary, key: String) -> String:
	if spec.has("unit"):
		return String(spec["unit"])
	for suffix: String in UNIT_SUFFIXES:
		if key.to_lower().ends_with(suffix):
			return String(UNIT_SUFFIXES[suffix])
	return ""


func _show_columns() -> void:
	var has := not _object.is_empty()
	_status.disabled = not has or _pending > 0
	_stage.disabled = not has or _pending > 0
	var status_index := STATUSES.find(String(_object.get("status", "")) if _object.get("status") is String else "")
	_status.select(status_index)
	_stage.clear()
	for stage: Dictionary in _stages:
		_stage.add_item(String(stage.get("name", "")))
		_stage.set_item_metadata(_stage.item_count - 1, String(stage.get("id", "")))
	_stage.add_item(tr("No stage"))
	_stage.set_item_metadata(_stage.item_count - 1, null)
	_select_stage(_stage_index(_object.get("stage_id")))
	_line_speed_section.visible = has and String(_object.get("kind", "")) == ALIGNMENT_DESIGN_KIND
	_line_speed.editable = _pending == 0
	_put_line_speed()
	_draw_props()


func _put_line_speed() -> void:
	if _line_speed_value is float or _line_speed_value is int:
		_line_speed.set_value(float(_line_speed_value))
	else:
		_line_speed.text = ""


## Sends the typed line speed (`design.set_line_speed`), unless it equals the stored one; an empty field clears it. A value the backend
## would refuse is refused here with the same bounds, and the stored value comes back.
func _commit_line_speed() -> void:
	edit_finished.emit()
	if _object.is_empty() or not _line_speed_section.visible:
		return
	var text := _line_speed.text.strip_edges()
	var value: Variant = null
	if not text.is_empty():
		if not _line_speed.is_valid():
			_put_line_speed()
			_show_error(_line_speed_error, tr("Type a speed above 0 and at most %s km/h, or leave the field empty for none.") % Fmt.number(MAX_LINE_SPEED_KMH, -1))
			return
		value = _line_speed.value()
	var stored: Variant = _line_speed_value
	if (value == null and stored == null) or (value != null and stored != null and float(stored) == float(value)):
		_line_speed_error.visible = false
		return
	_line_speed_error.visible = false
	var object_id := _object_id
	var envelope := await _send("design.set_line_speed", {"design_id": _object_id, "line_speed_kmh": value}, _line_speed_error)
	if object_id != _object_id:
		return
	if envelope.type == "res":
		_line_speed_value = envelope.result.get("line_speed_kmh")
	_put_line_speed()


func _stage_index(stage_id: Variant) -> int:
	for index in _stage.item_count:
		var meta: Variant = _stage.get_item_metadata(index)
		if (stage_id == null and meta == null) or (stage_id is String and meta is String and String(meta) == String(stage_id)):
			return index
	return _stage.item_count - 1


func _draw_props() -> void:
	_prop_fields.clear()
	for child: Node in _props_box.get_children():
		_props_box.remove_child(child)
		child.free()
	if _object.is_empty():
		return
	var props: Dictionary = _object.get("props", {})
	for set_info: Variant in _schema.get("sets", []):
		if not (set_info is Dictionary):
			continue
		var set_name := String(set_info.get("name", ""))
		var stored: Dictionary = props.get(set_name, {}) if props.get(set_name) is Dictionary else {}
		var keys := PackedStringArray()
		for key: Variant in set_info.get("fields", []):
			keys.append(String(key))
		if bool(set_info.get("free", false)):
			var free_keys := PackedStringArray(stored.keys())
			free_keys.sort()
			keys.append_array(free_keys)
		if keys.is_empty():
			continue
		var caption := Label.new()
		caption.name = "Set_%s" % set_name
		caption.text = String(set_names().get(set_name, set_name.capitalize()))
		caption.add_theme_color_override(&"font_color", CAPTION_COLOUR)
		_props_box.add_child(caption)
		var specs: Dictionary = set_info.get("specs", {}) if set_info.get("specs") is Dictionary else {}
		for key: String in keys:
			_add_prop(set_name, key, specs.get(key, {}) if specs.get(key) is Dictionary else {}, stored.get(key))


func _add_prop(set_name: String, key: String, spec: Dictionary, value: Variant) -> void:
	var path := "%s.%s" % [set_name, key]
	var row := HBoxContainer.new()
	row.name = "Prop_%s_%s" % [set_name, key]
	var label := Label.new()
	var words := key.replace("_", " ")
	label.text = words.left(1).to_upper() + words.substr(1)
	label.custom_minimum_size = Vector2(110, 0)
	label.clip_text = true
	label.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
	label.tooltip_text = "\n".join(PackedStringArray([label.text, key]))
	label.mouse_filter = Control.MOUSE_FILTER_PASS
	row.add_child(label)
	var type := field_type(spec, value)
	var control: Control
	match type:
		"yes_no":
			var check := CheckBox.new()
			check.text = tr("Yes")
			check.toggled.connect(func(_on: bool) -> void: _commit_prop(path))
			control = check
		"choice":
			var choice := OptionButton.new()
			choice.fit_to_longest_item = false
			choice.clip_text = true
			choice.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
			choice.size_flags_horizontal = Control.SIZE_EXPAND_FILL
			choice.item_selected.connect(func(index: int) -> void: choice.tooltip_text = choice.get_item_text(index))
			choice.add_item(no_choice_text())
			for option: Variant in spec.get("choices", []):
				choice.add_item(String(option))
			choice.item_selected.connect(func(_index: int) -> void: _commit_prop(path))
			control = choice
		"number":
			var number := NumberField.new()
			number.size_flags_horizontal = Control.SIZE_EXPAND_FILL
			number.text_submitted.connect(func(_text: String) -> void: _commit_prop(path))
			number.focus_exited.connect(_commit_prop.bind(path))
			control = number
		_:
			var edit := LineEdit.new()
			edit.size_flags_horizontal = Control.SIZE_EXPAND_FILL
			edit.max_length = int(_schema.get("text_max", 0))
			edit.text_submitted.connect(func(_text: String) -> void: _commit_prop(path))
			edit.focus_exited.connect(_commit_prop.bind(path))
			control = edit
	control.name = "Value"
	control.focus_mode = Control.FOCUS_ALL
	if not (control is BaseButton):
		control.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	row.add_child(control)
	var unit := unit_of(spec, key) if type == "number" else ""
	if not unit.is_empty():
		var unit_label := Label.new()
		unit_label.name = "Unit"
		unit_label.text = unit
		row.add_child(unit_label)
	_props_box.add_child(row)
	var error := _error_label()
	_props_box.add_child(error)
	_prop_fields[path] = {"control": control, "error": error, "type": type, "set": set_name, "key": key}
	_put_stored(path)


static func no_choice_text() -> String:
	return TranslationServer.translate("Not set")


## Puts the stored value of `path` into its control, without a commit.
func _put_stored(path: String) -> void:
	var entry: Dictionary = _prop_fields[path]
	var value: Variant = _stored(String(entry["set"]), String(entry["key"]))
	var control: Control = entry["control"]
	match String(entry["type"]):
		"yes_no":
			(control as CheckBox).set_pressed_no_signal(value is bool and bool(value))
		"choice":
			var choice := control as OptionButton
			var index := 0
			for position in choice.item_count:
				if position > 0 and value != null and choice.get_item_text(position) == str(value):
					index = position
			choice.select(index)
			choice.tooltip_text = choice.text
		"number":
			var number := control as NumberField
			if value is int or value is float:
				number.set_value(float(value))
			else:
				number.text = ""
		_:
			(control as LineEdit).text = "" if value == null else str(value)


func _stored(set_name: String, key: String) -> Variant:
	var props: Dictionary = _object.get("props", {})
	var stored: Variant = props.get(set_name)
	return (stored as Dictionary).get(key) if stored is Dictionary else null


## The value the control of `path` holds now: null for an empty field, which removes the key. `[false, reason]` when it is not a
## value.
func _typed(path: String) -> Array:
	var entry: Dictionary = _prop_fields[path]
	var control: Control = entry["control"]
	match String(entry["type"]):
		"yes_no":
			return [true, (control as CheckBox).button_pressed]
		"choice":
			var choice := control as OptionButton
			return [true, null if choice.selected <= 0 else choice.get_item_text(choice.selected)]
		"number":
			var number := control as NumberField
			if number.text.strip_edges().is_empty():
				return [true, null]
			if not number.is_number():
				return [false, tr("Type a number.")]
			return [true, number.text.strip_edges().to_float()]
	var text := (control as LineEdit).text
	return [true, null if text.strip_edges().is_empty() else text]


## Sends the whole property sets with the field `path` changed, unless it equals the stored value. A refusal, local or the
## backend's, puts the stored value back and shows the reason beside the field.
func _commit_prop(path: String) -> void:
	edit_finished.emit()
	if not _prop_fields.has(path) or _object.is_empty():
		return
	var entry: Dictionary = _prop_fields[path]
	var set_name := String(entry["set"])
	var key := String(entry["key"])
	var typed := _typed(path)
	var error := entry["error"] as Label
	if not bool(typed[0]):
		_put_stored(path)
		_show_error(error, String(typed[1]))
		return
	var value: Variant = typed[1]
	var stored: Variant = _stored(set_name, key)
	if value == stored or (value is float and (stored is int or stored is float) and float(stored) == value):
		error.visible = false
		return
	var props: Dictionary = (_object.get("props", {}) as Dictionary).duplicate(true)
	var group: Dictionary = props.get(set_name, {}) if props.get(set_name) is Dictionary else {}
	if value == null:
		group.erase(key)
	else:
		group[key] = value
	if group.is_empty():
		props.erase(set_name)
	else:
		props[set_name] = group
	error.visible = false
	var object_id := _object_id
	var envelope := await _send("entity.set_props", {"id": _object_id, "props": props}, error)
	if object_id != _object_id:
		return
	if envelope.type == "res":
		_object["props"] = envelope.result.get("props", props)
	if _prop_fields.has(path):
		_put_stored(path)


func _on_status_selected(index: int) -> void:
	if _object.is_empty() or index < 0 or index >= STATUSES.size():
		return
	var status := String(STATUSES[index])
	if status == String(_object.get("status", "")):
		return
	_status_error.visible = false
	var object_id := _object_id
	var envelope := await _send("entity.set_status", {"ids": [_object_id], "status": status}, _status_error)
	if object_id != _object_id:
		return
	if envelope.type == "res":
		_object["status"] = status
	_status.select(STATUSES.find(String(_object.get("status", ""))))


func _on_stage_selected(index: int) -> void:
	if _object.is_empty() or index < 0:
		return
	var stage_id: Variant = _stage.get_item_metadata(index)
	if stage_id == _object.get("stage_id"):
		return
	_stage_error.visible = false
	var object_id := _object_id
	var envelope := await _send("entity.set_stage", {"ids": [_object_id], "stage_id": stage_id}, _stage_error)
	if object_id != _object_id:
		return
	if envelope.type == "res":
		_object["stage_id"] = stage_id
	_select_stage(_stage_index(_object.get("stage_id")))


## Coroutine. One command. A refusal's sentence goes to `error` (the caller puts the stored value back); the reply is returned.
func _send(method: String, params: Dictionary, error: Label) -> IpcEnvelope:
	_pending += 1
	var object_id := _object_id
	var envelope := await Session.design_request(method, params)
	_pending -= 1
	if object_id != _object_id:
		return envelope
	if envelope.type == "res":
		EventBus.status_message.emit(tr("Done. Ctrl+Z undoes it."))
		return envelope
	var refusal: Dictionary = envelope.error
	_show_error(error, Messages.of_error(refusal))
	return envelope


func _show_error(label: Label, text: String) -> void:
	label.text = text
	label.visible = not text.is_empty()


func _add_section(key: StringName, caption: String, value: Control, error: Label) -> void:
	var box := VBoxContainer.new()
	box.name = "Section_%s" % String(key)
	box.add_theme_constant_override(&"separation", 2)
	var label := Label.new()
	label.name = "Caption"
	label.text = caption
	label.add_theme_color_override(&"font_color", CAPTION_COLOUR)
	box.add_child(label)
	box.add_child(value)
	box.add_child(error)
	add_child(box)


func _error_label() -> Label:
	var label := Label.new()
	label.name = "Error"
	label.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	label.add_theme_color_override(&"font_color", ERROR_COLOUR)
	label.visible = false
	return label
