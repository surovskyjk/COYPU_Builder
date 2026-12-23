class_name LibraryThumbnails
extends Node
## The library's thumbnails (T-193, contract: the library panel). A thumbnail is rendered once per mesh key, in an off-screen
## [SubViewport] with its own world, and kept twice: in memory, and as a PNG under `user://library_thumbnails/`, so a later run reads
## it instead of rendering again. An entry of one instance is keyed by its mesh key; an assembly by the SHA-256 of its mesh keys and
## their transforms, which together say what it draws.
##
## The meshes and the transforms are the backend's ([ObjectMeshes], the catalogue entry's `instance_transforms`); the camera is framed
## on their bounds, which is a view, not geometry. [method set_renderer] replaces the render for a test: `(entry) -> Image`.

const DIRECTORY := "user://library_thumbnails"
const SIZE_PX := 64
const BACKGROUND := Color(0.16, 0.17, 0.19, 1.0)
## Where a sign's face is seen from (T-281): an item's face looks to its -x, which is Godot's -x too.
const FACE_VIEW := Vector3(-1.0, 0.12, 0.3)
## Behind a sign or a signal: both a white board and a black signal head stand out from it.
const FACE_BACKGROUND := Color(0.36, 0.43, 0.5, 1.0)
const HEAD_MATERIAL := "signal_head"
const FACE_MATERIALS: Array[String] = ["retro_", "paint_"]

var _meshes: ObjectMeshes
var _directory := DIRECTORY
var _textures := {}  # key -> Texture2D
var _pending := {}  # key -> true while it renders
var _renders := 0
var _renderer := Callable()

## A thumbnail of `key` is ready (rendered or read).
signal ready_for(key: String, texture: Texture2D)


func _init(meshes: ObjectMeshes = null, directory: String = DIRECTORY) -> void:
	name = "LibraryThumbnails"
	_meshes = meshes
	_directory = directory


func set_meshes(meshes: ObjectMeshes) -> void:
	_meshes = meshes


## Test seam: `(entry) -> Image` instead of the SubViewport render. Empty restores the render.
func set_renderer(renderer: Callable) -> void:
	_renderer = renderer


func directory() -> String:
	return _directory


## How many thumbnails were rendered in this run: each key once, and none whose PNG was cached.
func render_count() -> int:
	return _renders


## The box of a sign's face or a signal's head (T-281): of the mesh's surfaces in the materials of [constant FACE_MATERIALS]; null when
## it has none. A signal is framed on its head alone, where its lamps are.
static func face_box(mesh: ArrayMesh) -> Variant:
	var heads := {}
	var faces := {}
	for surface in mesh.get_surface_count():
		var material_name := mesh.surface_get_name(surface)
		if material_name.begins_with(HEAD_MATERIAL):
			heads[surface] = true
		elif FACE_MATERIALS.any(func(prefix: String) -> bool: return material_name.begins_with(prefix)):
			faces[surface] = true
	var box: Variant = null
	for surface: int in (heads if not heads.is_empty() else faces):
		var arrays := mesh.surface_get_arrays(surface)
		var positions: PackedVector3Array = arrays[Mesh.ARRAY_VERTEX]
		for index: int in arrays[Mesh.ARRAY_INDEX]:
			box = AABB(positions[index], Vector3.ZERO) if box == null else (box as AABB).expand(positions[index])
	return box


## The key a thumbnail of `entry` is kept by; empty when the entry draws nothing.
static func key_of(entry: Dictionary) -> String:
	var keys: Array = entry.get("mesh_keys", [])
	if keys.is_empty():
		return ""
	if keys.size() == 1:
		return String(keys[0])
	var parts := PackedStringArray()
	var transforms: Array = entry.get("instance_transforms", [])
	for index in keys.size():
		parts.append(String(keys[index]))
		if index < transforms.size():
			parts.append(var_to_str(transforms[index]))
	return "|".join(parts).sha256_text()


func path_of(key: String) -> String:
	return "%s/%s.png" % [_directory, key]


## The thumbnail of `entry` if it is in memory, else null (nothing starts).
func cached(entry: Dictionary) -> Texture2D:
	return _textures.get(key_of(entry))


