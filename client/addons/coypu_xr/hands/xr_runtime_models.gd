class_name XrRuntimeModels
extends Node3D
## The runtime's own models of the controllers (T-313, contract 1), drawn by the engine where the OpenXR runtime offers them (Godot's
## `OpenXRRenderModelManager`, project setting `xr/openxr/extensions/render_model`). Where it does not, nothing is made here, and
## [XrHandModel] draws a neutral controller.
##
## The engine's node may only be made while its extension is active: without it, it reports an error each time it moves. So
## [method start] asks first.

const EXTENSION := &"OpenXRRenderModelExtension"

var _models := {XrInput.LEFT: 0, XrInput.RIGHT: 0}
var _managers := {}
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
		manager.render_model_added.connect(func(_model: OpenXRRenderModel) -> void: count(side, 1))
		manager.render_model_removed.connect(func(_model: OpenXRRenderModel) -> void: count(side, -1))
		add_child(manager)
		_managers[side] = manager


func stop() -> void:
	for child in get_children():
		remove_child(child)
		child.free()
	_managers.clear()
	_before_panel = {XrInput.LEFT: false, XrInput.RIGHT: false}
	_models = {XrInput.LEFT: 0, XrInput.RIGHT: 0}


## A model of the hand `side` came (`by` 1) or went (-1).
func count(side: StringName, by: int) -> void:
	_models[side] = maxi(int(_models[side]) + by, 0)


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


## Whether the runtime draws the controller of the hand `side` now.
func draws(side: StringName) -> bool:
	return int(_models[side]) > 0
