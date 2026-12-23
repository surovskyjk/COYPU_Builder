class_name TrackMaterials
extends RefCounted
## Three placeholder `StandardMaterial3D`s for the track scene (T-121) -- rail, sleeper, ballast -- and the road's (T-265),
## distinguishable by albedo and roughness only, no textures, no shaders. T-144's view modes replace these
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
static var _running: StandardMaterial3D

## The bright band a running wheel keeps on a rail's head (T-279). A rail's texture coordinate `u` is the distance along its outline from
## the edge of its running surface, in metres (`coypu_io_mesh.profiles`), so the band is the first [constant RUNNING_BAND_M] of it.
const RUNNING_BAND_M := 0.05
const _BAND_TEXELS := 512
# Factors of the rail's own look. The band is less metallic, so that it stays bright under a dark sky.
const _BAND_ALBEDO := Color(7.0, 7.0, 7.0)
const _BAND_ROUGHNESS := 1.3
const _BAND_METALLIC := 0.4


static func rail_material() -> StandardMaterial3D:
	if _rail == null:
		_rail = _build("TrackMaterial_Rail_Placeholder", Color(0.30, 0.31, 0.33), 0.7, 0.3)
	return _rail


## A swept rail's material (T-279): [method rail_material]'s look, with the head's running band brighter and smoother. A turnout's rails
## have another texture coordinate, so they keep the plain look.
static func running_rail_material() -> StandardMaterial3D:
	if _running == null:
		_running = rail_material().duplicate() as StandardMaterial3D
		_running.resource_name = "TrackMaterial_Rail_Running"
		_running.albedo_texture = _band_texture(_BAND_ALBEDO, Color.WHITE)
		_running.roughness_texture = _band_texture(Color(_BAND_ROUGHNESS, _BAND_ROUGHNESS, _BAND_ROUGHNESS), Color.WHITE)
		_running.metallic_texture = _band_texture(Color(_BAND_METALLIC, _BAND_METALLIC, _BAND_METALLIC), Color.WHITE)
		_running.texture_repeat = false
		# A street's paving is level with the rail's top, so the rail is drawn a little nearer than it is: 1 cm at 20 m.
		_running.use_z_clip_scale = true
		_running.z_clip_scale = 0.9995
		_running.texture_filter = BaseMaterial3D.TEXTURE_FILTER_LINEAR
	return _running


## One row of [constant _BAND_TEXELS] texels over the first metre of the outline: `band` on the running surface, `rest` beyond it.
static func _band_texture(band: Color, rest: Color) -> ImageTexture:
	var image := Image.create(_BAND_TEXELS, 1, false, Image.FORMAT_RGBF)
	for i in _BAND_TEXELS:
		image.set_pixel(i, 0, band if float(i) + 0.5 < RUNNING_BAND_M * _BAND_TEXELS else rest)
	return ImageTexture.create_from_image(image)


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
static func for_surface(surface: String) -> StandardMaterial3D:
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
