class_name DrawReadout
extends Node
## What the drawing makes, beside the pointer (T-299): the length with the pointer as the last point, the radius that fits at the last
## PI, and one short sentence for each PI whose curve does not fit; those PIs are marked. Every number is the backend's
## (`design.fit_points`), asked for the newest pointer with one request in flight; the client computes none (ADR 0001).
##
## The first drawing of a project with no place also says so here, once.

const CARD := "res://addons/coypu_alignment/readout_card.tscn"

var _draw: DrawDesignTool
var _request := Callable()
var _view: SubViewport
var _card: ReadoutCard
var _wanted := {}
var _asked := {}
var _busy := false
var _warned_project := ""
var _warning := false


func _init() -> void:
	name = "DrawReadout"


## `view` holds the card; `request` is `(method, params) -> IpcEnvelope` (a coroutine).
func setup(draw: DrawDesignTool, view: SubViewport, request: Callable) -> void:
	_draw = draw
	_view = view
	_request = request
	_card = (load(CARD) as PackedScene).instantiate() as ReadoutCard
	_card.name = "DrawReadoutCard"
	view.add_child(_card)
	draw.pointer_moved.connect(_on_pointer_moved)
	draw.points_changed.connect(func(_count: int) -> void: _on_points_changed())
	draw.refused.connect(func(_sentence: String) -> void: _asked = {})
	draw.created.connect(func(_id: String) -> void: _hide())
	draw.cancelled.connect(_hide)


func card() -> ReadoutCard:
	return _card


## A drawing begins: the card says what to click, and that the project has no place when it has none and this is its first drawing.
func begin() -> void:
	_wanted = {}
	_asked = {}
	_warning = not Origin.has_base_point() and _warned_project != Session.project_id()
	if _warning:
		_warned_project = Session.project_id()
	_show({})
	_card.follow(Vector2(_view.size) * 0.5, Vector2(_view.size))


static func no_place_text() -> String:
	return TranslationServer.translate("This project has no place, so the design lies at E 0, N 0, not on the map. To give one, make a new project with a place.")


## The lines of a `design.fit_points` reply: the length, and the radius at the last PI beside the largest that fits there.
static func lines_of(reply: Dictionary) -> PackedStringArray:
	var lines := PackedStringArray([TranslationServer.translate("Length %s") % Fmt.length_m(float(reply.get("length_m", 0.0)), 0)])
	var pis: Array = reply.get("pis", [])
	if not pis.is_empty():
		var last: Dictionary = pis[-1]
		var radius := Fmt.length_m(float(last.get("radius_m", 0.0)), 0)
		if last.get("fits_m") != null:
			lines.append(TranslationServer.translate("PI %s: R %s, up to %s fits") % [
				Fmt.count(int(last["index"])), radius, Fmt.length_m(float(last["fits_m"]), 0)])
		else:
			lines.append(TranslationServer.translate("PI %s: R %s") % [Fmt.count(int(last["index"])), radius])
	return lines


## One sentence for each PI that does not fit.
static func problems_of(reply: Dictionary) -> PackedStringArray:
	var found := PackedStringArray()
	for pi: Dictionary in reply.get("pis", []):
		if bool(pi.get("ok", true)):
			continue
		if pi.get("fits_m") != null:
			found.append(TranslationServer.translate("PI %s: R %s does not fit") % [Fmt.count(int(pi["index"])), Fmt.length_m(float(pi["radius_m"]), 0)])
		else:
			found.append(TranslationServer.translate("PI %s: no curve fits here") % Fmt.count(int(pi["index"])))
	return found


func _on_pointer_moved(screen: Vector2) -> void:
	_card.follow(screen, Vector2(_view.size))
	var plan: Variant = _draw.plan_at(screen)
	if plan == null or _draw.point_count() == 0:
		return
	var params := _draw.request_params()
	params.erase("name")
	(params["points"] as Array).append([(plan as PackedFloat64Array)[0], (plan as PackedFloat64Array)[1]])
	_wanted = params
	_pump()


func _on_points_changed() -> void:
	_wanted = {}
	if _draw.point_count() == 0:
		_show({})


func _pump() -> void:
	if _busy or _wanted.is_empty() or _wanted == _asked:
		return
	_busy = true
	_asked = _wanted
	var placed := _draw.point_count()
	var envelope: IpcEnvelope = await _request.call("design.fit_points", _asked)
	_busy = false
	if not is_instance_valid(_draw) or not _draw.is_active():
		return
	if envelope != null and envelope.type == "res" and placed == _draw.point_count():
		_show(envelope.result)
	_pump()


func _show(reply: Dictionary) -> void:
	var lines := lines_of(reply) if not reply.is_empty() else PackedStringArray([tr("Click the start point.")])
	_card.show_lines(_draw.design_name(), lines, false)
	var problems := problems_of(reply)
	var bad: Array[int] = []
	for pi: Dictionary in reply.get("pis", []):
		if not bool(pi.get("ok", true)):
			bad.append(int(pi["index"]))
	_draw.set_bad(bad)
	if not problems.is_empty():
		_card.show_issues(problems, true)
	elif _warning:
		_card.show_issues(PackedStringArray([no_place_text()]), false)
	_card.reset_size()


func _hide() -> void:
	_wanted = {}
	_asked = {}
	_card.hide_card()
