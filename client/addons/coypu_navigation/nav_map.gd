class_name NavMap
extends Control
## The map (T-328): the tracks and roads, the stops, the structures, the trains and the user with their direction of view, over the project's
## imagery, with north and a scale. The desktop's card and the panel in VR use this one control; [member font_px] sizes all of it.
##
## It is drawn flat, so it costs no second picture of the scene. The ground (the imagery and the lines) is drawn once around where the map
## stands and then only moved and turned; it is drawn again when the zoom or the project changes, or the map has gone far. The marks over it are
## drawn when something on them has moved.
##
## Its owner calls [method show_place] while the map is seen. It stands around the place until it is dragged, and again after [method follow].

## A click or a point on the map: the place in the plan's axes (east, south; metres from the base point), and how far a finger's width is there.
signal place_chosen(at: Vector2, reach_m: float)
## The user zoomed: the metres across the map's shorter side.
signal zoomed(width_m: float)
## The map was dragged away from the user, or follows them again.
signal follow_changed(on: bool)

const WIDTH_MIN_M := 100.0
const WIDTH_MAX_M := 400000.0
const WIDTH_DEFAULT_M := 1500.0
const ZOOM_STEP := 1.5
const FONT_PX := 12.0
const REACH_PX := 12.0
const KEY_STEP := 0.2  # of the shorter side
const USER := Color(0.16, 0.47, 0.96)
const TRAIN := Color(1.0, 0.52, 0.08)
const STRUCTURES := {"bridge": Color(0.0, 0.62, 0.62), "tunnel": Color(0.45, 0.36, 0.75), "culvert": Color(0.25, 0.55, 0.85),
	"wall": Color(0.6, 0.45, 0.35)}
const SCALE_STEPS: Array[float] = [1.0, 2.0, 5.0]
## The map's colours in a light style and in a dark one.
static var LIGHT := painted(CoypuLook.light)
static var DARK := painted(CoypuLook.dark)

## The size of the map's texts; every mark is in proportion to it.
var font_px := FONT_PX:
	set(value):
		font_px = value
		_redraw()
## Whether the map turns with the view, so that ahead is up, or keeps north up.
var turning := false
var dark := false:
	set(value):
		if dark != value:
			dark = value
			_redraw()
## The colours of the theme the map lies in ([method painted]); empty for [constant LIGHT] or [constant DARK].
var paint_of_theme := {}:
	set(value):
		paint_of_theme = value
		_redraw()
## The buttons that lie on the map, if any, with the map's own top left corner as their parent's: no name is written under them.
var buttons: Control
## A press that moves less than this, in pixels, is a click.
var drag_px := 6.0
## Whether a tooltip names what is under the pointer. Off in VR, where a tooltip is a window nobody sees.
var tips := true
## The small map (T-348): the lines, the trains and the user alone.
var plain := false
## The scale at the top left, without a plate where no imagery lies under it, and the arrow to the north only while the map turns, at the bottom left (T-348).
var bar_on_top := false

var _model: NavModel
var _imagery: MapImagery
var _ground := Control.new()
var _marks := Control.new()
var _width_m := WIDTH_DEFAULT_M
var _place := NavPlace.new()
## The middle of the map in the plan's axes, float64: `[x, z]`.
var _centre := PackedFloat64Array([0.0, 0.0])
var _follows := true
var _angle := 0.0
var _anchor := Vector2.ZERO  # what the ground was drawn around
var _drawn_mpp := 0.0
var _tiles: Array[Vector3i] = []
var _credit := ""
var _trains: Array[Dictionary] = []
var _shown_key := []
var _pressed_at := Vector2.INF
var _dragged := false
var _stop_rects := {}  # the stop's index -> its label's rectangle
var _ground_draws := 0


func _init() -> void:
	name = "NavMap"
	clip_contents = true
	mouse_filter = Control.MOUSE_FILTER_STOP
	tooltip_auto_translate_mode = Node.AUTO_TRANSLATE_MODE_DISABLED  # the names are the project's
	custom_minimum_size = Vector2(120, 100)
	for layer: Control in [_ground, _marks]:
		layer.mouse_filter = Control.MOUSE_FILTER_IGNORE
		add_child(layer)
	_ground.name = "Ground"
	_marks.name = "Marks"
	_marks.set_anchors_preset(Control.PRESET_FULL_RECT)
	_ground.draw.connect(_draw_ground)
	_marks.draw.connect(_draw_marks)
	resized.connect(_redraw)
	for turned: Signal in [focus_entered, focus_exited]:
		turned.connect(_marks.queue_redraw)


