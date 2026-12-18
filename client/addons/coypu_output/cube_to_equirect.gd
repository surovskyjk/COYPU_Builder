class_name CubeToEquirect
extends RefCounted
## The cube-to-equirectangular mapping of the 360° panoramas (T-235 Part A, contract 3), in GDScript: the reference that
## `cube_to_equirect.gdshader` implements on the GPU, and the one the tests check. It resamples an image; it computes no geometry.
##
## Directions are in the panorama's frame: -Z is the heading, +Y is up and +X is to the right, as a Godot camera looks. In the
## equirectangular image `u` runs from 0 at the left edge to 1 at the right and `v` from 0 at the top to 1 at the bottom; the centre
## column (`u` = 0.5) faces the heading and the middle row (`v` = 0.5) is the level horizon. Longitude grows to the right.
##
## A face is a square render of 90° looking along its forward axis with its up axis at the top of the picture. Its `uv` has the
## picture's orientation: `u` to the right and `v` downward, both from 0 to 1.

const FACE_PX := 0
const FACE_NX := 1
const FACE_PY := 2
const FACE_NY := 3
const FACE_PZ := 4
const FACE_NZ := 5
const FACE_COUNT := 6
## Each face's forward axis and the axis at the top of its picture, by face index. The shader holds the same table.
const FACE_FORWARD: Array[Vector3] = [
	Vector3(1, 0, 0), Vector3(-1, 0, 0), Vector3(0, 1, 0), Vector3(0, -1, 0), Vector3(0, 0, 1), Vector3(0, 0, -1),
]
const FACE_UP: Array[Vector3] = [
	Vector3(0, 1, 0), Vector3(0, 1, 0), Vector3(0, 0, 1), Vector3(0, 0, -1), Vector3(0, 1, 0), Vector3(0, 1, 0),
]


## The direction of the equirectangular image's point (`u`, `v`): a unit vector in the panorama's frame.
static func direction_of(u: float, v: float) -> Vector3:
	var longitude := (u - 0.5) * TAU
	var latitude := (0.5 - v) * PI
	return Vector3(sin(longitude) * cos(latitude), sin(latitude), -cos(longitude) * cos(latitude))


## The equirectangular point (`u`, `v`) of `direction`, the inverse of [method direction_of]. `direction` need not be a unit vector.
static func uv_of(direction: Vector3) -> Vector2:
	var x: float = direction.x
	var z: float = direction.z
	var longitude := atan2(x, -z)
	var latitude := atan2(float(direction.y), sqrt(x * x + z * z))  # well conditioned at the poles, where asin is not
	return Vector2(longitude / TAU + 0.5, 0.5 - latitude / PI)


## The axis to the right of a face's picture: forward × up, as a Godot camera's basis has it.
static func face_right(face: int) -> Vector3:
	return FACE_FORWARD[face].cross(FACE_UP[face])


## The face `direction` falls on and its point there: `{face, uv}`. The face is that of the direction's largest component; a tie
## goes to x, then y, then z, as in the shader.
static func face_of(direction: Vector3) -> Dictionary:
	var a := direction.abs()
	var face := FACE_NZ
	if a.x >= a.y and a.x >= a.z:
		face = FACE_PX if direction.x >= 0.0 else FACE_NX
	elif a.y >= a.z:
		face = FACE_PY if direction.y >= 0.0 else FACE_NY
	else:
		face = FACE_PZ if direction.z >= 0.0 else FACE_NZ
	var depth := direction.dot(FACE_FORWARD[face])
	var x := direction.dot(face_right(face)) / depth
	var y := direction.dot(FACE_UP[face]) / depth
	return {"face": face, "uv": Vector2((x + 1.0) * 0.5, (1.0 - y) * 0.5)}


## The unit direction of the point `uv` of `face`, the inverse of [method face_of].
static func face_direction(face: int, uv: Vector2) -> Vector3:
	var x := uv.x * 2.0 - 1.0
	var y := 1.0 - uv.y * 2.0
	return (FACE_FORWARD[face] + face_right(face) * x + FACE_UP[face] * y).normalized()


## The angle between two directions, in radians, accurate for small angles too.
static func angle_between(a: Vector3, b: Vector3) -> float:
	var na := a.normalized()
	var nb := b.normalized()
	return atan2(na.cross(nb).length(), na.dot(nb))


## The colour of `image` at `uv` by bilinear filtering, the edges clamped: how the shader samples a face.
static func sample(image: Image, uv: Vector2) -> Color:
	var size := image.get_size()
	var x := clampf(uv.x * size.x - 0.5, 0.0, size.x - 1.0)
	var y := clampf(uv.y * size.y - 0.5, 0.0, size.y - 1.0)
	var x0 := floori(x)
	var y0 := floori(y)
	var x1 := mini(x0 + 1, size.x - 1)
	var y1 := mini(y0 + 1, size.y - 1)
	var fx := x - x0
	var fy := y - y0
	var top := image.get_pixel(x0, y0).lerp(image.get_pixel(x1, y0), fx)
	var bottom := image.get_pixel(x0, y1).lerp(image.get_pixel(x1, y1), fx)
	return top.lerp(bottom, fy)


## The equirectangular image, `width` × `width` / 2, of the six square `faces` (by face index), sampled at each pixel's centre: the
## CPU reference of the shader. Slow; the tests use it on small images.
static func equirect_of(faces: Array[Image], width: int) -> Image:
	var height := maxi(1, width / 2)
	var out := Image.create(width, height, false, Image.FORMAT_RGBA8)
	for row in height:
		for column in width:
			var hit := face_of(direction_of((column + 0.5) / width, (row + 0.5) / height))
			out.set_pixel(column, row, sample(faces[int(hit["face"])], hit["uv"]))
	return out
