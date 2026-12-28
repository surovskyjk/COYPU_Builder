class_name ViewLook
extends RefCounted
## The 3D view's look (T-234, ADR 0025 §3): applies a [ViewState] look to the environment, the sun light, the 3D [SubViewport],
## the terrain's ground colour and the editing overlays. It changes how the scene is drawn and never its content: no node is
## added or removed, no request is sent, and geometry is untouched.
##
## Every property a look sets is owned by all three looks, so switching back restores it exactly ([method snapshot] reads them
## all; the tests compare the snapshots field by field). `engineering` writes today's values.
##
## The VR look (T-237, ADR 0026 §5) starts from engineering's values and applies the switches of `vr_look.json`: MSAA 2×, no TAA,
## foveated shading through the XR interface's variable-rate image, one directional shadow of two hard cascades at 2 048 px, no
## screen-space effects, glow or fog, the render scale, its LOD scales and the vegetation's far distance. The viewport and renderer
## values it sets that the desktop looks leave to the user's settings (MSAA, TAA, the shading rate, the render scale, glow, fog and the
## directional shadow's atlas) are read when the VR look is entered and written back when it is left, so engineering and
## presentation stay exactly as they were.
##
## The context (T-245): the presentation look draws the context buildings and trees with the opaque variant of their materials while
## the x-ray fade is off, so they cast shadows (F175), and draws the woodlands' extra tree set; engineering and VR draw today's
## materials and today's trees ([method apply_context]). The background colour is owned by every look (F188): presentation writes its
## own, so it gives the same frame from whichever look it is entered, and the look it leaves to writes its own back.
##
## The engineering look draws [BackgroundGradient] behind the scene (T-306). VR keeps the plain colour, and so does a run for captures
## unless its scenario asks for the first look ([method set_plain_background]). The environment's `background_color` stays the plain colour
## in every case: the capture measures a scene against it.

## The layer the editing overlays draw on: the ghosts, handles and gizmos already set their `layers` to it (see GhostLine.RENDER_LAYER).
## A camera without this bit draws none of them. The overlays' own `visible` is never written (T-234).
const OVERLAY_LAYER := 1 << 19
const OVERLAY_GROUP := &"coypu_editing_overlay"
## The finished-ground layer the presentation look shows (the corridor's top surface, ADR 0025 §3).
const FINISHED_GROUND_LAYER := "corridor.top"
## The global shader parameter the terrain reads: 1 in presentation (the grass family's ground), 0 in every other look.
const GROUND_PARAM := &"coypu_presentation_ground"