func setup(model: NavModel, imagery: MapImagery) -> void:
	_model = model
	_imagery = imagery
	model.changed.connect(_redraw)
	if imagery != null:
		imagery.changed.connect(_redraw)


## Takes the choices that every map of `navigation` shares.
func take_choices(navigation: Navigation) -> void:
	turning = navigation.is_turning()
	set_width_m(navigation.width_m())


func width_m() -> float:
	return _width_m


func set_width_m(metres: float) -> void:
	_width_m = clampf(metres, WIDTH_MIN_M, WIDTH_MAX_M)


## Zooms by `steps` of [constant ZOOM_STEP] (positive: closer), about the pixel `about` while the map is dragged away, else about the middle.
func zoom(steps: float, about := Vector2.INF) -> void:
	var fixed := plan_of(about) if not _follows and about != Vector2.INF else Vector2.INF
	set_width_m(_width_m / pow(ZOOM_STEP, steps))
	if fixed != Vector2.INF:
		var moved := fixed - plan_of(about)
		_centre = PackedFloat64Array([_centre[0] + moved.x, _centre[1] + moved.y])
	zoomed.emit(_width_m)
	_update()


func follows() -> bool:
	return _follows


## Puts the user back in the middle after a drag.
func follow() -> void:
	if not _follows:
		_follows = true
		follow_changed.emit(true)
		show_place(_place)


## Shows the map for the user's place `place`.
func show_place(place: NavPlace) -> void:
	_place = place
	if _follows:
		_centre = PackedFloat64Array([place.about[0], place.about[2]])
	_angle = place.yaw if turning else 0.0
	_trains = _trains_now()
	_update()


func metres_per_px() -> float:
	return _width_m / maxf(minf(size.x, size.y), 1.0)


## The pixel of the plan's place `at`, and back.
func px_of(at: Vector2) -> Vector2:
	return size * 0.5 + Vector2(at.x - _centre[0], at.y - _centre[1]).rotated(_angle) / metres_per_px()


func plan_of(px: Vector2) -> Vector2:
	var off := ((px - size * 0.5) * metres_per_px()).rotated(-_angle)
	return Vector2(_centre[0] + off.x, _centre[1] + off.y)


## Whose imagery is shown, for the line under the map; empty without imagery. It is made as the ground is drawn, so reading it costs nothing.
func attribution() -> String:
	return _credit


## How often the ground was drawn: the tests count it.
func ground_draws() -> int:
	return _ground_draws


## The pixel the user is drawn at: their place, or the map's edge towards it.
func user_px() -> Vector2:
	return _held_inside(px_of(Vector2(_place.eye[0], _place.eye[2])))


# --- what is drawn when --------------------------------------------------------------------------------------------------------------

func _half_m() -> float:
	return size.length() * 0.5 * metres_per_px()


func _redraw() -> void:
	_drawn_mpp = 0.0
	_shown_key = []
	_update()


func _update() -> void:
	if size.x < 1.0 or size.y < 1.0 or not is_inside_tree():
		return
	var mpp := metres_per_px()
	var centre := Vector2(_centre[0], _centre[1])
	if mpp != _drawn_mpp or centre.distance_to(_anchor) > _half_m() * 0.6:
		_drawn_mpp = mpp
		_anchor = centre
		_ground.queue_redraw()
	_ground.position = size * 0.5 + (_anchor - centre).rotated(_angle) / mpp
	_ground.rotation = _angle
	var key := [mpp, centre, _angle, _place.yaw, _place.eye, _trains.hash()]
	if key != _shown_key:
		_shown_key = key
		_marks.queue_redraw()


func _trains_now() -> Array[Dictionary]:
	var out: Array[Dictionary] = []
	var driven := _model.playback() if _model != null else null
	if driven == null:
		return out
	var t := driven.time()
	for train in driven.trains():
		if train.table == null or not train.run.is_under_way(t):
			continue
		var station := train.run.station_at(t)
		var way := train.run.direction()
		var rear := train.table.position64_at(station - way * float(train.trainset.get("length_m", 20.0)))
		var front := train.table.position64_at(station)
		var behind := train.table.position64_at(station - way)
		var heading := Vector2(front[0] - behind[0], front[2] - behind[2])
		if heading.is_zero_approx():  # at the very start of the track there is nothing behind
			var ahead := train.table.position64_at(station + way)
			heading = Vector2(ahead[0] - front[0], ahead[2] - front[2])
		out.append({"front": Vector2(front[0], front[2]), "rear": Vector2(rear[0], rear[2]), "heading": heading.normalized(),
			"followed": train.run == driven.run_table()})
	return out


