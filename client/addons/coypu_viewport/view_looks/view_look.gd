class_name ViewLook
extends RefCounted
## The 3D view's look (T-234, ADR 0025 §3): applies a [ViewState] look to the environment, the sun light, the 3D [SubViewport],
## the terrain's ground colour and the editing overlays. It changes how the scene is drawn and never its content: no node is
## added or removed, no request is sent, and geometry is untouched.
##
## Every property a look sets is owned by all three looks, so switching back restores it exactly ([method snapshot] reads them
## all; the tests compare the snapshots field by field). `engineering` writes today's values, and `vr` is a copy of `engineering`
## until T-237 fills it in.

## The layer the editing overlays draw on: the ghosts, handles and gizmos already set their `layers` to it (see GhostLine.RENDER_LAYER).
## A camera without this bit draws none of them. The overlays' own `visible` is never written (T-234).
const OVERLAY_LAYER := 1 << 19
const OVERLAY_GROUP := &"coypu_editing_overlay"
## The finished-ground layer the presentation look shows (the corridor's top surface, ADR 0025 §3).
const FINISHED_GROUND_LAYER := "corridor.top"
## The global shader parameter the terrain reads: 1 in presentation (the grass family's ground), 0 in every other look.
const GROUND_PARAM := &"coypu_presentation_ground"

const ENGINEERING_BACKGROUND := Color(0.09, 0.1, 0.12, 1)
const ENGINEERING_ATLAS := 2048
const PRESENTATION_ATLAS := 4096
const PRESENTATION_SHADOW_MODE := DirectionalLight3D.SHADOW_PARALLEL_4_SPLITS
const PRESENTATION_SOFT_SHADOW := 0.6
## The directional shadow's reach (T-234, round 5): the orbit frames lie mostly beyond Godot's 100 m default, so the buildings cast
## no ground shadow there. Presentation reaches 600 m; engineering keeps the default. The splits are fractions of the reach.
const PRESENTATION_SHADOW_MAX_M := 600.0
const ENGINEERING_SHADOW_MAX_M := 100.0
const PRESENTATION_SHADOW_SPLITS := Vector3(0.1, 0.2, 0.5)
const ENGINEERING_SHADOW_SPLITS := Vector3(0.1, 0.2, 0.5)
## The presentation sky's lower hemisphere (T-234, round 5): a muted earth-green near the grass family's mean, so the band past the
## loaded terrain reads as distant ground. The sky is presentation-only; engineering draws none.
const PRESENTATION_GROUND_COLOUR := Color(0.5, 0.7, 0.3, 1.0)
const PRESENTATION_SSR_STEPS := 64
## The presentation ambient (T-234, round 5): a colour tinted to the sky, at this energy. The sky ambient (AMBIENT_SOURCE_SKY) lit no
## shaded face in the Kralupy noon cab, at energies 0, 2 and 6 alike, so the sky is not its source here. At this energy a shaded
## building face is about half its sunlit face in linear light (criterion 2 asks for a quarter).
const PRESENTATION_AMBIENT_ENERGY := 0.5
const PRESENTATION_AMBIENT_COLOUR := Color(0.55, 0.62, 0.72, 1.0)
## The sun's elevation at and above which the sun light has its full energy; below it the energy falls to zero at the horizon.
const SUN_FULL_ENERGY_DEG := 25.0
## The tone-mapping exposure by sun elevation (a fixed table, ADR 0025 §3): (elevation below, exposure). Tuned on the Kralupy
## captures (T-234); the noon row is the cab frame's and must not move without a capture.
const EXPOSURE_TABLE: Array[Vector2] = [Vector2(0.0, 3.8), Vector2(10.0, 3.2), Vector2(30.0, 2.6), Vector2(90.0, 2.1)]
## The meta key the sun light keeps its elevation under (set by SunLight, read here for the exposure).
const ELEVATION_META := &"elevation_deg"
## The far LOD distances' scale per look (T-234, contract 4): the track's sleeper and chunk distances and the context range double.
const PRESENTATION_LOD_SCALE := 2.0

## The finished-ground layer's visibility before the presentation look showed it, restored when the look changes back.
static var _finished_ground_before: Variant = null
static var _physical_sky: Sky
static var _ground_registered := false
static var _ground := 0.0
static var _global_seam := Callable()
static var _lod_scale := 1.0


## Registers the ground global once per process, at runtime (the project file is not touched). The terrain shader needs it.
static func register_ground_global() -> void:
	if _ground_registered:
		return
	_ground_registered = true
	RenderingServer.global_shader_parameter_add(GROUND_PARAM, RenderingServer.GLOBAL_VAR_TYPE_FLOAT, 0.0)


## Test seam (T-234): receives `(name, value)` instead of the renderer, so a test reads what a look sets. Empty in the application.
static func set_global_seam(seam: Callable) -> void:
	_global_seam = seam


## The ground value the last look set (0 in engineering, 1 in presentation).
static func ground_value() -> float:
	return _ground


