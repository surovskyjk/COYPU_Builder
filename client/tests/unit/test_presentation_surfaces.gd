extends GdUnitTestSuite
## PresentationSurfaces and the surface patterns (T-277, ADR 0025 §3): the presentation look draws the design's own surfaces with their
## families' patterns by swapping their materials, and every other look gives each surface its own material back. No backend.

const SHADER := "res://addons/coypu_viewport/view_looks/procedural_family.gdshader"
const PATTERNS := "res://addons/coypu_viewport/view_looks/surface_patterns.gdshaderinc"

var _root: Node3D


func before_test() -> void:
	_root = auto_free(Node3D.new())
	add_child(_root)
	PresentationSurfaces.apply(ViewState.ENGINEERING, _root)


func after_test() -> void:
	PresentationSurfaces.apply(ViewState.ENGINEERING, _root)
	ViewLook.hold_still(false)


static func _named(resource_name: String, colour := Color(0.2, 0.4, 0.6)) -> StandardMaterial3D:
	var material := StandardMaterial3D.new()
	material.resource_name = resource_name
	material.albedo_color = colour
	return material


static func _mesh(materials: Array) -> ArrayMesh:
	var mesh := ArrayMesh.new()
	for material: Material in materials:
		var arrays := []
		arrays.resize(Mesh.ARRAY_MAX)
		arrays[Mesh.ARRAY_VERTEX] = PackedVector3Array([Vector3.ZERO, Vector3.RIGHT, Vector3.BACK])
		mesh.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arrays)
		mesh.surface_set_material(mesh.get_surface_count() - 1, material)
	return mesh


func _shown(mesh: Mesh) -> MeshInstance3D:
	var node := MeshInstance3D.new()
	node.mesh = mesh
	_root.add_child(node)
	return node


static func _family(material: Material) -> String:
	return String(PresentationMaterials.families()[int((material as ShaderMaterial).get_shader_parameter("family"))])


func test_the_presentation_look_swaps_a_surfaces_material_and_the_next_look_gives_it_back() -> void:
	var steel := _named("ObjectMaterial_steel")
	var unknown := _named("ObjectMaterial_rubber")
	var unnamed := _named("")
	var mesh := _mesh([steel, unknown, unnamed])
	_shown(mesh)
	PresentationSurfaces.apply(ViewState.PRESENTATION, _root)
	assert_str(_family(mesh.surface_get_material(0))).is_equal("steel")
	assert_object(mesh.surface_get_material(1)).is_same(unknown)
	assert_object(mesh.surface_get_material(2)).is_same(unnamed)
	for look: StringName in [ViewState.ENGINEERING, ViewState.VR]:
		PresentationSurfaces.apply(ViewState.PRESENTATION, _root)
		PresentationSurfaces.apply(look, _root)
		assert_object(mesh.surface_get_material(0)).is_same(steel)
		assert_bool(mesh.has_meta(PresentationSurfaces.MATERIALS_META)).is_false()


func test_a_mesh_many_instances_share_is_dressed_once_and_no_node_is_added() -> void:
	var mesh := _mesh([_named("TrackMaterial_Ballast")])
	var multimesh := MultiMesh.new()
	multimesh.mesh = mesh
	var many := MultiMeshInstance3D.new()
	many.multimesh = multimesh
	_root.add_child(many)
	_shown(mesh)
	_shown(mesh)
	PresentationSurfaces.apply(ViewState.PRESENTATION, _root)
	assert_str(_family(mesh.surface_get_material(0))).is_equal("ballast")
	assert_int(_root.get_child_count()).is_equal(3)
	PresentationSurfaces.apply(ViewState.ENGINEERING, _root)
	assert_str(mesh.surface_get_material(0).resource_name).is_equal("TrackMaterial_Ballast")


func test_each_of_the_designs_materials_takes_its_family() -> void:
	var expected := {
		"TrackMaterial_Rail": "rail_steel", "TrackMaterial_Ballast": "ballast", "TrackMaterial_Road_Placeholder": "asphalt",
		"CorridorMaterial_slope_Current": "grass", "CorridorMaterial_formation_Current": "gravel",
		"CorridorMaterial_ballast_Current": "ballast", "ObjectMaterial_concrete": "concrete", "ObjectMaterial_foliage": "grass",
	}  # fmt: skip
	for name: String in expected:
		var twin := PresentationSurfaces.twin_of(_named(name))
		assert_object(twin).override_failure_message(name).is_not_null()
		assert_str(_family(twin)).override_failure_message(name).is_equal(expected[name])
	assert_str(_family(PresentationSurfaces.twin_of(TrackMaterials.ballast_material()))).is_equal("ballast")
	assert_object(PresentationSurfaces.twin_of(TrackMaterials.rail_material())).is_not_null()
	assert_object(PresentationSurfaces.twin_of(TrackMaterials.road_material())).is_not_null()