# --- the ground ----------------------------------------------------------------------------------------------------------------------

## The map's colours, each read with `of`, a `func(name: StringName, alpha: float) -> Color` such as [method CoypuLook.light].
static func painted(of: Callable) -> Dictionary:
	return {"ground": of.call(&"sunken", 1.0), "grid": of.call(&"grid_minor", 1.0), "casing": of.call(&"surface", 1.0),
		"line": of.call(&"ink", 1.0), "other": of.call(&"ink_soft", 1.0), "road": of.call(&"line_strong", 0.6), "ink": of.call(&"ink", 1.0),
		"halo": of.call(&"surface", 0.9), "plate": of.call(&"surface", 0.9)}


## The map's colours now: its keys are those of [constant LIGHT].
func colours() -> Dictionary:
	if not paint_of_theme.is_empty():
		return paint_of_theme
	return DARK if dark else LIGHT


func _k() -> float:
	return font_px / FONT_PX


func _draw_ground() -> void:
	_ground_draws += 1
	var paint := colours()
	var mpp := _drawn_mpp
	var half := _half_m()
	var reach := half * 1.7
	_ground.draw_rect(Rect2(-Vector2.ONE * reach / mpp, Vector2.ONE * 2.0 * reach / mpp), paint["ground"])
	var shown := _draw_imagery(half, mpp)
	_credit = _imagery.attribution(_tiles) if _imagery != null else ""
	if not shown:
		_draw_grid(reach, mpp, paint["grid"])
	if _model == null:
		return
	var window := Rect2(_anchor - Vector2.ONE * reach, Vector2.ONE * 2.0 * reach)
	var to_px := Transform2D(0.0, Vector2.ONE / mpp, 0.0, -_anchor / mpp)
	var k := _k()
	var driven := _model.playback()
	var followed := driven.alignment_id() if driven != null else ""
	if followed.is_empty():
		for track in _model.tracks:
			if not track.road:
				followed = track.id
				break
	for road in _model.tracks:
		if road.road:
			_draw_line(road.parts(window, mpp), to_px, 6.0 * k, paint["halo"])
			_draw_line(road.parts(window, mpp), to_px, 4.0 * k, paint["road"])
	for structure in _model.structures:
		var line: PackedVector2Array = to_px * (structure["line"] as PackedVector2Array)
		if line.size() >= 2:
			_ground.draw_polyline(line, STRUCTURES.get(structure["kind"], STRUCTURES["wall"]), 11.0 * k, true)
	for followed_now: bool in [false, true]:
		for track in _model.tracks:
			if track.road or (track.id == followed) != followed_now:
				continue
			var parts := track.parts(window, mpp)
			_draw_line(parts, to_px, (6.0 if followed_now else 4.5) * k, paint["casing"])
			_draw_line(parts, to_px, (3.0 if followed_now else 2.0) * k, paint["line"] if followed_now else paint["other"])


func _draw_line(parts: Array[PackedVector2Array], to_px: Transform2D, width_px: float, colour: Color) -> void:
	for part in parts:
		if part.size() >= 2:
			_ground.draw_polyline(to_px * part, colour, width_px, true)


func _draw_imagery(half: float, mpp: float) -> bool:
	_tiles = []
	if _imagery == null:
		return false
	_tiles = _imagery.tiles_about(_anchor, half * 1.6, mpp)
	_imagery.want(_tiles)
	var any := false
	for key in _tiles:
		var texture := _imagery.texture(key)
		if texture != null:
			var rect := MapImagery.rect_of(key)
			_ground.draw_texture_rect(texture, Rect2((rect.position - _anchor) / mpp, rect.size / mpp), false)
			any = true
	return any


## A light grid of round metres, so that a map without imagery shows that it moves.
func _draw_grid(reach: float, mpp: float, colour: Color) -> void:
	var step := round_length(60.0 * _k() * mpp)
	for axis in 2:
		for index in range(ceili((_anchor[axis] - reach) / step), floori((_anchor[axis] + reach) / step) + 1):
			var at := (index * step - _anchor[axis]) / mpp
			var end := reach / mpp
			_ground.draw_line(Vector2(at, -end) if axis == 0 else Vector2(-end, at), Vector2(at, end) if axis == 0 else Vector2(end, at), colour, 1.0)


