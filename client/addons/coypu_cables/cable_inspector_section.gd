class_name CableInspectorSection
extends VBoxContainer
## The Inspector's section of a cable route or a cable (T-282, contract 8). A route shows its length and its pieces, each with its type and
## its offset, and what lies in it; a cable shows its run and its length, and edits its system, type, cores, slack and current. Apply
## sends one `cable.set_route` or `cable.set`, and Delete one `cable.delete`: one undo step each.

## What the panel's header calls the subject (T-350).
var title := ""
signal delete_requested(id: String)
signal connect_requested(route_id: String)
signal select_requested(id: String)

var requester := Callable()

var _id := ""
var _route := {}
var _cable := {}
var _fields := {}
var _pieces: Array[Dictionary] = []
var _error := CableForm.note("")


func _init() -> void:
	name = "CableInspectorSection"
	add_theme_constant_override(&"separation", 6)


func subject_id() -> String:
	return _id


## The edited controls by name; a piece's are `type.<i>`, `offset.<i>` and `level.<i>`.
func fields() -> Dictionary:
	return _fields


func error_text() -> String:
	return _error.text


## Shows the route or the cable `id` of a `cable.list` result. False when it holds neither.
func show_subject(id: String, listed: Dictionary) -> bool:
	for child in get_children():
		remove_child(child)
		if child != _error:
			child.free()
	_fields.clear()
	_id = id
	_route = {}
	_cable = {}
	ThemeText.say(_error, "")
	for route: Dictionary in listed.get("routes", []):
		if String(route["id"]) == id:
			_route = route
			_show_route(listed)
			return true
	for cable: Dictionary in listed.get("cables", []):
		if String(cable["id"]) == id:
			_cable = cable
			_show_cable(listed)
			return true
	return false


func _notification(what: int) -> void:
	if what == NOTIFICATION_PREDELETE and is_instance_valid(_error) and _error.get_parent() == null:
		_error.free()


func _show_route(listed: Dictionary) -> void:
	title = InspectorPanel.titled(tr("Cable route"), String(_route["name"]))
	_field("name", tr("Name"), CableForm.text(String(_route["name"])))
	_row(tr("Length"), Fmt.length_m(float(_route["length_m"]), 1))
	_pieces.clear()
	var stretches := {}
	for stretch: Dictionary in _route.get("stretches", []):
		stretches[int(stretch["piece"])] = stretch
	var pieces: Array = _route.get("pieces", [])
	for index in pieces.size():
		var piece: Dictionary = (pieces[index] as Dictionary).duplicate(true)
		_pieces.append(piece)
		add_child(HSeparator.new())
		add_child(CableForm.note(piece_text(piece, stretches.get(index, {}) as Dictionary)))
		var crossing := String(piece["kind"]) == "cross"
		var types: Array = listed.get("types", [])
		_field("type.%d" % index, tr("Type"), CableForm.option())
		CableForm.fill(_fields["type.%d" % index] as OptionButton,
			CableForm.type_entries(types, ["under_track"] if crossing else [], [] if crossing else ["under_track"]), String(piece["type"]))
		if String(piece["kind"]) == "along":
			_field("offset.%d" % index, tr("Offset [m]"), CableForm.number(float(piece["offset"])), tr("From the track's centre, positive to the left."))
			_field("level.%d" % index, tr("Depth from"), CableForm.option(), tr("What the trench's depth is measured from."))
			CableForm.fill(_fields["level.%d" % index] as OptionButton, [["track", tr("The track's level")], ["ground", tr("The ground")]],
				String(piece["level"]))
	add_child(HSeparator.new())
	var held := 0
	for cable: Dictionary in listed.get("cables", []):
		if String((cable["cable"] as Dictionary)["route_id"]) == _id:
			held += 1
			var open := Button.new()
			open.text = tr("%s: %s") % [String((cable["cable"] as Dictionary)["name"]), CableTable.ends_text(cable)]
			open.clip_text = true
			open.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
			open.tooltip_text = open.text
			open.alignment = HORIZONTAL_ALIGNMENT_LEFT
			open.flat = true
			var cable_id := String(cable["id"])
			open.pressed.connect(func() -> void: select_requested.emit(cable_id))
			add_child(open)
	if held == 0:
		add_child(CableForm.note(tr("No cable lies in this route yet.")))
	var connect_button := Button.new()
	connect_button.text = tr("Connect objects…")
	connect_button.pressed.connect(func() -> void: connect_requested.emit(_id))
	add_child(connect_button)
	_actions(tr("Delete this route and its cables. Undo brings them back."))


