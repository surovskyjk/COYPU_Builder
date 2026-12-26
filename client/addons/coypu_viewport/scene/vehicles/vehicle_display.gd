class_name VehicleDisplay
extends RefCounted
## What a car's destination displays show (T-310): the text drawn as a grid of lamps, one texel a lamp. A short text fills the height, a longer one
## goes on two lines, and one that is still too long ends in an ellipsis. A material is made once per text and shape of display and shared.

const SHADER := preload("res://addons/coypu_viewport/scene/vehicles/vehicle_display.gdshader")
## The lamps over the display's height, and the font sizes of one line and of two.
const ROWS := 24
const _ONE_LINE := 20
const _LEAST_LINE := 14
const _TWO_LINES := 11
const _KEPT := 64

static var _materials: Dictionary = {}


static func material_of(text: String, aspect: float) -> ShaderMaterial:
	var columns := clampi(roundi(ROWS * aspect), 32, 400)
	var key := "%d|%s" % [columns, text]
	if not _materials.has(key):
		if _materials.size() >= _KEPT:
			_materials.clear()
		var material := ShaderMaterial.new()
		material.resource_name = "Vehicle_display"
		material.shader = SHADER
		material.set_shader_parameter("lamps", ImageTexture.create_from_image(picture_of(text, columns)))
		material.set_shader_parameter("grid", Vector2(columns, ROWS))
		_materials[key] = material
	return _materials[key]


## The name of the last stop of a run's `stop_times`, or an empty text when none has a name: then a train shows its own.
static func last_stop(stop_times: Array) -> String:
	for i in range(stop_times.size() - 1, -1, -1):
		var name := String(((stop_times[i] as Dictionary)["stop"] as Dictionary).get("name", "")).strip_edges()
		if not name.is_empty():
			return name
	return ""


## The lines the text is shown in at `columns` lamps, and their font size: `[size, line, line?]`.
static func lines_of(text: String, columns: int) -> Array:
	for one: int in range(_ONE_LINE, _LEAST_LINE - 1, -2):
		if width_of(text, one) <= columns - 4:
			return [one, text]
	var words := text.split(" ", false)
	var best: Array = []
	var least := INF
	for i in range(1, words.size()):
		var first := " ".join(words.slice(0, i))
		var second := " ".join(words.slice(i))
		var wide := maxf(width_of(first, _TWO_LINES), width_of(second, _TWO_LINES))
		if wide < least:
			least = wide
			best = [_TWO_LINES, first, second]
	if not best.is_empty() and least <= columns - 4:
		return best
	var size := _LEAST_LINE
	var cut := text
	while cut.length() > 1 and width_of(cut + "…", size) > columns - 4:
		cut = cut.left(-1)
	return [size, cut if cut == text else cut.strip_edges() + "…"]


static func width_of(text: String, size: int) -> float:
	return ThemeDB.fallback_font.get_string_size(text, HORIZONTAL_ALIGNMENT_LEFT, -1, size).x


## The lamps that burn, one 8-bit value a lamp, drawn by the text server on the CPU.
static func picture_of(text: String, columns: int) -> Image:
	var image := Image.create(columns, ROWS, false, Image.FORMAT_L8)
	if text.is_empty():
		return image
	var lines := lines_of(text, columns)
	var size: int = lines[0]
	var count := lines.size() - 1
	for i in count:
		var font := ThemeDB.fallback_font
		var capital := font.get_ascent(size) * 0.72
		var baseline := roundi(ROWS * (i + 0.5) / count + capital * 0.5)
		_write(image, lines[i + 1], size, baseline)
	return image


static func _write(image: Image, text: String, size: int, baseline: int) -> void:
	var line := TextLine.new()
	line.add_string(text, ThemeDB.fallback_font, size)
	var server := TextServerManager.get_primary_interface()
	var pen := (image.get_width() - line.get_line_width()) * 0.5
	for glyph: Dictionary in server.shaped_text_get_glyphs(line.get_rid()):
		var font: RID = glyph["font_rid"]
		if font.is_valid():
			var font_size := Vector2i(int(glyph["font_size"]), 0)
			var index: int = glyph["index"]
			server.font_render_glyph(font, font_size, index)
			var page := server.font_get_glyph_texture_idx(font, font_size, index)
			var from := Rect2i(server.font_get_glyph_uv_rect(font, font_size, index))
			if page >= 0 and from.has_area():
				var sheet := server.font_get_texture_image(font, font_size, page)
				var at := Vector2i((Vector2(roundf(pen), baseline) + server.font_get_glyph_offset(font, font_size, index) + (glyph["offset"] as Vector2)).round())
				for y in from.size.y:
					for x in from.size.x:
						var to := at + Vector2i(x, y)
						if to.x >= 0 and to.y >= 0 and to.x < image.get_width() and to.y < image.get_height():
							var ink := sheet.get_pixel(from.position.x + x, from.position.y + y)
							var value := maxf(image.get_pixelv(to).r, ink.a if sheet.detect_alpha() != Image.ALPHA_NONE else ink.r)
							image.set_pixelv(to, Color(value, value, value))
		pen += float(glyph["advance"]) * int(glyph["repeat"])
