class_name XrRuntimeModels
extends Node3D
## The runtime's own models of the controllers (T-313, contract 1), drawn by the engine where the OpenXR runtime offers them (Godot's
## `OpenXRRenderModelManager`, project setting `xr/openxr/extensions/render_model`). Where it does not, nothing is made here, and
## [XrHandModel] draws a neutral controller.
##
## A label points at the button that is drawn (T-326): the runtime's model names its moving parts, and [method buttons_of] finds each control
## by its name. A model on which a control is not found is not drawn, and our own controller, whose places are known, stands in for it.
##
## The engine's node may only be made while its extension is active: without it, it reports an error each time it moves. So
## [method start] asks first.

const LOOKS := 90
const EXTENSION := &"OpenXRRenderModelExtension"

## The words that name a control in a part's name, as a whole word. The lower and the upper button go by their letters, which the hand decides.
const NAMES := {
	XrActions.TRIGGER: ["trigger"], XrActions.GRIP: ["grip", "squeeze"], XrActions.STICK: ["stick", "thumbstick", "joystick"],
	XrActions.LOWER: [], XrActions.UPPER: [], XrActions.MENU: ["menu"],
}

var _models := {XrInput.LEFT: 0, XrInput.RIGHT: 0}
var _managers := {}
var _nodes := {XrInput.LEFT: {}, XrInput.RIGHT: {}}  # side -> control -> [Node3D, its middle in its own frame], all of them or none
var _roots := {XrInput.LEFT: null, XrInput.RIGHT: null}  # what the models of each hand are under
var _looks := {XrInput.LEFT: 0, XrInput.RIGHT: 0}  # how often the buttons are still looked for
var _before_panel := {XrInput.LEFT: false, XrInput.RIGHT: false}


## Whether the engine and the runtime offer models now.
static func offered(interface: XRInterface) -> bool:
	if not interface is OpenXRInterface or not interface.is_initialized() or not Engine.has_singleton(EXTENSION):
		return false
	return bool(Engine.get_singleton(EXTENSION).call(&"is_active"))


## Makes the engine's model node of each hand, when `interface` offers models and `wanted`. The models are placed in the tracking space, so
## this node is a child of the rig with an identity transform.
func start(interface: XRInterface, wanted: bool) -> void:
	stop()
	if not wanted or not offered(interface):
		return
	for side: StringName in XrInput.SIDES:
		var manager := OpenXRRenderModelManager.new()
		manager.tracker = OpenXRRenderModelManager.RENDER_MODEL_TRACKER_LEFT_HAND if side == XrInput.LEFT \
				else OpenXRRenderModelManager.RENDER_MODEL_TRACKER_RIGHT_HAND
		manager.render_model_added.connect(func(_model: OpenXRRenderModel) -> void: count(side, 1, manager))
		manager.render_model_removed.connect(func(_model: OpenXRRenderModel) -> void: count(side, -1, manager))
		add_child(manager)
		_managers[side] = manager


func stop() -> void:
	for child in get_children():
		remove_child(child)
		child.free()
	_managers.clear()
	_before_panel = {XrInput.LEFT: false, XrInput.RIGHT: false}
	_models = {XrInput.LEFT: 0, XrInput.RIGHT: 0}
	_nodes = {XrInput.LEFT: {}, XrInput.RIGHT: {}}


## A model of the hand `side` came (`by` 1) or went (-1), under `root`.
func count(side: StringName, by: int, root: Node3D) -> void:
	_models[side] = maxi(int(_models[side]) + by, 0)
	_roots[side] = root
	_looks[side] = LOOKS if int(_models[side]) > 0 else 0
	_nodes[side] = {}
	_look_for_buttons(side)


## Finds the buttons of the hand `side`, or tries again in the next frames: a model may be put together only after it was announced.
func _look_for_buttons(side: StringName) -> void:
	var root: Variant = _roots[side]
	if int(_looks[side]) == 0 or not is_instance_valid(root):
		return
	_looks[side] -= 1
	_nodes[side] = buttons_of(root, side)
	(root as Node3D).visible = not (_nodes[side] as Dictionary).is_empty()
	if (root as Node3D).visible:
		_looks[side] = 0
	elif int(_looks[side]) == 0:
		print("XrRuntimeModels: the runtime's %s controller does not name its buttons; Builder's own is drawn" % side)


