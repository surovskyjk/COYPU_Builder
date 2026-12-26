class_name TextureStore
extends RefCounted
## The images of the materials in use, as textures (T-278, contract item 3): each is fetched once from the project (`material.image`, in
## parts), decoded on a worker thread, given its mipmaps, and kept until no material in use names it.
##
## The memory of all textures is counted, mipmaps included, and never exceeds [constant BUDGET_BYTES]: [method plan] halves the largest
## image until the sum fits, and [method scaled_down] says how many images that touched.

const BUDGET_BYTES := 256 * 1024 * 1024
## How a PNG and a JPEG start.
const _PNG_START: PackedByteArray = [0x89, 0x50, 0x4E, 0x47, 0x0D, 0x0A, 0x1A, 0x0A]
const _JPEG_START: PackedByteArray = [0xFF, 0xD8, 0xFF]
## The smallest side an image is halved to.
const MIN_SIDE_PX := 4
const COLOUR := "colour"
const NORMAL := "normal"
const ROUGHNESS := "roughness"
## Bytes a texel takes in the format each role is kept in.
const TEXEL_BYTES := {COLOUR: 4, NORMAL: 2, ROUGHNESS: 1}

var budget := BUDGET_BYTES

var _request := Callable()
var _held := {}  # "role|sha" -> {texture: ImageTexture, mean: Color, bytes: int, halvings: int}
var _scaled := 0
var _fetches := 0


func set_request(request: Callable) -> void:
	_request = request


## The bytes the kept textures take on the graphics card, mipmaps included.
func used_bytes() -> int:
	var sum := 0
	for entry: Dictionary in _held.values():
		sum += int(entry["bytes"])
	return sum


## How many images are kept smaller than they are, to stay within the budget.
func scaled_down() -> int:
	return _scaled


func texture_count() -> int:
	return _held.size()


func fetch_count() -> int:
	return _fetches


static func key_of(role: String, sha: String) -> String:
	return "%s|%s" % [role, sha]


## The texture of an image, or null while it is not in.
func texture(role: String, sha: String) -> ImageTexture:
	var entry: Dictionary = _held.get(key_of(role, sha), {})
	return entry.get("texture")


## The mean colour of an image, white while it is not in.
func mean(role: String, sha: String) -> Color:
	var entry: Dictionary = _held.get(key_of(role, sha), {})
	return entry.get("mean", Color.WHITE)


## The bytes of a texture of `width` x `height` with its whole chain of mipmaps, in the format of `role`.
static func bytes_of(width: int, height: int, role: String) -> int:
	var texel := int(TEXEL_BYTES.get(role, 4))
	var w := maxi(width, 1)
	var h := maxi(height, 1)
	var sum := w * h * texel
	while w > 1 or h > 1:
		w = maxi(w / 2, 1)
		h = maxi(h / 2, 1)
		sum += w * h * texel
	return sum


## How often each image's sides are halved so that all fit in `room` bytes: the largest first, one halving at a time. `images` maps a key
## to `{role, width, height}`; the result maps each key to its number of halvings.
static func plan(images: Dictionary, room: int) -> Dictionary:
	var halvings := {}
	var sizes := {}
	var sum := 0
	for key: String in images:
		var image: Dictionary = images[key]
		halvings[key] = 0
		sizes[key] = bytes_of(int(image["width"]), int(image["height"]), String(image["role"]))
		sum += int(sizes[key])
	var keys := images.keys()
	keys.sort()  # the same images always give the same plan
	while sum > room:
		var largest := ""
		for key: String in keys:
			var image: Dictionary = images[key]
			if mini(int(image["width"]), int(image["height"])) >> int(halvings[key]) <= MIN_SIDE_PX:
				continue
			if largest.is_empty() or int(sizes[key]) > int(sizes[largest]):
				largest = key
		if largest.is_empty():
			break
		halvings[largest] = int(halvings[largest]) + 1
		var shrunk: Dictionary = images[largest]
		var by := int(halvings[largest])
		var next := bytes_of(maxi(int(shrunk["width"]) >> by, 1), maxi(int(shrunk["height"]) >> by, 1), String(shrunk["role"]))
		sum += next - int(sizes[largest])
		sizes[largest] = next
	return halvings


