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


func stop() -> void:
	for child in get_children():
		remove_child(child)
		child.free()
	_models = {XrInput.LEFT: 0, XrInput.RIGHT: 0}


## A model of the hand `side` came (`by` 1) or went (-1).
func count(side: StringName, by: int) -> void:
	_models[side] = maxi(int(_models[side]) + by, 0)


## Whether the runtime draws the controller of the hand `side` now.
func draws(side: StringName) -> bool:
	return int(_models[side]) > 0
