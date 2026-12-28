class_name FrontCamera
extends RideCamera
## The view from in front of the train (T-327): it rides ahead of the leading car's face with nothing of the train in it.

## How far ahead of the leading car's face the camera rides, and how high over the car's floor.
const AHEAD_M := 1.5
const ABOVE_FLOOR_M := 1.6


func place_on(spec: Dictionary) -> Vector3:
	return front_offset(spec)


## The place in front of the car `spec`, in the axes of its body: on the track's middle, ahead of the couplers.
static func front_offset(spec: Dictionary) -> Vector3:
	return Vector3(0.0, float(spec.get("floor_height_m", 0.0)) + ABOVE_FLOOR_M, -(float(spec.get("length_m", 0.0)) * 0.5 + AHEAD_M))
