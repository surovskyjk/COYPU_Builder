class_name FoliagePictures
extends Node
## The two pictures the trees of the presentation and VR looks are drawn with (T-318), both made in code:
## - the leaves ([method leaves]): four cells, one a kind of clump ([FoliageShapes]), drawn leaf by leaf into an image;
## - the far pictures ([method far]): every variant of every model seen from [constant VIEWS] heights, taken once by the renderer from the
##   very shapes and shader the near trees have, so a tree looks alike on both sides of the distance where it turns into its picture.
##
## Before the far pictures are taken, and without a renderer (the headless tests), the trees keep their near shape at every distance.

## Emitted once, when the far pictures are ready.
signal taken

const LEAF_CELL := 256
const FAR_CELL := 128
## The heights the far pictures are taken from: level with the tree, then 30, 60 and 90 degrees above it.
const VIEWS := 4
const COLUMNS := 16
## The crown's radius over the height the pictures are taken with, by model: the backend's usual tree and shrub.
const NOMINAL_RATIO := {"tree_broadleaf": 0.3, "tree_conifer": 0.3, "shrub": 0.55}
## Half a far picture's side, as a share of the tree's height: a tree and its crown fit in it from every height.
const FRAME_OF := {"tree_broadleaf": 0.62, "tree_conifer": 0.62, "shrub": 0.76}

static var _leaves: ImageTexture
static var _leaves_work := WorkerImage.new(leaves_image)
static var _far: ImageTexture
static var _taking: FoliagePictures


## Begins to draw the leaves on a worker, so the first look that shows them does not wait.
static func prepare() -> void:
	_leaves_work.start()


## The leaf picture: colour is the leaf's own share of light, alpha its outline. Made on first use; main thread only.
static func leaves() -> ImageTexture:
	if _leaves == null:
		_leaves = ImageTexture.create_from_image(_leaves_work.take())
	return _leaves


## The far pictures, or null until [method take] has them.
static func far() -> ImageTexture:
	return _far


## The first cell of `model` in the far pictures; variant `v` seen from height `h` is cell first + VIEWS * v + h.
static func first_cell(model: String) -> int:
	var cell := 0
	for name: String in TreeSpecies.VARIANTS:
		if name == model:
			return cell
		cell += VIEWS * (TreeSpecies.VARIANTS[name] as Array).size()
	return cell


static func rows() -> int:
	return ceili(float(first_cell("")) / COLUMNS)


## Takes the far pictures once, over the next frames, under `tree`'s root. Does nothing while they are being taken, once they are, and
## without a renderer.
static func take(tree: SceneTree) -> void:
	if _far != null or _taking != null or tree == null or DisplayServer.get_name() == "headless":
		return
	_taking = FoliagePictures.new()
	_taking.name = "FoliagePictures"
	tree.root.add_child.call_deferred(_taking)


func _ready() -> void:
	var viewport := SubViewport.new()
	viewport.size = Vector2i(COLUMNS, rows()) * FAR_CELL
	viewport.own_world_3d = true
	viewport.transparent_bg = true
	viewport.msaa_3d = Viewport.MSAA_4X
	viewport.render_target_update_mode = SubViewport.UPDATE_ALWAYS
	add_child(viewport)
	var environment := WorldEnvironment.new()
	environment.environment = Environment.new()
	environment.environment.background_mode = Environment.BG_CLEAR_COLOR
	viewport.add_child(environment)
	var camera := Camera3D.new()
	camera.projection = Camera3D.PROJECTION_ORTHOGONAL
	camera.keep_aspect = Camera3D.KEEP_WIDTH
	camera.size = COLUMNS
	camera.position = Vector3(0.5 * COLUMNS, -0.5 * rows(), 10.0)
	camera.far = 20.0
	viewport.add_child(camera)
	for model: String in TreeSpecies.VARIANTS:
		viewport.add_child(_sitters(model))
	for frame in 4:
		await RenderingServer.frame_post_draw
	var image := viewport.get_texture().get_image()
	if image != null and not image.is_empty():
		image.fix_alpha_edges()
		image.generate_mipmaps()
		_far = ImageTexture.create_from_image(image)
		FoliageModels.use_far_pictures(_far)
	_taking = null
	taken.emit()
	queue_free()


