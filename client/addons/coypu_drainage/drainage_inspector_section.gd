class_name DrainageInspectorSection
extends VBoxContainer
## The Inspector's section of a node or a link of the drainage (T-330, contract 8). It shows the levels, the fall and the depths of the
## backend, and edits the name, the part and its dimensions, the place, and the rules of the levels. Each edit is previewed
## ([signal drafted]), and [method show_draft] writes the previewed values into the rows. Apply sends one `drainage.set_node` or
## `drainage.set_link`, and Delete one `drainage.delete`: one undo step each.

## What the panel's header calls the subject (T-350).
var title := ""
signal delete_requested(id: String, join: bool)
signal select_requested(id: String)
## The edited node or link, as `drainage.preview` takes it: `{nodes}` or `{links}`. Empty when a number is not valid.
signal drafted(params: Dictionary)

const NODE_ROWS: Array[String] = ["top", "invert", "depth"]
const LINK_ROWS: Array[String] = ["length", "invert_from", "invert_to", "gradient", "depths"]
const NODE_KINDS: Array[String] = ["manhole", "inlet", "soakaway", "outfall", "joint"]

var requester := Callable()

var _id := ""
var _row := {}
var _is_link := false
var _parts: Array = []
var _listed := {}
var _fields := {}
var _values := {}  # a row's name -> its label
var _parameters := VBoxContainer.new()
var _reason := CableForm.note("")
var _error := CableForm.note("")


func _init() -> void:
	name = "DrainageInspectorSection"
	add_theme_constant_override(&"separation", 6)
	_parameters.add_theme_constant_override(&"separation", 6)
	_error.theme_type_variation = &"ErrorLabel"
	_error.visible = false


func _notification(what: int) -> void:
	if what != NOTIFICATION_PREDELETE:
		return
	for kept: Node in [_parameters, _reason, _error]:
		if is_instance_valid(kept) and kept.get_parent() == null:
			kept.free()


func subject_id() -> String:
	return _id


## The edited controls by name; a dimension of the part is `parameter.<name>`.
func fields() -> Dictionary:
	return _fields


## The text of a row of the backend's values: `invert`, `depth`, `gradient` and so on.
func value_text(row: String) -> String:
	return (_values[row] as Label).text if _values.has(row) else ""


func error_text() -> String:
	return _error.text


## Shows the node or the link `id` of a `drainage.list` result. False when it holds neither.
func show_subject(id: String, listed: Dictionary) -> bool:
	_id = id
	_listed = listed
	_parts = listed.get("parts", [])
	_clear()
	for kind: String in ["nodes", "links"]:
		for row: Dictionary in listed.get(kind, []):
			if String(row["id"]) == id:
				_row = row
				_is_link = kind == "links"
				if _is_link:
					_show_link(listed)
				else:
					_show_node(listed)
				_fill_values(row)
				return true
	return false


func _clear() -> void:
	for child in get_children():
		remove_child(child)
		if child not in [_parameters, _reason, _error]:
			child.free()
	_fields.clear()
	_values.clear()
	ThemeText.say(_error, "")


## Makes the node another kind, a joint at a low point an inlet for one, and shows what the new kind has. Apply keeps it.
func _change_kind(kind: String) -> void:
	var sent := change()
	var node: Dictionary = (sent[1]["node"] as Dictionary if not sent.is_empty() else _spec()).duplicate(true)
	var entries := DrainageText.part_entries(_parts, kind)
	node["kind"] = kind
	node["part"] = "" if entries.is_empty() else String((entries[0] as Array)[0])
	node["parameters"] = {}
	if kind == "outfall" and String((node["invert"] as Dictionary)["from"]) == "track" and _row.get("invert") != null:
		node["invert"] = {"from": "absolute", "value": _row["invert"]}
	_row = _row.merged({"node": node}, true)
	_clear()
	_show_node(_listed)
	_fill_values(_row)
	_draft()


func _spec() -> Dictionary:
	return _row["link"] if _is_link else _row["node"]