const ENGINEERING_BACKGROUND := Color(0.09, 0.1, 0.12, 1)
## The presentation look's background colour (T-245, F188). The physical sky covers the frame, so the colour is not drawn; it is the
## clear colour the capture measures the scene against, and it is engineering's so those measures do not move.
const PRESENTATION_BACKGROUND := Color(0.09, 0.1, 0.12, 1)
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
const PRESENTATION_GROUND_COLOUR := Color(0.57, 0.66, 0.40, 1.0)
const PRESENTATION_SSR_STEPS := 64
## The presentation ambient (T-234, round 5): a colour tinted to the sky, at this energy. The sky ambient (AMBIENT_SOURCE_SKY) lit no
## shaded face in the Kralupy noon cab, at energies 0, 2 and 6 alike, so the sky is not its source here. At this energy a shaded
## building face is about half its sunlit face in linear light (criterion 2 asks for a quarter).
const PRESENTATION_AMBIENT_ENERGY := 0.5
const PRESENTATION_AMBIENT_COLOUR := Color(0.55, 0.62, 0.72, 1.0)
## The ambient light in the evening (T-318): dimmer and bluer, or the walls would glow under a darkening sky.
const EVENING_AMBIENT_ENERGY := 0.42
const EVENING_AMBIENT_COLOUR := Color(0.42, 0.50, 0.68, 1.0)
## The VR look's ambient, a clear sky's (T-318), and its shadows' reach: two cascades over a street and the trees beside it.
const VR_AMBIENT_COLOUR := Color(0.77, 0.82, 0.90, 1.0)
const VR_AMBIENT_ENERGY := 0.7
const VR_SHADOW_MAX_M := 160.0
## The least share of the sun's energy the sky is evened out for: the engine draws the sky in proportion to the sun light's own energy, and
## that falls with the sun, so without this an evening sky is black (T-318).
const SKY_MIN_SUN := 0.12
## How much brighter than the engine's own the sky is drawn with the sun at the horizon, falling to none at [constant SKY_LOW_SUN_DEG].
const SKY_DUSK_GAIN := 2.6
## The haze of the air (T-318): a clear day's, so the land pales towards the horizon and ends in it at the drawing distance (T-340).
const HAZE_COLOUR := Color(0.60, 0.69, 0.78, 1.0)
const HAZE_EVENING_COLOUR := Color(0.30, 0.32, 0.38, 1.0)
## The sun's elevation at and above which the sun light has its full energy; below it the energy falls to zero at the horizon.
const SUN_FULL_ENERGY_DEG := 25.0
## The tone-mapping exposure by sun elevation (a fixed table, ADR 0025 §3): (elevation below, exposure). Tuned on the Kralupy
## captures (T-234); the noon row is the cab frame's and must not move without a capture.
const EXPOSURE_TABLE: Array[Vector2] = [Vector2(0.0, 3.8), Vector2(10.0, 3.2), Vector2(30.0, 2.6), Vector2(90.0, 2.1)]
## The presentation sky's air by the sun's height (T-306): the sun low, as the engine's own values give it, and the sun high, with less
## haze and more scattered blue, since the tone mapping greys the engine's midday sky. Between the two elevations it changes smoothly.
const SKY_LOW_SUN_DEG := 10.0
const SKY_HIGH_SUN_DEG := 30.0
const SKY_LOW_SUN := {"turbidity": 10.0, "mie": 0.005, "rayleigh": 2.0, "energy": 1.0, "blue": Color(0.3, 0.405, 0.6)}
const SKY_HIGH_SUN := {"turbidity": 2.0, "mie": 0.003, "rayleigh": 2.5, "energy": 1.6, "blue": Color(0.17, 0.38, 0.85)}
## The meta key the sun light keeps its elevation under (set by SunLight, read here for the exposure).
const ELEVATION_META := &"elevation_deg"
## The far LOD distances' scale per look (T-234, contract 4): the track's sleeper and chunk distances and the context range double.
const PRESENTATION_LOD_SCALE := 2.0
## The VR look's switches (T-237, contract 8).
const VR_TABLE_PATH := "res://addons/coypu_viewport/view_looks/vr_look.json"
const VR_KEYS: Array[String] = [
	"msaa", "taa", "vrs_xr", "shadow_size", "shadow_cascades", "soft_shadows", "ssao", "ssil", "ssr", "glow", "volumetric_fog",
	"render_scale", "terrain_lod_scale", "context_lod_scale", "vegetation_far_m",
]
## The project's directional shadow atlas and its soft-shadow filter, which the desktop looks keep.
const SHADOW_SIZE_SETTING := "rendering/lights_and_shadows/directional_shadow/size"
const SHADOW_16_BITS_SETTING := "rendering/lights_and_shadows/directional_shadow/16_bits"
const SOFT_SHADOW_SETTING := "rendering/lights_and_shadows/directional_shadow/soft_shadow_filter_quality"
## A tree cell keeps its own end range under this meta while the VR look draws it nearer (T-237).
const VEGETATION_META := &"coypu_vegetation_end"

## The finished-ground layer's visibility before the presentation look showed it, restored when the look changes back.
static var _finished_ground_before: Variant = null
static var _physical_sky: Sky
static var _ground_registered := false
static var _ground := 0.0
static var _global_seam := Callable()
static var _lod_scale := 1.0
static var _dip := 0.0
static var _context_lod_scale := 1.0
static var _terrain_lod_scale := 1.0
static var _vegetation_far_m := 0.0
static var _applied: StringName = &""
static var _vr_table := {}
static var _still := false
static var _plain_background: Variant = null
## The values the VR look replaced, read as it was entered and written back as it is left (T-237).
static var _before_vr := {}
static var _shadow_size := -1
static var _soft_shadow_quality := -1


## Registers the ground global once per process, at runtime (the project file is not touched). The terrain shader needs it.
static func register_ground_global() -> void:
	if _ground_registered:
		return
	_ground_registered = true
	RenderingServer.global_shader_parameter_add(GROUND_PARAM, RenderingServer.GLOBAL_VAR_TYPE_FLOAT, 0.0)
	SurfaceGlobals.register()
	GroundImage.register()
	if DisplayServer.get_name() != "headless":
		FoliagePictures.prepare()