func _show_cable(listed: Dictionary) -> void:
	var spec: Dictionary = _cable["cable"]
	title = InspectorPanel.titled(tr("Cable"), String(spec["name"]))
	_row(tr("Ends"), CableTable.ends_text(_cable))
	_row(tr("In the route"), Fmt.length_m(float(_cable["route_m"]), 1))
	_row(tr("Length"), Fmt.length_m(float(_cable["length_m"]), 1))
	_field("name", tr("Name"), CableForm.text(String(spec["name"])))
	_field("system", tr("System"), CableForm.option())
	CableForm.fill(_fields["system"] as OptionButton, CableForm.system_entries(listed.get("systems", CableText.SYSTEMS)), String(spec["system"]))
	_field("type", tr("Cable type"), CableForm.text(String(spec["type"])), tr("Free text, such as the conductors and their section."))
	_field("cores", tr("Cores"), CableForm.number(float(spec["cores"]), 1.0, 1000.0))
	_field("slack_m", tr("Slack per end [m]"), CableForm.number(float(spec["slack_m"]), 0.0, 1000.0))
	_field("extra_pct", tr("Extra length [%]"), CableForm.number(float(spec["extra_pct"]), 0.0, 100.0))
	_field("current_a", tr("Current [A]"), CableForm.number(float(spec["current_a"]), 0.0, 100000.0), tr("The stated current. Nothing is computed from it."))
	_actions(tr("Delete this cable. Undo brings it back."))


## What a piece is and where: "Trench beside the track, 1.200 to 1.450, 250.0 m".
static func piece_text(piece: Dictionary, stretch: Dictionary) -> String:
	var form := CableText.form_name(String(stretch.get("form", "")))
	var length := Fmt.length_m(float(stretch.get("end", 0.0)) - float(stretch.get("start", 0.0)), 1)
	var text := ""
	match String(piece["kind"]):
		"along":
			text = TranslationServer.translate("%s along the track, %s to %s, %s") % [form, Fmt.station(float(piece["s_from"])),
				Fmt.station(float(piece["s_to"])), length]
		"cross":
			text = TranslationServer.translate("%s across the track at %s, %s") % [form, Fmt.station(float(piece["s_from"])), length]
		_:
			text = TranslationServer.translate("%s over open ground, %s") % [form, length]
	if bool(stretch.get("no_ground", false)):
		text += "\n" + TranslationServer.translate("No ground is known here, so its height is estimated.")
	if bool(stretch.get("clipped", false)):
		text += "\n" + TranslationServer.translate("Its range was cut at the end of the track.")
	return text


func _row(text: String, value: String) -> void:
	add_child(CableForm.property(text, CableForm.note(value)))


func _field(key: String, text: String, control: Control, hint := "") -> void:
	_fields[key] = control
	add_child(CableForm.property(text, control, hint))


func _actions(delete_tip: String) -> void:
	add_child(_error)
	_error.theme_type_variation = &"ErrorLabel"
	_error.visible = false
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
	remove.pressed.connect(func() -> void: delete_requested.emit(_id))
	row.add_child(remove)
	add_child(row)


## The method and the parameters Apply sends, or an empty array when a number is not valid.
func change() -> Array:
	for field: Variant in _fields.values():
		if field is NumberField and not (field as NumberField).is_valid():
			return []
	var title := (_fields["name"] as LineEdit).text.strip_edges()
	if not _route.is_empty():
		var pieces: Array = []
		for index in _pieces.size():
			var piece := _pieces[index].duplicate(true)
			var type := CableForm.chosen(_fields["type.%d" % index] as OptionButton)
			if type != String(piece["type"]):
				piece["type"] = type
				piece["parameters"] = {}  # the overrides are the old type's
			if _fields.has("offset.%d" % index):
				piece["offset"] = (_fields["offset.%d" % index] as NumberField).value()
				piece["level"] = CableForm.chosen(_fields["level.%d" % index] as OptionButton)
			pieces.append(piece)
		return ["cable.set_route", {"id": _id, "name": title, "pieces": pieces}]
	var spec := (_cable["cable"] as Dictionary).duplicate(true)
	spec["name"] = title
	spec["system"] = CableForm.chosen(_fields["system"] as OptionButton)
	spec["type"] = (_fields["type"] as LineEdit).text.strip_edges()
	spec["cores"] = int((_fields["cores"] as NumberField).value())
	for key: String in ["slack_m", "extra_pct", "current_a"]:
		spec[key] = (_fields[key] as NumberField).value()
	return ["cable.set", {"id": _id, "cable": spec}]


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