func _show_node(listed: Dictionary) -> void:
	var node := _spec()
	var kind := String(node["kind"])
	title = InspectorPanel.titled(DrainageText.kind_name(kind), String(node["name"]))
	_rows([["top", tr("Top")], ["invert", tr("Invert")], ["depth", tr("Depth")]])
	_field("name", tr("Name"), CableForm.text(String(node["name"])))
	var kinds := CableForm.option()
	CableForm.fill(kinds, DrainageText.kind_entries(NODE_KINDS), kind)
	_fields["kind"] = kinds
	add_child(CableForm.property(tr("Kind"), kinds, tr("What stands here. An inlet or an outfall at a low point takes its water.")))
	kinds.item_selected.connect(func(_index: int) -> void: _change_kind.call_deferred(CableForm.chosen(kinds)))
	if kind != "joint":
		_part_fields(kind)
	add_child(HSeparator.new())
	var bases: Array = ["absolute"] if _on_open_ground() else ["absolute", "ditch"] if kind == "outfall" else ["absolute", "track", "ditch"]
	_level_fields("invert", tr("Invert"), bases)
	if kind != "joint":
		_level_fields("top", tr("Top"), ["surface", "absolute", "track"] if not _on_open_ground() else ["surface", "absolute"])
	if _on_open_ground():
		_number_field("e", tr("Easting [m]"), float(node["e"]), 3)
		_number_field("n", tr("Northing [m]"), float(node["n"]), 3)
	else:
		_number_field("s", tr("Station [m]"), float(node["s"]), 3)
		_number_field("y", tr("Offset [m]"), float(node["y"]), 3, tr("From the track's centre, positive to the left."))
	if kind == "outfall":
		_field("receives", tr("Runs into"), CableForm.text(String(node["receives"])), tr("Free text, such as the name of a stream."))
	var links := links_at(_id, listed)
	if not links.is_empty():
		add_child(HSeparator.new())
	for row: Dictionary in links:
		_link_button(row)
	var through := links.size() == 2 and String(links[0]["link"]["to_id"]) != String(links[1]["link"]["to_id"]) \
		and String(links[0]["link"]["from_id"]) != String(links[1]["link"]["from_id"])
	_actions(tr("Delete this point and join its two links into one. Undo brings it back.") if through
		else tr("Delete this point. Undo brings it back.") if links.is_empty()
		else tr("Delete the links that end here first."), through, through or links.is_empty())


func _show_link(listed: Dictionary) -> void:
	var link := _spec()
	var kind := String(link["kind"])
	title = InspectorPanel.titled(DrainageText.kind_name(kind), String(link["name"]))
	_rows([["length", tr("Length")], ["invert_from", tr("Invert, upper end")], ["invert_to", tr("Invert, lower end")], ["gradient", tr("Fall")],
		["depths", tr("Depth")]])
	_field("name", tr("Name"), CableForm.text(String(link["name"])))
	if kind not in ["section_ditch", "culvert"]:
		_part_fields(kind)
		add_child(HSeparator.new())
		if (link.get("points", []) as Array).is_empty() and _on_one_track(listed):
			var course := CableForm.option()
			CableForm.fill(course, [["straight", tr("Straight")], ["along", tr("Beside the track")]], String(link["course"]))
			_field("course", tr("Course"), course, tr("Straight between its two points, or at their offsets beside the track."))
		_number_field("drop_from_m", tr("Drop, upper end [m]"), float(link["drop_from_m"]), 3, tr("How far this end lies above the invert of its manhole."))
		_number_field("drop_to_m", tr("Drop, lower end [m]"), float(link["drop_to_m"]), 3, tr("How far this end lies above the invert of its manhole."))
	else:
		add_child(CableForm.note(tr("Its line and its levels are those of the section's ditch.") if kind == "section_ditch"
			else tr("Its line and its levels are those of the culvert.")))
	add_child(HSeparator.new())
	for end: Array in [["from_id", tr("From: %s")], ["to_id", tr("To: %s")]]:
		for row: Dictionary in listed.get("nodes", []):
			if String(row["id"]) == String(link[end[0]]):
				_select_button(String(end[1]) % (row["node"] as Dictionary)["name"], String(row["id"]))
	_actions(tr("Delete this link. Its points stay. Undo brings it back."), false)


func _on_one_track(listed: Dictionary) -> bool:
	var tracks := {}
	for row: Dictionary in listed.get("nodes", []):
		if String(row["id"]) in [String(_spec()["from_id"]), String(_spec()["to_id"])]:
			tracks[String((row["node"] as Dictionary)["alignment_id"])] = true
	return tracks.size() == 1 and not tracks.has("")


