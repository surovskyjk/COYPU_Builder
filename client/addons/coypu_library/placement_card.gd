class_name PlacementCard
extends PanelContainer
## The readout card of the placement tools (T-193, contract items 1 to 3). It follows the pointer and shows the lines the tool reads
## out from the backend's reply: the snap kind, the station, offset and height or the E, N, H, and the turn. The array tool adds the
## spacing field, the scatter tool the density, minimum distance and seed fields; while a field is shown the card stays where it is,
## so the pointer can reach it.

signal spacing_submitted(text: String)
signal density_edited(per_hectare: float)
signal min_distance_edited(metres: float)
signal seed_edited(value: int)

const OFFSET_PX := Vector2(28.0, 22.0)
const MESSAGE_COLOUR := Color(1.0, 0.62, 0.12)

enum Fields { NONE, SPACING, SCATTER }

var _title := Label.new()
var _lines := Label.new()
var _spacing_row := HBoxContainer.new()
var _spacing := LineEdit.new()
var _scatter_rows := GridContainer.new()
var _density := NumberField.new()
var _min_distance := NumberField.new()
var _seed := NumberField.new()
var _fields := Fields.NONE


func _init() -> void:
	name = "PlacementCard"
	z_index = 10
	mouse_filter = Control.MOUSE_FILTER_STOP
	var column := VBoxContainer.new()
	column.name = "Column"
	add_child(column)
	_title.name = "Title"
	_title.theme_type_variation = &"PanelTitle"
	column.add_child(_title)
	_lines.name = "Lines"
	_lines.custom_minimum_size = Vector2(240.0, 0.0)
	_lines.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	column.add_child(_lines)
	_spacing_row.name = "SpacingRow"
	var spacing_label := Label.new()
	spacing_label.text = tr("Spacing [m]")
	_spacing_row.add_child(spacing_label)
	_spacing.name = "Spacing"
	_spacing.custom_minimum_size = Vector2(150.0, 0.0)
	_spacing.tooltip_text = tr("A spacing in metres, such as 60, or a table by radius, such as 0: 45; 2000: 60 (from R 0 m every 45 m, from R 2000 m every 60 m).")
	_spacing.text_submitted.connect(func(text: String) -> void: spacing_submitted.emit(text))
	_spacing_row.add_child(_spacing)
	column.add_child(_spacing_row)
	_scatter_rows.name = "ScatterFields"
	_scatter_rows.columns = 2
	_add_field(tr("Density [per ha]"), _density, "Density", 0.0, true)
	_add_field(tr("Minimum distance [m]"), _min_distance, "MinDistance", 0.0, false)
	_add_field(tr("Seed"), _seed, "Seed", 0.0, false)
	_density.value_edited.connect(func(v: float) -> void: density_edited.emit(v))
	_min_distance.value_edited.connect(func(v: float) -> void: min_distance_edited.emit(v))
	_seed.value_edited.connect(func(v: float) -> void: seed_edited.emit(int(v)))
	column.add_child(_scatter_rows)
	set_fields(Fields.NONE)
	visible = false


func _add_field(label_text: String, field: NumberField, field_name: String, minimum: float, exclusive: bool) -> void:
	var label := Label.new()
	label.text = label_text
	_scatter_rows.add_child(label)
	field.name = field_name
	field.minimum = minimum
	field.minimum_exclusive = exclusive
	field.custom_minimum_size = Vector2(90.0, 0.0)
	_scatter_rows.add_child(field)


## Shows the fields of a tool: none, the array's spacing, or the scatter's density, minimum distance and seed.
func set_fields(fields: Fields) -> void:
	_fields = fields
	_spacing_row.visible = fields == Fields.SPACING
	_scatter_rows.visible = fields == Fields.SCATTER
	reset_size()


func fields() -> Fields:
	return _fields


func show_lines(title: String, lines: PackedStringArray) -> void:
	_title.text = title
	_lines.text = "\n".join(lines)
	visible = true
	reset_size()


func hide_card() -> void:
	visible = false
	set_fields(Fields.NONE)


func title_text() -> String:
	return _title.text


func lines_text() -> String:
	return _lines.text


func spacing_field() -> LineEdit:
	return _spacing


func density_field() -> NumberField:
	return _density


func min_distance_field() -> NumberField:
	return _min_distance


func seed_field() -> NumberField:
	return _seed


func set_spacing_text(text: String) -> void:
	_spacing.text = text


func set_scatter_values(per_hectare: float, metres: float, seed_value: int) -> void:
	_density.set_value(per_hectare)
	_min_distance.set_value(metres)
	_seed.set_value(float(seed_value))


## Moves the card beside the pointer at `screen`, inside `bounds`; a card that shows fields stays where it is.
func follow(screen: Vector2, bounds: Vector2) -> void:
	if _fields != Fields.NONE and visible:
		return
	var target := screen + OFFSET_PX
	var limit := bounds - size
	position = Vector2(clampf(target.x, 0.0, maxf(limit.x, 0.0)), clampf(target.y, 0.0, maxf(limit.y, 0.0)))