## The part of the model under `root` that each control of the hand `side` is, by the parts' names; empty when a control is missing.
static func buttons_of(root: Node, side: StringName) -> Dictionary:
	var out := {}
	for part: Node3D in root.find_children("*", "Node3D", true, false):
		var control := control_named(part.name, side)
		if control.is_empty() or out.has(control):
			continue
		var box := _box_of(part)
		if box.has_surface():
			out[control] = [part, box.get_center()]
	for control: StringName in XrActions.CONTROLS:
		if not out.has(control) and (control != XrActions.MENU or side == XrInput.LEFT):
			return {}
	return out


## The control a part named `part` is, or empty for another part or a name that fits more than one.
static func control_named(part: String, side: StringName) -> StringName:
	var words := part.to_snake_case().replace("-", "_").replace(" ", "_").replace(".", "_").split("_", false)
	var found: Array[StringName] = []
	for control: StringName in NAMES:
		var names: Array = NAMES[control]
		if control == XrActions.LOWER:
			names = ["x"] if side == XrInput.LEFT else ["a"]
		elif control == XrActions.UPPER:
			names = ["y"] if side == XrInput.LEFT else ["b"]
		if names.any(func(word: String) -> bool: return words.has(word)):
			found.append(control)
	return found[0] if found.size() == 1 else &""


## The middle of each control of the runtime's controller of the hand `side`, in the tracking space; empty when it is not drawn.
func places(side: StringName) -> Dictionary:
	var out := {}
	for control: StringName in _nodes[side]:
		var part: Variant = _nodes[side][control][0]
		if not is_instance_valid(part) or not (part as Node3D).is_inside_tree():
			return {}
		out[control] = global_transform.affine_inverse() * (part as Node3D).global_transform * (_nodes[side][control][1] as Vector3)
	return out


## The box of the meshes at and under `part`, in its own frame.
static func _box_of(part: Node3D) -> AABB:
	var box := AABB()
	var meshes: Array[Node] = part.find_children("*", "MeshInstance3D", true, false)
	if part is MeshInstance3D:
		meshes.append(part)
	for each: MeshInstance3D in meshes:
		if each.mesh == null:
			continue
		var pose := Transform3D.IDENTITY
		var node: Node3D = each
		while node != part:
			pose = node.transform * pose
			node = node.get_parent() as Node3D
		var own := pose * each.mesh.get_aabb()
		box = own if not box.has_surface() else box.merge(own)
	return box


## Whether the runtime's controller of the hand `side` is between the eyes and the panel, and so drawn over it, as [XrHandModel] is.
func set_before_panel(side: StringName, on: bool) -> void:
	if bool(_before_panel[side]) == on or not draws(side) or not _managers.has(side):
		return
	_before_panel[side] = on
	for node: MeshInstance3D in (_managers[side] as Node).find_children("*", "MeshInstance3D", true, false):
		for surface in node.get_surface_override_material_count():
			node.set_surface_override_material(surface, over_panel(node.mesh.surface_get_material(surface)) if on else null)


## `material` for a controller before the panel: drawn after it, still with depth. Null for a material that is not the engine's standard
## one, which is left as it is.
static func over_panel(material: Material) -> Material:
	if not material is BaseMaterial3D:
		return null
	var over := material.duplicate() as BaseMaterial3D
	over.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	over.depth_draw_mode = BaseMaterial3D.DEPTH_DRAW_ALWAYS
	over.render_priority = XrHandModel.BEFORE_PANEL
	return over


## Whether the runtime draws the controller of the hand `side` now. The rig asks once a frame.
func draws(side: StringName) -> bool:
	_look_for_buttons(side)
	return int(_models[side]) > 0 and not (_nodes[side] as Dictionary).is_empty()
