class_name PlanViewMode
extends CameraRig
## The plan view (T-175): an orthographic camera looking straight down, north up by default, its rotation locked to steps of 90°.
## The middle button, or Space with the left button, pans; the wheel zooms about the pointer. It is a [CameraRig] the [CameraManager]
## holds as [constant CameraManager.Mode.PLAN], so the terrain, the imagery and the context render as in 3D, and T-174's handles pick
## through its camera unchanged.
##
## Its arithmetic is the camera's own: a pixel of the view is [method metres_per_pixel] metres of the ground, the same across the whole
## view, so a pan moves the centre by the pointer's motion times that, and a zoom keeps the ground point under the pointer still.

const MIN_SIZE_M := 20.0
const MAX_SIZE_M := 30000.0
const DEFAULT_SIZE_M := 1500.0
const ZOOM_STEP_FACTOR := 0.9
## The camera stands this far above the ground it looks at, at least: above any terrain of the view, inside the far plane.
const MIN_ALTITUDE_M := 400.0
const MAX_ALTITUDE_M := 15000.0
const FALLBACK_VIEW_PX := Vector2(1600.0, 900.0)

## The ground point at the view's centre, base-relative in float64 (T-233, Part B, contract 4). The camera is drawn at its render position.
var _centre64 := PackedFloat64Array([0.0, 0.0, 0.0])
var _size := DEFAULT_SIZE_M
var _quarter := 0
var _panning := false
var _table: AlignmentTable
# The view and the free rectangle's offset the centre was framed for (T-207 A): when either changes, the centre moves so the
# ground point the framing put at the free rectangle's centre stays there, at the same height of view.
var _framed_view := Vector2.ZERO
var _framed_offset := Vector2.ZERO


func _init() -> void:
	super()
	_camera.projection = Camera3D.PROJECTION_ORTHOGONAL
	_camera.size = _size
	_camera.keep_aspect = Camera3D.KEEP_HEIGHT


func bind_corridor(_corridor: TrackCorridor, table: AlignmentTable) -> void:
	_table = table
	if table != null and table.row_count() > 0:
		focus_station(table.station_start())


func update_table(table: AlignmentTable) -> void:
	_table = table


func focus_station(s: float) -> void:
	if _table == null or _table.row_count() == 0:
		return
	_centre64 = _framed(_table.position64_at(s))


## The camera manager hands over the focus of the mode it leaves (T-175: plan and 3D keep the same place), base-relative and float64.
func take_focus(point: PackedFloat64Array) -> void:
	_centre64 = point.duplicate()


## The ground point at the view's centre, base-relative in float64.
func focus_point64() -> PackedFloat64Array:
	return _centre64.duplicate()


## The ground point at the view's centre, in render space.
func centre() -> Vector3:
	return Origin.local_of(_centre64)


## The ground point at the view's centre, base-relative in float64.
func centre64() -> PackedFloat64Array:
	return _centre64.duplicate()


func set_centre(point: PackedFloat64Array) -> void:
	_centre64 = point.duplicate()


## The height of the view in metres of ground: the orthographic camera's size.
func view_size() -> float:
	return _size


func set_view_size(metres: float) -> void:
	_size = clampf(metres, MIN_SIZE_M, MAX_SIZE_M)


## Frames `point` at `size_m` metres of height, as a fly-to frames its target in the 3D view (T-199 item 2): the view's centre moves so that
## `point` lands in the centre of the view's free rectangle, which the floating panels leave ([ViewClearance.framing_offset_px]), so a plan
## centring is not hidden behind a card.
func frame_point(point: PackedFloat64Array, size_m: float) -> void:
	set_view_size(size_m)
	_centre64 = _framed(point)


## The view centre that puts `point` in the centre of the free rectangle (T-199 item 2): the focus of a station and a fly-to both use it,
## so the plan's own centring never hides the point under a card.
func _framed(point: PackedFloat64Array) -> PackedFloat64Array:
	var offset_px := ViewClearance.framing_offset_px(self)
	_framed_view = _view_px()
	_framed_offset = offset_px
	return Origin.offset64(point, -_clearance_m(_framed_view, offset_px))


## The ground offset from the view's centre to the centre of the free rectangle, at the current height of view, for a view of `view`
## pixels and a free rectangle `offset_px` from the view's centre (T-207 A).
func _clearance_m(view: Vector2, offset_px: Vector2) -> Vector3:
	var mpp := _size / view.y
	return screen_right() * offset_px.x * mpp - screen_up() * offset_px.y * mpp


