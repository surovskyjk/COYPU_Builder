class_name SleeperField
extends MultiMeshInstance3D
## One chunk's sleepers, placed directly from [AlignmentTable] (ADR 0007: per-instance placement is
## evaluation, and evaluation belongs in the client, never the backend). Each instance's transform is
## [method AlignmentTable.sample]'s `position`/`rotation` at that sleeper's station, offset downward along
## the frame's own up axis so the sleeper top sits [constant SLEEPER_TOP_ABOVE_BALLAST_M] above the ballast top, clear of its z-fight (T-161 G1)
## -- sleepers therefore inherit cant roll
## and gradient pitch exactly as the rails do, by construction, with no separate roll/pitch math here.
##
## **ADR 0004**: like a [TrackChunk], a sleeper field is tile-local -- [method populate] subtracts the float64
## tile `anchor` from every instance position in float64 and places the node through [Origin] at it (ADR 0026 §3),
## or the float32 instance transforms would shimmer at corridor scale exactly as un-tiled vertices would.
##
## **T-279**: a field shows the sleepers of one [TrackRange], with its type's own body ([method populate_range]). [method populate] draws
## the plain box on the one grid of a track whose reply lists no ranges.

const DEFAULT_SPACING_M := 0.6  # sleeper pitch
const _EPS := 1e-9
const SLEEPER_SIZE := Vector3(2.6, 0.16, 0.26)  # length across track, height, width along track

## Depth of the rail foot below the track plane (`AlignmentTable.sample().position`, which sits at
## rail-head-top level -- see docs/data-contracts/track-mesh.md), matching
## `io/mesh/profiles.py: DEFAULT_RAIL_HEIGHT_M`. Like [constant SLEEPER_SIZE], this is a documented
## placeholder: the frame table carries no rail-profile data for this to read back from the alignment
## itself (ADR 0006 -- nothing here assumes a specific gauge or rail section).
const RAIL_FOOT_DEPTH_M := 0.172

## How far the sleeper top sits above the ballast top (T-161 G1). The ballast top is drawn at `-RAIL_FOOT_DEPTH_M` (backend
## `io/mesh/profiles.py: ballast_profile`), so a sleeper top at that same height is coplanar with it and z-fights into fragments. The
## 15 mm is the rail pad's place: the rail foot sits 15 mm into the sleeper, where it cannot be seen.
const SLEEPER_TOP_ABOVE_BALLAST_M := 0.015

## The body of the sleeper shader (T-144 B): the placeholder's look, and the x-ray zone as its alpha, dithered like the terrain's. The
## zone is the terrain's (see [method TerrainMaterial.xray_zone]), so the sleepers fade with the ground in X-ray and in no other mode.
## A mesh's vertex colour, white where it has none, tints the look (T-279: the steel bar of a twin-block sleeper).
const FADE_BODY := """
uniform vec3 sleeper_albedo;
uniform float sleeper_roughness;

void fragment() {
	ALBEDO = sleeper_albedo * COLOR.rgb;
	ROUGHNESS = sleeper_roughness;
	METALLIC = 0.0;
	vec3 world = (INV_VIEW_MATRIX * vec4(VERTEX, 1.0)).xyz;
	ALPHA = xray_zone(world);
	ALPHA_HASH_SCALE = 1.0;
}
"""

static var _shared_mesh: BoxMesh
static var _fade_material: ShaderMaterial
static var _type_materials := {}
static var _fade_shader: Shader


func _init() -> void:
	multimesh = MultiMesh.new()
	multimesh.transform_format = MultiMesh.TRANSFORM_3D
	multimesh.mesh = _sleeper_mesh()
	material_override = fade_material()


## The sleepers' material (T-144 B): one shared shader material whose look is [method TrackMaterials.sleeper_material]'s, and whose alpha is
## the x-ray zone (1 in every other mode). Built once, like the placeholder it replaces.
static func fade_material() -> ShaderMaterial:
	if _fade_material == null:
		_fade_material = _fading(TrackMaterials.sleeper_material())
	return _fade_material


## The material of a sleeper type (T-279): timber's is [method fade_material]; concrete's and steel's are made the same way from their
## own looks, one for each look.
static func material_of(sleeper_type: String) -> ShaderMaterial:
	var look := TrackMaterials.for_sleeper(sleeper_type)
	if look == TrackMaterials.sleeper_material():
		return fade_material()
	if not _type_materials.has(look.resource_name):
		_type_materials[look.resource_name] = _fading(look)
	return _type_materials[look.resource_name]


