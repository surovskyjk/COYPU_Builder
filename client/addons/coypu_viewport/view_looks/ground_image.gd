class_name GroundImage
extends RefCounted
## The one image the grassland is made of (T-318), drawn in code: red holds blades of grass, stroke by stroke, green tufts, and blue and
## alpha two smooth noises for the wide tones. Its edges meet, and each channel's mean is a half, so a layer that is too far away to see
## leaves the colour as it is. `grassland.gdshaderinc` lays it down in several sizes. Made once, when a look first draws the ground.

const PARAM := &"coypu_ground_image"
const SIDE := 512
const STROKES := 9000
const TUFTS := 2600

static var _registered := false
static var _made := false


static var _texture: ImageTexture
static var _work := WorkerImage.new(image)


## Registers the global with a plain grey pixel, so the terrain's shaders compile before the image is made, and begins to make it.
static func register() -> void:
	if _registered:
		return
	_registered = true
	var plain := Image.create_empty(1, 1, false, Image.FORMAT_RGBA8)
	plain.fill(Color(0.5, 0.5, 0.5, 0.5))
	_texture = ImageTexture.create_from_image(plain)
	RenderingServer.global_shader_parameter_add(PARAM, RenderingServer.GLOBAL_VAR_TYPE_SAMPLER2D, _texture)
	if DisplayServer.get_name() != "headless":
		_work.start()


## Gives the image to the shaders, on the first call only.
static func provide() -> void:
	if _made or DisplayServer.get_name() == "headless":
		return
	_made = true
	register()
	_texture = ImageTexture.create_from_image(_work.take())
	RenderingServer.global_shader_parameter_set(PARAM, _texture)


static func image() -> Image:
	var blades := _blades()
	var tufts := _tufts()
	var one := _noise(3182, 0.011, 4)
	var two := _noise(3183, 0.014, 3)
	var data := PackedByteArray()
	data.resize(SIDE * SIDE * 4)
	for at in SIDE * SIDE:
		data[4 * at] = blades[at]
		data[4 * at + 1] = tufts[at]
		data[4 * at + 2] = one[at]
		data[4 * at + 3] = two[at]
	var made := Image.create_from_data(SIDE, SIDE, false, Image.FORMAT_RGBA8, data)
	made.generate_mipmaps()
	return made


## A noise whose edges meet, stretched to the full range and moved to a mean of a half.
static func _noise(noise_seed: int, frequency: float, octaves: int) -> PackedByteArray:
	var noise := FastNoiseLite.new()
	noise.seed = noise_seed
	noise.noise_type = FastNoiseLite.TYPE_SIMPLEX_SMOOTH
	noise.frequency = frequency
	noise.fractal_octaves = octaves
	var picture := noise.get_seamless_image(SIDE, SIDE)
	picture.convert(Image.FORMAT_L8)
	return _centred(picture.get_data())


## Tufts: rounded cushions of many sizes, each light on one side and dark in the gap on the other, over a soft noise.
static func _tufts() -> PackedByteArray:
	var bytes := _noise(3181, 0.03, 3)
	var light := PackedFloat32Array()
	light.resize(bytes.size())
	for index in bytes.size():
		light[index] = 0.25 + 0.3 * bytes[index] / 255.0
	var rng := RandomNumberGenerator.new()
	rng.seed = 3184
	for tuft in TUFTS:
		var middle := Vector2(rng.randf(), rng.randf()) * SIDE
		var radius := rng.randf_range(4.0, 12.0)
		var tone := rng.randf_range(0.7, 1.15)
		var reach := ceili(radius)
		for y in range(-reach, reach + 1):
			for x in range(-reach, reach + 1):
				var away := Vector2(x, y).length() / radius
				if away >= 1.0:
					continue
				var index := posmod(int(middle.y) + y, SIDE) * SIDE + posmod(int(middle.x) + x, SIDE)
				var lit := tone * (0.55 + 0.3 * (1.0 - away) + 0.28 * (x - y) / (2.0 * radius))
				light[index] = lerpf(light[index], lit, smoothstep(1.0, 0.6, away))
	for index in light.size():
		bytes[index] = clampi(roundi(255.0 * light[index]), 0, 255)
	return _centred(bytes)


## Blades of grass seen from above: short strokes bent a little, lighter towards their tips, over darker ground, each running over the edge
## to the other side.
static func _blades() -> PackedByteArray:
	var light := PackedFloat32Array()
	light.resize(SIDE * SIDE)
	light.fill(0.30)
	var rng := RandomNumberGenerator.new()
	rng.seed = 3180
	for stroke in STROKES:
		var at := Vector2(rng.randf(), rng.randf()) * SIDE
		var angle := rng.randf_range(0.0, TAU)
		var bend := rng.randf_range(-0.05, 0.05)
		var length := rng.randi_range(10, 26)
		var tone := rng.randf_range(0.36, 0.86)
		for step in length:
			var share := float(step) / float(length)
			var x := posmod(int(at.x), SIDE)
			var y := posmod(int(at.y), SIDE)
			var value := tone * (0.62 + 0.45 * share)
			light[y * SIDE + x] = value
			if share < 0.7:
				light[y * SIDE + (x + 1) % SIDE] = value * 0.94
			angle += bend
			at += Vector2(cos(angle), sin(angle))
	var bytes := PackedByteArray()
	bytes.resize(light.size())
	for index in light.size():
		bytes[index] = clampi(roundi(255.0 * light[index]), 0, 255)
	return _centred(bytes)


static func _centred(bytes: PackedByteArray) -> PackedByteArray:
	var sum := 0
	for value in bytes:
		sum += value
	var shift := roundi(127.5 - float(sum) / float(bytes.size()))
	for index in bytes.size():
		bytes[index] = clampi(bytes[index] + shift, 0, 255)
	return bytes
