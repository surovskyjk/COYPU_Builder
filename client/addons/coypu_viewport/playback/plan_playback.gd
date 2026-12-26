class_name PlanPlayback
extends Node
## Draws the trains of a service plan (T-295) beside the one the [PlaybackController] drives. The controller is bound to the followed
## train's run on the plan's clock, so the transport, the cameras, the read-outs and VR need no other rule; this node poses every other
## train that is under way at the clock's time.
##
## A train costs what the controller's does, [method TrainsetKinematics.pose] and one transform per part, and nothing while it is out of its
## run. One farther from the camera than [constant FAR_LIMIT_M] is hidden after one look at its front's place, and its wheels turn only
## within [constant WHEELS_TO_M], the near level's range. At most [constant MAX_DRAWN] trains are drawn, the earliest departures first.
## The nodes are kept in a pool per trainset, so a train that departs builds nothing; equal cars share their meshes ([VehicleModel]).

const MAX_DRAWN := 24
const FAR_LIMIT_M := 4000.0
const WHEELS_TO_M := VehicleModel.MID_FROM_M

## The followed train changed: the owner binds the playback to it.
signal followed(train: PlanTrain)

var _trains: Array[PlanTrain] = []
var _starts := PackedFloat64Array()
var _ends := PackedFloat64Array()
var _timeline: TimelineState
var _parent: Node3D
var _followed := -1
var _pool: Dictionary = {}  # trainset id -> Array[TrainsetNode] not in use
var _drawn := PackedInt32Array()  # the trains drawn now, by index, the followed one included
var _posed := 0
var _camera := Callable()


## `parent` takes the trains' nodes. `camera`, `() -> Camera3D`, is the view they are judged from; empty uses the parent's viewport's.
func setup(parent: Node3D, camera := Callable()) -> void:
	_parent = parent
	_camera = camera


## Shows `trains` on `timeline`, following the one at `index`. The trains are sorted by their start.
func bind(trains: Array[PlanTrain], timeline: TimelineState, index: int = 0) -> void:
	clear()
	_trains = trains
	_timeline = timeline
	for train: PlanTrain in _trains:
		_starts.append(train.run.start_s())
		_ends.append(train.run.end_s())
	_fill_pool()
	_timeline.changed.connect(refresh)
	Origin.origin_shifted.connect(_on_origin_shifted)
	follow(clampi(index, 0, _trains.size() - 1))


func clear() -> void:
	if _timeline != null and _timeline.changed.is_connected(refresh):
		_timeline.changed.disconnect(refresh)
	if Origin.origin_shifted.is_connected(_on_origin_shifted):
		Origin.origin_shifted.disconnect(_on_origin_shifted)
	for train: PlanTrain in _trains:
		if is_instance_valid(train.node):
			train.node.queue_free()
		train.node = null
	for nodes: Array in _pool.values():
		for node: Node in nodes:
			if is_instance_valid(node):
				node.queue_free()
	_pool.clear()
	_trains = []
	_starts.clear()
	_ends.clear()
	_drawn.clear()
	_timeline = null
	_followed = -1


func _exit_tree() -> void:
	clear()


func is_bound() -> bool:
	return _timeline != null


func trains() -> Array[PlanTrain]:
	return _trains


func train(index: int) -> PlanTrain:
	return _trains[index] if index >= 0 and index < _trains.size() else null


func followed_index() -> int:
	return _followed


## Follows the train at `index`: it takes a node whether it is under way or not, since the cameras hold on to it.
func follow(index: int) -> void:
	if index < 0 or index >= _trains.size() or index == _followed:
		return
	_followed = index
	_take_node(_trains[index])
	refresh()
	followed.emit(_trains[index])


## The trains drawn at the clock's time, by index.
func drawn() -> PackedInt32Array:
	return _drawn


## How many trains this node posed at the last tick; the followed one is the controller's.
func posed_count() -> int:
	return _posed