## Every variant of `model` once a height, each in its own square of the picture, turned so that the camera sees it from that height.
static func _sitters(model: String) -> MultiMeshInstance3D:
	var count := (TreeSpecies.VARIANTS[model] as Array).size()
	var ratio: float = NOMINAL_RATIO[model]
	var scale := 0.5 / float(FRAME_OF[model])
	var multimesh := MultiMesh.new()
	multimesh.transform_format = MultiMesh.TRANSFORM_3D
	multimesh.use_custom_data = true
	multimesh.instance_count = count * VIEWS
	multimesh.mesh = FoliageModels.mesh_of(model)
	for variant in count:
		for view in VIEWS:
			var cell := first_cell(model) + VIEWS * variant + view
			var middle := Vector3(cell % COLUMNS + 0.5, -(cell / COLUMNS) - 0.5, 0.0)
			var turned := Basis(Vector3.RIGHT, deg_to_rad(90.0 * view / float(VIEWS - 1))) * Basis.from_scale(Vector3(ratio, 1.0, ratio) * scale)
			multimesh.set_instance_transform(VIEWS * variant + view, Transform3D(turned, middle - turned * Vector3(0.0, 0.5, 0.0)))
			multimesh.set_instance_custom_data(VIEWS * variant + view, Color(0.5, 0.0, (float(variant) + 0.5) / float(count), 0.0))
	var node := MultiMeshInstance3D.new()
	node.multimesh = multimesh
	node.material_override = FoliageModels.sitter_material(model)
	node.custom_aabb = AABB(Vector3(-100, -100, -100), Vector3(200, 200, 200))
	return node


# --- the leaves ---------------------------------------------------------------------------------------------------------------------

static func leaves_image() -> Image:
	var side := 2 * LEAF_CELL
	var data := PackedByteArray()
	data.resize(side * side * 4)
	var rng := RandomNumberGenerator.new()
	rng.seed = 318
	_cluster(data, side, Vector2i(0, 0), rng, 170, 20.0, 0.52)
	_cluster(data, side, Vector2i(LEAF_CELL, 0), rng, 420, 14.0, 0.52)
	_bough(data, side, Vector2i(0, LEAF_CELL), rng)
	_tuft(data, side, Vector2i(LEAF_CELL, LEAF_CELL), rng)
	var image := Image.create_from_data(side, side, false, Image.FORMAT_RGBA8, data)
	image.fix_alpha_edges()
	image.generate_mipmaps()
	return image


## A cluster of `count` leaves `length` pixels long, denser in the middle, each pointing outwards and lit its own way.
static func _cluster(data: PackedByteArray, side: int, corner: Vector2i, rng: RandomNumberGenerator, count: int, length: float, wide: float) -> void:
	var middle := Vector2(0.5 * LEAF_CELL, 0.5 * LEAF_CELL)
	for k in count:
		var angle := rng.randf_range(0.0, TAU)
		# Lobes: the cluster reaches farther some ways than others, so its outline is no disc.
		var lobe := 0.74 + 0.26 * sin(3.0 * angle + 1.3) * cos(2.0 * angle)
		var out := sqrt(rng.randf()) * (0.47 * LEAF_CELL - 0.5 * length) * lobe
		var at := middle + Vector2(cos(angle), sin(angle)) * out
		var pointing := angle + rng.randf_range(-0.9, 0.9)
		_leaf(data, side, corner, at, pointing, 0.5 * length * rng.randf_range(0.75, 1.15), wide, rng.randf_range(0.62, 1.0))