## The links that run into or leave the node `id`.
static func links_at(id: String, listed: Dictionary) -> Array:
	return (listed.get("links", []) as Array).filter(func(row: Dictionary) -> bool:
		return id in [String((row["link"] as Dictionary)["from_id"]), String((row["link"] as Dictionary)["to_id"])])


func _on_open_ground() -> bool:
	return String(_spec().get("alignment_id", "")).is_empty()


func _link_button(row: Dictionary) -> void:
	var link: Dictionary = row["link"]
	_select_button((tr("In: %s") if String(link["to_id"]) == _id else tr("Out: %s")) % link["name"], String(row["id"]))


func _select_button(text: String, id: String) -> void:
	var button := Button.new()
	button.text = text
	button.clip_text = true
	button.alignment = HORIZONTAL_ALIGNMENT_LEFT
	button.flat = true
	button.pressed.connect(func() -> void: select_requested.emit(id))
	add_child(button)


func _rows(rows: Array) -> void:
	for row: Array in rows:
		var value := CableForm.note("")
		_values[row[0]] = value
		add_child(CableForm.property(String(row[1]), value))
	add_child(_reason)


func _field(key: String, text: String, control: Control, hint := "") -> void:
	_fields[key] = control
	add_child(CableForm.property(text, control, hint))
	_watch(control)


func _watch(control: Control) -> void:
	if control is NumberField:
		(control as NumberField).text_changed.connect(func(_text: String) -> void: _draft())
	elif control is OptionButton:
		(control as OptionButton).item_selected.connect(func(_index: int) -> void: _draft())


func _number_field(key: String, text: String, value: float, decimals: int, hint := "") -> void:
	var field := CableForm.number(value)
	field.display_decimals = decimals
	field.set_value(value)
	_field(key, text, field, hint)


func _level_fields(key: String, text: String, bases: Array) -> void:
	var level: Dictionary = _spec()[key]
	var basis := CableForm.option()
	CableForm.fill(basis, bases.map(func(b: String) -> Array: return [b, DrainageText.basis_name(b)]), String(level["from"]))
	_fields[key + ".from"] = basis
	add_child(CableForm.property(tr("%s, set as") % text, basis, tr("What the value below is measured from.")))
	_number_field(key + ".value", tr("%s, value [m]") % text, float(level["value"]), 3)
	basis.item_selected.connect(func(_index: int) -> void: _start_value(key, CableForm.chosen(basis), level); _draft())


## A value over another base starts anew: at the height the backend gave where that is the base, else at nought.
func _start_value(key: String, basis: String, level: Dictionary) -> void:
	var value := 0.0
	if basis == String(level["from"]):
		value = float(level["value"])
	elif basis == "absolute" and _row.get(key) != null:
		value = float(_row[key])
	(_fields[key + ".value"] as NumberField).set_value(value)


func _part_fields(form: String) -> void:
	var part := CableForm.option()
	CableForm.fill(part, DrainageText.part_entries(_parts, form), String(_spec()["part"]))
	_fields["part"] = part
	add_child(CableForm.property(tr("Part"), part))
	part.item_selected.connect(func(_index: int) -> void: _fill_parameters({}); _draft())
	add_child(_parameters)
	_fill_parameters(_spec().get("parameters", {}))


## The dimensions of the chosen part, with `overrides` over its own.
func _fill_parameters(overrides: Dictionary) -> void:
	for child in _parameters.get_children():
		_parameters.remove_child(child)
		child.free()
	for key: String in _fields.keys():
		if key.begins_with("parameter."):
			_fields.erase(key)
	var part := DrainageText.part_of(_parts, CableForm.chosen(_fields["part"] as OptionButton))
	var own: Dictionary = part.get("parameters", {})
	for parameter: String in own:
		var field := CableForm.number(float(overrides.get(parameter, own[parameter])), 0.0, 1000.0)
		_fields["parameter." + parameter] = field
		_parameters.add_child(CableForm.property(DrainageText.parameter_name(parameter), field))
		_watch(field)


