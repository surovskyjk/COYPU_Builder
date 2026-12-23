class_name MaterialPreview
extends SubViewportContainer
## The preview of a material (T-278, contract item 4) against a grid of 1 m: a bend of a road, 3 m wide, and a box of 1 m that stands turned
## beside it. The three mappings differ to the eye: `world` runs straight through the bend and the box, `surface` follows the bend, `item`
## turns with the box. The preview has its own world and draws only when what it shows changed.

const SIZE := Vector2i(400, 300)
const BEND_RADIUS_M := 7.0
const ROAD_WIDTH_M := 3.0
const BEND_RAD := 1.1
const BEND_STEPS := 24
const GRID_M := 1.0
const GRID_COLOUR := Color(1.0, 1.0, 1.0, 0.45)
const GROUND := Color(0.3, 0.32, 0.34)

var _viewport := SubViewport.new()
var _road := MeshInstance3D.new()
var _box := MeshInstance3D.new()
var _road_material := ShaderMaterial.new()
var _box_material := ShaderMaterial.new()


func _init() -> void:
	name = "MaterialPreview"
	custom_minimum_size = Vector2(SIZE)
	stretch = true
	_viewport.name = "View"
	_viewport.size = SIZE
	_viewport.own_world_3d = true
	_viewport.msaa_3d = Viewport.MSAA_4X
	_viewport.render_target_update_mode = SubViewport.UPDATE_ONCE
	add_child(_viewport)
	var environment := Environment.new()
	environment.background_mode = Environment.BG_COLOR
	environment.background_color = Color(0.16, 0.17, 0.19)
	environment.ambient_light_source = Environment.AMBIENT_SOURCE_COLOR
	environment.ambient_light_color = Color(0.6, 0.62, 0.66)
	var world := WorldEnvironment.new()
	world.environment = environment
	_viewport.add_child(world)
	var light := DirectionalLight3D.new()
	light.rotation_degrees = Vector3(-50.0, 35.0, 0.0)
	_viewport.add_child(light)
	var ground := MeshInstance3D.new()
	var plane := PlaneMesh.new()
	plane.size = Vector2(40.0, 40.0)
	ground.mesh = plane
	ground.position.y = -0.02
	var ground_material := StandardMaterial3D.new()
	ground_material.albedo_color = GROUND
	ground.material_override = ground_material
	_viewport.add_child(ground)
	_road.name = "Road"
	_road.mesh = bend()
	_road.material_override = _road_material
	_viewport.add_child(_road)
	_box.name = "Box"
	var cube := BoxMesh.new()
	cube.size = Vector3.ONE
	_box.mesh = cube
	_box.position = Vector3(2.4, 0.5, 0.2)
	_box.rotation.y = deg_to_rad(25.0)
	_box.material_override = _box_material
	_viewport.add_child(_box)
	var grid := MeshInstance3D.new()
	grid.name = "Grid"
	grid.mesh = grid_mesh()
	_viewport.add_child(grid)
	var camera := Camera3D.new()
	camera.fov = 40.0
	_viewport.add_child(camera)
	camera.look_at_from_position(Vector3(1.2, 6.2, 6.4), Vector3(0.4, 0.0, -0.4), Vector3.UP)
	camera.current = true


## Shows the definition `item` with its `textures` by role and the `mean` of its colour image.
func show_material(item: Dictionary, textures: Dictionary, mean: Color) -> void:
	var mapping := String(item.get("mapping", "world"))
	for material: ShaderMaterial in [_road_material, _box_material]:
		material.shader = TexturedMaterials.OPAQUE if float(item.get("opacity", 1.0)) >= 1.0 else TexturedMaterials.CLEAR
		TexturedMaterials.paint(material, item, textures, mean)
	_road_material.set_shader_parameter("mapping", TexturedMaterials.SURFACE if mapping == "surface" else TexturedMaterials.WORLD)
	_box_material.set_shader_parameter("mapping", TexturedMaterials.WORLD if mapping == "world" else TexturedMaterials.BOX)
	_viewport.render_target_update_mode = SubViewport.UPDATE_ONCE


func road_material() -> ShaderMaterial:
	return _road_material


func box_material() -> ShaderMaterial:
	return _box_material


## The bend of the road, with the offset and the station in metres as its coordinates, as the track and the roads give them.
static func bend() -> ArrayMesh:
	var vertices := PackedVector3Array()
	var normals := PackedVector3Array()
	var uvs := PackedVector2Array()
	var indices := PackedInt32Array()
	for step in BEND_STEPS + 1:
		var angle := BEND_RAD * (float(step) / BEND_STEPS - 0.5)
		for side: float in [-0.5, 0.5]:
			var radius := BEND_RADIUS_M + side * ROAD_WIDTH_M
			vertices.append(Vector3(radius * cos(angle) - BEND_RADIUS_M - 0.6, 0.0, -radius * sin(angle)))
			normals.append(Vector3.UP)
			uvs.append(Vector2(side * ROAD_WIDTH_M, BEND_RADIUS_M * angle))
		if step > 0:
			var a := 2 * (step - 1)
			indices.append_array(PackedInt32Array([a, a + 2, a + 1, a + 1, a + 2, a + 3]))
	var arrays := []
	arrays.resize(Mesh.ARRAY_MAX)
	arrays[Mesh.ARRAY_VERTEX] = vertices
	arrays[Mesh.ARRAY_NORMAL] = normals
	arrays[Mesh.ARRAY_TEX_UV] = uvs
	arrays[Mesh.ARRAY_INDEX] = indices
	var mesh := ArrayMesh.new()
	mesh.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arrays)
	return mesh


## Lines [constant GRID_M] apart, just above the road.
static func grid_mesh() -> ImmediateMesh:
	var mesh := ImmediateMesh.new()
	var material := StandardMaterial3D.new()
	material.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	material.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	material.albedo_color = GRID_COLOUR
	mesh.surface_begin(Mesh.PRIMITIVE_LINES, material)
	for step in range(-6, 7):
		var at := float(step) * GRID_M
		mesh.surface_add_vertex(Vector3(at, 0.015, -6.0))
		mesh.surface_add_vertex(Vector3(at, 0.015, 6.0))
		mesh.surface_add_vertex(Vector3(-6.0, 0.015, at))
		mesh.surface_add_vertex(Vector3(6.0, 0.015, at))
	mesh.surface_end()
	return mesh
