class_name DiagnosticsLegend
extends PanelContainer
## The Diagnostics legend (T-144 C): a small card over the 3D view's lower-left corner, shown in Diagnostics only. It names the quantity
## and its unit, and shows the colour bar with the range (Ramp), or the three bands with the limit in use (Limits). It takes no input,
## and it reads the same colours as [method TrackDiagnostics.ramp_colour] and [method TrackDiagnostics.band_colour].

const CARD_WIDTH := 240.0
const CONTENT_GAP := 6
const SWATCH_SIZE := Vector2(14, 14)
const BAR_HEIGHT := 14.0
const BAR_STOPS := 9
const SCALE_ROW_HEIGHT := 16.0

const FALLBACK_COLOURS := {
	&"card": Color(0.98, 0.98, 0.97, 0.94),
	&"ink": Color(0.13, 0.15, 0.18, 1.0),
	&"caption": Color(0.36, 0.40, 0.45, 1.0),
}

var _content: VBoxContainer
var _shown_key: Array = []


func _init() -> void:
	mouse_filter = Control.MOUSE_FILTER_IGNORE
	focus_mode = Control.FOCUS_NONE
	custom_minimum_size = Vector2(CARD_WIDTH, 0.0)
	visible = false
	_content = VBoxContainer.new()
	_content.add_theme_constant_override(&"separation", CONTENT_GAP)
	_content.mouse_filter = Control.MOUSE_FILTER_IGNORE
	add_child(_content)


func _ready() -> void:
	var box := StyleBoxFlat.new()
	box.bg_color = _colour(&"card")
	box.set_corner_radius_all(6)
	box.set_content_margin_all(10)
	add_theme_stylebox_override(&"panel", box)


## Shows the legend for the view's state, or hides it outside Diagnostics. The card is rebuilt only when the state changes. `value_range`
## is the drawn alignment's (min, max) of the quantity; `limit` is the limit in the quantity's unit, 0 for none.
func show_state(on: bool, quantity: StringName, scale: StringName, value_range: Vector2, limit: float) -> void:
	visible = on
	if not on:
		return
	var key := [quantity, scale, value_range, limit]
	if key == _shown_key:
		return
	_shown_key = key
	for child in _content.get_children():
		_content.remove_child(child)
		child.free()
	_build(quantity, scale, value_range, limit)


## The text of every label on the card, in order: the title and unit, the range or the bands, and the notes (for the tests).
func texts() -> PackedStringArray:
	var out := PackedStringArray()
	_collect(_content, out)
	return out


## The title line, such as "Curvature [1/m]".
func title_text() -> String:
	if _content.get_child_count() == 0:
		return ""
	return (_content.get_child(0) as Label).text


## Whether the quantity is zero all along the line (T-144 C review item 8): the legend then says so, and draws no bar.
static func is_flat(value_range: Vector2) -> bool:
	return value_range.x == 0.0 and value_range.y == 0.0


## Where 0 falls on the bar, from 0 at its left end to 1 at its right; -1 when 0 is outside the range, so no "0" is shown.
static func zero_fraction(value_range: Vector2) -> float:
	if value_range.x > 0.0 or value_range.y < 0.0 or value_range.y <= value_range.x:
		return -1.0
	return -value_range.x / (value_range.y - value_range.x)


func _build(quantity: StringName, scale: StringName, value_range: Vector2, limit: float) -> void:
	var extent := TrackDiagnostics.extent_of(value_range)
	var flat := is_flat(value_range)
	_content.add_child(_title_row(quantity))
	if quantity == ViewState.CURVATURE:
		_content.add_child(_caption(tr("red = left curve · blue = right curve")))
		if not flat:
			_content.add_child(_caption(tr("tightest curve R = %s") % _radius_text(extent)))
	if flat:
		_content.add_child(_caption(_flat_text(quantity)))
	if scale == ViewState.LIMITS:
		_build_limits(quantity, limit)
	elif not flat:
		_build_ramp(quantity, value_range, extent)


func _flat_text(quantity: StringName) -> String:
	match quantity:
		ViewState.CURVATURE:
			return tr("This line has no curvature.")
		ViewState.CANT:
			return tr("This line has no cant.")
	return tr("This line has no gradient.")


func _title_row(quantity: StringName) -> Label:
	var label := _label(_title_of(quantity), &"ink")
	label.theme_type_variation = &"PanelTitle"
	return label


func _build_ramp(quantity: StringName, value_range: Vector2, extent: float) -> void:
	var gradient := Gradient.new()
	var colours := PackedColorArray()
	var offsets := PackedFloat32Array()
	for stop in BAR_STOPS:
		var position := float(stop) / (BAR_STOPS - 1)
		var value := lerpf(value_range.x, value_range.y, position)
		colours.append(TrackDiagnostics.ramp_colour(quantity, value, extent))
		offsets.append(position)
	gradient.offsets = offsets
	gradient.colors = colours
	var texture := GradientTexture1D.new()
	texture.gradient = gradient
	var bar := TextureRect.new()
	bar.texture = texture
	bar.stretch_mode = TextureRect.STRETCH_SCALE
	bar.custom_minimum_size = Vector2(0.0, BAR_HEIGHT)
	bar.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_content.add_child(bar)
	_content.add_child(_scale_labels(quantity, value_range))


