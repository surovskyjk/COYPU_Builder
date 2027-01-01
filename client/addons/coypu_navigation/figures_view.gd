class_name FiguresView
extends VBoxContainer
## The chosen figures as a control (T-328). As pairs, two to a line with a short caption left and the value right, for the
## desktop's card, where the next stop is a sentence (T-348), and one to a line where two do not fit; as lines for the panel in VR. A figure with a long value has a
## line of its own.

## The figures take another height than before.
signal laid_out

const PAIR_GAP_PX := 14
## Between the two lines of a caption, as a share of its size.
const CAPTION_SPACING := -0.34
## The figures whose captions say which cant was taken. Among the pairs they then have a line each, with the whole caption.
const MARKED: Array[StringName] = [FigureText.CANT, FigureText.DEFICIENCY]

var _as_lines := false
var _marked := false
var _caption_px := 12
var _value_px := 15
var _caption_colour := CoypuLook.dark(&"ink_soft")
var _value_colour := CoypuLook.dark(&"ink")
var _ids: Array[StringName] = []
var _captions := {}  # id -> Label
var _values := {}  # id -> Label
var _rows: Array[HBoxContainer] = []  # the pairs
var _paired: Array[Control] = []  # the figures that stand in pairs where there is room
var _single_below := 0.0  # two to a line need this width, and the view had less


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
	for id: StringName in _values:
		if _captions.has(id):
			(_captions[id] as Label).add_theme_color_override(&"font_color", caption)
		(_values[id] as Label).add_theme_color_override(&"font_color", value)


## Lays out the figures `ids`. Nothing is built anew while they stay the same.
func set_ids(ids: Array[StringName]) -> void:
	if ids == _ids and not _values.is_empty():
		return
	_ids = ids.duplicate()
	_single_below = 0.0
	_lay_out()


func _lay_out() -> void:
	_captions = {}
	_values = {}
	_rows = []
	_paired = []
	for child in get_children():
		remove_child(child)
		child.free()
	var narrow := _ids.filter(func(id: StringName) -> bool: return not FigureText.WIDE.has(id) and not (_marked and MARKED.has(id)))
	if _as_lines:
		for id in _ids:
			_cell(self, id, narrow.has(id))
		return
	var row: HBoxContainer = null
	for index in narrow.size():
		if _single_below > 0.0:
			_paired.append(_cell(self, narrow[index], true))
			continue
		if index % 2 == 0:
			row = HBoxContainer.new()
			row.mouse_filter = Control.MOUSE_FILTER_IGNORE
			row.add_theme_constant_override(&"separation", PAIR_GAP_PX)
			add_child(row)
			_rows.append(row)
		_paired.append(_cell(row, narrow[index], true))
	if row != null and narrow.size() % 2 == 1:
		var empty := Control.new()
		empty.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		row.add_child(empty)
	for id in _ids:
		if id == FigureText.NEXT_STOP:
			_values[id] = _label(self, _caption_px, _value_colour)
			(_values[id] as Label).name = String(id)
			(_values[id] as Label).mouse_filter = Control.MOUSE_FILTER_PASS
		elif not narrow.has(id):
			_cell(self, id, MARKED.has(id))


func ids() -> Array[StringName]:
	return _ids


## Writes `figures`; a label is touched only when its text differs.
func show_figures(figures: FigureSet) -> void:
	var marked := not _as_lines and (figures.without_cant or not figures.cant_tier.is_empty())
	if marked != _marked:
		_marked = marked
		_single_below = 0.0
		_lay_anew(figures)
	_write_all(figures)
	var needed := _pair_width()
	if _single_below > 0.0 and size.x >= _single_below and size.x >= needed:
		_single_below = 0.0
		_lay_anew(figures)
	elif _single_below == 0.0 and size.x > 0.0 and size.x < needed:
		_single_below = needed + PAIR_GAP_PX  # wider than needed, so that a longer number does not turn it back and forth
		_lay_anew(figures)
	_share_width()


func _lay_anew(figures: FigureSet) -> void:
	_lay_out()
	_write_all(figures)
	laid_out.emit()


## The width that two figures to a line need.
func _pair_width() -> float:
	var columns := _columns()
	return columns.x + PAIR_GAP_PX + columns.y if _paired.size() > 1 else 0.0


## The widths of the left and the right figures of the pairs.
func _columns() -> Vector2:
	var wide := Vector2.ZERO
	for index in _paired.size():
		wide[index % 2] = maxf(wide[index % 2], _needed(_paired[index]))
	return wide


func _write_all(figures: FigureSet) -> void:
	for id in _ids:
		if not _captions.has(id):
			var sentence := FigureText.stop_sentence(figures)
			_write(_values[id], sentence)
			(_values[id] as Label).tooltip_text = sentence
			continue
		_write(_captions[id], FigureText.caption(id, figures) if _as_lines or _marked and MARKED.has(id) else FigureText.short_caption(id, figures))
		_write(_values[id], FigureText.value(id, figures))


## The two columns of pairs are equal, unless one needs more than its half: then it takes that much from the other.
func _share_width() -> void:
	if _rows.is_empty():
		return
	var columns := _columns()
	var left := columns.x
	var right := columns.y
	var room := size.x - PAIR_GAP_PX
	var share := 0.5
	if left + right > room and left + right > 0.0:
		share = left / (left + right)
	elif room > 0.0:
		share = clampf(0.5, left / room, 1.0 - right / room)
	for row in _rows:
		_stretch(row.get_child(0) as Control, share)
		_stretch(row.get_child(1) as Control, 1.0 - share)


static func _stretch(cell: Control, ratio: float) -> void:
	if not is_equal_approx(cell.size_flags_stretch_ratio, ratio):
		cell.size_flags_stretch_ratio = ratio


## The width at which nothing in `cell` is cut off.
static func _needed(cell: Control) -> float:
	var wide := 0.0
	for label: Label in cell.get_children():
		wide += ceilf(label.get_theme_font(&"font").get_string_size(label.text, HORIZONTAL_ALIGNMENT_LEFT, -1, label.get_theme_font_size(&"font_size")).x) + 1.0
	return wide + (cell.get_theme_constant(&"separation") if cell.get_child_count() > 1 else 0)


## The value of the figure `id` as it is shown.
func value_text(id: StringName) -> String:
	return (_values[id] as Label).text if _values.has(id) else ""


func caption_text(id: StringName) -> String:
	return (_captions[id] as Label).text if _captions.has(id) else ""


static func _write(label: Label, text: String) -> void:
	if label.text != text:
		label.text = text


func _cell(parent: Control, id: StringName, one_line: bool) -> Control:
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
		if _as_lines:
			# A caption that says which cant was taken needs two lines beside its value.
			caption.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
			caption.add_theme_constant_override(&"line_spacing", roundi(CAPTION_SPACING * _caption_px))
		caption.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		for label: Label in [caption, _values[id]]:
			label.text_overrun_behavior = TextServer.OVERRUN_NO_TRIMMING
			label.clip_text = false
	if not _as_lines:
		(_values[id] as Label).add_theme_font_override(&"font", CoypuLook.font(true))
	return cell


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