## Poses the trains for the clock's time. It runs on every change of the clock.
func refresh() -> void:
	_posed = 0
	_drawn.clear()
	if _timeline == null:
		return
	var t := _timeline.time()
	var room := MAX_DRAWN
	if _followed >= 0:
		var own := _trains[_followed]
		own.node.visible = t >= _starts[_followed] and t <= _ends[_followed]
		if own.node.visible:
			room -= 1
			_drawn.append(_followed)
	var eye := _eye()
	for i in _trains.size():
		if i == _followed:
			continue
		var train := _trains[i]
		if t < _starts[i] or t > _ends[i] or room <= 0:
			if train.node != null:
				_give_back(train)
			continue
		room -= 1
		var lead := train.run.station_at(t)
		var away := 0.0
		if eye.is_finite():
			away = Origin.local_of(train.table.position64_at(lead)).distance_to(eye)
		if away > FAR_LIMIT_M + train.length_m():
			if train.node != null:
				_give_back(train)
			continue
		_take_node(train)
		train.node.visible = true
		TrainsetKinematics.pose(train.table, train.trainset, lead, train.direction(), train.poses)
		var rolls := away <= WHEELS_TO_M + train.length_m()
		for k in train.node.car_count():
			var pose: TrainsetKinematics.CarPose = train.poses[k]
			var car := train.node.car(k)
			car.apply_pose(pose.body, pose.bogie_front, pose.bogie_rear)
			if rolls:
				car.roll_to(lead)
		_posed += 1
		_drawn.append(i)


## The train whose car the ray meets first, by index, or -1. `from` and `along` are in render space.
func pick(from: Vector3, along: Vector3) -> int:
	var best := -1
	var nearest := INF
	for i in _drawn:
		var node := _trains[i].node
		for k in node.car_count():
			var body := node.car(k).body()
			if body.mesh == null:
				continue
			var inverse := body.global_transform.affine_inverse()
			var hit: Variant = body.mesh.get_aabb().intersects_ray(inverse * from, inverse.basis * along)
			if hit != null:
				var away := from.distance_to(body.global_transform * (hit as Vector3))
				if away < nearest:
					nearest = away
					best = i
	return best


func _eye() -> Vector3:
	var camera: Camera3D = null
	if _camera.is_valid():
		camera = _camera.call()
	elif _parent != null and _parent.is_inside_tree():
		camera = _parent.get_viewport().get_camera_3d()
	return camera.global_position if camera != null and camera.is_inside_tree() else Vector3.INF


func _on_origin_shifted(_delta: Vector3) -> void:
	refresh()


# --- the nodes ----------------------------------------------------------------------------------------------------------------------------

func _take_node(train: PlanTrain) -> void:
	if train.node != null:
		return
	var free_nodes: Array = _pool.get(train.trainset_id(), [])
	train.node = free_nodes.pop_back() if not free_nodes.is_empty() else _build(train)
	train.node.set_destination(VehicleDisplay.last_stop(train.run.stop_times()))
	if train.poses.size() != train.node.car_count():
		train.poses.clear()
		for k in train.node.car_count():
			train.poses.append(TrainsetKinematics.CarPose.new())


func _build(train: PlanTrain) -> TrainsetNode:
	var node := TrainsetNode.build(train.trainset)
	node.visible = false
	_parent.add_child(node)
	return node


func _give_back(train: PlanTrain) -> void:
	train.node.visible = false
	if not _pool.has(train.trainset_id()):
		_pool[train.trainset_id()] = []
	(_pool[train.trainset_id()] as Array).append(train.node)
	train.node = null


## As many nodes per trainset as run at once, so that none is built while the clock runs.
func _fill_pool() -> void:
	var most := {}
	for i in _trains.size():
		var at_once := 0
		for k in _trains.size():
			if _trains[k].trainset_id() == _trains[i].trainset_id() and _starts[k] <= _starts[i] and _ends[k] >= _starts[i]:
				at_once += 1
		most[_trains[i].trainset_id()] = maxi(int(most.get(_trains[i].trainset_id(), 0)), at_once)
	for train: PlanTrain in _trains:
		var id := train.trainset_id()
		if not _pool.has(id):
			_pool[id] = []
			for k in mini(int(most[id]) + 1, MAX_DRAWN):  # and one for the followed train, which keeps its own
				(_pool[id] as Array).append(_build(train))
