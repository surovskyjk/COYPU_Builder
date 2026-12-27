class_name CabShape
extends VehicleShape
## The mesh collector of the cab's own fittings (T-327): [VehicleShape]'s, drawn with `cab_surface.gdshader`, which reads its slots as a cab's
## materials: PAINT a hard grey plastic, MATTE a soft dark one, STEEL metal, SEAT cloth, INNER the lining, RUBBER, CEILING_LIGHT the cab's lamp,
## and WINDOW a face that shows its place on the desk's sheet ([CabSheet]), given by its UV.

const SHADER := preload("res://addons/coypu_viewport/scene/cab/cab_surface.gdshader")


## A flat piece that shows `cell` of the desk's sheet (in the sheet's own parts, 0 to 1), `size` large, looking along the Z axis of `at`.
func picture(at: Transform3D, size: Vector2, cell: Rect2) -> void:
	var h := size * 0.5
	var n := at.basis.z
	var a := at * Vector3(-h.x, -h.y, 0)
	var b := at * Vector3(h.x, -h.y, 0)
	var c := at * Vector3(h.x, h.y, 0)
	var d := at * Vector3(-h.x, h.y, 0)
	var ua := Vector2(cell.position.x, cell.end.y)
	var ub := cell.end
	var uc := Vector2(cell.end.x, cell.position.y)
	var ud := cell.position
	triangle(WINDOW, a, b, c, n, n, n, Color.WHITE, ua, ub, uc)
	triangle(WINDOW, a, c, d, n, n, n, Color.WHITE, ua, uc, ud)


## The round middle of `cell`, as a gauge shows it.
func round_picture(at: Transform3D, radius: float, cell: Rect2) -> void:
	var steps := 28
	var n := at.basis.z
	var middle := cell.get_center()
	for i in steps:
		var a := Vector2.from_angle(TAU * i / steps)
		var b := Vector2.from_angle(TAU * (i + 1) / steps)
		triangle(WINDOW, at.origin, at * Vector3(a.x * radius, a.y * radius, 0), at * Vector3(b.x * radius, b.y * radius, 0), n, n, n, Color.WHITE,
			middle, middle + Vector2(a.x, -a.y) * cell.size * 0.5, middle + Vector2(b.x, -b.y) * cell.size * 0.5)


## Carries `profile`, points of (forward, up), along `frames`, whose −Z looks forward and Y up; each face looks to the left of its way.
## `rises` multiplies the height of the points above `flat_to` at each frame. `fit` moves every corner, so that the piece keeps inside the cab.
func sweep(slot: int, frames: Array[Transform3D], profile: PackedVector2Array, color: Color, rises: PackedFloat64Array, flat_to: float, fit: Callable) -> void:
	for p in profile.size() - 1:
		var along := (profile[p + 1] - profile[p]).normalized()
		var normal := Vector2(-along.y, along.x)
		for i in frames.size() - 1:
			var corners: Array[Vector3] = []
			var normals: Array[Vector3] = []
			for pick: Vector2i in [Vector2i(i, p), Vector2i(i + 1, p), Vector2i(i + 1, p + 1), Vector2i(i, p + 1)]:
				var at := profile[pick.y]
				corners.append(fit.call(frames[pick.x] * Vector3(0, risen(at.y, rises[pick.x], flat_to), -at.x)))
				normals.append(frames[pick.x].basis * Vector3(0, normal.y, -normal.x))
			quad_smooth(slot, corners[0], corners[1], corners[2], corners[3], normals[0], normals[1], normals[2], normals[3], color)


## The height `y` of a section where what lies over `flat_to` rises only by the share `rise`.
static func risen(y: float, rise: float, flat_to: float) -> float:
	return flat_to + (y - flat_to) * rise if y > flat_to else y


## The mesh, its surfaces dressed in `material`.
func build_with(material: Material) -> ArrayMesh:
	var mesh := build()
	if mesh != null:
		for i in mesh.get_surface_count():
			mesh.surface_set_material(i, material)
	return mesh