func _actions(delete_tip: String, join: bool, can_delete := true) -> void:
	add_child(_error)
	var row := HBoxContainer.new()
	row.alignment = BoxContainer.ALIGNMENT_END
	var apply := Button.new()
	apply.name = "Apply"
	apply.text = tr("Apply")
	apply.pressed.connect(func() -> void: apply_changes())
	row.add_child(apply)
	var remove := Button.new()
	remove.name = "Delete"
	remove.text = tr("Delete")
	remove.tooltip_text = delete_tip
	remove.disabled = not can_delete
	remove.pressed.connect(func() -> void: delete_requested.emit(_id, join))
	row.add_child(remove)
	add_child(row)


func _fill_values(row: Dictionary) -> void:
	if _is_link:
		_values["length"].text = DrainageText.length(row.get("length_m"))
		_values["invert_from"].text = DrainageText.level(row.get("invert_from"))
		_values["invert_to"].text = DrainageText.level(row.get("invert_to"))
		_values["gradient"].text = DrainageText.gradient(row.get("gradient"))
		_values["depths"].text = DrainageText.depths(row)
	else:
		for key in NODE_ROWS:
			_values[key].text = DrainageText.level(row.get(key))
	_reason.text = DrainageText.reason_text(String(row.get("reason", "")))
	_reason.visible = not _reason.text.is_empty()


## Shows the rows of a `drainage.preview` reply, or why there is none.
func show_draft(reply: Dictionary) -> void:
	var error: Variant = reply.get("error")
	ThemeText.say(_error, Messages.ref_text(error as Dictionary) if error is Dictionary else "")
	for row: Dictionary in reply.get("links" if _is_link else "nodes", []):
		if String(row["id"]) == _id:
			_fill_values(row)


func _draft() -> void:
	var sent := change()
	if sent.is_empty():
		drafted.emit({})
		return
	var request: Dictionary = sent[1]
	if _is_link:
		request["link"]["id"] = _id
		drafted.emit({"links": [request["link"]]})
	else:
		request["node"]["id"] = _id
		drafted.emit({"nodes": [request["node"]]})


## The method and the parameters Apply sends, or an empty array when a number is not valid.
func change() -> Array:
	for field: Variant in _fields.values():
		if field is NumberField and not (field as NumberField).is_valid():
			return []
	var spec := _spec().duplicate(true)
	spec["name"] = (_fields["name"] as LineEdit).text.strip_edges()
	if _fields.has("part"):
		_take_part(spec)
	for key: String in ["s", "y", "e", "n", "drop_from_m", "drop_to_m"]:
		if _fields.has(key):
			spec[key] = (_fields[key] as NumberField).value()
	for key: String in ["invert", "top"]:
		if _fields.has(key + ".from"):
			spec[key] = {"from": CableForm.chosen(_fields[key + ".from"] as OptionButton), "value": (_fields[key + ".value"] as NumberField).value()}
	if _fields.has("course"):
		spec["course"] = CableForm.chosen(_fields["course"] as OptionButton)
	if _fields.has("receives"):
		spec["receives"] = (_fields["receives"] as LineEdit).text.strip_edges()
	return ["drainage.set_link", {"id": _id, "link": spec}] if _is_link else ["drainage.set_node", {"id": _id, "node": spec}]


## Only a dimension that differs from the part's own is an override.
func _take_part(spec: Dictionary) -> void:
	spec["part"] = CableForm.chosen(_fields["part"] as OptionButton)
	var own: Dictionary = DrainageText.part_of(_parts, String(spec["part"])).get("parameters", {})
	var overrides := {}
	for parameter: String in own:
		var chosen := (_fields["parameter." + parameter] as NumberField).value()
		if chosen != float(own[parameter]):
			overrides[parameter] = chosen
	spec["parameters"] = overrides


## Coroutine. Sends the change.
func apply_changes() -> IpcEnvelope:
	var sent := change()
	if sent.is_empty():
		ThemeText.say(_error, tr("A number is missing or out of range."))
		return null
	var envelope: IpcEnvelope = await requester.call(String(sent[0]), sent[1] as Dictionary)
	if not is_instance_valid(self):
		return envelope
	if envelope == null or envelope.type != "res":
		ThemeText.say(_error, Messages.of_error(envelope.error) if envelope != null else tr("The change could not be made."))
	else:
		ThemeText.say(_error, "")
	return envelope
