class_name XrTableCutWarmup
extends RefCounted
## Makes the shaders of the table's cut ([XrTableCutShaders]) before the table is opened (T-340).
##
## The renderer compiles a shader on its own threads, but whoever draws with it first waits for it, and for many at once that is most of a
## second. So while VR is in another mode the scene is looked through a few nodes a frame, and a material whose shader has no variant yet
## gets one, one at a time with a rest between them. After a pass it starts again, for what was loaded meanwhile.

const NODES_A_FRAME := 8
## Frames between two shaders, and between two passes.
const SHADER_REST := 10
const PASS_REST := 300

var _walk: Array = []
var _known := {}  # the instance ids of the materials seen in this pass
var _rest := 0


## One frame over what is drawn under `world` and the layers beside it, except under `skip`.
func step(world: Node3D, skip: Node) -> void:
	if _rest > 0:
		_rest -= 1
		return
	if _walk.is_empty():
		_known.clear()
		_walk.append(world)
		_walk.append_array(XrTableMode.layers_beside(world))
	for turn in NODES_A_FRAME:
		if _walk.is_empty():
			_rest = PASS_REST
			return
		var node: Variant = _walk.back()
		if not is_instance_valid(node) or node == skip or not node is GeometryInstance3D or not _prepare(node):
			_walk.pop_back()
			if is_instance_valid(node) and node != skip:
				_walk.append_array((node as Node).get_children())
		else:
			_rest = SHADER_REST
			return


## Makes one shader that `drawn` needs; false when it needs none.
func _prepare(drawn: GeometryInstance3D) -> bool:
	if drawn is Label3D or drawn is Sprite3D:
		return false
	var mesh := XrTableCut.mesh_of(drawn)
	var materials: Array[Material] = [drawn.material_overlay, drawn.material_override]
	if drawn.material_override == null and mesh != null:
		for surface in mesh.get_surface_count():
			materials.append(XrTableCut.surface_material(drawn, mesh, surface))
	for material in materials:
		if material != null and not _known.has(material.get_instance_id()):
			_known[material.get_instance_id()] = true
			if XrTableCutShaders.prepare(material):
				return true
	return false
