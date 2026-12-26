class_name DesignSession
extends RefCounted
## The client's state of the alignment design being edited (T-174, ADR 0015 §9). It holds the reply of `design.get`: the
## PIs, VPIs and cant as the backend reports them, the revision they belong to, and each PI's position as Godot axes
## (float32, relative to the project base point). It computes nothing: every value comes from the backend.
##
## [method refresh] reads the design through [param request], a Callable `(method, params) -> IpcEnvelope` that is
## `Backend.request` in the application and a fake in the unit tests.

var design_id := ""
var revision := -1
var status := ""
var design_name := ""
var keep_chainage_default := true
var pis: Array = []
var vpis: Array = []
var cant: Array = []
var pi_info: Array = []
var vpi_info: Array = []
var issues: Array = []
var pi_positions := PackedVector3Array()
## The record of a derived parallel track (T-178): `reference_id`, `side` (+1 left, -1 right) and `rule`. Empty for any other design.
var derived: Dictionary = {}
## The junction a generated leg belongs to (T-187, T-188): `junction` and `role`. Empty for any other design.
var generated: Dictionary = {}


func _init(id: String = "") -> void:
	design_id = id


## Coroutine. Reads `design.get` through `request` and keeps its reply. False when the request failed; the state then
## stays as it was.
func refresh(request: Callable) -> bool:
	var envelope: IpcEnvelope = await request.call("design.get", {"design_id": design_id})
	if envelope == null or envelope.type != "res":
		return false
	apply(envelope)
	return true


## Keeps the reply of a `design.get` envelope (also used by the tests, which build the envelope themselves).
func apply(envelope: IpcEnvelope) -> void:
	var result: Dictionary = envelope.result
	revision = int(result.get("revision", revision))
	status = String(result.get("status", ""))
	design_name = String(result.get("name", ""))
	keep_chainage_default = bool(result.get("keep_chainage_default", true))
	pis = result.get("pis", [])
	vpis = result.get("vpis", [])
	cant = result.get("cant", [])
	pi_info = result.get("pi_info", [])
	vpi_info = result.get("vpi_info", [])
	issues = result.get("issues", [])
	pi_positions = envelope.blobs.get("pi_position", PackedVector3Array())
	var record: Variant = result.get("derived")
	derived = record if record is Dictionary else {}
	var leg: Variant = result.get("generated")
	generated = leg if leg is Dictionary else {}


func pi_count() -> int:
	return pis.size()


func vpi_count() -> int:
	return vpis.size()


## The PI at `index` as the backend gives it: e, n, radius, entry, exit and locks.
func pi(index: int) -> Dictionary:
	return pis[index] if index >= 0 and index < pis.size() else {}


func vpi(index: int) -> Dictionary:
	return vpis[index] if index >= 0 and index < vpis.size() else {}


## The derived values of the PI at `index`: its station, deflection, tangent lengths and curve stations.
func pi_detail(index: int) -> Dictionary:
	return pi_info[index] if index >= 0 and index < pi_info.size() else {}


func vpi_detail(index: int) -> Dictionary:
	return vpi_info[index] if index >= 0 and index < vpi_info.size() else {}


## The cant row of the curve at PI `pi_index`, or an empty dictionary when the curve has none.
func cant_of(pi_index: int) -> Dictionary:
	for row: Dictionary in cant:
		if int(row.get("pi_index", -1)) == pi_index:
			return row
	return {}


## The PI's position in Godot axes (relative to the base point), or the zero vector when the index is out of range.
func world_position(index: int) -> Vector3:
	return pi_positions[index] if index >= 0 and index < pi_positions.size() else Vector3.ZERO


## The PI's position in Godot axes relative to the base point, in float64 (T-233, Part B): the float32 value widened, the origin of its
## placed marker and of a drag that starts from it.
func world_position64(index: int) -> PackedFloat64Array:
	return Origin.anchor_of([world_position(index).x, world_position(index).y, world_position(index).z])


## Plan position of the PI as (E, N), from the backend's own numbers. A [Vector2] holds 32 bits, which round a Křovák coordinate to
## 6 cm: a value sent back to the backend is read from [method plan_e] and [method plan_n] instead.
func plan_position(index: int) -> Vector2:
	var item := pi(index)
	return Vector2(float(item.get("e", 0.0)), float(item.get("n", 0.0)))


## The PI's E as the backend gives it, in 64 bits.
func plan_e(index: int) -> float:
	return float(pi(index).get("e", 0.0))


## The PI's N as the backend gives it, in 64 bits.
func plan_n(index: int) -> float:
	return float(pi(index).get("n", 0.0))


## The plan vector (E, N) from PI `from` to PI `to`, its difference taken in 64 bits before it is narrowed.
func plan_offset(from: int, to: int) -> Vector2:
	return Vector2(plan_e(to) - plan_e(from), plan_n(to) - plan_n(from))


## Whether PI `index` is an end of the alignment, which cannot be deleted.
func is_end_pi(index: int) -> bool:
	return index == 0 or index == pi_count() - 1


## Whether the design is a derived parallel track (T-178): it follows its reference and is not edited by its PIs.
func is_derived() -> bool:
	return not derived.is_empty()


## Whether the design is a junction's generated leg (T-188): the junction owns its PIs and VPIs, so every edit of it is refused
## (`design.locked_by_junction`).
func is_generated() -> bool:
	return not generated.is_empty()


## Whether the design's own PIs are locked: a derived track follows its reference, and a leg follows its junction.
func is_locked() -> bool:
	return is_derived() or is_generated()


## The id of the design a derived track follows; "" for any other design, or when the reference is not in the variant.
func reference_id() -> String:
	var id: Variant = derived.get("reference_id")
	return String(id) if id != null else ""


## The side of a derived track: +1 left of its reference's direction of travel, -1 right; 0 for any other design.
func side() -> int:
	return int(derived.get("side", 0))


## How far, in millimetres, the heights of a derived track of an earlier version are from those of today's derivation; 0 for any other.
func outdated_mm() -> float:
	return float(derived.get("outdated_mm", 0.0))


## The spacing rule of a derived track as the backend gives it: `d`, `widening`, `overrides` and `cant`; empty for any other design.
func spacing_rule() -> Dictionary:
	var rule: Variant = derived.get("rule")
	return rule if rule is Dictionary else {}