## Applies `look` to `env`, `sun`, `viewport` and the ground global (T-234). Every property the look owns is set, so a switch back
## restores the previous look exactly.
static func apply(look: StringName, env: WorldEnvironment, sun: DirectionalLight3D, viewport: SubViewport) -> void:
	if env.environment == null:
		env.environment = Environment.new()
	register_ground_global()
	if look == ViewState.PRESENTATION:
		_apply_presentation(env.environment, sun, viewport)
	else:
		_apply_engineering(env.environment, sun, viewport)
	_set_ground(1.0 if look == ViewState.PRESENTATION else 0.0)
	_lod_scale = PRESENTATION_LOD_SCALE if look == ViewState.PRESENTATION else 1.0


## The far LOD distances' scale of the last look applied (1 in engineering, 2 in presentation).
static func lod_scale() -> float:
	return _lod_scale


static func _set_ground(value: float) -> void:
	_ground = value
	if _global_seam.is_valid():
		_global_seam.call(GROUND_PARAM, value)
	else:
		RenderingServer.global_shader_parameter_set(GROUND_PARAM, value)


static func _apply_engineering(environment: Environment, sun: DirectionalLight3D, viewport: SubViewport) -> void:
	environment.background_mode = Environment.BG_COLOR
	environment.background_color = ENGINEERING_BACKGROUND
	environment.sky = null
	environment.ambient_light_source = Environment.AMBIENT_SOURCE_COLOR
	environment.ambient_light_color = Color(1, 1, 1, 1)
	environment.ambient_light_energy = 0.6
	environment.tonemap_mode = Environment.TONE_MAPPER_LINEAR
	environment.tonemap_exposure = 1.0
	environment.ssao_enabled = false
	environment.ssil_enabled = false
	environment.ssr_enabled = false
	environment.ssr_max_steps = 64
	sun.shadow_enabled = true
	sun.directional_shadow_mode = DirectionalLight3D.SHADOW_PARALLEL_4_SPLITS
	sun.directional_shadow_blend_splits = false
	sun.light_angular_distance = 0.0
	_set_shadow_reach(sun, ENGINEERING_SHADOW_MAX_M, ENGINEERING_SHADOW_SPLITS)
	viewport.positional_shadow_atlas_size = ENGINEERING_ATLAS


static func _apply_presentation(environment: Environment, sun: DirectionalLight3D, viewport: SubViewport) -> void:
	environment.background_mode = Environment.BG_SKY
	environment.sky = _sky()
	environment.ambient_light_source = Environment.AMBIENT_SOURCE_COLOR
	environment.ambient_light_color = PRESENTATION_AMBIENT_COLOUR
	environment.ambient_light_energy = PRESENTATION_AMBIENT_ENERGY
	environment.tonemap_mode = Environment.TONE_MAPPER_AGX
	environment.tonemap_exposure = exposure_for(_elevation_of(sun))
	environment.ssao_enabled = true
	environment.ssil_enabled = true
	environment.ssr_enabled = true
	environment.ssr_max_steps = PRESENTATION_SSR_STEPS
	sun.shadow_enabled = true
	sun.directional_shadow_mode = PRESENTATION_SHADOW_MODE
	sun.directional_shadow_blend_splits = true
	sun.light_angular_distance = PRESENTATION_SOFT_SHADOW
	_set_shadow_reach(sun, PRESENTATION_SHADOW_MAX_M, PRESENTATION_SHADOW_SPLITS)
	viewport.positional_shadow_atlas_size = PRESENTATION_ATLAS


## Sets the directional shadow's reach and its three split fractions (T-234, round 5).
static func _set_shadow_reach(sun: DirectionalLight3D, max_m: float, splits: Vector3) -> void:
	sun.directional_shadow_max_distance = max_m
	sun.directional_shadow_split_1 = splits.x
	sun.directional_shadow_split_2 = splits.y
	sun.directional_shadow_split_3 = splits.z


## The physical sky (ADR 0025 §3), made once and kept, so a switch reuses it. Its lower hemisphere is the muted earth-green (T-234).
static func _sky() -> Sky:
	if _physical_sky == null:
		var material := PhysicalSkyMaterial.new()
		material.ground_color = PRESENTATION_GROUND_COLOUR
		_physical_sky = Sky.new()
		_physical_sky.sky_material = material
	return _physical_sky


## The tone-mapping exposure for a sun at `elevation_deg` (T-234): a fixed table, so the same sun gives the same picture.
static func exposure_for(elevation_deg: float) -> float:
	for row: Vector2 in EXPOSURE_TABLE:
		if elevation_deg < row.x:
			return row.y
	return EXPOSURE_TABLE[EXPOSURE_TABLE.size() - 1].y


static func _elevation_of(sun: DirectionalLight3D) -> float:
	return float(sun.get_meta(ELEVATION_META, SUN_FULL_ENERGY_DEG))


## Shows or hides the editing overlays (T-234): the cameras under `viewport` draw the overlay layer only when they are shown. Nothing
## else changes: no overlay's own `visible` is written, so an overlay its tool hid stays hidden, and one its tool shows is not drawn
## while the overlays are off.
static func apply_overlays(viewport: Node, shown: bool) -> void:
	for camera: Camera3D in viewport.find_children("*", "Camera3D", true, false):
		set_camera_overlays(camera, shown)


