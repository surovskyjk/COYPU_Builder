class_name TexturedMaterials
extends Node
## Materials with images on what the 3D views draw (T-278, contract items 2 and 3).
##
## The project maps material names to definitions (`material.list`), and a placed object may have its own. Every mesh surface keeps the
## material it was built with, and where a definition stands in for that material's name, the definition's one shared [ShaderMaterial] is
## drawn in its place; without one, the first material is back. So with no override everything looks as before, and one material serves
## both looks: the engineering look draws its colour image, the presentation look all its images.
##
## [method dress] is the one place a surface's material is chosen. It is run on a mesh as it is built, on a node as it enters the tree, and
## on every mesh when the materials, the look or the X-ray view change. It may be run any number of times.
##
## `coypu_library` owns the node; there is one at a time, and the static functions reach it.

## The materials were read again and are drawn.
signal changed()
## No read of the materials is running any more.
signal read_settled()

const OPAQUE := preload("res://addons/coypu_viewport/view_looks/textured_surface.gdshader")
const CLEAR := preload("res://addons/coypu_viewport/view_looks/textured_surface_clear.gdshader")
## On a mesh: the material each surface had before a definition stood in for it.
const BELOW_META := &"coypu_textured_below"
## On a node: the material override it had before.
const OVERRIDE_META := &"coypu_textured_override"
## On a mesh of an object with its own materials: `{material name or "*": definition SHA-256}`.
const OWN_META := &"coypu_own_materials"
## On a material: the names it is looked up by, first to last, where its resource name does not say it.
const NAMES_META := &"coypu_material_names"
## On a material made here: true.
const MARK := &"coypu_textured"
const OBJECT_PREFIX := PresentationSurfaces.OBJECT_PREFIX
const JUNCTION_PREFIX := PresentationSurfaces.JUNCTION_PREFIX
const TRACK_PREFIX := PresentationSurfaces.TRACK_PREFIX
const CORRIDOR_PREFIX := PresentationSurfaces.CORRIDOR_PREFIX
## The presentation look's own metas (T-277): the materials a patterned mesh and a patterned node were built with.
const PATTERNED_META := PresentationSurfaces.MATERIALS_META
const PATTERNED_OVERRIDE_META := PresentationSurfaces.OVERRIDE_META
const ALL := "*"
const WORLD := 0
const SURFACE := 1
const ITEM := 2
const BOX := 3
const _CORRIDOR_ELSE := {"top": "grass", "slope": "grass", "berm": "grass", "ditch": "grass", "formation": "gravel"}

static var _active: TexturedMaterials

var _request := Callable()
var _store := TextureStore.new()
var _definitions := {}  # sha -> MaterialDTO
var _overrides := {}  # material name -> sha
var _names: Array = []
var _materials := {}  # "sha|mapping|grow" -> ShaderMaterial
var _own := {}  # "mesh id|signature" -> ArrayMesh
var _revision := -1
var _reading := false
var _read_again := false
var _dressed := false


func _init() -> void:
	name = "TexturedMaterials"


func setup(request: Callable) -> void:
	set_request(request)
	Origin.origin_shifted.connect(_on_origin_shifted)
	Origin.base_point_changed.connect(func(_e: float, _n: float, _h: float) -> void: _on_origin_shifted(Vector3.ZERO))
	EventBus.view_changed.connect(_on_view_changed)


func set_request(request: Callable) -> void:
	_request = request
	_store.set_request(request)


func _enter_tree() -> void:
	_active = self
	get_tree().node_added.connect(_on_node_added)


func _exit_tree() -> void:
	get_tree().node_added.disconnect(_on_node_added)
	if _active == self:
		clear()
		_active = null


static func active() -> TexturedMaterials:
	return _active


func store() -> TextureStore:
	return _store


## The project's materials, by name.
func definitions() -> Array:
	var found := _definitions.values()
	found.sort_custom(func(a: Dictionary, b: Dictionary) -> bool: return String(a["name"]).naturalnocasecmp_to(String(b["name"])) < 0)
	return found


