class_name CoypuLook
extends RefCounted
## The values of the COYPU manual as Builder uses them (T-345): the two weights of the font, and the colours of a drawing that has no
## [Theme] of its own. The values themselves are in [CoypuTokens], a copy of the manual's file that is never edited.

const THEMES: Array[StringName] = [&"light", &"paper", &"dark", &"contrast"]
const ACCENTS: Array[StringName] = [&"blue", &"teal", &"violet", &"graphite"]
const PALETTES: Array[StringName] = [&"calm", &"colourful", &"mono"]

const _REGULAR := preload("res://addons/coypu_core/look/fonts/IBMPlexSans-Regular.ttf")
const _ITALIC := preload("res://addons/coypu_core/look/fonts/IBMPlexSans-Italic.ttf")
const _STRONG := preload("res://addons/coypu_core/look/fonts/IBMPlexSans-SemiBold.ttf")
## Four lines that stay apart in black and white: the manual's palette has two blacks and two greys, which differ by their dashes only.
const _GREYS := {
	&"light": [Color("#000000"), Color("#2e2e2e"), Color("#737373"), Color("#949494")],
	&"dark": [Color("#ffffff"), Color("#d1d1d1"), Color("#8c8c8c"), Color("#6b6b6b")],
}
const _SIGNS := {
	&"accepted": preload("res://addons/coypu_core/look/signs/accepted.svg"),
	&"error": preload("res://addons/coypu_core/look/signs/error.svg"), &"ok": preload("res://addons/coypu_core/look/signs/ok.svg"),
	&"outdated": preload("res://addons/coypu_core/look/signs/outdated.svg"),
	&"running": preload("res://addons/coypu_core/look/signs/running.svg"),
	&"warning": preload("res://addons/coypu_core/look/signs/warning.svg"),
}

## The light theme with the blue accent: what a panel falls back to before it has a theme.
static var _light := colours(&"light", &"blue", &"calm")
## Cards and labels over the 3D view stay dark in every theme, as the panel in VR does.
static var _dark := colours(&"dark", &"blue", &"calm")
static var _fonts := {}
static var _painted := {}


## The font of the interface: regular for text, `strong` for titles and values. A sign the font has not is taken from the engine's.
static func font(strong := false) -> Font:
	if not _fonts.has(strong):
		var made := FontVariation.new()
		made.base_font = _STRONG if strong else _REGULAR
		made.fallbacks = [ThemeDB.fallback_font]
		_fonts[strong] = made
	return _fonts[strong]


## The italic of the symbols of quantities (T-350).
static func italic() -> Font:
	if not _fonts.has(&"italic"):
		var made := FontVariation.new()
		made.base_font = _ITALIC
		made.fallbacks = [ThemeDB.fallback_font]
		_fonts[&"italic"] = made
	return _fonts[&"italic"]


## The manual's sign of a state, white for the colour it is drawn in, or null for a state without one (T-354).
static func sign_of(state: StringName) -> Texture2D:
	return _SIGNS.get(state)


## The sign in `colour`, for the icon of a row in a list, which takes no colour of its theme.
static func painted_sign(state: StringName, colour: Color) -> Texture2D:
	var key := String(state) + colour.to_html()
	if not _painted.has(key):
		var image := sign_of(state).get_image()
		image.decompress()
		image.convert(Image.FORMAT_RGBA8)
		for y in image.get_height():
			for x in image.get_width():
				image.set_pixel(x, y, Color(colour, image.get_pixel(x, y).a))
		_painted[key] = ImageTexture.create_from_image(image)
	return _painted[key]


static func light(name: StringName, alpha := 1.0) -> Color:
	return _with(_light[name], alpha)


static func dark(name: StringName, alpha := 1.0) -> Color:
	return _with(_dark[name], alpha)


## A colour of the look `control` has now, for a panel that draws or paints a cell itself. Without the app's theme it is the light look's.
static func of(control: Control, name: StringName, alpha := 1.0) -> Color:
	if control != null and control.has_theme_color(name, &"CoypuLook"):
		return _with(control.get_theme_color(name, &"CoypuLook"), alpha)
	return light(name, alpha)


## A blue that shows on the light and on the dark ground alike, for a mark or a tint that is stored and not drawn again with the look.
static func anywhere(alpha := 1.0) -> Color:
	return _with(CoypuTokens.SERIES[&"colourful_dark"][0], alpha)


