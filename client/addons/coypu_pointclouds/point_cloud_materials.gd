class_name PointCloudMaterials
extends RefCounted
## The materials of a scan's points (T-314): one per cloud, so that each has the ranges of its own heights and intensities. Both shaders
## take their colour from `point_cloud_colour.gdshaderinc`.

const TILE_SHADER := preload("res://addons/coypu_pointclouds/point_cloud.gdshader")
const SECTION_SHADER := preload("res://addons/coypu_pointclouds/point_cloud_section.gdshader")

static var _class_texture: ImageTexture


## The material of the tiles of `cloud`, an entry of `pointcloud.list`.
static func for_tiles(cloud: Dictionary, style: PointCloudStyle) -> ShaderMaterial:
	var material := ShaderMaterial.new()
	material.shader = TILE_SHADER
	var heights: Array = cloud.get("height", [0.0, 1.0])
	var base := Origin.base_point().z
	_set_ranges(material, bool(cloud.get("colour", false)), cloud.get("intensity", [0.0, 0.0]),
		Vector2(float(heights[0]) - base, float(heights[1]) - base))
	apply(material, style)
	return material


## The material of the points in the cross-section; [method set_section_ranges] gives it the clouds' ranges.
static func for_section(style: PointCloudStyle) -> ShaderMaterial:
	var material := ShaderMaterial.new()
	material.shader = SECTION_SHADER
	_set_ranges(material, true, [0.0, 0.0], Vector2(0.0, 1.0))
	apply(material, style)
	return material


## The ranges for the points of `clouds` together, with the heights taken from `datum`.
static func set_section_ranges(material: ShaderMaterial, clouds: Array, datum: float) -> void:
	var heights := Vector2(INF, -INF)
	var intensity := Vector2(INF, -INF)
	var coloured := false
	for cloud: Dictionary in clouds:
		heights = Vector2(minf(heights.x, float(cloud["height"][0])), maxf(heights.y, float(cloud["height"][1])))
		intensity = Vector2(minf(intensity.x, float(cloud["intensity"][0])), maxf(intensity.y, float(cloud["intensity"][1])))
		coloured = coloured or bool(cloud.get("colour", false))
	if heights.x > heights.y:
		return
	_set_ranges(material, coloured, [intensity.x, intensity.y], heights - Vector2(datum, datum))


static func _set_ranges(material: ShaderMaterial, coloured: bool, intensity: Array, heights: Vector2) -> void:
	material.set_shader_parameter(&"has_colour", coloured)
	material.set_shader_parameter(&"intensity_range", Vector2(float(intensity[0]), float(intensity[1])))
	material.set_shader_parameter(&"height_range", heights)
	material.set_shader_parameter(&"class_colours", class_texture())


## The style's choices on `material`: its colour mode, its point size and the classes switched off.
static func apply(material: ShaderMaterial, style: PointCloudStyle) -> void:
	material.set_shader_parameter(&"colour_mode", PointCloudStyle.MODES.find(style.mode()))
	material.set_shader_parameter(&"point_scale", style.size())
	material.set_shader_parameter(&"hidden_classes", PointCloudStyle.class_mask(PointCloudStyle.hidden_classes()))


## The colours of the 256 classes, a pixel each.
static func class_texture() -> ImageTexture:
	if _class_texture == null:
		var image := Image.create_empty(256, 1, false, Image.FORMAT_RGBA8)
		for code in 256:
			image.set_pixel(code, 0, PointCloudStyle.class_colour(code))
		_class_texture = ImageTexture.create_from_image(image)
	return _class_texture
