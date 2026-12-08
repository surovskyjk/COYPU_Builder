class_name TreeModels
extends RefCounted
## The three instance models of the vegetation layer (T-155, Part B), built in code: a broadleaf tree, a conifer and a shrub.
##
## Each is a unit model, 1 m tall and 1 m across its crown, so the transform the backend sends carries the tree's own size: its
## y column is the height and its x and z columns the crown radius. The client never sizes a tree. Each model has at most
## [constant MAX_TRIANGLES] triangles, and its faces point outward. Faces are wound clockwise seen from outside, as Godot draws them.

const MAX_TRIANGLES := 120
const MODEL_BROADLEAF := "tree_broadleaf"
const MODEL_CONIFER := "tree_conifer"
const MODEL_SHRUB := "shrub"
## The rings and the segments of a crown's ellipsoid: 6 rings of 8 segments make 80 triangles.
const RINGS := 6
const SEGMENTS := 8
const TRUNK_RADIUS_M := 0.08
const TRUNK_TOP_M := 0.45
## A point inside every model, for orienting the faces: the trunk, the cone and the crown are all convex around it.
const INTERIOR := Vector3(0.0, 0.5, 0.0)

static var _cache: Dictionary = {}


## The mesh of `model`, made on first use and kept, or null for a model with no mesh.
static func mesh_of(model: String) -> ArrayMesh:
	if _cache.has(model):
		return _cache[model]
	var mesh := _build(model)
	if mesh != null:
		_cache[model] = mesh
	return mesh


static func _build(model: String) -> ArrayMesh:
	var st := SurfaceTool.new()
	st.begin(Mesh.PRIMITIVE_TRIANGLES)
	match model:
		MODEL_BROADLEAF:
			_trunk(st)
			_ellipsoid(st, Vector3(0.0, 0.62, 0.0), Vector3(1.0, 0.38, 1.0))
		MODEL_CONIFER:
			_trunk(st)
			_cone(st)
		MODEL_SHRUB:
			_ellipsoid(st, Vector3(0.0, 0.5, 0.0), Vector3(1.0, 0.5, 1.0))
		_:
			return null
	return st.commit()


## A six-sided trunk from the ground to TRUNK_TOP_M, with its sides only: the crown covers its top.
static func _trunk(st: SurfaceTool) -> void:
	var sides := 6
	for side in sides:
		var a0 := TAU * float(side) / float(sides)
		var a1 := TAU * float(side + 1) / float(sides)
		var b0 := Vector3(cos(a0) * TRUNK_RADIUS_M, 0.0, sin(a0) * TRUNK_RADIUS_M)
		var b1 := Vector3(cos(a1) * TRUNK_RADIUS_M, 0.0, sin(a1) * TRUNK_RADIUS_M)
		var t0 := b0 + Vector3(0.0, TRUNK_TOP_M, 0.0)
		var t1 := b1 + Vector3(0.0, TRUNK_TOP_M, 0.0)
		_triangle(st, b0, b1, t1)
		_triangle(st, b0, t1, t0)


## A cone of base radius 1 m on the ground line y = 0.2 and apex at 1 m, with its base cap.
static func _cone(st: SurfaceTool) -> void:
	var sides := 8
	var apex := Vector3(0.0, 1.0, 0.0)
	var centre := Vector3(0.0, 0.2, 0.0)
	for side in sides:
		var a0 := TAU * float(side) / float(sides)
		var a1 := TAU * float(side + 1) / float(sides)
		var r0 := centre + Vector3(cos(a0), 0.0, sin(a0))
		var r1 := centre + Vector3(cos(a1), 0.0, sin(a1))
		_triangle(st, r0, r1, apex)
		_triangle(st, centre, r0, r1)


## An ellipsoid with `centre` and `radii`, as RINGS bands of SEGMENTS quads, the quads split into two triangles except at the poles.
static func _ellipsoid(st: SurfaceTool, centre: Vector3, radii: Vector3) -> void:
	for band in RINGS:
		for segment in SEGMENTS:
			var a := _ellipsoid_point(centre, radii, band, segment)
			var b := _ellipsoid_point(centre, radii, band, segment + 1)
			var c := _ellipsoid_point(centre, radii, band + 1, segment + 1)
			var d := _ellipsoid_point(centre, radii, band + 1, segment)
			if band > 0:
				_triangle(st, a, b, c)
			if band < RINGS - 1:
				_triangle(st, a, c, d)


static func _ellipsoid_point(centre: Vector3, radii: Vector3, ring: int, segment: int) -> Vector3:
	var phi := PI * float(ring) / float(RINGS)
	var theta := TAU * float(segment) / float(SEGMENTS)
	return centre + Vector3(
		radii.x * sin(phi) * cos(theta), radii.y * cos(phi), radii.z * sin(phi) * sin(theta)
	)


## One triangle, its faces outward. The right-hand normal of (a, b, c) is turned to point into the model (toward INTERIOR), and
## the vertices are ordered to match, so Godot draws it from outside. Its normal is set to the outward one.
static func _triangle(st: SurfaceTool, a: Vector3, b: Vector3, c: Vector3) -> void:
	var normal := (b - a).cross(c - a)
	if normal.length_squared() == 0.0:
		return
	if normal.dot(INTERIOR - a) < 0.0:
		var swap := b
		b = c
		c = swap
		normal = -normal
	var outward := -normal.normalized()
	for vertex: Vector3 in [a, b, c]:
		st.set_normal(outward)
		st.add_vertex(vertex)