## Test seam (T-234): receives `(name, value)` instead of the renderer, so a test reads what a look sets. Empty in the application.
static func set_global_seam(seam: Callable) -> void:
	_global_seam = seam


## The ground value the last look set (0 in engineering, 1 in presentation and VR).
static func ground_value() -> float:
	return _ground


## Applies `look` to `env`, `sun`, `viewport` and the ground global (T-234). Every property the look owns is set, so a switch back
## restores the previous look exactly.
static func apply(look: StringName, env: WorldEnvironment, sun: DirectionalLight3D, viewport: SubViewport) -> void:
	if env.environment == null:
		env.environment = Environment.new()
	register_ground_global()
	var leaving_vr := _applied == ViewState.VR and look != ViewState.VR
	if look == ViewState.VR and _applied != ViewState.VR:
		_before_vr = _vr_owned(env.environment, viewport)
	if look == ViewState.PRESENTATION:
		_apply_presentation(env.environment, sun, viewport)
	elif look == ViewState.VR:
		_apply_vr(env.environment, sun, viewport)
	else:
		_apply_engineering(env.environment, sun, viewport)
	if leaving_vr:
		_restore_vr_owned(env.environment, viewport)
	_dress_surroundings(look, sun, viewport)
	_lod_scale = PRESENTATION_LOD_SCALE if look == ViewState.PRESENTATION else 1.0
	var table := vr_switches()
	_context_lod_scale = PRESENTATION_LOD_SCALE if look == ViewState.PRESENTATION else 1.0
	_terrain_lod_scale = 1.0
	if look == ViewState.VR:
		_context_lod_scale = float(table["context_lod_scale"])
		_terrain_lod_scale = float(table["terrain_lod_scale"])
	_set_vegetation(viewport, float(table["vegetation_far_m"]) if look == ViewState.VR else 0.0)
	Car.set_vr_levels(look == ViewState.VR, viewport.get_tree() if viewport.is_inside_tree() else null)
	VehicleMaterials.set_evening(VehicleMaterials.evening_of(_elevation_of(sun)) if look == ViewState.PRESENTATION else 0.0,
		viewport.get_tree() if viewport.is_inside_tree() else null)
	_applied = look
	if viewport.is_inside_tree():
		_watch_tree(viewport.get_tree())
	PresentationSurfaces.apply(look, viewport)


## Whether `look` draws the surroundings as they look rather than as they are measured (T-318): grassland, the buildings' shells, the leafy
## trees and the reflecting water. The presentation and VR looks do.
static func shows_surroundings(look: StringName) -> bool:
	return look == ViewState.PRESENTATION or look == ViewState.VR


## Gives the ground, the water, the windows and the trees what `look` needs of them (T-318).
static func _dress_surroundings(look: StringName, sun: DirectionalLight3D, viewport: SubViewport) -> void:
	var shown := shows_surroundings(look)
	_set_ground(1.0 if shown else 0.0)
	SurfaceGlobals.set_daylight(SurfaceGlobals.daylight_at(_elevation_of(sun)) if look == ViewState.PRESENTATION else 1.0)
	SurfaceGlobals.set_own_sky(look == ViewState.VR)
	FoliageModels.set_near(FoliageModels.VR_NEAR_M if look == ViewState.VR else FoliageModels.NEAR_M)
	if shown and viewport.is_inside_tree():
		GroundImage.provide()
		FoliagePictures.take(viewport.get_tree())


## The far LOD distances' scale of the last look applied (1 in engineering, 2 in presentation).
static func lod_scale() -> float:
	return _lod_scale


## The context range's scale of the last look applied: 2 in presentation, the table's in VR, 1 in engineering (T-237).
static func context_lod_scale() -> float:
	return _context_lod_scale


## The terrain's LOD split distance scale of the last look applied: the table's in VR, 1 otherwise (T-237).
static func terrain_lod_scale() -> float:
	return _terrain_lod_scale


## The farthest a tree is drawn in the last look applied, in metres; 0 when the trees keep their own range (T-237).
static func vegetation_far_m() -> float:
	return _vegetation_far_m