func definition(sha: String) -> Dictionary:
	return _definitions.get(sha, {})


func overrides() -> Dictionary:
	return _overrides


## The material names an override is offered for.
func names() -> Array:
	return _names


func revision() -> int:
	return _revision


## How many shared materials there are: one for each definition in use, mapping and offset of the surface.
func material_count() -> int:
	return _materials.size()


## Coroutine. Reads the project's materials and draws them. A call while one runs reads once more after it, and returns after that.
func refresh() -> void:
	if _reading:
		_read_again = true
		await read_settled
		return
	_reading = true
	while true:
		_read_again = false
		var envelope: IpcEnvelope = await _request.call("material.list", {})
		if envelope != null and envelope.type == "res":
			await show_materials(envelope.result)
		if not _read_again:
			break
	_reading = false
	read_settled.emit()


## Coroutine. Draws the materials of a `material.list` reply: the images of those in use first, then every mesh at once.
func show_materials(listed: Dictionary) -> void:
	var next := {}
	var images := {}
	for item: Dictionary in listed.get("materials", []):
		var sha := String(item["sha256"])
		next[sha] = item
		if (item.get("names", []) as Array).is_empty() and int(item.get("objects", 0)) == 0:
			continue
		for image: Dictionary in item.get("images", []):
			images[TextureStore.key_of(String(image["role"]), String(image["sha256"]))] = image
	_revision = int(listed.get("revision", _revision))
	await _store.keep(images)
	_definitions = next
	_overrides = (listed.get("overrides", {}) as Dictionary).duplicate()
	_names = listed.get("names", [])
	for key: String in _materials.keys():
		if not _definitions.has(key.get_slice("|", 0)):
			_materials.erase(key)
		else:
			_fill(_materials[key], _definitions[key.get_slice("|", 0)])
	dress_all()
	changed.emit()


## Forgets the materials and gives every mesh its own back.
func clear() -> void:
	_definitions = {}
	_overrides = {}
	dress_all()
	_materials.clear()
	_own.clear()
	_store.keep({})


# --- what a surface is drawn with ---------------------------------------------------------------------------

## The names `material` is looked up by, first to last; none for a material no definition may stand in for: a stale corridor's, a
## see-through one of the design, one without a name.
static func names_of(material: Material) -> PackedStringArray:
	if material == null:
		return PackedStringArray()
	if material.has_meta(NAMES_META):
		return material.get_meta(NAMES_META)
	var own := material as StandardMaterial3D
	if own == null:
		return PackedStringArray()
	var given := own.resource_name
	if given.begins_with(OBJECT_PREFIX):
		return PackedStringArray([given.trim_prefix(OBJECT_PREFIX)])
	if own.transparency != BaseMaterial3D.TRANSPARENCY_DISABLED:
		return PackedStringArray()
	if given.begins_with(TRACK_PREFIX):
		var part := given.trim_prefix(TRACK_PREFIX).get_slice("_", 0).to_lower()
		return PackedStringArray([part, "asphalt"]) if part == "road" else PackedStringArray([part])
	if given.begins_with(JUNCTION_PREFIX):
		var role := given.trim_prefix(JUNCTION_PREFIX)
		return PackedStringArray([role, "sleeper"]) if role == "bearer" else PackedStringArray([role])
	if given.begins_with(CORRIDOR_PREFIX) and given.ends_with("_Current"):
		var code := given.trim_prefix(CORRIDOR_PREFIX).trim_suffix("_Current")
		return PackedStringArray([code, _CORRIDOR_ELSE[code]]) if _CORRIDOR_ELSE.has(code) else PackedStringArray([code])
	return PackedStringArray()


## The definition that stands in for `material`, or "" for none: the object's own first, for the name and then for all its parts, then
## the project's by the material's names.
func sha_for(material: Material, own: Dictionary = {}) -> String:
	var names := names_of(material)
	for material_name in names:
		if own.has(material_name):
			return String(own[material_name])
	if own.has(ALL):
		return String(own[ALL])
	for material_name in names:
		if _overrides.has(material_name):
			return String(_overrides[material_name])
	return ""


