class_name RideCamera
extends CameraRig
## A camera that rides on the leading car's body (T-327): the cab's ([CabCamera]) and the one in front of the train ([FrontCamera]). The rig takes the
## body's whole transform each frame, cant and all, so the view turns only as the train does; the camera has its place on the body, and the user
## may look round from there by dragging. The key that has the orbit camera follow the train again looks ahead again here.

const LOOK_SPEED := 0.0035
const PITCH_LIMIT := deg_to_rad(80.0)
const YAW_LIMIT := deg_to_rad(150.0)

var _trainset: TrainsetNode
var _looking := false
var _yaw := 0.0
var _pitch := 0.0
var _place_known := false


func bind_subject(trainset: TrainsetNode, _controller: PlaybackController) -> void:
	_trainset = trainset
	_place_known = false


func activated() -> void:
	_looking = false
	look_ahead()
	_take_place()


func update(_delta: float) -> void:
	if not _has_train():
		return
	_take_place()
	global_transform = _trainset.car(0).body().global_transform


## The camera's place is found when it is first needed: finding the cab's reads the car's whole shell.
func _take_place() -> void:
	if not _place_known and _has_train():
		_place_known = true
		_camera.position = place_on(_trainset.car(0).spec())


func _has_train() -> bool:
	return _trainset != null and is_instance_valid(_trainset) and _trainset.car_count() > 0


## The camera's place on a car, in the axes of its body: across, up from the rails, and −z ahead.
func place_on(_spec: Dictionary) -> Vector3:
	return Vector3.ZERO


## The pitch the camera looks ahead at.
func rest_pitch() -> float:
	return 0.0


func look_ahead() -> void:
	_yaw = 0.0
	_pitch = rest_pitch()
	_camera.rotation = Vector3(_pitch, 0.0, 0.0)


func handle_input(event: InputEvent) -> void:
	if event.is_action_pressed("camera_follow_train"):
		look_ahead()
	elif event.is_action_pressed("camera_orbit_rotate"):
		_looking = true
	elif event.is_action_released("camera_orbit_rotate"):
		_looking = false
	elif event is InputEventMouseMotion and _looking:
		var motion := (event as InputEventMouseMotion).relative
		_yaw = clampf(_yaw + motion.x * LOOK_SPEED, -YAW_LIMIT, YAW_LIMIT)
		_pitch = clampf(_pitch + motion.y * LOOK_SPEED, -PITCH_LIMIT, PITCH_LIMIT)
		_camera.rotation = Vector3(_pitch, _yaw, 0.0)