## The largest of 1, 2 and 5 times a power of ten that is not more than `metres`.
static func round_length(metres: float) -> float:
	var power := pow(10.0, floorf(log(maxf(metres, 1e-3)) / log(10.0)))
	var best := power
	for step in SCALE_STEPS:
		if step * power <= metres * 1.0001:
			best = step * power
	return best


# --- the marks ----------------------------------------------------------------------------------------------------------------------

func _draw_marks() -> void:
	if _model == null:
		return
	if plain:
		for train in _trains:
			_draw_train(train)
		_draw_user()
		return
	var taken: Array[Rect2] = [_bar_rect()]
	if _shows_north():
		taken.append(_north_rect())
	if buttons != null:
		taken.append(buttons.get_rect())
	for train in _trains:
		_draw_train(train)
	_draw_stops(taken)
	_draw_user()
	if _shows_north():
		_draw_north()
	_draw_bar()
	if has_focus():
		_marks.draw_rect(Rect2(Vector2.ZERO, size).grow(-1.5), USER, false, 3.0)


func _draw_stops(taken: Array[Rect2]) -> void:
	var paint := colours()
	var k := _k()
	var whole := Rect2(Vector2.ZERO, size)
	_stop_rects = {}
	for index in _model.stops.size():
		var stop := _model.stops[index]
		var at := px_of(stop["at"])
		if not whole.grow(6.0 * k).has_point(at):
			continue
		_marks.draw_circle(at, 5.0 * k, paint["line"], true, -1.0, true)
		_marks.draw_circle(at, 3.2 * k, paint["casing"], true, -1.0, true)
		var text: String = stop["name"]
		if text.is_empty():
			continue
		var font := get_theme_default_font()
		var pixels := int(font_px)
		var wide := font.get_string_size(text, HORIZONTAL_ALIGNMENT_LEFT, -1, pixels)
		for side: Vector2 in [Vector2(9.0 * k, -wide.y * 0.5), Vector2(-9.0 * k - wide.x, -wide.y * 0.5), Vector2(-wide.x * 0.5, 7.0 * k),
				Vector2(-wide.x * 0.5, -7.0 * k - wide.y)]:
			var rect := Rect2(at + side, wide)
			if not whole.encloses(rect) or not ViewClearance.rect_clear(rect.grow(2.0), taken):
				continue
			taken.append(rect)
			_stop_rects[index] = rect
			_text(rect.position + Vector2(0.0, font.get_ascent(pixels)), text, paint["ink"])
			break


func _text(baseline: Vector2, text: String, colour: Color) -> void:
	var font := get_theme_default_font()
	_marks.draw_string_outline(font, baseline, text, HORIZONTAL_ALIGNMENT_LEFT, -1, int(font_px), int(4.0 * _k()), colours()["halo"])
	_marks.draw_string(font, baseline, text, HORIZONTAL_ALIGNMENT_LEFT, -1, int(font_px), colour)


## A train as long as it is, and at least as long as can be seen, with its front pointed.
func _draw_train(train: Dictionary) -> void:
	var k := _k()
	var front := px_of(train["front"])
	var ahead := (train["heading"] as Vector2).rotated(_angle)
	var rear := px_of(train["rear"])
	var least := (15.0 if train["followed"] else 10.0) * k
	if front.distance_to(rear) < least:
		rear = front - ahead * least
	var half := (5.0 if train["followed"] else 3.5) * k
	var back := (front - rear).normalized() if front != rear else ahead
	var side := ahead.orthogonal() * half
	var back_side := back.orthogonal() * half
	var shoulder := front - ahead * half * 1.4
	var shape := PackedVector2Array([front, shoulder + side, rear + back_side, rear - back_side, shoulder - side])
	_marks.draw_colored_polygon(shape, TRAIN if train["followed"] else TRAIN.darkened(0.25))
	shape.append(front)
	_marks.draw_polyline(shape, Color.WHITE, 1.6 * k, true)


