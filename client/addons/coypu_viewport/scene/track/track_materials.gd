class_name TrackMaterials
extends RefCounted
## Three placeholder `StandardMaterial3D`s for the track scene (T-121) -- rail, sleeper, ballast -- and the road's (T-265),
## distinguishable by albedo and roughness only, no textures; a running rail alone has a shader (T-290). T-144's view modes replace these
## wholesale; the `resource_name`s below are the seam a future swap targets.
##
## Each material is built once and cached (static): dozens of chunks sharing one [Material] instance per
## surface lets Godot batch them, and there is no reason for `rail_left`/`rail_right`/repeated `ballast`
## surfaces across chunks to each own a private copy of the same placeholder look.

static var _rail: StandardMaterial3D
static var _sleeper: StandardMaterial3D
static var _ballast: StandardMaterial3D
static var _road: StandardMaterial3D
static var _concrete: StandardMaterial3D
static var _steel: StandardMaterial3D
static var _fastening: StandardMaterial3D
static var _running: ShaderMaterial

## The bright band a running wheel keeps on a rail's head (T-279). A rail's texture coordinate `u` is the distance along its outline from
## the edge of its running surface, in metres (`coypu_io_mesh.profiles`), so the band is the first [constant RUNNING_BAND_M] of it.
const RUNNING_BAND_M := 0.05
## The band's colour as a factor of the rail's own.
const RUNNING_BAND_ALBEDO := 7.0
## The least width of a running rail's top on the screen, in pixels.
const RAIL_MIN_WIDTH_PX := 1.6
const _RAIL_SHADER := preload("res://addons/coypu_viewport/scene/track/track_rail.gdshader")


static func rail_material() -> StandardMaterial3D:
	if _rail == null:
		_rail = _build("TrackMaterial_Rail_Placeholder", Color(0.30, 0.31, 0.33), 0.7, 0.3)
	return _rail


## A swept rail's material (T-279): [method rail_material]'s look, with the head's running band brighter and smoother, and never thinner
## on the screen than the shader's least width (T-290).
static func running_rail_material() -> ShaderMaterial:
	if _running == null:
		_running = running_rail("TrackMaterial_Rail_Running", "rail", RUNNING_BAND_M, 0.026)
	return _running


## A running rail's material of its own, called `res_name` and known to the project's materials as `role`: its head's top is
## `2 * half_top_m` wide and its first `band_m` bright.
static func running_rail(res_name: String, role: String, band_m: float, half_top_m: float) -> ShaderMaterial:
	var look := rail_material()
	var made := ShaderMaterial.new()
	made.resource_name = res_name
	made.shader = _RAIL_SHADER
	made.set_shader_parameter("albedo", look.albedo_color)
	made.set_shader_parameter("metallic", look.metallic)
	made.set_shader_parameter("roughness", look.roughness)
	made.set_shader_parameter("band_m", band_m)
	made.set_shader_parameter("band_albedo", RUNNING_BAND_ALBEDO)
	made.set_shader_parameter("min_width_px", RAIL_MIN_WIDTH_PX)
	made.set_shader_parameter("half_top_m", half_top_m)
	made.set_meta(TexturedMaterials.NAMES_META, PackedStringArray([role]))
	return made


## The look of a sleeper type (T-279): timber's is [method sleeper_material].
static func for_sleeper(sleeper_type: String) -> StandardMaterial3D:
	match sleeper_type:
		TrackRange.CONCRETE_MONO, TrackRange.CONCRETE_TWIN, TrackRange.SLAB_BLOCK:
			if _concrete == null:
				_concrete = _build("TrackMaterial_Sleeper_Concrete", Color(0.56, 0.55, 0.52), 0.0, 0.9)
			return _concrete
		TrackRange.STEEL_TROUGH, TrackRange.STEEL_Y:
			if _steel == null:
				_steel = _build("TrackMaterial_Sleeper_Steel", Color(0.31, 0.24, 0.2), 0.0, 0.8)
			return _steel
	return sleeper_material()


## The fastenings' look (T-279): each part's own colour, from the mesh ([FasteningMeshes]).
static func fastening_material() -> StandardMaterial3D:
	if _fastening == null:
		_fastening = _build("TrackMaterial_Fastening", Color.WHITE, 0.0, 0.65)
		_fastening.vertex_color_use_as_albedo = true
		_fastening.vertex_color_is_srgb = true
	return _fastening


static func sleeper_material() -> StandardMaterial3D:
	if _sleeper == null:
		_sleeper = _build("TrackMaterial_Sleeper_Placeholder", Color(0.24, 0.16, 0.09), 0.0, 0.9)
	return _sleeper


static func ballast_material() -> StandardMaterial3D:
	if _ballast == null:
		_ballast = _build("TrackMaterial_Ballast_Placeholder", Color(0.45, 0.43, 0.39), 0.0, 1.0)
	return _ballast


## The carriageway of a trolleybus or road alignment (T-265, [RoadStrips]): an asphalt grey, drawn from both sides, so the strip's
## winding does not matter.
static func road_material() -> StandardMaterial3D:
	if _road == null:
		_road = _build("TrackMaterial_Road_Placeholder", Color(0.22, 0.22, 0.23), 0.0, 0.95)
		_road.cull_mode = BaseMaterial3D.CULL_DISABLED
	return _road


## Picks the placeholder material for one `alignment.track_mesh` surface name ("rail_left" | "rail_right"
## | "ballast"); an unrecognised surface falls back to the rail look rather than crashing the chunk build.
static func for_surface(surface: String) -> Material:
	match surface:
		"rail_left", "rail_right":
			return running_rail_material()
		"ballast":
			return ballast_material()
		_:
			push_warning("TrackMaterials: unknown surface '%s', falling back to rail material" % surface)
			return rail_material()


static func _build(res_name: String, albedo: Color, metallic: float, roughness: float) -> StandardMaterial3D:
	var mat := StandardMaterial3D.new()
	mat.resource_name = res_name
	mat.albedo_color = albedo
	mat.metallic = metallic
	mat.roughness = roughness
	return mat
