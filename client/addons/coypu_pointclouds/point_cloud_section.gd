class_name PointCloudSection
extends Control
## The scan in the cross-section view (T-314): the points within a distance of the section, drawn over the design, so a survey is checked
## against it. The distance is chosen in a row under the view's header ([constant DISTANCES], 0.25 m by default); "Scan" switches the points off.
##
## The points come from `pointcloud.section`, which searches every point of the shown clouds. One request is in flight at a time, and when it
## answers, the newest section shown is asked for next. The points are drawn only while the view shows the station they were asked for.

const DISTANCES: Array[float] = [0.05, 0.1, 0.25, 0.5, 1.0]
const DISTANCE_DEFAULT := 0.25
const TIMEOUT_SEC := 30.0

var _view: CrossSectionView
var _field: PointCloudField
var _style: PointCloudStyle
var _request := Callable()
var _material: ShaderMaterial
var _mesh: ArrayMesh
var _asked := {}      # the params of the request in flight, or of the last one
var _reply := {}      # the last reply's result
var _shown_for := {}  # {design, station} the points belong to
var _in_flight := false
var _again := false
var _bar := HBoxContainer.new()
var _switch := CheckBox.new()
var _distance := OptionButton.new()


## Puts the overlay on `view`, for the clouds of `field`.
func setup(view: CrossSectionView, field: PointCloudField) -> void:
	name = "PointCloudSection"
	_view = view
	_field = field
	_style = field.style()
	_material = PointCloudMaterials.for_section(_style)
	material = _material
	mouse_filter = Control.MOUSE_FILTER_IGNORE
	set_anchors_preset(Control.PRESET_FULL_RECT)
	view.canvas().add_child(self)
	view.canvas().draw.connect(queue_redraw)
	view.section_shown.connect(func(_station: float) -> void: refresh())
	_field.clouds_changed.connect(_on_clouds_changed)
	_style.changed.connect(_on_style_changed)
	EventBus.layers_changed.connect(_on_layers_changed)
	_bar.name = "ScanControls"
	_switch.name = "ShowScan"
	_switch.text = tr("Scan")
	_switch.button_pressed = true
	_switch.tooltip_text = tr("Draw the points of the scan over the section.")
	_switch.toggled.connect(func(_on: bool) -> void: refresh())
	_bar.add_child(_switch)
	_distance.name = "ScanDistance"
	for metres in DISTANCES:
		_distance.add_item("± " + Fmt.length_m(metres, 2))
	_distance.auto_translate_mode = Node.AUTO_TRANSLATE_MODE_DISABLED
	_distance.select(DISTANCES.find(DISTANCE_DEFAULT))
	_distance.fit_to_longest_item = false
	_distance.clip_text = true
	_distance.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
	_distance.custom_minimum_size = Vector2(110.0, 0.0)
	_distance.tooltip_text = tr("How far before and after the section a point may be to be drawn.")
	_distance.item_selected.connect(func(_index: int) -> void: refresh())
	_bar.add_child(_distance)
	view.header().add_sibling(_bar)
	_on_clouds_changed()


func _notification(what: int) -> void:
	if what == NOTIFICATION_TRANSLATION_CHANGED:
		for index in _distance.item_count:
			_distance.set_item_text(index, "± " + Fmt.length_m(DISTANCES[index], 2))


func set_request(request: Callable) -> void:
	_request = request


func distance_choice() -> OptionButton:
	return _distance


func switch() -> CheckBox:
	return _switch


func controls() -> Control:
	return _bar


func distance_m() -> float:
	return DISTANCES[_distance.selected]


## The points drawn, or 0 while there are none for the section shown.
func point_count() -> int:
	return int(_reply.get("count", 0)) if _is_current() else 0


func mesh() -> ArrayMesh:
	return _mesh


func _on_clouds_changed() -> void:
	_bar.visible = not _field.clouds().is_empty()
	refresh()


func _on_layers_changed() -> void:
	PointCloudMaterials.apply(_material, _style)
	var hidden := Array(PointCloudStyle.hidden_classes())
	if hidden != _asked.get("hidden_classes", []) or _field.has_shown() != (_mesh != null):
		refresh()


func _on_style_changed() -> void:
	PointCloudMaterials.apply(_material, _style)


func _is_current() -> bool:
	return _mesh != null and _switch.button_pressed and _shown_for.get("design", "") == _view.design_id() \
		and absf(float(_shown_for.get("station", NAN)) - _view.station()) <= CrossSectionView.SAME_STATION_M


## Coroutine. Asks for the points of the section the view shows. A call while a request is in flight asks again when it has answered.
func refresh() -> void:
	queue_redraw()
	if _in_flight:
		_again = true
		return
	if not _switch.button_pressed or not _field.has_shown() or _view.section().is_empty() or is_nan(_view.station()):
		_mesh = null
		return
	_in_flight = true
	_again = false
	var design := _view.design_id()
	var station := _view.station()
	_asked = {"alignment_id": design, "station": station, "distance_m": distance_m(), "hidden_classes": Array(PointCloudStyle.hidden_classes())}
	var envelope: IpcEnvelope
	if _request.is_valid():
		envelope = await _request.call("pointcloud.section", _asked, TIMEOUT_SEC)
	else:
		envelope = await Backend.request("pointcloud.section", _asked, TIMEOUT_SEC)
	if not is_instance_valid(self) or not is_inside_tree():
		return
	_in_flight = false
	if envelope != null and envelope.type == "res":
		_take(envelope, design, station)
	else:
		_mesh = null
	if _again:
		refresh()


func _take(envelope: IpcEnvelope, design: String, station: float) -> void:
	_reply = envelope.result
	_shown_for = {"design": design, "station": station}
	_mesh = PointCloudField.mesh_of(envelope.blobs.get("points", PackedVector3Array()), envelope.blobs.get("colour", PackedByteArray()),
		envelope.blobs.get("intensity", PackedByteArray()))
	PointCloudMaterials.set_section_ranges(_material, _field.clouds().filter(func(cloud: Dictionary) -> bool: return bool(cloud.get("shown", true))),
		float(_reply.get("datum", 0.0)))
	queue_redraw()


## Where the overlay draws an offset and a height above the reply's datum: the view's own scale and place.
func placement() -> Transform2D:
	var datum := float(_reply.get("datum", 0.0))
	var scale := _view.view_scale()
	return Transform2D(Vector2(-scale, 0.0), Vector2(0.0, -scale), _view.to_canvas(0.0, datum))


func _draw() -> void:
	if _is_current() and _view.view_scale() > 0.0:
		draw_mesh(_mesh, null, placement())
