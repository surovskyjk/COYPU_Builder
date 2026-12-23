class_name VehicleMaterials
extends RefCounted
## The six materials every vehicle is drawn with (T-276), made once and shared by all cars: a car's own colours are in the vertices.

const _NAMES: Array[String] = ["paint", "matte", "glass", "steel", "head_lamp", "tail_lamp"]

static var _materials: Array[StandardMaterial3D] = []


## The material of a slot of [VehicleShape].
static func of(slot: int) -> StandardMaterial3D:
	if _materials.is_empty():
		for i in _NAMES.size():
			_materials.append(_make(i))
	return _materials[slot]


static func _make(slot: int) -> StandardMaterial3D:
	var material := StandardMaterial3D.new()
	material.resource_name = "Vehicle_%s" % _NAMES[slot]
	material.vertex_color_use_as_albedo = true
	material.vertex_color_is_srgb = true
	material.roughness = [0.32, 0.85, 0.06, 0.38, 0.2, 0.2][slot]
	material.metallic = [0.0, 0.0, 0.25, 0.75, 0.0, 0.0][slot]
	if slot == VehicleShape.HEAD or slot == VehicleShape.TAIL:
		material.emission_enabled = true
		material.emission = Color(1.0, 0.95, 0.82) if slot == VehicleShape.HEAD else Color(1.0, 0.05, 0.03)
		material.emission_energy_multiplier = 3.0 if slot == VehicleShape.HEAD else 1.6
	return material