## How a definition's images lie on a surface of `material`: an item has no stations, so `surface` is `item` there; a surface of the track,
## the roads or the corridor has no frame of its own, so `item` is `world` there.
static func mapping_for(material: Material, wanted: String) -> int:
	var of_track := material.resource_name.begins_with(TRACK_PREFIX) or material.resource_name.begins_with(JUNCTION_PREFIX)
	if not of_track and (material.has_meta(NAMES_META) or material.resource_name.begins_with(OBJECT_PREFIX)):
		return WORLD if wanted == "world" else ITEM
	return SURFACE if wanted == "surface" else WORLD


## The shared material of the definition `sha` for a mapping and the offset `grow_m` of the surface, made once.
func material_of(sha: String, mapping: int, grow_m: float = 0.0) -> ShaderMaterial:
	var key := "%s|%d|%.3f" % [sha, mapping, grow_m]
	if not _materials.has(key):
		var made := ShaderMaterial.new()
		made.set_meta(MARK, true)
		made.set_shader_parameter("mapping", mapping)
		made.set_shader_parameter("grow_m", grow_m)
		_fill(made, _definitions[sha])
		_materials[key] = made
	return _materials[key]


func _fill(material: ShaderMaterial, item: Dictionary) -> void:
	var held := {}
	var mean := Color.WHITE
	for image: Dictionary in item.get("images", []):
		var role := String(image["role"])
		held[role] = _store.texture(role, String(image["sha256"]))
		if role == TextureStore.COLOUR:
			mean = _store.mean(role, String(image["sha256"]))
	paint(material, item, held, mean)
	material.set_shader_parameter("detail", 1.0 if Session.view().look() == ViewState.PRESENTATION else 0.0)
	material.set_shader_parameter("world_shift", shift_for(Origin.render_origin(), float(item.get("size_m", 1.0))))


## Sets `material` to the definition `item` (a `material.list` entry) with its `textures` by role, a missing or null one left out, and the
## `mean` colour of its colour image. All images are drawn, on no render origin; [method material_of] sets both for the 3D views.
static func paint(material: ShaderMaterial, item: Dictionary, textures: Dictionary, mean: Color) -> void:
	var colour: Array = item.get("base_colour", [1.0, 1.0, 1.0])
	material.resource_name = "Textured_%s" % String(item.get("name", ""))
	material.shader = CLEAR if float(item.get("opacity", 1.0)) < 1.0 else OPAQUE
	material.set_shader_parameter("base_colour", Color(float(colour[0]), float(colour[1]), float(colour[2])))
	for key: String in ["roughness", "metallic", "opacity", "glow", "size_m"]:
		material.set_shader_parameter(key, float(item.get(key, 1.0)))
	for role: String in [TextureStore.COLOUR, TextureStore.NORMAL, TextureStore.ROUGHNESS]:
		var texture: Texture2D = textures.get(role)
		material.set_shader_parameter("has_" + role, texture != null)
		material.set_shader_parameter(role + "_image", texture)
	material.set_shader_parameter("mean_colour", mean)
	material.set_shader_parameter("detail", 1.0)


## The render origin modulo the length of the image, in float64: what the shader adds to a render position so that the image stays on its
## place in the project.
static func shift_for(origin: PackedFloat64Array, size_m: float) -> Vector3:
	return Vector3(fposmod(origin[0], size_m), fposmod(origin[1], size_m), fposmod(origin[2], size_m))


# --- dressing meshes and nodes ------------------------------------------------------------------------------

## Draws the surfaces of `mesh` with the definitions that stand in for their materials, or with their own.
static func dress(mesh: Mesh) -> void:
	if _active != null:
		_active.dress_mesh(mesh)