## A stale corridor's colour is a warning and a see-through surface shows what is behind it: neither is covered by a pattern.
func test_a_stale_corridor_and_a_see_through_surface_keep_their_material() -> void:
	assert_object(PresentationSurfaces.twin_of(_named("CorridorMaterial_slope_Stale"))).is_null()
	var glass := _named("ObjectMaterial_steel")
	glass.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	assert_object(PresentationSurfaces.twin_of(glass)).is_null()


func test_a_twin_keeps_the_colour_the_sides_and_the_offset_of_the_material_it_stands_for() -> void:
	var own := _named("ObjectMaterial_steel", Color(0.7, 0.1, 0.1))
	var twin := PresentationSurfaces.twin_of(own)
	assert_that(twin.get_shader_parameter("albedo")).is_equal(own.albedo_color)
	assert_object(PresentationSurfaces.twin_of(_named("ObjectMaterial_steel", Color(0.7, 0.1, 0.1)))).is_same(twin)
	assert_bool(twin.shader.code.contains("cull_disabled")).is_false()
	var slope := _named("CorridorMaterial_slope_Current", Color.MAGENTA)
	slope.cull_mode = BaseMaterial3D.CULL_DISABLED
	slope.grow = true
	slope.grow_amount = 0.04
	var grass := PresentationSurfaces.twin_of(slope)
	assert_bool(grass.shader.code.contains("render_mode cull_disabled;")).is_true()
	assert_float(grass.get_shader_parameter("grow_m")).is_equal_approx(0.04, 1e-6)
	assert_that(grass.get_shader_parameter("albedo")).is_not_equal(Color.MAGENTA)


func test_a_mesh_whose_material_is_set_again_is_dressed_by_a_refresh() -> void:
	var mesh := _mesh([_named("CorridorMaterial_slope_Current")])
	_shown(mesh)
	PresentationSurfaces.apply(ViewState.PRESENTATION, _root)
	var stale := _named("CorridorMaterial_slope_Stale")
	mesh.surface_set_material(0, stale)
	PresentationSurfaces.refresh(mesh)
	assert_object(mesh.surface_get_material(0)).is_same(stale)
	PresentationSurfaces.apply(ViewState.ENGINEERING, _root)
	assert_object(mesh.surface_get_material(0)).is_same(stale)


func test_an_override_is_dressed_and_given_back() -> void:
	var node := _shown(BoxMesh.new())
	var own := _named("ObjectMaterial_concrete")
	node.material_override = own
	PresentationSurfaces.apply(ViewState.PRESENTATION, _root)
	assert_str(_family(node.material_override)).is_equal("concrete")
	PresentationSurfaces.apply(ViewState.ENGINEERING, _root)
	assert_object(node.material_override).is_same(own)


## Every layer of a pattern is behind a fade of the pixel's footprint, so none shimmers far away, and no pattern reads a file.
func test_the_patterns_fade_with_the_footprint_and_read_no_texture() -> void:
	var code := (load(PATTERNS) as ShaderInclude).code
	assert_bool(code.contains("sampler2D")).is_false()
	for pattern: String in ["stones", "meadow", "earth", "crowns", "asphalt", "concrete", "tiles", "timber"]:
		var from := code.find("vec3 %s(" % pattern)
		assert_int(from).override_failure_message(pattern).is_greater(-1)
		assert_int(code.substr(from, code.find("\n}\n", from) - from).count("grain_fade(footprint")) \
			.override_failure_message(pattern).is_greater_equal(1)
	var family := (load(SHADER) as Shader).code
	assert_bool(family.contains("fwidth(world_position)")).is_true()
	assert_bool(family.contains("TIME")).is_false()


func test_the_wind_blows_in_the_presentation_look_alone_and_stops_for_an_output() -> void:
	assert_bool(ViewLook.sways(ViewState.ENGINEERING)).is_false()
	assert_bool(ViewLook.sways(ViewState.VR)).is_false()
	var free := DisplayServer.accessibility_should_reduce_animation() != 1
	assert_bool(ViewLook.sways(ViewState.PRESENTATION)).is_equal(free)
	ViewLook.hold_still(true)
	assert_bool(ViewLook.sways(ViewState.PRESENTATION)).is_false()
	assert_bool(ContextMaterials.sways()).is_false()
	ViewLook.hold_still(false)
	ContextMaterials.set_sway(true)
	assert_float(float(ContextMaterials.opaque_for_key("tree_conifer").get_shader_parameter("sway_m"))).is_greater(0.0)
	ContextMaterials.set_sway(false)
	assert_float(float(ContextMaterials.opaque_for_key("tree_conifer").get_shader_parameter("sway_m"))).is_equal(0.0)
