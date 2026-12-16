class_name PresentationMaterials
extends RefCounted
## The presentation look's procedural materials (T-234, ADR 0025 §3). A backend material name maps to one family
## (ballast, concrete, steel, asphalt, grass, gravel, water, timber, rail steel) by the name patterns of
## `presentation_materials.json`. Each family is a shader with world-space noise and no texture file. A name no family
## matches keeps its engineering material: [method for_name] answers null for it.

const TABLE_PATH := "res://addons/coypu_viewport/view_looks/presentation_materials.json"
const SHADER_PATH := "res://addons/coypu_viewport/view_looks/procedural_family.gdshader"

static var _families: Dictionary = {}
static var _shader: Shader
static var _cache: Dictionary = {}


## The family of `name` (for example `&"steel"`), or an empty name when no family matches it.
static func family_of(name: String) -> StringName:
	var table := _table()
	for family: String in table:
		for pattern: String in table[family]["patterns"]:
			if name.match(pattern):
				return StringName(family)
	return &""


## The material of `name`, made once and kept, or null when no family matches it (the caller keeps its engineering material).
static func for_name(name: String) -> Material:
	var family := family_of(name)
	if family.is_empty():
		return null
	if not _cache.has(family):
		_cache[family] = _make(family)
	return _cache[family]


## The families' names, in their index order.
static func families() -> Array[StringName]:
	var table := _table()
	var names: Array[StringName] = []
	for family: String in table:
		names.append(StringName(family))
	names.sort_custom(func(a: StringName, b: StringName) -> bool: return index_of(a) < index_of(b))
	return names


## The shader's `family` index of `family`, or -1 for an unknown name.
static func index_of(family: StringName) -> int:
	var table := _table()
	return int(table[String(family)]["index"]) if table.has(String(family)) else -1


## The names the table leaves to the engineering material on purpose.
static func fallback_patterns() -> PackedStringArray:
	var raw: Array = _load_table().get("fallback", [])
	var out := PackedStringArray()
	for pattern: Variant in raw:
		out.append(String(pattern))
	return out


static func _make(family: StringName) -> ShaderMaterial:
	var entry: Dictionary = _table()[String(family)]
	var material := ShaderMaterial.new()
	if _shader == null:
		_shader = load(SHADER_PATH)
	material.shader = _shader
	var colour: Array = entry["albedo"]
	material.set_shader_parameter("family", int(entry["index"]))
	material.set_shader_parameter("albedo", Color(colour[0], colour[1], colour[2]))
	material.set_shader_parameter("roughness", float(entry["roughness"]))
	material.set_shader_parameter("metallic", float(entry["metallic"]))
	material.set_shader_parameter("variation", float(entry["variation"]))
	return material


static func _table() -> Dictionary:
	if _families.is_empty():
		_families = _load_table().get("families", {})
	return _families


static func _load_table() -> Dictionary:
	var parsed: Variant = JSON.parse_string(FileAccess.get_file_as_string(TABLE_PATH))
	return parsed if parsed is Dictionary else {}
