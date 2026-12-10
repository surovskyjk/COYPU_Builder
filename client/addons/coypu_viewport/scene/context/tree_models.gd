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
## The crown of a broadleaf: an ellipsoid of these centre and radii in the unit model (its foot at y 0.24, its top at y 1.0).
const BROADLEAF_CENTRE := Vector3(0.0, 0.62, 0.0)
const BROADLEAF_RADII := Vector3(1.0, 0.38, 1.0)
## A shrub: an ellipsoid of these centre and radii.
const SHRUB_CENTRE := Vector3(0.0, 0.5, 0.0)
const SHRUB_RADII := Vector3(1.0, 0.5, 1.0)
## A conifer's cone: its base cap on the ground line CONE_BASE_Y_M with radius CONE_BASE_RADIUS_M, its apex at CONE_APEX_Y_M.
const CONE_BASE_Y_M := 0.2
const CONE_APEX_Y_M := 1.0
const CONE_BASE_RADIUS_M := 1.0
const CONE_SIDES := 8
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
			_ellipsoid(st, BROADLEAF_CENTRE, BROADLEAF_RADII)
		MODEL_CONIFER:
			_trunk(st)
			_cone(st)
		MODEL_SHRUB:
			_ellipsoid(st, SHRUB_CENTRE, SHRUB_RADII)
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


## A cone of base radius CONE_BASE_RADIUS_M on the ground line CONE_BASE_Y_M and apex at CONE_APEX_Y_M, with its base cap.
static func _cone(st: SurfaceTool) -> void:
	var apex := Vector3(0.0, CONE_APEX_Y_M, 0.0)
	var centre := Vector3(0.0, CONE_BASE_Y_M, 0.0)
	for side in CONE_SIDES:
		var a0 := TAU * float(side) / float(CONE_SIDES)
		var a1 := TAU * float(side + 1) / float(CONE_SIDES)
		var r0 := centre + CONE_BASE_RADIUS_M * Vector3(cos(a0), 0.0, sin(a0))
		var r1 := centre + CONE_BASE_RADIUS_M * Vector3(cos(a1), 0.0, sin(a1))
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


## The distance `t >= 0` at which the ray `from` + `t * direction` meets the drawn shape of a `model` in its unit model space, or INF.
## The shape is the model's proxies: a broadleaf's crown ellipsoid and trunk, a conifer's cone (its side and its base cap) and trunk, a
## shrub's ellipsoid. A start inside any proxy, trunk included, gives no hit at all: the camera inside a crown or a trunk does not select
## that tree (F3), even when the ray would leave the trunk's wall ahead. A start outside every proxy takes the nearest proxy it meets.
## The pick maps the ray into the instance's unit space with the inverse of its transform, which keeps `t`.
static func proxy_hit(model: String, from: Vector3, direction: Vector3) -> float:
	if _inside_any_proxy(model, from):
		return INF
	match model:
		MODEL_BROADLEAF:
			return minf(_ellipsoid_hit(from, direction, BROADLEAF_CENTRE, BROADLEAF_RADII), _tube_hit(from, direction, TRUNK_RADIUS_M, TRUNK_TOP_M))
		MODEL_CONIFER:
			return minf(_cone_hit(from, direction, CONE_BASE_Y_M, CONE_APEX_Y_M, CONE_BASE_RADIUS_M), _tube_hit(from, direction, TRUNK_RADIUS_M, TRUNK_TOP_M))
		MODEL_SHRUB:
			return _ellipsoid_hit(from, direction, SHRUB_CENTRE, SHRUB_RADII)
	return INF


## Whether `from` lies inside any proxy of `model`, its trunk included (the proxies' own inside tests, as one).
static func _inside_any_proxy(model: String, from: Vector3) -> bool:
	match model:
		MODEL_BROADLEAF:
			return _inside_ellipsoid(from, BROADLEAF_CENTRE, BROADLEAF_RADII) or _inside_tube(from, TRUNK_RADIUS_M, TRUNK_TOP_M)
		MODEL_CONIFER:
			return _inside_cone(from, CONE_BASE_Y_M, CONE_APEX_Y_M, CONE_BASE_RADIUS_M) or _inside_tube(from, TRUNK_RADIUS_M, TRUNK_TOP_M)
		MODEL_SHRUB:
			return _inside_ellipsoid(from, SHRUB_CENTRE, SHRUB_RADII)
	return false


static func _inside_ellipsoid(from: Vector3, centre: Vector3, radii: Vector3) -> bool:
	var o := _scaled(from - centre, radii)
	return o.dot(o) <= 1.0