## The user: a dot with the field of view before it, or at the edge of the map an arrow towards them.
func _draw_user() -> void:
	var k := _k()
	var at := px_of(Vector2(_place.eye[0], _place.eye[2]))
	var shown := user_px()
	var way := NavPlace.direction_of(_place.yaw).rotated(_angle)
	if shown != at:
		var out := (at - shown).normalized()
		var side := out.orthogonal() * 6.0 * k
		var arrow := PackedVector2Array([shown + out * 5.0 * k, shown - out * 6.0 * k + side, shown - out * 6.0 * k - side])
		_marks.draw_colored_polygon(arrow, USER)
		arrow.append(arrow[0])
		_marks.draw_polyline(arrow, Color.WHITE, 1.6 * k, true)
		return
	var length := 40.0 * k
	var cone := PackedVector2Array([shown])
	var fade := PackedColorArray([Color(USER, 0.8)])
	for step in 9:
		cone.append(shown + way.rotated(deg_to_rad(-32.0 + 8.0 * step)) * length)
		fade.append(Color(USER, 0.0))
	_marks.draw_polygon(cone, fade)
	var tip := PackedVector2Array([shown + way * 16.0 * k, shown + way.rotated(0.9) * 7.0 * k, shown + way.rotated(-0.9) * 7.0 * k])
	_marks.draw_colored_polygon(tip, Color.WHITE)
	_marks.draw_circle(shown, 7.0 * k, Color.WHITE, true, -1.0, true)
	_marks.draw_circle(shown, 5.2 * k, USER, true, -1.0, true)
	for index in tip.size():
		tip[index] = shown + (tip[index] - shown) * 0.8
	_marks.draw_colored_polygon(tip, USER)


func _held_inside(at: Vector2) -> Vector2:
	var inner := Rect2(Vector2.ZERO, size).grow(-12.0 * _k())
	if inner.has_point(at) or not inner.has_area():
		return at
	var middle := size * 0.5
	var out := at - middle
	var share := minf(inner.size.x * 0.5 / maxf(absf(out.x), 1e-6), inner.size.y * 0.5 / maxf(absf(out.y), 1e-6))
	return middle + out * share


func _shows_north() -> bool:
	return turning or not bar_on_top


func _north_rect() -> Rect2:
	if bar_on_top:
		return Rect2(Vector2(6.0, size.y / _k() - 36.0) * _k(), Vector2.ONE * 30.0 * _k())
	return Rect2(Vector2.ONE * 6.0 * _k(), Vector2.ONE * 30.0 * _k())


func _draw_north() -> void:
	var k := _k()
	var rect := _north_rect()
	var centre := rect.get_center()
	var paint := colours()
	_marks.draw_circle(centre, rect.size.x * 0.5, paint["plate"], true, -1.0, true)
	var up := Vector2.UP.rotated(_angle)
	var side := up.orthogonal() * 4.0 * k
	_marks.draw_colored_polygon(PackedVector2Array([centre + up * 13.0 * k, centre + up * 4.0 * k + side, centre + up * 4.0 * k - side]), Color(0.86, 0.16, 0.14))
	var font := get_theme_default_font()
	var pixels := int(font_px)
	var letter := TranslationServer.translate("N", "north on the map")
	var wide := font.get_string_size(letter, HORIZONTAL_ALIGNMENT_LEFT, -1, pixels)
	var at := centre - up * 4.0 * k
	_marks.draw_string(font, at + Vector2(-wide.x * 0.5, font.get_ascent(pixels) - wide.y * 0.5), letter, HORIZONTAL_ALIGNMENT_LEFT, -1, pixels, paint["ink"])


## The scale's bar: its metres and its text.
func scale_bar() -> Dictionary:
	var metres := round_length(80.0 * _k() * metres_per_px())
	return {"metres": metres, "text": "%s m" % Fmt.number(metres, 0) if metres < 1000.0 else "%s km" % Fmt.number(metres / 1000.0, 0)}


func _bar_rect() -> Rect2:
	var k := _k()
	var font := get_theme_default_font()
	var text := font.get_string_size(scale_bar()["text"], HORIZONTAL_ALIGNMENT_LEFT, -1, int(font_px))
	var wide := maxf(float(scale_bar()["metres"]) / metres_per_px(), text.x) + 12.0 * k
	return Rect2(6.0 * k, 5.0 * k if bar_on_top else size.y - text.y - 13.0 * k, wide, text.y + 8.0 * k)


