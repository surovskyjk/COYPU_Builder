class_name CabKit
extends RefCounted
## What is built for the inside of one kind of car (T-327), once per kind and shared: the cab's layout, which the cameras need, the cab's
## fittings and the near body with its full interior. [CabRide] has them built, one part a frame, when a train comes; nothing of them is drawn from outside.

static var _kits: Dictionary = {}

## Null without a front cab.
var layout: CabLayout
var _model: VehicleModel
var _inside: ArrayMesh
var _fittings: CabModel
var _solid: TriangleMesh


## The kit of the car `spec`, or null for a wagon, which has no inside.
static func of(spec: Dictionary) -> CabKit:
	var key := VehicleModel.key_of(spec)
	if not _kits.has(key):
		_kits[key] = _make(spec)
	return _kits[key]


## Builds one part ahead of its use: the fittings, or the near body.
static func build_part(spec: Dictionary, with_fittings: bool) -> void:
	var kit := of(spec)
	if kit == null:
		return
	if with_fittings:
		kit.fittings()
	else:
		kit.inside()


## Builds what the view's names keep off ([method solid]) ahead of its use.
static func build_cover(spec: Dictionary) -> void:
	var kit := of(spec)
	if kit != null:
		kit.solid()


static func forget_all() -> void:
	_kits.clear()


static func _make(spec: Dictionary) -> CabKit:
	if VehicleLook.of(spec) in VehicleLook.WAGONS:
		return null
	var kit := CabKit.new()
	kit._model = VehicleModel.opened(spec)
	if kit._model.has_cab(1.0) and kit._model.front_nose() != null:
		kit.layout = CabLayout.read(kit._model)
	return kit


## The near body with its room in full; the cab's own fittings are not in it.
func inside() -> ArrayMesh:
	if _inside == null:
		var front := NAN
		if layout != null:
			front = layout.wall_f if not is_nan(layout.wall_f) else -layout.eye.z - 0.60
		VehicleSaloon.draw(_model, _model.body_shape(), front)
		_inside = _model.body_shape().build()
		_model = null
	return _inside


## The cab's fittings, or null without a front cab.
func fittings() -> CabModel:
	if _fittings == null and layout != null:
		_fittings = CabModel.build(layout)
	return _fittings


## What one does not see through from the seat, for rays: the near body without its glass, and the fittings. Null without a front cab.
func solid() -> TriangleMesh:
	if _solid == null and layout != null:
		var faces := fittings().mesh.get_faces()
		var body := ArrayMesh.new()
		body.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, inside().surface_get_arrays(0))
		faces.append_array(body.get_faces())
		_solid = TriangleMesh.new()
		_solid.create_from_faces(faces)
	return _solid