## Moves the centre when a layout change (a dock, a floating panel, the window) moves the free rectangle, so the plan keeps the
## station it is framed on at the same height of view (T-207 A). Nothing moves before a focus was framed.
func _reframe_on_layout_change() -> void:
	if _framed_view.y <= 0.0:
		return
	var view := _view_px()
	var offset_px := ViewClearance.framing_offset_px(self)
	if view != _framed_view or offset_px != _framed_offset:
		_centre64 = Origin.offset64(_centre64, _clearance_m(_framed_view, _framed_offset) - _clearance_m(view, offset_px))
		_framed_view = view
		_framed_offset = offset_px


## How many quarter turns the view is rotated clockwise from north up: 0 to 3.
func quarter() -> int:
	return _quarter


## Rotates the view by `steps` quarter turns (positive clockwise: east comes to the top after one).
func rotate_quarter(steps: int) -> void:
	_quarter = posmod(_quarter + steps, 4)


func set_north_up() -> void:
	_quarter = 0


## The direction on the ground that points up the view: north (−Z) at quarter 0, then east, south and west.
func screen_up() -> Vector3:
	var directions := [Vector3(0.0, 0.0, -1.0), Vector3(1.0, 0.0, 0.0), Vector3(0.0, 0.0, 1.0), Vector3(-1.0, 0.0, 0.0)]
	return directions[_quarter]


## The direction on the ground that points right across the view.
func screen_right() -> Vector3:
	var up := screen_up()
	return Vector3(-up.z, 0.0, up.x)


## Metres of ground per pixel of the view: the size over the view's height.
func metres_per_pixel() -> float:
	return _size / _view_px().y


func _view_px() -> Vector2:
	if _camera.is_inside_tree():
		var viewport := _camera.get_viewport()
		if viewport != null:
			var rect := viewport.get_visible_rect().size
			if rect.y > 0.0:
				return rect
	return FALLBACK_VIEW_PX


func update(_delta: float) -> void:
	_reframe_on_layout_change()
	var altitude := clampf(_size, MIN_ALTITUDE_M, MAX_ALTITUDE_M)
	var up := screen_up()
	var right := screen_right()
	var back := Vector3.UP
	var origin := Origin.local_of(Origin.offset64(_centre64, Vector3(0.0, altitude, 0.0)))
	_camera.size = _size
	if _camera.is_inside_tree():
		_camera.global_transform = Transform3D(Basis(right, up, back), origin)
	else:
		_camera.transform = Transform3D(Basis(right, up, back), origin)


func activated() -> void:
	_panning = false


## The middle button, or the left button while Space is held, pans; the wheel zooms about the pointer. The left button alone is left
## to the handles and the selection: the plan view does not rotate freely.
func handle_input(event: InputEvent) -> void:
	if event is InputEventMouseButton:
		var button := event as InputEventMouseButton
		if button.button_index == MOUSE_BUTTON_MIDDLE or (button.button_index == MOUSE_BUTTON_LEFT and (_panning or Input.is_key_pressed(KEY_SPACE))):
			_panning = button.pressed
		elif button.pressed and button.button_index == MOUSE_BUTTON_WHEEL_UP:
			zoom_about(button.position, ZOOM_STEP_FACTOR)
		elif button.pressed and button.button_index == MOUSE_BUTTON_WHEEL_DOWN:
			zoom_about(button.position, 1.0 / ZOOM_STEP_FACTOR)
	elif event is InputEventMouseMotion and _panning:
		pan_by((event as InputEventMouseMotion).relative)


## Moves the view with the pointer's motion of `pixels`: the ground under the pointer follows it.
func pan_by(pixels: Vector2) -> void:
	var mpp := metres_per_pixel()
	_centre64 = Origin.offset64(_centre64, -screen_right() * pixels.x * mpp + screen_up() * pixels.y * mpp)


## Zooms by `factor` (below 1 zooms in) about the view pixel `at`: the ground point under it stays under it.
func zoom_about(at: Vector2, factor: float) -> void:
	var before := _size
	var offset := ground_offset(at)
	set_view_size(_size * factor)
	var applied := _size / before
	_centre64 = Origin.offset64(_centre64, offset * (1.0 - applied))


## The ground offset from the view's centre of the view pixel `at`, at the current size.
func ground_offset(at: Vector2) -> Vector3:
	var view := _view_px()
	var mpp := metres_per_pixel()
	var d := at - view * 0.5
	return screen_right() * d.x * mpp - screen_up() * d.y * mpp


func is_panning() -> bool:
	return _panning
