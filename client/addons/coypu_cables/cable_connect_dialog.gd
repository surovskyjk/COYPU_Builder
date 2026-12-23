class_name CableConnectDialog
extends ConfirmationDialog
## Connect… (T-282, contract 3): the cabinet, the route, the system, and which objects, all of a kind on a design's range. OK sends one
## `cable.connect`, one undo step; the pairs already connected get no second cable. Every list comes from the newest `cable.list`, and
## the dialog says how many objects are in the range now. A refusal is shown in the dialog, which stays open.

## The cables `ids` were made; empty when all were there already.
signal connected(ids: Array)

const WIDTH_PX := 480

var requester := Callable()

var _listed := {}
var _designs: Array = []
var _busy := false
var _cabinet := CableForm.option()
var _route := CableForm.option()
var _system := CableForm.option()
var _role := CableForm.option()
var _design := CableForm.option()
var _from := CableForm.number(0.0)
var _to := CableForm.number(0.0)
var _mode := CableForm.option()
var _type := CableForm.text("")
var _cores := CableForm.number(4.0, 1.0, 1000.0)
var _slack := CableForm.number(2.0, 0.0, 1000.0)
var _extra := CableForm.number(5.0, 0.0, 100.0)
var _current := CableForm.number(0.0, 0.0, 100000.0)
var _count := CableForm.note("")
var _error := CableForm.note("")


func _init() -> void:
	name = "CableConnectDialog"
	title = tr("Connect objects to a cabinet")
	min_size = Vector2i(460, 0)
	exclusive = false
	dialog_hide_on_ok = false
	ok_button_text = tr("Connect")
	cancel_button_text = tr("Cancel")
	var body := VBoxContainer.new()
	body.add_theme_constant_override(&"separation", 6)
	add_child(body)
	for row: Control in [
		CableForm.caption(tr("Cabinet"), _cabinet, tr("Where the cables start.")),
		CableForm.caption(tr("Route"), _route, tr("The cable route they lie in.")),
		CableForm.caption(tr("System"), _system),
		CableForm.caption(tr("Connect"), _role, tr("The kind of object the cables feed.")),
		CableForm.caption(tr("On design"), _design),
		CableForm.caption(tr("From [m]"), _from),
		CableForm.caption(tr("To [m]"), _to),
		CableForm.caption(tr("Cables"), _mode),
		CableForm.caption(tr("Cable type"), _type, tr("Free text, such as the conductors and their section.")),
		CableForm.caption(tr("Cores"), _cores),
		CableForm.caption(tr("Slack per end [m]"), _slack, tr("Added at each end: the way up into the cabinet and to the object.")),
		CableForm.caption(tr("Extra length [%]"), _extra),
		CableForm.caption(tr("Current each [A]"), _current, tr("The stated current of one object. Nothing is computed from it.")),
		_count, _error,
	]:
		body.add_child(row)
	_error.add_theme_color_override(&"font_color", Color(1.0, 0.45, 0.42))
	_error.visible = false
	for line: Label in [_count, _error]:
		line.custom_minimum_size.x = WIDTH_PX - 40.0  # a wrapped label with no least width asks for a line per letter
	CableForm.fill(_mode, [["each", tr("One to each object")], ["loop", tr("One loop through all")]])
	_route.item_selected.connect(func(_index: int) -> void: _show_design_of_route())
	for pick: OptionButton in [_cabinet, _system, _role]:
		pick.item_selected.connect(func(_index: int) -> void: _update())
	_design.item_selected.connect(func(_index: int) -> void: _on_design())
	for field: NumberField in [_from, _to, _cores, _slack, _extra, _current]:
		field.value_edited.connect(func(_value: float) -> void: _update())
	confirmed.connect(func() -> void: submit())


## Opens on the newest `cable.list` and the designs (`alignment_id`, `name`, `station_start`, `station_end`). `route_id` preselects a route.
func open(listed: Dictionary, designs: Array, route_id := "") -> void:
	show_lists(listed, designs, route_id)
	reset_size()
	popup_centered(Vector2i(WIDTH_PX, 0))


