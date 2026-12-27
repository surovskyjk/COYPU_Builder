class_name GroundGrid
extends MeshInstance3D
## A level grid to stand on while no terrain covers the place (T-306): 10 m lines and stronger 100 m lines at the round values of the
## project's map coordinates, fading with distance. One draw call; the shader draws it behind every surface.
##
## It lies at the project's height, or a whole number of [constant STEP_M] over or under it: the step that keeps it just under what the
## camera looks at, since a line may climb or fall far from its start. A new step is eased, never jumped to.
##
## It shows in the engineering look while its switch is on ([method ViewState.ground_grid]) and a project is open.
## A terrain that covers the point the camera looks at hides it. Neither VR nor the presentation look draws it. A still or a video
## shows what the view shows, so it holds the grid only while the switch is on. An export reads the backend's model and never holds it.

const SHADER := preload("res://addons/coypu_viewport/view_looks/ground_grid.gdshader")
const MAJOR_M := 100.0
## The project's height is the rail's at the first alignment's start; the ground lies about a track's build-up under it.
const UNDER_RAIL_M := 0.9
const STEP_M := 5.0
const EASE_M_PER_S := 8.0
const CHECK_EVERY_S := 0.25

var _terrain_at := Callable()
var _focus := Callable()
var _suppressed := false
var _since_check := 0.0
var _height := 0.0


func _init() -> void:
	name = "GroundGrid"
	var plane := PlaneMesh.new()
	plane.size = Vector2(2.0, 2.0)
	mesh = plane
	var material := ShaderMaterial.new()
	material.shader = SHADER
	material.render_priority = Material.RENDER_PRIORITY_MIN  # before every other see-through surface, which then draws over it
	material_override = material
	cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	gi_mode = GeometryInstance3D.GI_MODE_DISABLED
	custom_aabb = AABB(Vector3(-1e6, -1e6, -1e6), Vector3(2e6, 2e6, 2e6))  # the vertex stage moves it with the camera
	visible = false


## `terrain_at` answers whether a shown terrain covers a base-relative plan point `(x, z)`; `focus` gives the render-space point the
## camera looks at, or null while no camera is in the tree (as a scene is torn down).
func setup(terrain_at: Callable, focus: Callable) -> void:
	_terrain_at = terrain_at
	_focus = focus
	EventBus.view_changed.connect(refresh)
	EventBus.project_changed.connect(refresh)
	EventBus.layers_changed.connect(refresh)
	Origin.base_point_changed.connect(refresh.unbind(3))
	Origin.origin_shifted.connect(refresh.unbind(1))
	refresh()
	_settle_at(level_under(_looked_at()[1]))


## Hides the grid whatever the view asks for: a run for captures keeps its plain background.
func set_suppressed(on: bool) -> void:
	_suppressed = on
	refresh()


func _process(delta: float) -> void:
	_since_check += delta
	if _since_check >= CHECK_EVERY_S:
		refresh()
	var level := level_under(_looked_at()[1])
	if _height != level:
		_settle_at(move_toward(_height, level, EASE_M_PER_S * delta) if visible else level)


func _settle_at(height: float) -> void:
	_height = height
	Origin.place(self, PackedFloat64Array([0.0, height - UNDER_RAIL_M, 0.0]))


## The grid's height, before the build-up is taken off, for a base-relative height `y` the camera looks at.
static func level_under(y: float) -> float:
	return floorf(y / STEP_M + 0.01) * STEP_M


## What the camera looks at, base-relative.
func _looked_at() -> PackedFloat64Array:
	var at: Variant = _focus.call() if _focus.is_valid() else null
	return Origin.render_to_base(at) if at != null else PackedFloat64Array([0.0, 0.0, 0.0])


## Lines the grid up with the map and decides whether it shows.
func refresh() -> void:
	_since_check = 0.0
	(material_override as ShaderMaterial).set_shader_parameter(&"phase", phase_of(Origin.from_render64(PackedFloat64Array([0.0, 0.0, 0.0]))))
	visible = wanted(Session.view(), not Session.project_id().is_empty(), _suppressed) and not _covered()


static func wanted(view: ViewState, project_open: bool, suppressed: bool) -> bool:
	return project_open and not suppressed and view.ground_grid() and view.look() == ViewState.ENGINEERING


## Where the round 100 m of the map lie in render space, within one spacing, when the render origin stands at `(E, N, H)`.
static func phase_of(origin_enh: PackedFloat64Array) -> Vector2:
	return Vector2(fposmod(-origin_enh[0], MAJOR_M), fposmod(origin_enh[1], MAJOR_M))


func _covered() -> bool:
	if not _terrain_at.is_valid():
		return false
	var at := _looked_at()
	return bool(_terrain_at.call(at[0], at[2]))