## Sets whether `camera` draws the overlay layer (T-234). Called for every camera when it becomes current, so a camera made after
## the look was applied draws the overlays exactly as the others do.
static func set_camera_overlays(camera: Camera3D, shown: bool) -> void:
	if shown:
		camera.cull_mask |= OVERLAY_LAYER
	else:
		camera.cull_mask &= ~OVERLAY_LAYER


## Applies the overlay choice of the view state to `camera` (T-234): the camera of a rig, when it becomes current.
static func apply_camera_overlays(camera: Camera3D) -> void:
	set_camera_overlays(camera, Session.view().overlays_shown())


## Registers `node` as an editing overlay (T-234): it and every visual node under it, now or added later, draw on the overlay layer.
static func tag_overlay(node: Node) -> void:
	node.add_to_group(OVERLAY_GROUP)
	_watch_tree(node.get_tree())
	_layer_subtree(node)


static func _layer_subtree(root: Node) -> void:
	if root is VisualInstance3D:
		(root as VisualInstance3D).layers = OVERLAY_LAYER
	for child in root.get_children():
		_layer_subtree(child)


static var _watched_tree_id := 0


static func _watch_tree(tree: SceneTree) -> void:
	if tree == null or _watched_tree_id == tree.get_instance_id():
		return
	_watched_tree_id = tree.get_instance_id()
	tree.node_added.connect(_on_node_added)


static func _on_node_added(node: Node) -> void:
	if node is VisualInstance3D and _under_overlay(node):
		(node as VisualInstance3D).layers = OVERLAY_LAYER


static func _under_overlay(node: Node) -> bool:
	var parent := node.get_parent()
	while parent != null:
		if parent.is_in_group(OVERLAY_GROUP):
			return true
		parent = parent.get_parent()
	return false


## Shows the finished ground in the presentation look and restores the layer's previous visibility otherwise (T-234).
static func apply_finished_ground(look: StringName) -> void:
	var layers := Session.layers()
	if look == ViewState.PRESENTATION:
		if _finished_ground_before == null:
			_finished_ground_before = layers.is_visible(FINISHED_GROUND_LAYER)
		layers.set_visible(FINISHED_GROUND_LAYER, true)
	elif _finished_ground_before != null:
		layers.set_visible(FINISHED_GROUND_LAYER, bool(_finished_ground_before))
		_finished_ground_before = null


## The values the look owns, read back, for the switch tests: every key `apply` sets.
static func snapshot(env: WorldEnvironment, sun: DirectionalLight3D, viewport: SubViewport) -> Dictionary:
	var e := env.environment
	return {
		"background_mode": e.background_mode,
		"background_color": e.background_color,
		"sky": e.sky,
		"ambient_light_source": e.ambient_light_source,
		"ambient_light_color": e.ambient_light_color,
		"ambient_light_energy": e.ambient_light_energy,
		"tonemap_mode": e.tonemap_mode,
		"tonemap_exposure": e.tonemap_exposure,
		"ssao_enabled": e.ssao_enabled,
		"ssil_enabled": e.ssil_enabled,
		"ssr_enabled": e.ssr_enabled,
		"ssr_max_steps": e.ssr_max_steps,
		"sun_shadow_enabled": sun.shadow_enabled,
		"sun_shadow_mode": sun.directional_shadow_mode,
		"sun_blend_splits": sun.directional_shadow_blend_splits,
		"shadow_max_distance": sun.directional_shadow_max_distance,
		"shadow_split_1": sun.directional_shadow_split_1,
		"shadow_split_2": sun.directional_shadow_split_2,
		"shadow_split_3": sun.directional_shadow_split_3,
		"sky_ground_colour": _sky_ground_of(e),
		"sun_angular_distance": sun.light_angular_distance,
		"atlas_size": viewport.positional_shadow_atlas_size,
		"ground": _ground,
		"lod_scale": _lod_scale,
	}


## The lower hemisphere colour of the sky the environment draws, or null when it draws none (T-234, round 5).
static func _sky_ground_of(environment: Environment) -> Variant:
	if environment.sky == null or not environment.sky.sky_material is PhysicalSkyMaterial:
		return null
	return (environment.sky.sky_material as PhysicalSkyMaterial).ground_color


## The keys `apply` sets, in one list: a switch test checks that both looks write the same set.
static func owned_keys() -> PackedStringArray:
	return PackedStringArray([
		"background_mode", "background_color", "sky", "ambient_light_source", "ambient_light_color",
		"ambient_light_energy", "tonemap_mode", "tonemap_exposure", "ssao_enabled", "ssil_enabled", "ssr_enabled",
		"ssr_max_steps", "sun_shadow_enabled", "sun_shadow_mode", "sun_blend_splits", "sun_angular_distance",
		"atlas_size", "ground", "lod_scale", "shadow_max_distance", "shadow_split_1", "shadow_split_2", "shadow_split_3",
		"sky_ground_colour",
	])