## The VR look's switches, read once from `vr_look.json` (T-237, contract 8). A key the file lacks takes engineering's value.
static func vr_switches() -> Dictionary:
	if _vr_table.is_empty():
		var parsed: Variant = JSON.parse_string(FileAccess.get_file_as_string(VR_TABLE_PATH))
		var read: Dictionary = parsed if parsed is Dictionary else {}
		var table := {
			"msaa": 4, "taa": false, "vrs_xr": false, "shadow_size": 4096, "shadow_cascades": 4, "soft_shadows": false, "ssao": false,
			"ssil": false, "ssr": false, "glow": false, "volumetric_fog": false, "render_scale": 1.0, "terrain_lod_scale": 1.0,
			"context_lod_scale": 1.0, "vegetation_far_m": 0.0,
		}
		for key in VR_KEYS:
			if read.has(key):
				table[key] = read[key]
		_vr_table = table
	return _vr_table.duplicate()


## The 3D MSAA mode of a sample count (0, 2, 4 or 8).
static func msaa_of(samples: int) -> Viewport.MSAA:
	match samples:
		2:
			return Viewport.MSAA_2X
		4:
			return Viewport.MSAA_4X
		8:
			return Viewport.MSAA_8X
	return Viewport.MSAA_DISABLED


## The directional shadow mode of a cascade count (1, 2 or 4).
static func cascades_of(count: int) -> DirectionalLight3D.ShadowMode:
	match count:
		1:
			return DirectionalLight3D.SHADOW_ORTHOGONAL
		2:
			return DirectionalLight3D.SHADOW_PARALLEL_2_SPLITS
	return DirectionalLight3D.SHADOW_PARALLEL_4_SPLITS


static func _set_ground(value: float) -> void:
	_ground = value
	if _global_seam.is_valid():
		_global_seam.call(GROUND_PARAM, value)
	else:
		RenderingServer.global_shader_parameter_set(GROUND_PARAM, value)


## Draws the engineering look on its plain colour while `on` (T-306); the next [method apply] follows it.
static func set_plain_background(on: bool) -> void:
	_plain_background = on


## Whether the engineering look draws its plain colour in place of the gradient: in a run for captures, until its scenario says otherwise.
static func plain_background() -> bool:
	if _plain_background == null:
		_plain_background = CliArgs.from_cmdline().has("capture")
	return bool(_plain_background)


static func _apply_engineering(environment: Environment, sun: DirectionalLight3D, viewport: SubViewport) -> void:
	environment.background_mode = Environment.BG_COLOR if plain_background() else Environment.BG_SKY
	environment.background_color = ENGINEERING_BACKGROUND
	environment.sky = null if plain_background() else BackgroundGradient.sky()
	environment.reflected_light_source = Environment.REFLECTION_SOURCE_DISABLED  # the gradient is a backdrop: it lights no surface
	environment.ambient_light_source = Environment.AMBIENT_SOURCE_COLOR
	environment.ambient_light_color = Color(1, 1, 1, 1)
	environment.ambient_light_energy = 0.6
	_set_haze(environment, BackgroundGradient.colours()[1], 1.0)
	environment.fog_enabled = not plain_background()  # with fog the renderer draws a plain colour as black
	DrawDistance.set_haze(environment, DrawDistance.reach(), true)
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


## The VR look (T-237): engineering's environment and light, then the switches of `vr_look.json`.
static func _apply_vr(environment: Environment, sun: DirectionalLight3D, viewport: SubViewport) -> void:
	_apply_engineering(environment, sun, viewport)
	# T-318: a day outside. The sky is a backdrop that lights nothing; the light it would give is the ambient colour.
	environment.background_mode = Environment.BG_SKY
	environment.sky = DaySky.sky()
	environment.ambient_light_color = VR_AMBIENT_COLOUR
	environment.ambient_light_energy = VR_AMBIENT_ENERGY
	_set_haze(environment, DaySky.HORIZON_COLOUR, 1.0)
	DrawDistance.set_haze(environment, DrawDistance.reach(), false)
	_set_shadow_reach(sun, VR_SHADOW_MAX_M, ENGINEERING_SHADOW_SPLITS)
	var table := vr_switches()
	environment.ssao_enabled = bool(table["ssao"])
	environment.ssil_enabled = bool(table["ssil"])
	environment.ssr_enabled = bool(table["ssr"])
	environment.glow_enabled = bool(table["glow"])
	environment.volumetric_fog_enabled = bool(table["volumetric_fog"])
	sun.directional_shadow_mode = cascades_of(int(table["shadow_cascades"]))
	sun.directional_shadow_blend_splits = false
	sun.light_angular_distance = PRESENTATION_SOFT_SHADOW if bool(table["soft_shadows"]) else 0.0
	viewport.msaa_3d = msaa_of(int(table["msaa"]))
	viewport.use_taa = bool(table["taa"])
	viewport.vrs_mode = Viewport.VRS_XR if bool(table["vrs_xr"]) else Viewport.VRS_DISABLED
	# T-325: every frame, not once. The engine copies the interface's rates once and then takes no more, so a second entry, a new render
	# scale or new samples, each of which makes the target anew, would draw with a rate image nobody filled: a black picture.
	viewport.vrs_update_mode = Viewport.VRS_UPDATE_ALWAYS
	viewport.scaling_3d_scale = float(table["render_scale"])
	var quality := _project_soft_shadow_quality() if bool(table["soft_shadows"]) else RenderingServer.SHADOW_QUALITY_HARD
	_set_directional_shadow(int(table["shadow_size"]), quality)