func dress_mesh(mesh: Mesh) -> void:
	if mesh == null or not mesh is ArrayMesh:
		return
	var below: Array = mesh.get_meta(BELOW_META, [])
	if below.is_empty() and _overrides.is_empty() and not mesh.has_meta(OWN_META):
		return
	var own: Dictionary = mesh.get_meta(OWN_META, {})
	var kept: Array = []
	var any := false
	for surface in mesh.get_surface_count():
		var current := mesh.surface_get_material(surface)
		var base: Material = current
		if _is_ours(current):
			base = below[surface] if surface < below.size() else null
		var wanted := _stand_in(base, _named(mesh, surface, base), own)
		kept.append(base if wanted != null else null)
		var drawn: Material = wanted if wanted != null else base
		if drawn != current:
			mesh.surface_set_material(surface, drawn)
			if wanted == null:
				PresentationSurfaces.dress_surface(mesh, surface)
		any = any or wanted != null
	if any:
		mesh.set_meta(BELOW_META, kept)
		_dressed = true
	elif mesh.has_meta(BELOW_META):
		mesh.remove_meta(BELOW_META)


## The material names of the surfaces of `mesh`, as it was built.
static func mesh_names(mesh: Mesh) -> PackedStringArray:
	var out := PackedStringArray()
	if mesh == null:
		return out
	var below: Array = mesh.get_meta(BELOW_META, [])
	for surface in mesh.get_surface_count():
		var base := mesh.surface_get_material(surface)
		if _is_ours(base):
			base = below[surface]
		var names := names_of(_named(mesh, surface, base))
		if not names.is_empty() and not out.has(names[0]):
			out.append(names[0])
	return out


## Draws `instance` with the materials its mesh was built with, whatever stands in for them: a picture that outlives the project's
## materials, as the library's thumbnails do, must not show them.
static func show_built(instance: MeshInstance3D) -> void:
	var below: Array = instance.mesh.get_meta(BELOW_META, [])
	for surface in instance.mesh.get_surface_count():
		if _is_ours(instance.mesh.surface_get_material(surface)):
			instance.set_surface_override_material(surface, below[surface])


static func _is_ours(material: Material) -> bool:
	return material != null and material.has_meta(MARK)


## The material whose name counts for a surface drawn with `base`: the one it was built with, where the presentation look draws a pattern in
## its place, else `base` itself.
static func _named(mesh: Mesh, surface: int, base: Material) -> Material:
	var built: Array = mesh.get_meta(PATTERNED_META, [])
	return built[surface] if surface < built.size() and built[surface] != null else base


func _stand_in(base: Material, named: Material, own: Dictionary = {}) -> ShaderMaterial:
	var sha := sha_for(named, own)
	if sha.is_empty() or not _definitions.has(sha) or base == null:
		return null
	var standard := named as StandardMaterial3D
	var grow := standard.grow_amount if standard != null and standard.grow else 0.0
	return material_of(sha, mapping_for(named, String((_definitions[sha] as Dictionary).get("mapping", "world"))), grow)


## The same for a node: its mesh, and its material override. The sleepers of the track fade by their own shader, which a definition's
## material replaces, but for the X-ray view.
func dress_node(node: Node) -> void:
	var geometry := node as GeometryInstance3D
	if geometry == null:
		return
	if geometry is MeshInstance3D:
		dress_mesh((geometry as MeshInstance3D).mesh)
	elif geometry is MultiMeshInstance3D and (geometry as MultiMeshInstance3D).multimesh != null:
		dress_mesh((geometry as MultiMeshInstance3D).multimesh.mesh)
	var base := geometry.material_override
	if _is_ours(base):
		base = geometry.get_meta(OVERRIDE_META, null)
	if base == null:
		return
	var wanted: ShaderMaterial = null
	if geometry is SleeperField:
		var sha := String(_overrides.get("sleeper", ""))
		if _definitions.has(sha) and Session.view().mode() != ViewState.XRAY:
			var by_item := String((_definitions[sha] as Dictionary).get("mapping", "world")) != "world"
			wanted = material_of(sha, BOX if by_item else WORLD)
	else:
		var built: Material = geometry.get_meta(PATTERNED_OVERRIDE_META, base)
		var sha := sha_for(built) if built.has_meta(NAMES_META) else ""
		if _definitions.has(sha):
			wanted = material_of(sha, WORLD)
	if wanted != null:
		geometry.set_meta(OVERRIDE_META, base)
		geometry.material_override = wanted
		_dressed = true
	elif geometry.has_meta(OVERRIDE_META):
		geometry.material_override = base
		geometry.remove_meta(OVERRIDE_META)
		PresentationSurfaces.dress_node(geometry)


