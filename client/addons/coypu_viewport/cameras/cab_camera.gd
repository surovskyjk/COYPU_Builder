class_name CabCamera
extends RideCamera
## The driver's seat (T-124, T-327). The rig takes the leading car's body transform whole ([RideCamera]), so it inherits the cant's roll the
## playback has baked into the pose; the eye's place on the car is the camera's own local position. The headset rides at the same place
## (`XrCabMode`).
##
## In a car with a front cab the eye is the driver's in the cab that is drawn round it ([CabLayout]). A car without one, a wagon or a coach that leads,
## has no seat to sit in: there the eye stays where it was before the cab was drawn, and the train stays out of the view.

## How far above `floor_height_m`'s own datum the eye sits in a car without a cab. The exported camera path uses these three figures as well
## (`camera_path.py`).
const EYE_HEIGHT_ABOVE_FLOOR_M := 1.6

## How far back from the car's own front face (local `-length_m/2`, matching
## `CarMeshBuilder.body_mesh`'s box) the driver's eye sits -- enough that the eye is not literally at the
## windshield glass.
const CAB_FRONT_SETBACK_M := 0.6

## How far in from the car's own side wall (local `+-width_m/2`) the driver's eye sits.
const CAB_LATERAL_INSET_M := 0.3

## `CarSpecDTO` (`docs/data-contracts/vehicle-catalogue.md`) carries no field recording which side a
## driver's console is on. Phase 1 fixes it to the car's local `+X` side; flagged here and in the task's
## closing report as an assumption, the same way `CarMeshBuilder`'s own header flags its schema gaps.
const CAB_SIDE_SIGN := 1.0

## Godot's default cull mask: every one of the twenty visual layers, the orbit and wayside cameras' mask (T-161).
const ALL_LAYERS := (1 << 20) - 1

## The cab never draws the lead car's own body (T-161, F66): the body is on [constant Car.BODY_LAYER] and this mask leaves that layer out.
## Built in `_init` with the rig, so the mask holds before any subject binds.
func _init() -> void:
	super()
	camera().cull_mask = ALL_LAYERS & ~Car.BODY_LAYER


## A little down, so that the desk is in view under the line.
func rest_pitch() -> float:
	return deg_to_rad(-9.0)


func place_on(spec: Dictionary) -> Vector3:
	return eye_offset(spec)


## Pure and testable without a bound trainset or a live [Session] cache: `spec` is one `CarSpecDTO`
## dictionary. The body's local axes match `CarMeshBuilder.body_mesh` exactly (width across X, height up
## Y, length along Z, front face at `-length_m/2`), so the offsets below land inside the car's own shell.
static func eye_offset(spec: Dictionary) -> Vector3:
	return _eye_in(CabLayout.of(spec), spec)


## The same for a car, whose layout is found only once: the headset asks each frame.
static func eye_on(car: Car) -> Vector3:
	return _eye_in(car.cab_layout(), car.spec())


static func _eye_in(layout: CabLayout, spec: Dictionary) -> Vector3:
	if layout != null:
		return layout.eye
	var length_m := float(spec.get("length_m", 0.0))
	var width_m := float(spec.get("width_m", 0.0))
	var floor_height_m := float(spec.get("floor_height_m", 0.0))

	var forward_m := maxf(length_m * 0.5 - CAB_FRONT_SETBACK_M, 0.0)
	var lateral_m := maxf(width_m * 0.5 - CAB_LATERAL_INSET_M, 0.0) * CAB_SIDE_SIGN
	var up_m := floor_height_m + EYE_HEIGHT_ABOVE_FLOOR_M
	return Vector3(lateral_m, up_m, -forward_m)
