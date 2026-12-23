class_name MaterialTiles
extends Node
## The tiles of the Materials page (T-278): each material on a lit sphere one image across, rendered once in an off-screen
## [SubViewport] with its own world and kept in memory by the definition's SHA-256. Its images are read small and dropped after the render,
## so the page takes nothing from the memory of the 3D views' textures. [method set_renderer] replaces the render for a test.

## The tile of the material `sha256` is ready; null when the render gave no image (the headless renderer).
signal ready_for(sha256: String, texture: Texture2D)

const SIZE_PX := 96
## The side an image is halved to for a tile.
const IMAGE_PX := 512
const BACKGROUND := Color(0.16, 0.17, 0.19, 1.0)

var _store := TextureStore.new()
var _textures := {}  # sha -> Texture2D
var _queue: Array[Dictionary] = []
var _running := false
var _renders := 0
var _renderer := Callable()


func _init() -> void:
	name = "MaterialTiles"


func set_request(request: Callable) -> void:
	_store.set_request(request)


## Test seam: `(item) -> Image` instead of the SubViewport render. Empty restores the render.
func set_renderer(renderer: Callable) -> void:
	_renderer = renderer


func render_count() -> int:
	return _renders


func cached(sha: String) -> Texture2D:
	return _textures.get(sha)


## Coroutine. Renders the tiles of `items` (`material.list` entries) that are not held, one after the other, and forgets the others.
func want(items: Array) -> void:
	var shas := {}
	_queue.clear()
	for item: Dictionary in items:
		var sha := String(item["sha256"])
		shas[sha] = true
		if not _textures.has(sha):
			_queue.append(item)
	for sha: String in _textures.keys():
		if not shas.has(sha):
			_textures.erase(sha)
	if _running:
		return
	_running = true
	while not _queue.is_empty():
		var item: Dictionary = _queue.pop_front()
		var sha := String(item["sha256"])
		_renders += 1
		var image: Image = null
		if _renderer.is_valid():
			image = await _renderer.call(item)
		else:
			image = await _render(item)
		if image != null and not image.is_empty():
			_textures[sha] = ImageTexture.create_from_image(image)
		ready_for.emit(sha, _textures.get(sha))
	_running = false


func is_busy() -> bool:
	return _running


## How often an image's sides are halved so that the larger is at most `side`.
static func halvings_for(width: int, height: int, side: int) -> int:
	var by := 0
	while maxi(width, height) >> by > side:
		by += 1
	return by


func _render(item: Dictionary) -> Image:
	var textures := {}
	var mean := Color.WHITE
	for image: Dictionary in item.get("images", []):
		var role := String(image["role"])
		var made := await _store.image_of(String(image["sha256"]), role, halvings_for(int(image["width"]), int(image["height"]), IMAGE_PX))
		if made != null:
			textures[role] = ImageTexture.create_from_image(made)
			if role == TextureStore.COLOUR:
				mean = TextureStore.mean_of(made)
	if not is_inside_tree():
		return null
	var radius := 0.5 * float(item.get("size_m", 1.0))
	var viewport := SubViewport.new()
	viewport.name = "TileViewport"
	viewport.size = Vector2i(SIZE_PX, SIZE_PX)
	viewport.own_world_3d = true
	viewport.msaa_3d = Viewport.MSAA_4X
	viewport.render_target_update_mode = SubViewport.UPDATE_DISABLED
	var environment := Environment.new()
	environment.background_mode = Environment.BG_COLOR
	environment.background_color = BACKGROUND
	environment.ambient_light_source = Environment.AMBIENT_SOURCE_COLOR
	environment.ambient_light_color = Color(0.45, 0.46, 0.5)
	var world := WorldEnvironment.new()
	world.environment = environment
	viewport.add_child(world)
	add_child(viewport)
	var sphere := SphereMesh.new()
	sphere.radius = radius
	sphere.height = 2.0 * radius
	var ball := MeshInstance3D.new()
	ball.mesh = sphere
	var material := ShaderMaterial.new()
	material.shader = TexturedMaterials.CLEAR if float(item.get("opacity", 1.0)) < 1.0 else TexturedMaterials.OPAQUE
	TexturedMaterials.paint(material, item, textures, mean)
	material.set_shader_parameter("mapping", TexturedMaterials.BOX)
	ball.material_override = material
	viewport.add_child(ball)
	var light := DirectionalLight3D.new()
	light.rotation_degrees = Vector3(-45.0, 40.0, 0.0)
	viewport.add_child(light)
	var camera := Camera3D.new()
	camera.fov = 30.0
	camera.near = radius * 0.1
	camera.far = radius * 20.0
	viewport.add_child(camera)
	camera.look_at_from_position(Vector3(0.0, 0.35, 1.0).normalized() * radius * 4.3, Vector3.ZERO, Vector3.UP)
	camera.current = true
	viewport.render_target_update_mode = SubViewport.UPDATE_ONCE
	await RenderingServer.frame_post_draw
	await RenderingServer.frame_post_draw
	var image := viewport.get_texture().get_image() if viewport.get_texture() != null else null
	viewport.queue_free()
	return image