## Coroutine. The thumbnail of `entry`: from memory, from its PNG, or rendered and saved. Null when the entry draws nothing or the
## render gives no image (the headless renderer).
func thumbnail(entry: Dictionary) -> Texture2D:
	var key := key_of(entry)
	if key.is_empty():
		return null
	if _textures.has(key):
		return _textures[key]
	if _pending.has(key):
		while true:
			var got: Array = await ready_for
			if String(got[0]) == key:
				return got[1]
	if FileAccess.file_exists(path_of(key)):
		var image := Image.load_from_file(ProjectSettings.globalize_path(path_of(key)))
		if image != null and not image.is_empty():
			var read := ImageTexture.create_from_image(image)
			_textures[key] = read
			ready_for.emit(key, read)
			return read
	_pending[key] = true
	_renders += 1
	var rendered: Image = await _render(entry)
	_pending.erase(key)
	var texture: Texture2D = null
	if rendered != null and not rendered.is_empty():
		DirAccess.make_dir_recursive_absolute(ProjectSettings.globalize_path(_directory))
		rendered.save_png(path_of(key))
		texture = ImageTexture.create_from_image(rendered)
		_textures[key] = texture
	ready_for.emit(key, texture)
	return texture


func _render(entry: Dictionary) -> Image:
	if _renderer.is_valid():
		return await _renderer.call(entry)
	if _meshes == null:
		return null
	var keys: Array = entry.get("mesh_keys", [])
	var transforms: Array = entry.get("instance_transforms", [])
	var viewport := SubViewport.new()
	viewport.name = "ThumbnailViewport"
	viewport.size = Vector2i(SIZE_PX, SIZE_PX)
	viewport.own_world_3d = true
	viewport.transparent_bg = false
	viewport.render_target_update_mode = SubViewport.UPDATE_DISABLED
	var environment := Environment.new()
	environment.background_mode = Environment.BG_COLOR
	environment.background_color = BACKGROUND
	environment.ambient_light_source = Environment.AMBIENT_SOURCE_COLOR
	environment.ambient_light_color = Color(0.55, 0.55, 0.6)
	var world := WorldEnvironment.new()
	world.environment = environment
	viewport.add_child(world)
	# In the tree from the start, so a render still awaiting its meshes is freed with this node, never left an orphan.
	add_child(viewport)
	var bounds := AABB()
	var first := true
	var faced := false
	for index in mini(keys.size(), transforms.size()):
		var mesh := await _meshes.mesh(String(keys[index]))
		if not is_instance_valid(viewport):
			return null
		if mesh == null:
			continue
		var row := PackedFloat32Array(transforms[index])
		var transform := ObjectMeshes.transform_of(row, 0)
		var instance := MeshInstance3D.new()
		instance.mesh = mesh
		TexturedMaterials.show_built(instance)  # T-278: the picture is kept for other projects too
		instance.transform = transform
		viewport.add_child(instance)
		# T-281: a sign or a signal is framed on its face, from the side its face looks to.
		var face: Variant = face_box(mesh) if not String(entry.get("group", "")).is_empty() else null
		faced = faced or face != null
		var box := transform * (face as AABB if face != null else mesh.get_aabb())
		bounds = box if first else bounds.merge(box)
		first = false
	if first:
		viewport.free()
		return null
	var light := DirectionalLight3D.new()
	light.rotation_degrees = Vector3(-50.0, 35.0, 0.0)
	viewport.add_child(light)
	var camera := Camera3D.new()
	var centre := bounds.get_center()
	var radius := maxf(bounds.size.length() * 0.5, 0.25)
	camera.fov = 35.0
	camera.near = radius * 0.05
	camera.far = radius * 20.0
	var eye := centre + Vector3(1.0, 0.75, 1.2).normalized() * radius / sin(deg_to_rad(camera.fov * 0.5))
	if faced:
		light.rotation_degrees = Vector3(-35.0, -70.0, 0.0)
		environment.background_color = FACE_BACKGROUND
		eye = centre + FACE_VIEW.normalized() * 0.64 * maxf(bounds.size.y, bounds.size.z) / tan(deg_to_rad(camera.fov * 0.5))
	viewport.add_child(camera)
	camera.look_at_from_position(eye, centre, Vector3.UP)
	camera.current = true
	viewport.render_target_update_mode = SubViewport.UPDATE_ONCE
	await RenderingServer.frame_post_draw
	await RenderingServer.frame_post_draw
	var image := viewport.get_texture().get_image() if viewport.get_texture() != null else null
	viewport.queue_free()
	return image