func show_lists(listed: Dictionary, designs: Array, route_id := "") -> void:
	_listed = listed
	_designs = designs
	var cabinets: Array = []
	var roles := {}
	for object: Dictionary in listed.get("objects", []):
		roles[String(object["role"])] = true
		if String(object["role"]) == "cabinet":
			cabinets.append([String(object["id"]), CableText.object_label(object)])
	var routes: Array = []
	for route: Dictionary in listed.get("routes", []):
		routes.append([String(route["id"]), String(route["name"])])
	var kinds: Array = []
	for role in CableText.ROLES:
		if roles.has(role):
			kinds.append([role, CableText.role_name(role)])
	var tracks: Array = []
	for design: Dictionary in designs:
		tracks.append([String(design["alignment_id"]), String(design.get("name", ""))])
	CableForm.fill(_cabinet, cabinets, CableForm.chosen(_cabinet))
	CableForm.fill(_route, routes, route_id if not route_id.is_empty() else CableForm.chosen(_route))
	CableForm.fill(_system, CableForm.system_entries(listed.get("systems", CableText.SYSTEMS)),
		CableForm.chosen(_system) if _system.selected >= 0 else "signalling")
	CableForm.fill(_role, kinds, CableForm.chosen(_role))
	CableForm.fill(_design, tracks, CableForm.chosen(_design))
	_error.visible = false
	_show_design_of_route()


## Chooses the design the route runs along, whose objects it most likely feeds.
func _show_design_of_route() -> void:
	for route: Dictionary in _listed.get("routes", []):
		if String(route["id"]) != CableForm.chosen(_route):
			continue
		for piece: Dictionary in route.get("pieces", []):
			for index in _design.item_count:
				if not String(piece.get("alignment_id", "")).is_empty() and String(_design.get_item_metadata(index)) == String(piece["alignment_id"]):
					_design.select(index)
					_on_design()
					return
	_on_design()


func _on_design() -> void:
	for design: Dictionary in _designs:
		if String(design["alignment_id"]) == CableForm.chosen(_design):
			_from.set_value(snappedf(float(design.get("station_start", 0.0)), 0.001))
			_to.set_value(snappedf(float(design.get("station_end", 0.0)), 0.001))
	_update()


## The objects the rule would take now.
func matched() -> Array:
	var found: Array = []
	var cabinet := CableForm.chosen(_cabinet)
	for object: Dictionary in _listed.get("objects", []):
		if String(object["role"]) != CableForm.chosen(_role) or String(object["id"]) == cabinet:
			continue
		if String(object.get("alignment_id", "")) != CableForm.chosen(_design) or object.get("station") == null:
			continue
		var station := float(object["station"])
		if station >= minf(_from.value(), _to.value()) and station <= maxf(_from.value(), _to.value()):
			found.append(object)
	return found


## Why Connect is off, or "".
func missing() -> String:
	if _cabinet.item_count == 0:
		return tr("Place a cabinet first: the library lists them under electrical equipment.")
	if _route.item_count == 0:
		return tr("Draw a cable route first.")
	for field: NumberField in [_from, _to, _cores, _slack, _extra, _current]:
		if not field.is_valid():
			return tr("A number is missing or out of range.")
	if matched().is_empty():
		return tr("No object of this kind stands on the range.")
	return ""


func _update() -> void:
	var why := missing()
	var count := matched().size()
	_count.text = why if not why.is_empty() else tr_n("%d object on the range.", "%d objects on the range.", count) % count
	get_ok_button().disabled = _busy or not why.is_empty()


func params() -> Dictionary:
	return {
		"cabinet_id": CableForm.chosen(_cabinet), "route_id": CableForm.chosen(_route), "system": CableForm.chosen(_system),
		"role": CableForm.chosen(_role), "alignment_id": CableForm.chosen(_design),
		"s_from": minf(_from.value(), _to.value()), "s_to": maxf(_from.value(), _to.value()), "mode": CableForm.chosen(_mode),
		"type": _type.text.strip_edges(), "cores": int(_cores.value()), "slack_m": _slack.value(), "extra_pct": _extra.value(),
		"current_a": _current.value(),
	}


## Coroutine. Sends `cable.connect`.
func submit() -> IpcEnvelope:
	if _busy or not missing().is_empty():
		return null
	_busy = true
	_update()
	var envelope: IpcEnvelope = await requester.call("cable.connect", params())
	_busy = false
	_update()
	if envelope == null or envelope.type != "res":
		_error.text = Messages.of_error(envelope.error) if envelope != null else tr("The objects could not be connected.")
		_error.visible = true
		return envelope
	hide()
	connected.emit(envelope.result.get("ids", []) as Array)
	return envelope


## The controls by name, for the tests and the capture.
func fields() -> Dictionary:
	return {"cabinet": _cabinet, "route": _route, "system": _system, "role": _role, "design": _design, "from": _from, "to": _to,
		"mode": _mode, "type": _type, "cores": _cores, "count": _count, "error": _error}