## Dresses every mesh of the tree again; nothing where no definition is in use and none was.
func dress_all() -> void:
	if not is_inside_tree() or (not _dressed and _overrides.is_empty() and _own.is_empty()):
		return
	_dressed = false
	for mesh: ArrayMesh in _own.values():
		dress_mesh(mesh)
	for kind: String in ["MeshInstance3D", "MultiMeshInstance3D"]:
		for node: Node in get_tree().root.find_children("*", kind, true, false):
			dress_node(node)


## The mesh an object with its own materials `own` is drawn with: `mesh` with the same surfaces, dressed for it, one for all the objects
## that share the mesh and the materials. `mesh` itself for an object without any.
static func own_mesh(mesh: ArrayMesh, own: Dictionary) -> ArrayMesh:
	if mesh == null or own.is_empty() or _active == null:
		return mesh
	return _active._own_mesh(mesh, own)


## Gives `mesh`, which one object alone is drawn with, that object's own materials; an empty `own` takes them away.
static func wear(mesh: Mesh, own: Dictionary) -> void:
	if mesh == null or own == mesh.get_meta(OWN_META, {}):
		return
	if own.is_empty():
		mesh.remove_meta(OWN_META)
	else:
		mesh.set_meta(OWN_META, own.duplicate())
	dress(mesh)


func _own_mesh(mesh: ArrayMesh, own: Dictionary) -> ArrayMesh:
	var key := "%d|%s" % [mesh.get_instance_id(), signature(own)]
	if not _own.has(key):
		_drop_unused()
		var made := mesh.duplicate() as ArrayMesh
		for meta: StringName in mesh.get_meta_list():
			made.set_meta(meta, mesh.get_meta(meta))
		made.set_meta(OWN_META, own.duplicate())
		_own[key] = made
	dress_mesh(_own[key])
	return _own[key]


## An object's own materials as one text, in the order of the names.
static func signature(own: Dictionary) -> String:
	var parts := PackedStringArray()
	for key: String in own:
		parts.append("%s=%s" % [key, own[key]])
	parts.sort()
	return ",".join(parts)


## Forgets the meshes of objects with their own materials that no object is drawn with any more: this dictionary and the variable here
## hold the last two references.
func _drop_unused() -> void:
	for key: String in _own.keys():
		var held: ArrayMesh = _own[key]
		if held.get_reference_count() <= 2:
			_own.erase(key)


func _on_node_added(node: Node) -> void:
	if node is GeometryInstance3D and not (_overrides.is_empty() and _own.is_empty()):
		_dress_later.call_deferred(node.get_instance_id())


func _dress_later(id: int) -> void:
	var node := instance_from_id(id) as Node
	if node != null and node.is_inside_tree():
		dress_node(node)


func _on_origin_shifted(_delta: Vector3) -> void:
	for key: String in _materials:
		var item: Dictionary = _definitions.get(key.get_slice("|", 0), {})
		(_materials[key] as ShaderMaterial).set_shader_parameter("world_shift", shift_for(Origin.render_origin(), float(item.get("size_m", 1.0))))


func _on_view_changed() -> void:
	var detail := 1.0 if Session.view().look() == ViewState.PRESENTATION else 0.0
	for material: ShaderMaterial in _materials.values():
		material.set_shader_parameter("detail", detail)
	dress_all.call_deferred()