## Coroutine. Keeps exactly `images` (a key to `{role, sha256, width, height}`): drops the others, and fetches or scales those that are not
## held as the plan wants them. An image the backend refuses or that does not decode is left out.
func keep(images: Dictionary) -> void:
	var wanted := plan(images, budget)
	for key: String in _held.keys():
		if not wanted.has(key) or int((_held[key] as Dictionary)["halvings"]) != int(wanted[key]):
			_held.erase(key)
	_scaled = 0
	for key: String in wanted:
		if int(wanted[key]) > 0:
			_scaled += 1
	for key: String in wanted:
		if _held.has(key):
			continue
		var image: Dictionary = images[key]
		var made := await image_of(String(image["sha256"]), String(image["role"]), int(wanted[key]))
		if made != null:
			_held[key] = {
				"texture": ImageTexture.create_from_image(made),
				"mean": mean_of(made),
				"bytes": made.get_data_size(),
				"halvings": int(wanted[key]),
			}


## Coroutine. The image `sha`, decoded, halved and in the format of `role`, with its mipmaps; null when it cannot be read.
func image_of(sha: String, role: String, halvings: int = 0) -> Image:
	var bytes := await _bytes_of(sha)
	if bytes.is_empty():
		return null
	var out := []
	var task := WorkerThreadPool.add_task(func() -> void: out.append(decoded(bytes, role, halvings)), false, "Decode a material's image")
	var tree := Engine.get_main_loop() as SceneTree
	var claim := func() -> void: WorkerThreadPool.wait_for_task_completion(task)
	tree.root.tree_exiting.connect(claim)  # a quit in the meantime must claim the task: see [WorkerImage]
	while not WorkerThreadPool.is_task_completed(task):
		await tree.process_frame
	tree.root.tree_exiting.disconnect(claim)
	claim.call()
	return out[0] if not out.is_empty() else null


## Coroutine. The bytes of the image `sha`, part by part; empty on a refusal.
func _bytes_of(sha: String) -> PackedByteArray:
	var bytes := PackedByteArray()
	var parts := 1
	var part := 0
	_fetches += 1
	while part < parts:
		var envelope: IpcEnvelope = await _request.call("material.image", {"sha256": sha, "part": part})
		if envelope == null or envelope.type != "res":
			return PackedByteArray()
		bytes.append_array(envelope.blobs.get("data", PackedByteArray()))
		parts = int(envelope.result.get("parts", 1))
		part += 1
	return bytes


## The image in PNG or JPEG `bytes`, read by its first bytes; null when it does not decode.
static func read_image(bytes: PackedByteArray) -> Image:
	var png := bytes.slice(0, _PNG_START.size()) == _PNG_START
	if not png and bytes.slice(0, _JPEG_START.size()) != _JPEG_START:
		return null
	var image := Image.new()
	var error := image.load_png_from_buffer(bytes) if png else image.load_jpg_from_buffer(bytes)
	return image if error == OK and not image.is_empty() else null


## [method read_image], halved `halvings` times, in the format of `role` and with its mipmaps.
static func decoded(bytes: PackedByteArray, role: String, halvings: int = 0) -> Image:
	var image := read_image(bytes)
	if image == null:
		return null
	image.clear_mipmaps()
	if halvings > 0:
		image.convert(Image.FORMAT_RGBA8)
		image.resize(maxi(image.get_width() >> halvings, 1), maxi(image.get_height() >> halvings, 1), Image.INTERPOLATE_TRILINEAR)
		image.clear_mipmaps()
	match role:
		NORMAL:
			image.convert(Image.FORMAT_RG8)
		ROUGHNESS:
			image.convert(Image.FORMAT_R8)
		_:
			image.convert(Image.FORMAT_RGBA8)
	image.generate_mipmaps()
	return image


## The mean colour of an image with mipmaps: its last one, a single texel.
static func mean_of(image: Image) -> Color:
	var small := image.duplicate() as Image
	small.clear_mipmaps()
	small.resize(1, 1, Image.INTERPOLATE_TRILINEAR)
	return small.get_pixel(0, 0)
