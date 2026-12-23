class_name CarMeshBuilder
extends RefCounted
## `CarSpec` -> the dimensions and offsets every part of a car stands by, and the plain frame and wheel primitives (T-122). The shaped
## bodies and running gear come from [VehicleModel] and [VehicleRunningGear] (T-276).
##
## **Vertical datum: the rail head.** `lrs.frames` puts a bogie's own origin at the track-plane centre at
## its pivot station under `RotationPivot.LOW_RAIL` (`docs/data-contracts/trainset-chain.md` step 2), and
## the body's origin at the midpoint of its two bogies' positions (step 3) -- both are, for meshing
## purposes, the rail head. Every `_offset_m` function below returns a local Y measured up from that
## datum (0.0), never an absolute Y.
##
## **Why [method body_mesh] carries its height in its vertices.** [method Car.apply_pose] replaces the body node's whole `transform` every
## frame, so a `position` set once at build time would be wiped and the body would stand buried at the rail head. The bogie's parts need no
## such care: they are children of the nodes that are posed.
##
## **Ambiguity flagged in the closing report:** `gauge_mm` lives on `VehicleSpecDTO`/`TrainsetDTO`, not on
## `CarSpecDTO` -- there is no such field in the schema `docs/data-contracts/vehicle-catalogue.md` documents
## for `cars[]`. The bogie frame's width is nonetheless specified as "the gauge wide", so a caller that has
## the trainset-level value (`TrainsetNode.build`) folds it into the per-car dictionary as `"gauge_mm"`
## before calling [method Car.from_spec] -- `Car.from_spec`'s own signature is untouched (still one
## `Dictionary` plus an index), only the dictionary's contents gain one key. A spec missing `"gauge_mm"`
## (e.g. a bare `CarSpecDTO` dict in a unit test) falls back to [constant DEFAULT_GAUGE_MM] rather than
## failing, so every function here stays usable standalone.

## Standard-gauge fallback (mm) for a spec dictionary with no `"gauge_mm"` key.
const DEFAULT_GAUGE_MM := 1435.0

## Bogie frame height as a fraction of `wheel_diameter_m` -- Phase 1 has no dimension for this beyond
## "flattened", so it is expressed relative to the one wheel dimension every spec already carries.
const _FRAME_HEIGHT_FACTOR := 0.4

## Wheel tread width (the cylinder's own height before it is rotated onto its side) -- a fixed Phase 1
## placeholder; the schema carries no per-vehicle tread-width field to size this from.
const _WHEEL_TREAD_WIDTH_M := 0.15

const DEFAULT_BODY_COLOR := "#808080"
const _BOGIE_COLOR := "#303030"

static var _bogie_material: StandardMaterial3D


## The shaped body of [VehicleModel], which fills the box `length_m x width_m x height_m` standing [code]floor_height_m[/code] above the
## rail head: the one mesh every equal car shares.
static func body_mesh(spec: Dictionary) -> ArrayMesh:
	return VehicleModel.of(spec).body


## Local Y of the middle of the body's box, above the rail head.
static func body_offset_m(spec: Dictionary) -> float:
	return float(spec["floor_height_m"]) + float(spec["height_m"]) * 0.5


## Bogie frame box: `bogie_wheelbase_m + wheel_diameter_m` long, the gauge wide, flattened in height. See
## the class header for where `gauge_mm` comes from when it is not on `spec` itself.
static func bogie_frame_mesh(spec: Dictionary) -> BoxMesh:
	var wheel_diameter_m := float(spec["wheel_diameter_m"])
	var gauge_m := float(spec.get("gauge_mm", DEFAULT_GAUGE_MM)) / 1000.0
	var mesh := BoxMesh.new()
	mesh.size = Vector3(
		gauge_m, wheel_diameter_m * _FRAME_HEIGHT_FACTOR, float(spec["bogie_wheelbase_m"]) + wheel_diameter_m
	)
	return mesh


## Local Y the bogie frame's node must sit at -- centred at the same height as the wheelsets so the frame
## visually wraps them.
static func bogie_frame_offset_m(spec: Dictionary) -> float:
	return float(spec["wheel_diameter_m"]) * 0.5


## One wheel's cylinder, `wheel_diameter_m` across. `CylinderMesh`'s own axis is local Y; the caller rotates
## the instance onto the track-crossing (X) axis -- this function only sizes it.
static func wheel_mesh(spec: Dictionary) -> CylinderMesh:
	var radius := float(spec["wheel_diameter_m"]) * 0.5
	var mesh := CylinderMesh.new()
	mesh.top_radius = radius
	mesh.bottom_radius = radius
	mesh.height = _WHEEL_TREAD_WIDTH_M
	return mesh


## Local Y a wheelset's node must sit at: its centre, `wheel_diameter_m / 2` above the rail head.
static func wheel_offset_m(spec: Dictionary) -> float:
	return float(spec["wheel_diameter_m"]) * 0.5


## Local Z separation between the bogie's two wheelsets.
static func wheel_spacing_m(spec: Dictionary) -> float:
	return float(spec["bogie_wheelbase_m"])


## Cached: every bogie frame in every car shares the same placeholder look.
static func bogie_material() -> StandardMaterial3D:
	if _bogie_material == null:
		_bogie_material = _build_material("BogieFrame", _BOGIE_COLOR)
	return _bogie_material


static func _build_material(res_name: String, hex_color: String) -> StandardMaterial3D:
	var mat := StandardMaterial3D.new()
	mat.resource_name = "CarMeshMaterial_%s" % res_name
	mat.albedo_color = Color(hex_color)
	return mat