static func _fading(look: StandardMaterial3D) -> ShaderMaterial:
	var material := ShaderMaterial.new()
	material.shader = fade_shader()
	material.set_shader_parameter("sleeper_albedo", TerrainMaterial.linear_vec3(look.albedo_color))
	material.set_shader_parameter("sleeper_roughness", look.roughness)
	return material


## The sleepers' shader resource (T-144 B), in the flavour of [method TerrainMaterial.flavour]: alpha-to-coverage under MSAA, alpha hash
## otherwise (T-144 B review item 3). [method use_coverage] switches it.
static func fade_shader() -> Shader:
	if _fade_shader == null:
		_fade_shader = Shader.new()
		_fade_shader.code = _fade_code(TerrainMaterial.coverage_on())
	return _fade_shader


## Switches the sleepers' shader to the flavour for MSAA on or off. Called from `main.gd`'s `apply_render_to`, with the terrain's.
static func use_coverage(on: bool) -> void:
	if _fade_shader != null:
		_fade_shader.code = _fade_code(on)


static func _fade_code(coverage: bool) -> String:
	return TerrainMaterial.flavour("shader_type spatial;\nrender_mode depth_draw_opaque;\n" + TerrainMaterial.XRAY_CODE + FADE_BODY, coverage)


## Places the sleepers of one chunk `[from_station, to_station)` of a track (T-224 A, the rule of `coypu_design.track.sleepers`):
## the stations are the track's own grid, `table.station_start() + k * spacing_m` (a product, so no rounding builds up along the track),
## and a station belongs to the chunk when `from_station <= s < to_station`. The chunk that reaches the track's end also takes
## `s = to_station`, so every station belongs to exactly one chunk. A station inside one of the `excluded` ranges (`[lo, hi]` pairs:
## the junctions' extents that `alignment.track_mesh` lists, T-188) gets no sleeper: the junction's own bearers take its place.
func populate(
	table: AlignmentTable,
	from_station: float,
	to_station: float,
	spacing_m: float = DEFAULT_SPACING_M,
	anchor: PackedFloat64Array = PackedFloat64Array([0.0, 0.0, 0.0]),
	excluded: Array = []
) -> void:
	Origin.place(self, anchor)

	var grid_start := table.station_start()
	var span := chunk_range(grid_start, table.station_end(), spacing_m, from_station, to_station)
	var count := span.y - span.x
	var placed := transforms(table, grid_start + float(span.x) * spacing_m, spacing_m, count, anchor)
	var kept: Array[Transform3D] = []
	for i in count:
		if not is_excluded(grid_start + float(span.x + i) * spacing_m, excluded):
			kept.append(placed[i])
	multimesh.instance_count = kept.size()
	for i in kept.size():
		multimesh.set_instance_transform(i, kept[i])


## Places the sleepers one [TrackRange] has in the chunk `[from_station, to_station)` (T-279): the type's own body at the range's own
## stations, `last` when the range ends the track. The `excluded` ranges have none, as in [method populate].
func populate_range(
	table: AlignmentTable, track: TrackRange, from_station: float, to_station: float, last: bool, anchor: PackedFloat64Array,
	excluded: Array = []
) -> void:
	Origin.place(self, anchor)
	multimesh.mesh = SleeperMeshes.body(track)
	material_override = material_of(track.sleeper_type)
	var kept := range_transforms(table, track, track.indices_in(from_station, to_station, last), anchor, excluded)
	multimesh.instance_count = kept.size()
	for i in kept.size():
		multimesh.set_instance_transform(i, kept[i])


## The tile-local frames of the rail seats of a range's sleepers `[span.x, span.y)`, less the `excluded` ones: the track's frame, lowered
## by the range's seat depth. Every other Y sleeper is turned round, so that its two arms alternate between the rails.
static func range_transforms(
	table: AlignmentTable, track: TrackRange, span: Vector2i, anchor: PackedFloat64Array, excluded: Array
) -> Array[Transform3D]:
	var out: Array[Transform3D] = []
	if span.y <= span.x:
		return out
	var turns := track.sleeper_type == TrackRange.STEEL_Y
	var poses := table.poses(track.station_of(span.x), track.spacing_m, span.y - span.x)
	for i in poses.size():
		var k := span.x + i
		if is_excluded(track.station_of(k), excluded):
			continue
		var placed := _placed(poses[i], anchor, track.seat_depth_m())
		out.append(placed.rotated_local(Vector3.UP, PI) if turns and k % 2 == 1 else placed)
	return out