## A leaf: a lens `half` pixels long either side of `at`, darker along its rib and on one half.
static func _leaf(data: PackedByteArray, side: int, corner: Vector2i, at: Vector2, angle: float, half: float, wide: float, light: float) -> void:
	var along := Vector2(cos(angle), sin(angle))
	var reach := ceili(half)
	for y in range(maxi(floori(at.y) - reach, 1), mini(ceili(at.y) + reach, LEAF_CELL - 2) + 1):
		for x in range(maxi(floori(at.x) - reach, 1), mini(ceili(at.x) + reach, LEAF_CELL - 2) + 1):
			var way := Vector2(x, y) - at
			var u := way.dot(along) / half
			var v := way.dot(Vector2(-along.y, along.x)) / (half * wide)
			if absf(u) >= 1.0 or absf(v) > 1.0 - u * u:
				continue
			_put(data, side, corner + Vector2i(x, y), light * (0.82 if absf(v) < 0.12 else (1.0 if v > 0.0 else 0.88)))


## A conifer's bough seen from above: a stem from the top down, side twigs drooping from it, needles on each. Its end is ragged.
static func _bough(data: PackedByteArray, side: int, corner: Vector2i, rng: RandomNumberGenerator) -> void:
	for k in 30:
		var t := (float(k) + 0.5) / 30.0
		var start := Vector2(0.5 * LEAF_CELL, lerpf(6.0, 0.86 * LEAF_CELL, t))
		var way := -1.0 if k % 2 == 0 else 1.0
		var length := LEAF_CELL * (0.16 + 0.32 * sin(PI * clampf(t * 0.8 + 0.18, 0.0, 1.0))) * rng.randf_range(0.8, 1.08)
		var twig := Vector2(way * 0.8, 0.62).normalized().rotated(rng.randf_range(-0.12, 0.12))
		_needles(data, side, corner, start, start + twig * length, rng, 15.0, 0.62)
	_needles(data, side, corner, Vector2(0.5 * LEAF_CELL, 2.0), Vector2(0.5 * LEAF_CELL, LEAF_CELL - 14.0), rng, 13.0, 0.5)


## A pine's tuft: twigs spreading from below the middle, each a brush of long needles.
static func _tuft(data: PackedByteArray, side: int, corner: Vector2i, rng: RandomNumberGenerator) -> void:
	var middle := Vector2(0.5 * LEAF_CELL, 0.62 * LEAF_CELL)
	for k in 17:
		var angle := TAU * (float(k) + rng.randf_range(-0.3, 0.3)) / 17.0
		var twig := Vector2(cos(angle), 0.8 * sin(angle))
		var length := LEAF_CELL * rng.randf_range(0.24, 0.38)
		_needles(data, side, corner, middle + twig * 0.2 * length, middle + twig * length, rng, 24.0, 0.8)


## Needles along both sides of the twig from `from` to `to`, `length` pixels long, leaning forward.
static func _needles(data: PackedByteArray, side: int, corner: Vector2i, from: Vector2, to: Vector2, rng: RandomNumberGenerator, length: float, lean: float) -> void:
	var along := (to - from).normalized()
	var count := int(from.distance_to(to) / 1.7)
	for k in count:
		var t := float(k) / float(maxi(count - 1, 1))
		var way := along.rotated((1.0 if k % 2 == 0 else -1.0) * lean * rng.randf_range(0.8, 1.3))
		var light := rng.randf_range(0.6, 1.0)
		var start := from.lerp(to, t)
		var reach := length * lerpf(1.0, 0.6, t) * rng.randf_range(0.7, 1.1)
		for step in int(reach * 1.4):
			var at := start + way * (float(step) / 1.4)
			var x := int(at.x)
			var y := int(at.y)
			if x > 0 and y > 0 and x < LEAF_CELL - 2 and y < LEAF_CELL - 2:
				_put(data, side, corner + Vector2i(x, y), light)
				_put(data, side, corner + Vector2i(x + 1, y), light * 0.9)


static func _put(data: PackedByteArray, side: int, at: Vector2i, light: float) -> void:
	var offset := 4 * (at.y * side + at.x)
	var value := clampi(roundi(255.0 * light), 0, 255)
	data[offset] = value
	data[offset + 1] = value
	data[offset + 2] = value
	data[offset + 3] = 255