## The labels under the bar (T-144 C review item 8): the range's ends at the bar's ends, and "0" where 0 falls on the bar. No "0" when 0
## is outside the range.
func _scale_labels(quantity: StringName, value_range: Vector2) -> Control:
	var row := Control.new()
	row.custom_minimum_size = Vector2(0.0, SCALE_ROW_HEIGHT)
	row.mouse_filter = Control.MOUSE_FILTER_IGNORE
	var low := _label(_value_text(quantity, value_range.x), &"caption")
	var high := _label(_value_text(quantity, value_range.y), &"caption")
	var zero: Label = null
	var fraction := zero_fraction(value_range)
	row.add_child(low)
	row.add_child(high)
	if fraction >= 0.0:
		zero = _label("0", &"caption")
		row.add_child(zero)
	row.resized.connect(func() -> void: _place_scale_labels(row, low, high, zero, fraction))
	_place_scale_labels(row, low, high, zero, fraction)
	return row


## Places the scale's labels in `row`: the low end at the left, the high end at the right, and 0 centred on its fraction of the bar and kept
## inside the row.
static func _place_scale_labels(row: Control, low: Label, high: Label, zero: Label, fraction: float) -> void:
	var width := row.size.x
	low.size = low.get_combined_minimum_size()
	high.size = high.get_combined_minimum_size()
	low.position = Vector2.ZERO
	high.position = Vector2(maxf(width - high.size.x, 0.0), 0.0)
	if zero != null:
		zero.size = zero.get_combined_minimum_size()
		zero.position = Vector2(clampf(width * fraction - zero.size.x * 0.5, 0.0, maxf(width - zero.size.x, 0.0)), 0.0)


func _build_limits(quantity: StringName, limit: float) -> void:
	_content.add_child(_band_row(TrackDiagnostics.NEUTRAL_COLOUR, tr("within 80 %")))
	_content.add_child(_band_row(TrackDiagnostics.AMBER_COLOUR, "80–100 %"))
	var over := tr("over the limit (no limit set)") if limit <= 0.0 else tr("over the limit (%s)") % _limit_text(quantity, limit)
	_content.add_child(_band_row(TrackDiagnostics.OVER_COLOUR, over))


func _band_row(colour: Color, text: String) -> HBoxContainer:
	var row := HBoxContainer.new()
	row.mouse_filter = Control.MOUSE_FILTER_IGNORE
	var swatch := ColorRect.new()
	swatch.color = colour
	swatch.custom_minimum_size = SWATCH_SIZE
	swatch.mouse_filter = Control.MOUSE_FILTER_IGNORE
	row.add_child(swatch)
	row.add_child(_label(text, &"ink"))
	return row


func _label(text: String, token: StringName) -> Label:
	var label := Label.new()
	label.text = text
	label.mouse_filter = Control.MOUSE_FILTER_IGNORE
	label.add_theme_color_override(&"font_color", _colour(token))
	return label


func _caption(text: String) -> Label:
	var label := _label(text, &"caption")
	label.theme_type_variation = &"HintLabel"
	return label


func _colour(token: StringName) -> Color:
	if has_theme_color(token, &"DiagnosticsLegend"):
		return get_theme_color(token, &"DiagnosticsLegend")
	return FALLBACK_COLOURS[token]


static func _title_of(quantity: StringName) -> String:
	match quantity:
		ViewState.CANT:
			return TranslationServer.translate("Cant [mm]")
		ViewState.GRADIENT:
			return TranslationServer.translate("Gradient [‰]")
	return TranslationServer.translate("Curvature [1/m]")


## A value of the quantity as the legend shows it: curvature in 1/m, cant in mm, gradient in ‰.
static func _value_text(quantity: StringName, value: float) -> String:
	match quantity:
		ViewState.CANT:
			return Fmt.number(value, 0)
		ViewState.GRADIENT:
			return _signed(value * 1000.0, 1)
	return _signed(value, 4)


## A number with its sign shown, as the legend writes a signed value: "+0.5", "−0.5".
static func _signed(value: float, decimals: int) -> String:
	var text := Fmt.number(value, decimals)
	return text if text.begins_with(Fmt.MINUS) else "+" + text


## A limit as the legend names it: curvature as the smallest radius, cant in mm, gradient in ‰.
static func _limit_text(quantity: StringName, limit: float) -> String:
	match quantity:
		ViewState.CANT:
			return TranslationServer.translate("%s mm") % Fmt.number(limit, 0)
		ViewState.GRADIENT:
			return TranslationServer.translate("%s ‰") % Fmt.number(limit * 1000.0, 1)
	return TranslationServer.translate("R under %s") % _radius_text(limit)


static func _radius_text(curvature: float) -> String:
	return TranslationServer.translate("%s m") % Fmt.number(1.0 / curvature, 0) if curvature > 0.0 else TranslationServer.translate("no limit")


func _collect(node: Node, out: PackedStringArray) -> void:
	for child in node.get_children():
		if child is Label:
			out.append((child as Label).text)
		_collect(child, out)