## The values only the VR look sets, as they are now: the desktop looks leave them to the user's settings and the project.
static func _vr_owned(environment: Environment, viewport: SubViewport) -> Dictionary:
	return {
		"msaa": viewport.msaa_3d, "taa": viewport.use_taa, "vrs_mode": viewport.vrs_mode, "vrs_update_mode": viewport.vrs_update_mode,
		"render_scale": viewport.scaling_3d_scale,
		"glow": environment.glow_enabled, "volumetric_fog": environment.volumetric_fog_enabled, "shadow_size": shadow_size(),
		"soft_shadow_quality": soft_shadow_quality(),
	}


static func _restore_vr_owned(environment: Environment, viewport: SubViewport) -> void:
	if _before_vr.is_empty():
		return
	viewport.msaa_3d = _before_vr["msaa"]
	viewport.use_taa = _before_vr["taa"]
	viewport.vrs_mode = _before_vr["vrs_mode"]
	viewport.vrs_update_mode = _before_vr["vrs_update_mode"]
	viewport.scaling_3d_scale = _before_vr["render_scale"]
	environment.glow_enabled = _before_vr["glow"]
	environment.volumetric_fog_enabled = _before_vr["volumetric_fog"]
	_set_directional_shadow(int(_before_vr["shadow_size"]), int(_before_vr["soft_shadow_quality"]))
	_before_vr = {}


## The directional shadow atlas's size the renderer was last given: the project's until a look changes it.
static func shadow_size() -> int:
	if _shadow_size < 0:
		_shadow_size = int(ProjectSettings.get_setting(SHADOW_SIZE_SETTING, 4096))
	return _shadow_size


## The directional soft-shadow filter the renderer was last given: the project's until a look changes it.
static func soft_shadow_quality() -> int:
	if _soft_shadow_quality < 0:
		_soft_shadow_quality = _project_soft_shadow_quality()
	return _soft_shadow_quality


static func _project_soft_shadow_quality() -> int:
	return int(ProjectSettings.get_setting(SOFT_SHADOW_SETTING, RenderingServer.SHADOW_QUALITY_SOFT_LOW))


static func _set_directional_shadow(size: int, quality: int) -> void:
	if size != shadow_size():
		_shadow_size = size
		RenderingServer.directional_shadow_atlas_set_size(size, bool(ProjectSettings.get_setting(SHADOW_16_BITS_SETTING, true)))
	if quality != soft_shadow_quality():
		_soft_shadow_quality = quality
		RenderingServer.directional_soft_shadow_filter_set_quality(quality as RenderingServer.ShadowQuality)


## Draws every tree cell under `root` no farther than `far_m`, or at its own range when `far_m` is 0 (T-237). A cell added later
## takes the same limit as it enters the tree.
static func _set_vegetation(root: Node, far_m: float) -> void:
	if far_m == _vegetation_far_m and far_m <= 0.0:
		return
	_vegetation_far_m = far_m
	if root.is_inside_tree():
		_watch_tree(root.get_tree())
	for node: Node in root.find_children("*", "MultiMeshInstance3D", true, false):
		_limit_vegetation(node as MultiMeshInstance3D)


## Whether `node` is a tree cell of the context (T-155 Part C): a multimesh drawn to the trees' range.
static func is_tree_cell(node: Node) -> bool:
	if not node is MultiMeshInstance3D:
		return false
	var end := float(node.get_meta(ContextTile.RANGE_META, (node as MultiMeshInstance3D).visibility_range_end))
	return node.has_meta(VEGETATION_META) or is_equal_approx(end, ContextMaterials.RANGE_TREES_M)