## The colours by the names [method CoypuTokens.colours] gives, and the lines and the area of a chart beside them.
static func colours(theme: StringName, accent: StringName, palette: StringName) -> Dictionary:
	var all := CoypuTokens.colours(theme, accent)
	var lines := CoypuTokens.series(theme, palette)
	for index in lines.size():
		all[StringName("series_%d" % (index + 1))] = lines[index]
	if palette == &"calm":
		all[&"series_1"] = all[&"accent"]
	all[&"series_area"] = CoypuTokens.series_area(theme, palette)
	return all


## The profile, its bands and its handles, by the names their `_colour` asks for. Cut, fill, ground and formation stay apart in every palette,
## so the calm one takes the lines of the colourful one, and the black and white one has shades of its own. A handle that can be dragged is hollow, a locked one is grey.
static func profile(c := _light, palette := &"calm") -> Dictionary:
	var tone := &"dark" if c[&"surface"].get_luminance() < 0.5 else &"light"
	var mono := palette == &"mono"
	var apart: Array = CoypuTokens.series(tone, &"colourful") if not mono else _GREYS[tone]
	var lines := CoypuTokens.series(tone, palette)
	var first: Color = c[&"accent"] if palette == &"calm" else lines[0]
	var ground: Color = c[&"ink"] if palette == &"calm" else lines[2] if mono else lines[1]
	var cut: Color = CoypuTokens.series_area(tone)
	var accent: Color = c[&"accent"]
	var fill: Color = c[&"soft"] if tone == &"dark" else Color.from_hsv(accent.h, accent.s * 0.24, 0.93)
	if mono:
		cut = Color("#b8b8b8") if tone == &"light" else Color("#575757")
		fill = Color.WHITE * (0.95 if tone == &"light" else 0.18)
		fill.a = 1.0
	return {
		&"ink": c[&"ink"], &"label": c[&"ink_soft"],
		&"curve": c[&"soft"] if palette == &"calm" else CoypuTokens.series_area(tone, palette), &"rail": first, &"ground": ground,
		&"cut": cut, &"fill": fill,
		&"cut_bar": c[&"ink_soft"], &"fill_bar": first, &"formation": c[&"ink_off"] if not mono else Color("#999999") if tone == &"light" else Color("#757575"),
		&"no_ground": c[&"ink_soft"], &"background": c[&"surface"], &"grid": CoypuTokens.THEMES[&"contrast"][&"grid_major"] if c[&"ink"] == Color.BLACK else c[&"line"], &"cursor": c[&"accent"], &"hover": c[&"ink_soft"],
		&"structure": apart[2], &"band_left": apart[0], &"band_right": apart[1], &"band_structure": _with(apart[2], 0.35),
		&"axis": c[&"line_strong"], &"stale": c[&"warning"], &"handle": c[&"surface"], &"handle_locked": c[&"line_strong"],
		&"handle_selected": c[&"accent"], &"tangent": _with(c[&"ink"], 0.85), &"ghost": c[&"accent"], &"refused": c[&"error"], &"readout": c[&"ink"],
		&"readout_plate": _with(c[&"surface"], 0.85),
		&"tier_I100": apart[0], &"tier_I130": apart[2], &"tier_I150": apart[1], &"tier_K": apart[3],
	}


## The strip along the line: the curvature, the stops, the speed and the cursor.
static func timeline(c := _light, palette := &"calm") -> Dictionary:
	var tone := &"dark" if c[&"surface"].get_luminance() < 0.5 else &"light"
	return {
		&"ink": c[&"ink"], &"curve": c[&"soft"] if palette == &"calm" else CoypuTokens.series_area(tone, palette), &"ring": c[&"surface"],
		&"speed": c[&"accent"] if palette == &"calm" else CoypuTokens.series(tone, palette)[0], &"axis": c[&"line_strong"],
		&"label": c[&"ink_soft"], &"playhead": c[&"accent"],
	}


## The dashes of a polyline, as pairs of points: `dash` long with `gap` between them, measured along the line.
static func dashes(points: PackedVector2Array, dash: float, gap: float) -> PackedVector2Array:
	var out := PackedVector2Array()
	var left := dash
	var on := true
	for i in range(1, points.size()):
		var at := points[i - 1]
		var length := at.distance_to(points[i])
		while length > left:
			var next := at.move_toward(points[i], left)
			if on:
				out.append_array([at, next])
			length -= left
			at = next
			on = not on
			left = dash if on else gap
		if on and length > 0.0:
			out.append_array([at, points[i]])
		left -= length
	return out


static func _with(colour: Color, alpha: float) -> Color:
	return Color(colour, alpha)
