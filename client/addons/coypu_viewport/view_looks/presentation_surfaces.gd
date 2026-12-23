class_name PresentationSurfaces
extends RefCounted
## The design's own surfaces in the presentation look (T-277, ADR 0025 §3): the track, the junctions, the roads, the corridor, the
## structures and the placed items are built with plain [StandardMaterial3D]s, and in this look each is drawn with its family's pattern
## ([PresentationMaterials]). Until T-277 only the context was.
##
## The look swaps the material of a mesh's surfaces for the material's twin and puts the first back when it changes, so a mesh shared
## by many instances is dressed once and nothing else of it changes. A material is known by its `resource_name` ([method key_of]); one with
## another name, a see-through one, and a stale corridor's keep their own. A twin takes its family's pattern and the colour of the
## material it stands for, or the family's own where the material's is a sign colour of the engineering look (the corridor's).
##
## The meshes under the 3D view are dressed when the look changes, a node added later as it enters the tree, and a mesh whose material was set
## again through [method refresh].

const MATERIALS_META := &"coypu_engineering_materials"
const OVERRIDE_META := &"coypu_engineering_override"
## The name an item's or a structure's material starts with; the rest is the backend's material name.
const OBJECT_PREFIX := "ObjectMaterial_"
const JUNCTION_PREFIX := "Junction_"
const TRACK_PREFIX := "TrackMaterial_"
const CORRIDOR_PREFIX := "CorridorMaterial_"
const _TRACK_NAMES := {"road": "asphalt"}
## The corridor codes' materials: what the ground of each is made of.
const _CORRIDOR_NAMES := {
	"top": "grass", "slope": "grass", "berm": "grass", "ditch": "grass", "formation": "gravel", "ballast": "ballast",
}

static var _on := false
static var _twins: Dictionary = {}


## Dresses every mesh under `root` for `look`, or gives them their own materials back. A repeat of the same look does nothing.
static func apply(look: StringName, root: Node) -> void:
	var on := look == ViewState.PRESENTATION
	if on == _on:
		return
	_on = on
	for kind: String in ["MeshInstance3D", "MultiMeshInstance3D"]:
		for node: Node in root.find_children("*", kind, true, false):
			dress_node(node)


## Whether the last look applied draws the patterns.
static func is_on() -> bool:
	return _on


## Dresses the mesh of `node` and its override, or undresses them, as the look asks. For a node that draws no mesh it does nothing.
static func dress_node(node: Node) -> void:
	var geometry := node as GeometryInstance3D
	if geometry == null:
		return
	if geometry is MeshInstance3D:
		dress((geometry as MeshInstance3D).mesh)
	elif geometry is MultiMeshInstance3D and (geometry as MultiMeshInstance3D).multimesh != null:
		dress((geometry as MultiMeshInstance3D).multimesh.mesh)
	if _on and geometry.material_override is StandardMaterial3D:
		var twin := twin_of(geometry.material_override)
		if twin != null:
			geometry.set_meta(OVERRIDE_META, geometry.material_override)
			geometry.material_override = twin
	elif not _on and geometry.has_meta(OVERRIDE_META):
		geometry.material_override = geometry.get_meta(OVERRIDE_META)
		geometry.remove_meta(OVERRIDE_META)


## Dresses `mesh`'s surfaces, or undresses them, as the look asks.
static func dress(mesh: Mesh) -> void:
	if mesh == null or not mesh is ArrayMesh:
		return
	if not _on:
		if mesh.has_meta(MATERIALS_META):
			var own: Array = mesh.get_meta(MATERIALS_META)
			mesh.remove_meta(MATERIALS_META)
			for surface in mini(own.size(), mesh.get_surface_count()):
				if own[surface] != null:
					mesh.surface_set_material(surface, own[surface])
		return
	if mesh.has_meta(MATERIALS_META):
		return
	var kept: Array = []
	var any := false
	for surface in mesh.get_surface_count():
		var twin := twin_of(mesh.surface_get_material(surface))
		kept.append(mesh.surface_get_material(surface) if twin != null else null)
		if twin != null:
			mesh.surface_set_material(surface, twin)
			any = true
	if any:
		mesh.set_meta(MATERIALS_META, kept)


## Dresses one surface of `mesh` that got its own material back while the look is on: a material of the project (T-278) stood in for it.
static func dress_surface(mesh: Mesh, surface: int) -> void:
	var own := mesh.surface_get_material(surface)
	var twin := twin_of(own) if _on else null
	if twin == null:
		return
	var kept: Array = (mesh.get_meta(MATERIALS_META, []) as Array).duplicate()
	kept.resize(mesh.get_surface_count())
	kept[surface] = own
	mesh.surface_set_material(surface, twin)
	mesh.set_meta(MATERIALS_META, kept)


## Dresses `mesh` after its materials were set again: what it was built with is what they are now.
static func refresh(mesh: Mesh) -> void:
	if mesh != null and mesh.has_meta(MATERIALS_META):
		mesh.remove_meta(MATERIALS_META)
	dress(mesh)


## The backend's material name `material` stands for, or an empty string for a material the look leaves alone.
static func key_of(material: Material) -> String:
	var name := material.resource_name if material != null else ""
	if name.begins_with(OBJECT_PREFIX):
		return name.trim_prefix(OBJECT_PREFIX)
	if name.begins_with(JUNCTION_PREFIX):
		return name.trim_prefix(JUNCTION_PREFIX)
	if name.begins_with(TRACK_PREFIX):
		var track := name.trim_prefix(TRACK_PREFIX).get_slice("_", 0).to_lower()
		return _TRACK_NAMES.get(track, track)
	if name.begins_with(CORRIDOR_PREFIX) and name.ends_with("_Current"):
		return _CORRIDOR_NAMES.get(name.trim_prefix(CORRIDOR_PREFIX).trim_suffix("_Current"), "")
	return ""


## The patterned material that stands for `material`, made once for each family, colour and form, or null when it keeps its own.
static func twin_of(material: Material) -> ShaderMaterial:
	var own := material as StandardMaterial3D
	if own == null or own.transparency != BaseMaterial3D.TRANSPARENCY_DISABLED:
		return null
	var name := key_of(own)
	var family := PresentationMaterials.family_of(name)
	if name.is_empty() or family.is_empty():
		return null
	var of_family := own.resource_name.begins_with(CORRIDOR_PREFIX)
	var two_sided := own.cull_mode == BaseMaterial3D.CULL_DISABLED
	var grow := own.grow_amount if own.grow else 0.0
	var key := "%s|%s|%s|%.3f" % [name, "" if of_family else own.albedo_color.to_html(), two_sided, grow]
	if not _twins.has(key):
		var twin := PresentationMaterials.made(name, two_sided)
		if not of_family:
			twin.set_shader_parameter("albedo", own.albedo_color)
		twin.set_shader_parameter("grow_m", grow)
		_twins[key] = twin
	return _twins[key]