## The sleeper stations of a whole track, `station_start + k * spacing_m` up to `station_end`, minus the closed `excluded` ranges.
## The same stations as `coypu_design.track.sleeper_stations` and `shared/golden/sleepers.json`.
static func stations(station_start: float, station_end: float, spacing_m: float = DEFAULT_SPACING_M, excluded: Array = []) -> PackedFloat64Array:
	var out := PackedFloat64Array()
	var span := chunk_range(station_start, station_end, spacing_m, station_start, station_end + _EPS)
	for k in range(span.x, span.y):
		var station := station_start + float(k) * spacing_m
		if not is_excluded(station, excluded):
			out.append(station)
	return out


## The index range `[k0, k1)` of the grid stations `station_start + k * spacing_m` that a chunk `[from_station, to_station)` shows:
## `from <= s < to`, and `s <= to` for the chunk that reaches the track's end (`to_station >= station_end`). A grid that does not
## exist (a spacing that is not positive, an empty track) gives an empty range.
static func chunk_range(station_start: float, station_end: float, spacing_m: float, from_station: float, to_station: float) -> Vector2i:
	if not spacing_m > 0.0 or station_end < station_start:
		return Vector2i.ZERO
	var reaches_end := to_station >= station_end - _EPS
	var k0 := maxi(int(floor((from_station - station_start) / spacing_m)) - 1, 0)
	while station_start + float(k0) * spacing_m < from_station:
		k0 += 1
	var k1 := k0
	while true:
		var s := station_start + float(k1) * spacing_m
		if s > station_end + _EPS or not (s < to_station or (reaches_end and s <= to_station)):
			break
		k1 += 1
	return Vector2i(k0, k1)


## Whether `station` lies inside one of the `excluded` ranges, each a `[lo, hi]` pair (T-188).
static func is_excluded(station: float, excluded: Array) -> bool:
	for pair: Variant in excluded:
		if pair is Array and (pair as Array).size() >= 2 and station >= float(pair[0]) and station <= float(pair[1]):
			return true
	return false


## The tile-local transforms of `count` sleepers from `from_station`, `spacing_m` apart: [method transform_for_station] at each of
## their stations, from one bulk [method AlignmentTable.poses] walk (T-185), which a span patch's rebuild of a dozen chunks needs.
static func transforms(
	table: AlignmentTable, from_station: float, spacing_m: float, count: int, anchor: PackedFloat64Array
) -> Array[Transform3D]:
	var out: Array[Transform3D] = []
	for pose in table.poses(from_station, spacing_m, count):
		out.append(_placed(pose, anchor))
	return out


## One sleeper's tile-local transform at `station`: [method AlignmentTable.sample]'s position/rotation,
## offset down the frame's own up axis so the sleeper top meets the rail foot -- cant roll and gradient
## pitch come along automatically since the basis is taken straight from the sampled frame, never
## re-derived. Pure and side-effect-free (unlike [method populate], it never touches [member multimesh]),
## which is what makes it directly unit-testable: the [MultiMesh]/RenderingServer's own instance-transform
## storage does not round-trip under Godot's headless dummy renderer, so tests assert against this
## function's return value instead of reading transforms back out of a built field.
static func transform_for_station(table: AlignmentTable, station: float, anchor: PackedFloat64Array) -> Transform3D:
	var sample := table.sample(station)
	return _placed(Transform3D(Basis(sample.rotation), sample.position), anchor)


## A sleeper at the frame `pose` (the sampled rotation and position): tile-local, and dropped by `drop_m` along the frame's own up axis. The
## origin is subtracted in float64, before the narrowing (T-233).
static func _placed(pose: Transform3D, anchor: PackedFloat64Array, drop_m: float = sleeper_drop_m()) -> Transform3D:
	var offset := Vector3(pose.origin.x - anchor[0], pose.origin.y - anchor[1], pose.origin.z - anchor[2])
	var local_position := offset - pose.basis.y * drop_m
	return Transform3D(pose.basis, local_position)


## How far below the rail-head datum a sleeper's centre sits (T-161 G1): its half height plus the rail foot depth, less the lift that keeps
## its top clear of the ballast top. [method transform_for_station] applies it along the frame's own up axis.
static func sleeper_drop_m() -> float:
	return SLEEPER_SIZE.y * 0.5 + RAIL_FOOT_DEPTH_M - SLEEPER_TOP_ABOVE_BALLAST_M


static func _sleeper_mesh() -> BoxMesh:
	if _shared_mesh == null:
		_shared_mesh = BoxMesh.new()
		_shared_mesh.size = SLEEPER_SIZE
	return _shared_mesh