static func _limit_vegetation(node: MultiMeshInstance3D) -> void:
	if not is_tree_cell(node):
		return
	if not node.has_meta(VEGETATION_META):
		node.set_meta(VEGETATION_META, float(node.get_meta(ContextTile.RANGE_META, node.visibility_range_end)))
	var own := float(node.get_meta(VEGETATION_META))
	if _vegetation_far_m > 0.0:
		ContextTile.apply_range(node, minf(own, _vegetation_far_m))
	else:
		ContextTile.apply_range(node, own)
		node.remove_meta(VEGETATION_META)


static func _apply_presentation(environment: Environment, sun: DirectionalLight3D, viewport: SubViewport) -> void:
	environment.background_mode = Environment.BG_SKY
	environment.background_color = PRESENTATION_BACKGROUND
	environment.sky = _sky()
	_set_air(environment.sky.sky_material as PhysicalSkyMaterial, _elevation_of(sun))
	environment.reflected_light_source = Environment.REFLECTION_SOURCE_BG
	environment.ambient_light_source = Environment.AMBIENT_SOURCE_COLOR
	var daylight := SurfaceGlobals.daylight_at(_elevation_of(sun))
	environment.ambient_light_color = EVENING_AMBIENT_COLOUR.lerp(PRESENTATION_AMBIENT_COLOUR, daylight)
	environment.ambient_light_energy = lerpf(EVENING_AMBIENT_ENERGY, PRESENTATION_AMBIENT_ENERGY, daylight)
	_set_haze(environment, HAZE_EVENING_COLOUR.lerp(HAZE_COLOUR, daylight), 0.5)
	# The physical sky's own light where the land ends, whatever the sun does, so the land meets it without a line (T-340).
	environment.fog_aerial_perspective = 1.0
	DrawDistance.set_haze(environment, DrawDistance.reach(), false)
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


## The air between the eye and the land (T-318): a term of each surface's own shader, no screen effect, so the headset may have it. The
## sky has its own air.
static func _set_haze(environment: Environment, colour: Color, energy: float) -> void:
	environment.fog_enabled = true
	environment.fog_light_color = colour
	environment.fog_light_energy = energy
	environment.fog_sun_scatter = 0.0
	environment.fog_sky_affect = 0.0
	environment.fog_aerial_perspective = 0.0


## Ends the land in haze where the view of the look last applied ends (T-340), for an eye `height_m` above it. Called each frame; it
## writes nothing while the view reaches as far as before.
static func follow_reach(environment: Environment, height_m: float) -> void:
	if environment == null:
		return
	var plain := _applied == ViewState.ENGINEERING
	DrawDistance.set_haze(environment, DrawDistance.reach(), plain)
	var dip := DaySky.dip_for(height_m, DrawDistance.reach())
	if dip == _dip:
		return
	_dip = dip
	DaySky.set_dip(dip)
	BackgroundGradient.set_dip(dip)


## Gives the trees their end range for the present drawing distance (T-340).
static func follow_draw_distance(viewport: SubViewport) -> void:
	_set_vegetation(viewport, _vegetation_far_m)


## Whether the context draws with the opaque variant of its materials (T-245, F175): in the presentation look, while the x-ray fade
## is off. X-ray fades the context and Diagnostics draws it see-through, both through ALPHA, so either mode keeps today's materials.
static func context_opaque(look: StringName, mode: StringName) -> bool:
	return shows_surroundings(look) and mode != ViewState.XRAY and mode != ViewState.DIAGNOSTICS


## Whether the context draws the woodlands' extra tree set (T-245, ADR 0025 §3): the presentation look does; engineering and VR draw
## today's set alone.
static func draws_extra_trees(look: StringName) -> bool:
	return look == ViewState.PRESENTATION


## Applies the view's look and mode to the context field `field` (T-245): its opaque materials and its extra tree set. The field calls
## it on every view change; it sends no request and adds or removes no node.
static func apply_context(field: ContextField, view: ViewState) -> void:
	field.set_look_state(context_opaque(view.look(), view.mode()), draws_extra_trees(view.look()))
	ContextMaterials.set_sway(sways(view.look()))


## Whether the wind moves the trees (T-277): in the presentation look alone, so never in VR, and not in a run for captures, while an
## output holds the view still ([method hold_still]), nor when the system asks for less motion.
static func sways(look: StringName) -> bool:
	return look == ViewState.PRESENTATION and not _still and not CliArgs.from_cmdline().has("capture") \
		and DisplayServer.accessibility_should_reduce_animation() != 1