static func _inside_tube(from: Vector3, radius: float, top: float) -> bool:
	return from.x * from.x + from.z * from.z <= radius * radius and from.y >= 0.0 and from.y <= top


static func _inside_cone(from: Vector3, base_y: float, apex_y: float, base_radius: float) -> bool:
	var k := base_radius / (apex_y - base_y)
	return Vector2(from.x, from.z).length() <= k * (apex_y - from.y) and from.y >= base_y and from.y <= apex_y


## The nearest `t >= 0` at which the ray meets the ellipsoid of `centre` and `radii`, or INF; a ray starting inside it meets it at no hit.
static func _ellipsoid_hit(from: Vector3, direction: Vector3, centre: Vector3, radii: Vector3) -> float:
	if _inside_ellipsoid(from, centre, radii):
		return INF
	var o := _scaled(from - centre, radii)
	var d := _scaled(direction, radii)
	# The quadratic is solved from the ray's point nearest the centre, so its terms stay small for a ray that starts far away.
	var a := d.dot(d)
	var nearest := -o.dot(d) / a
	var p := o + nearest * d
	for t: float in _quadratic_roots(a, 2.0 * p.dot(d), p.dot(p) - 1.0):
		if nearest + t >= 0.0:
			return nearest + t
	return INF


## The nearest `t >= 0` at which the ray meets the wall of a tube on the axis x = z = 0 from y = 0 to `top`, or INF. The tube has no caps:
## the drawn trunk is open at the ground and covered by the crown at its top. A ray starting inside the tube meets it at no hit.
static func _tube_hit(from: Vector3, direction: Vector3, radius: float, top: float) -> float:
	if _inside_tube(from, radius, top):
		return INF
	var a := direction.x * direction.x + direction.z * direction.z
	if a < 1e-12:
		return INF
	var nearest := -(from.x * direction.x + from.z * direction.z) / a
	var px := from.x + nearest * direction.x
	var pz := from.z + nearest * direction.z
	for t: float in _quadratic_roots(a, 2.0 * (px * direction.x + pz * direction.z), px * px + pz * pz - radius * radius):
		var s := nearest + t
		var y := from.y + s * direction.y
		if s >= 0.0 and y >= 0.0 and y <= top:
			return s
	return INF


## The nearest `t >= 0` at which the ray meets a cone's side or its base cap, or INF. The cone has radius k * (apex - y) at height y,
## with k = base radius / height, and spans base_y to apex_y. A ray starting inside it meets it at no hit.
static func _cone_hit(from: Vector3, direction: Vector3, base_y: float, apex_y: float, base_radius: float) -> float:
	if _inside_cone(from, base_y, apex_y, base_radius):
		return INF
	var k := base_radius / (apex_y - base_y)
	var best := INF
	if direction.y != 0.0:
		var t_base := (base_y - from.y) / direction.y
		var across := Vector2(from.x + t_base * direction.x, from.z + t_base * direction.z)
		if t_base >= 0.0 and across.length() <= base_radius:
			best = t_base
	# On the side, x^2 + z^2 = k^2 (apex - y)^2 with y = from.y + t * direction.y: a quadratic in t, solved from the ray's point nearest the
	# base centre (its terms stay small for a ray that starts far away); `nearest` is added back to each root.
	var nearest := -(from - Vector3(0.0, base_y, 0.0)).dot(direction) / direction.dot(direction)
	var p := from + nearest * direction
	var e := apex_y - p.y
	var f := -direction.y
	var a := direction.x * direction.x + direction.z * direction.z - k * k * f * f
	var b := 2.0 * (p.x * direction.x + p.z * direction.z) - 2.0 * k * k * e * f
	var c := p.x * p.x + p.z * p.z - k * k * e * e
	for root: float in _quadratic_roots(a, b, c):
		var t := nearest + root
		var y := from.y + t * direction.y
		if t >= 0.0 and t < best and y >= base_y and y <= apex_y:
			best = t
	return best


## The real roots of a t^2 + b t + c = 0, in order of the formula's sign (not sorted for a negative a). A linear equation gives one root.
static func _quadratic_roots(a: float, b: float, c: float) -> PackedFloat64Array:
	var roots := PackedFloat64Array()
	if absf(a) < 1e-12:
		if absf(b) > 1e-12:
			roots.append(-c / b)
		return roots
	var discriminant := b * b - 4.0 * a * c
	if discriminant < 0.0:
		return roots
	var root := sqrt(discriminant)
	roots.append((-b - root) / (2.0 * a))
	roots.append((-b + root) / (2.0 * a))
	return roots


static func _scaled(v: Vector3, radii: Vector3) -> Vector3:
	return Vector3(v.x / radii.x, v.y / radii.y, v.z / radii.z)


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
