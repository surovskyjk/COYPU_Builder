class_name XrCabMode
extends RefCounted
## The rides on the train (T-238, T-327): in the driver's seat, and in front of the train ([member front]), where the same rules hold about another point.
##
## The cab ride (T-238, contract 4; ADR 0026 §4 and §8): the XR origin rides the lead car at the cab's eye point, and the head moves freely
## from there.
##
## Each frame the origin's transform is the lead car's body transform, times the cab's eye offset ([method CabCamera.eye_offset], the
## desktop cab's rule), times the seat offset: `origin = body · eye · seat` ([method XrRig.ride]). The body is posed by the playback in
## float64 (T-233 B) and drawn under the render origin; the rig takes the product's position back to the base point in float64, so a
## shift of the render origin re-places it with the car. The train's motion, its cant and grade included, is shown as it is; the comfort
## vignette sees it.
##
## The seat offset is set only by [method recentre] (also on entering) and by the comfort turns ([method turn]), never per frame: the head
## is at the eye point, facing the direction of travel in yaw, right after a recentre, and moves freely from there.

## Whether the user rides in front of the train instead of in the driver's seat.
var front := false
var _seat := Transform3D.IDENTITY


## Whether the cab can be ridden: a run is bound and its consist has a lead car.
static func available(playback: PlaybackController, trainset: TrainsetNode) -> bool:
	return playback != null and is_instance_valid(playback) and playback.is_bound() \
			and trainset != null and is_instance_valid(trainset) and trainset.car_count() > 0


func enter(rig: XrRig) -> void:
	recentre(rig)


## The lead car's body in render space relative to the world node.
static func body_transform(trainset: TrainsetNode) -> Transform3D:
	return XrPointingCollision.world_local(trainset.car(0).body())


## The ride's eye point and orientation: the body times the eye offset of the lead car, in its cab or `ahead` of its front.
static func eye_transform(trainset: TrainsetNode, ahead := false) -> Transform3D:
	var spec := trainset.car(0).spec()
	return body_transform(trainset) * Transform3D(Basis(), FrontCamera.front_offset(spec) if ahead else CabCamera.eye_offset(spec))


## Sets the seat offset so that the head, as it is tracked now, is at the eye point and faces the direction of travel (the body's −Z)
## in yaw only; the head's own pitch and roll are kept. Then rides there.
func recentre(rig: XrRig) -> void:
	var head := rig.camera().transform
	var forward := -head.basis.z
	var turn := Basis(Vector3.UP, -atan2(-forward.x, -forward.z))
	_seat = Transform3D(turn, -(turn * head.origin))
	update(rig)
	rig.comfort().reset_motion()  # a new place, not a motion


## A comfort turn of `angle_rad` about the head's vertical in the cab: the seat turns about the head, which keeps its place.
func turn(rig: XrRig, angle_rad: float) -> void:
	var at := _seat * rig.camera().transform.origin
	var spin := Basis(Vector3.UP, angle_rad)
	_seat = Transform3D(spin, at - spin * at) * _seat


func seat() -> Transform3D:
	return _seat


## Rides the lead car: the origin is `body · eye · seat`.
func update(rig: XrRig) -> void:
	var trainset := rig.subject()
	if trainset == null or not is_instance_valid(trainset) or trainset.car_count() == 0:
		return
	rig.ride(eye_transform(trainset, front) * _seat)


## In the cab, a station jump moves the train: the playback seeks to the first time the lead reaches `station_m`.
func station_jump(rig: XrRig, station_m: float) -> void:
	var playback := rig.playback()
	if playback != null and is_instance_valid(playback):
		playback.seek_station(station_m)
	update(rig)
	rig.comfort().reset_motion()