func _draw_bar() -> void:
	var k := _k()
	var rect := _bar_rect()
	var paint := colours()
	if not bar_on_top or not _tiles.is_empty():
		var plate := StyleBoxFlat.new()
		plate.bg_color = paint["plate"]
		plate.set_corner_radius_all(int(4.0 * k))
		_marks.draw_style_box(plate, rect)
	var font := get_theme_default_font()
	var left := rect.position + Vector2(6.0 * k, 1.0 * k)
	_marks.draw_string(font, left + Vector2(0.0, font.get_ascent(int(font_px))), scale_bar()["text"], HORIZONTAL_ALIGNMENT_LEFT, -1, int(font_px), paint["ink"])
	var y := rect.end.y - 3.0 * k
	var bar := float(scale_bar()["metres"]) / metres_per_px()
	_marks.draw_polyline(PackedVector2Array([Vector2(left.x, y - 4.0 * k), Vector2(left.x, y), Vector2(left.x + bar, y), Vector2(left.x + bar, y - 4.0 * k)]),
			paint["ink"], 1.6 * k)


# --- the pointer --------------------------------------------------------------------------------------------------------------------

func _gui_input(event: InputEvent) -> void:
	if event is InputEventMouseButton:
		_on_button(event)
	elif event is InputEventKey:
		if event.pressed and event.get_modifiers_mask() & ~KEY_MASK_KPAD & ~KEY_MASK_SHIFT == 0 and _on_key(event.keycode):
			accept_event()
	elif event is InputEventMouseMotion and _pressed_at != Vector2.INF:
		var moved: Vector2 = event.position - _pressed_at
		if not _dragged and moved.length() < drag_px:
			return
		if not _dragged:
			_dragged = true
			_leave()
		_pressed_at = event.position
		_move_by(moved)
		accept_event()


func _leave() -> void:
	if _follows:
		_follows = false
		follow_changed.emit(false)


## Moves what the map shows by `px`.
func _move_by(px: Vector2) -> void:
	var off := (px * metres_per_px()).rotated(-_angle)
	_centre = PackedFloat64Array([_centre[0] - off.x, _centre[1] - off.y])
	_update()


## With the keyboard on the map: the arrows look around, plus and minus zoom, Home goes back to the user, and Enter moves the view to the middle.
func _on_key(key: Key) -> bool:
	match key:
		KEY_LEFT, KEY_RIGHT, KEY_UP, KEY_DOWN:
			_leave()
			_move_by({KEY_LEFT: Vector2.RIGHT, KEY_RIGHT: Vector2.LEFT, KEY_UP: Vector2.DOWN, KEY_DOWN: Vector2.UP}[key] * minf(size.x, size.y) * KEY_STEP)
		KEY_PLUS, KEY_EQUAL, KEY_KP_ADD:
			zoom(1.0)
		KEY_MINUS, KEY_KP_SUBTRACT:
			zoom(-1.0)
		KEY_HOME:
			follow()
		KEY_ENTER, KEY_KP_ENTER:
			if _follows:
				return false
			place_chosen.emit(plan_of(size * 0.5), REACH_PX * _k() * metres_per_px())
		_:
			return false
	return true


func _on_button(event: InputEventMouseButton) -> void:
	match event.button_index:
		MOUSE_BUTTON_WHEEL_UP, MOUSE_BUTTON_WHEEL_DOWN:
			if event.pressed:
				zoom(0.5 if event.button_index == MOUSE_BUTTON_WHEEL_UP else -0.5, event.position)
			accept_event()
		MOUSE_BUTTON_LEFT, MOUSE_BUTTON_MIDDLE:
			if event.pressed:
				_pressed_at = event.position
				_dragged = false
			else:
				var chosen := not _dragged and _pressed_at != Vector2.INF and event.button_index == MOUSE_BUTTON_LEFT
				_pressed_at = Vector2.INF
				if chosen and Rect2(Vector2.ZERO, size).has_point(event.position):
					place_chosen.emit(plan_of(event.position), REACH_PX * _k() * metres_per_px())
			accept_event()


func _get_tooltip(at: Vector2) -> String:
	if not tips or _model == null:
		return ""
	var reach := REACH_PX * _k()
	for index in _model.stops.size():
		var stop := _model.stops[index]
		if px_of(stop["at"]).distance_to(at) <= reach or (_stop_rects.get(index, Rect2()) as Rect2).has_point(at):
			return "%s, %s" % [stop["name"], Fmt.station(stop["station_m"])]
	var plan := plan_of(at)
	for structure in _model.structures:
		var line: PackedVector2Array = structure["line"]
		for point in line:
			if point.distance_to(plan) <= reach * metres_per_px() and not String(structure["name"]).is_empty():
				return structure["name"]
	var found := _model.nearest(plan.x, plan.y, "", reach * metres_per_px())
	if found.is_empty():
		return ""
	return "%s, %s" % [(found["track"] as NavTrack).name, Fmt.station(found["station"])]