## Stills the trees while `on` (T-277): a still or a video frame is drawn when the view has settled, not at the clock's own pace, so a
## sway would jump from frame to frame.
static func hold_still(on: bool) -> void:
	_still = on
	ContextMaterials.set_sway(sways(_applied))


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


## Gives the sky the air of a sun at `elevation_deg` (T-306).
static func _set_air(material: PhysicalSkyMaterial, elevation_deg: float) -> void:
	var high := smoothstep(SKY_LOW_SUN_DEG, SKY_HIGH_SUN_DEG, elevation_deg)
	material.turbidity = lerpf(SKY_LOW_SUN["turbidity"], SKY_HIGH_SUN["turbidity"], high)
	material.mie_coefficient = lerpf(SKY_LOW_SUN["mie"], SKY_HIGH_SUN["mie"], high)
	material.rayleigh_coefficient = lerpf(SKY_LOW_SUN["rayleigh"], SKY_HIGH_SUN["rayleigh"], high)
	material.energy_multiplier = lerpf(SKY_LOW_SUN["energy"], SKY_HIGH_SUN["energy"], high)
	material.ground_color = ground_colour(material.energy_multiplier)
	material.energy_multiplier *= lerpf(SKY_DUSK_GAIN, 1.0, smoothstep(0.0, SKY_LOW_SUN_DEG, elevation_deg))
	material.energy_multiplier /= maxf(SunLight.energy_of(elevation_deg), SKY_MIN_SUN)
	material.rayleigh_color = (SKY_LOW_SUN["blue"] as Color).lerp(SKY_HIGH_SUN["blue"], high)


## The lower hemisphere's colour that still shows as [constant PRESENTATION_GROUND_COLOUR] when the sky is drawn `energy` times as bright.
static func ground_colour(energy: float) -> Color:
	var linear := PRESENTATION_GROUND_COLOUR.srgb_to_linear()
	return Color(linear.r / energy, linear.g / energy, linear.b / energy, 1.0).linear_to_srgb()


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
	if PresentationSurfaces.is_on() and node is GeometryInstance3D:
		PresentationSurfaces.dress_node(node)
	if _vegetation_far_m > 0.0 and node is MultiMeshInstance3D:
		_limit_vegetation(node as MultiMeshInstance3D)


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
		"reflected_light_source": e.reflected_light_source,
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
		"glow": e.glow_enabled,
		"volumetric_fog": e.volumetric_fog_enabled,
		"msaa": viewport.msaa_3d,
		"taa": viewport.use_taa,
		"vrs_mode": viewport.vrs_mode,
		"vrs_update_mode": viewport.vrs_update_mode,
		"render_scale": viewport.scaling_3d_scale,
		"shadow_size": shadow_size(),
		"soft_shadow_quality": soft_shadow_quality(),
		"terrain_lod_scale": _terrain_lod_scale,
		"context_lod_scale": _context_lod_scale,
		"vegetation_far_m": _vegetation_far_m,
	}


## The lower hemisphere colour of the sky the environment draws, or null when it draws none (T-234, round 5).
static func _sky_ground_of(environment: Environment) -> Variant:
	if environment.sky == null or not environment.sky.sky_material is PhysicalSkyMaterial:
		return null
	return (environment.sky.sky_material as PhysicalSkyMaterial).ground_color


## The keys `apply` sets, in one list: a switch test checks that both looks write the same set.
static func owned_keys() -> PackedStringArray:
	return PackedStringArray([
		"background_mode", "background_color", "sky", "reflected_light_source", "ambient_light_source", "ambient_light_color",
		"ambient_light_energy", "tonemap_mode", "tonemap_exposure", "ssao_enabled", "ssil_enabled", "ssr_enabled",
		"ssr_max_steps", "sun_shadow_enabled", "sun_shadow_mode", "sun_blend_splits", "sun_angular_distance",
		"atlas_size", "ground", "lod_scale", "shadow_max_distance", "shadow_split_1", "shadow_split_2", "shadow_split_3",
		"sky_ground_colour", "glow", "volumetric_fog", "msaa", "taa", "vrs_mode", "vrs_update_mode",
		"render_scale", "shadow_size", "soft_shadow_quality", "terrain_lod_scale", "context_lod_scale", "vegetation_far_m",
	])
