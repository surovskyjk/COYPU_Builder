class_name FiguresView
extends VBoxContainer
## The chosen figures as a control (T-328). As tiles, two to a line with the caption over the value, for the desktop's card; as lines, the
## caption before the value, for the panel in VR. A figure with a long value has a line of its own.

const TILE_GAP_PX := 10
const CAPTION_SPACING_PX := -10
## The caption of the cant deficiency is too long for half a line in Czech.
const WIDE_TILES: Array[StringName] = [FigureText.DEFICIENCY]

var _as_lines := false
var _caption_px := 12
var _value_px := 15
var _caption_colour := Color(0.6, 0.65, 0.7)
var _value_colour := Color.WHITE
var _ids: Array[StringName] = []
var _captions := {}  # id -> Label
var _values := {}  # id -> Label


## `as_lines` for one figure to a line. The sizes are of the texts, in pixels.
func setup(as_lines: bool, caption_px: int, value_px: int) -> void:
	name = "Figures"
	_as_lines = as_lines
	_caption_px = caption_px
	_value_px = value_px
	mouse_filter = Control.MOUSE_FILTER_IGNORE
	add_theme_constant_override(&"separation", 4 if as_lines else 6)


func set_colours(caption: Color, value: Color) -> void:
	_caption_colour = caption
	_value_colour = value
	for id: StringName in _captions:
		(_captions[id] as Label).add_theme_color_override(&"font_color", caption)
		(_values[id] as Label).add_theme_color_override(&"font_color", value)


## Lays out the figures `ids`. Nothing is built anew while they stay the same.
func set_ids(ids: Array[StringName]) -> void:
	if ids == _ids and not _captions.is_empty():
		return
	_ids = ids.duplicate()
	_captions = {}
	_values = {}
	for child in get_children():
		remove_child(child)
		child.free()
	var narrow := _ids.filter(func(id: StringName) -> bool: return not (FigureText.WIDE.has(id) or not _as_lines and WIDE_TILES.has(id)))
	if _as_lines:
		for id in _ids:
			_cell(self, id, narrow.has(id))
		return
	var row: HBoxContainer = null
	for index in narrow.size():
		if index % 2 == 0:
			row = HBoxContainer.new()
			row.mouse_filter = Control.MOUSE_FILTER_IGNORE
			row.add_theme_constant_override(&"separation", TILE_GAP_PX)
			add_child(row)
		_cell(row, narrow[index], false)
	if narrow.size() % 2 == 1:
		var empty := Control.new()
		empty.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		row.add_child(empty)
	for id in _ids:
		if not narrow.has(id):
			_cell(self, id, false)


func ids() -> Array[StringName]:
	return _ids


## Writes `figures`; a label is touched only when its text differs.
func show_figures(figures: FigureSet) -> void:
	for id in _ids:
		_write(_captions[id], FigureText.caption(id, figures))
		_write(_values[id], FigureText.value(id, figures))


## The value of the figure `id` as it is shown.
func value_text(id: StringName) -> String:
	return (_values[id] as Label).text if _values.has(id) else ""


func caption_text(id: StringName) -> String:
	return (_captions[id] as Label).text if _captions.has(id) else ""


static func _write(label: Label, text: String) -> void:
	if label.text != text:
		label.text = text


func _cell(parent: Control, id: StringName, one_line: bool) -> void:
	var cell: BoxContainer = HBoxContainer.new() if one_line else VBoxContainer.new()
	cell.name = String(id)
	cell.mouse_filter = Control.MOUSE_FILTER_IGNORE
	cell.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	cell.add_theme_constant_override(&"separation", 8 if one_line else -2)
	parent.add_child(cell)
	_captions[id] = _label(cell, _caption_px, _caption_colour)
	_values[id] = _label(cell, _value_px, _value_colour)
	if one_line:
		var caption: Label = _captions[id]
		# A caption that says which cant was taken needs two lines beside its value.
		caption.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
		caption.add_theme_constant_override(&"line_spacing", CAPTION_SPACING_PX)
		caption.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		for label: Label in [caption, _values[id]]:
			label.text_overrun_behavior = TextServer.OVERRUN_NO_TRIMMING
			label.clip_text = false


## The texts are translated already, and a stop's name is the project's.
func _label(parent: Control, px: int, colour: Color) -> Label:
	var label := Label.new()
	label.auto_translate_mode = Node.AUTO_TRANSLATE_MODE_DISABLED
	label.mouse_filter = Control.MOUSE_FILTER_IGNORE
	label.add_theme_font_size_override(&"font_size", px)
	label.add_theme_color_override(&"font_color", colour)
	label.clip_text = true
	label.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
	parent.add_child(label)
	return label
