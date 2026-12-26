class_name TableOptionsPanel
extends VBoxContainer
## The options of a table viewport in "Viewport options…" (T-284, contract 2): what the table lists, its heading, the columns shown and
## their order, and, for a table of the document, whether it lists all of the variant or what lies on one track in a range.
##
## The panel holds the choices only. The names of the sources and the columns and their order are the backend's
## (`coypu_drafting.tables.COLUMNS`; a backend test compares the two), and the composer decides what each cell says.

## A choice changed; `ranged` says whether the table now needs a track and a range.
signal range_needed(ranged: bool)

const COLUMNS := {
	"alignment_elements": ["number", "element", "station_from", "station_to", "length", "radius", "hand", "cant", "parameter", "easting", "northing"],
	"key_points": ["number", "point", "station", "easting", "northing", "height"],
	"profile_points": ["number", "station", "height", "grade", "radius", "tangent", "ordinate"],
	"junctions": ["number", "name", "type", "track", "station", "angle", "hand"],
	"structures": ["number", "name", "type", "track", "station_from", "station_to", "length"],
	"objects": ["number", "name", "type", "track", "station", "offset"],
	"quantities": ["wbs", "item", "quantity", "unit"],
	"cadastre_parcels": ["number", "zone", "parcel", "area"],
	"project_data": ["item", "value"],
	"sheets": ["code", "title", "scale", "paper", "revision", "date"]
}
## The sources that read an alignment, so need a track and a range.
const TRACK_SOURCES: Array[String] = ["alignment_elements", "key_points", "profile_points"]
## The sources whose rows lie on a track, so may be kept to a range.
const PLACED_SOURCES: Array[String] = ["junctions", "structures", "objects"]
const DEFAULT_SOURCE := "alignment_elements"
const LIST_HEIGHT_PX := 230.0
const MAX_WBS_LEVEL := 9

var _source: OptionButton
var _heading: LineEdit
var _ranged: CheckBox
var _level_row: HBoxContainer
var _level: SpinBox
var _list: Tree
var _up: Button
var _down: Button


func _init() -> void:
	name = "TableOptions"
	add_theme_constant_override(&"separation", 8)
	var source_row := HBoxContainer.new()
	add_child(source_row)
	_source = OptionButton.new()
	_source.name = "TableSource"
	_source.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	for source: String in COLUMNS:
		_source.add_item(source_name(source))
		_source.set_item_metadata(_source.item_count - 1, source)
	_source.item_selected.connect(func(_index: int) -> void: _on_source())
	source_row.add_child(_caption(tr("Table of")))
	source_row.add_child(_source)
	var heading_row := HBoxContainer.new()
	add_child(heading_row)
	_heading = LineEdit.new()
	_heading.name = "TableHeading"
	_heading.max_length = 200
	_heading.placeholder_text = tr("The table's own heading")
	_heading.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	heading_row.add_child(_caption(tr("Heading")))
	heading_row.add_child(_heading)
	_ranged = CheckBox.new()
	_ranged.name = "TableRanged"
	_ranged.text = tr("Only on one track, in a range")
	_ranged.tooltip_text = tr("Off: the table lists all of the variant.")
	_ranged.toggled.connect(func(_on: bool) -> void: range_needed.emit(needs_range()))
	add_child(_ranged)
	_level_row = HBoxContainer.new()
	add_child(_level_row)
	_level = SpinBox.new()
	_level.name = "TableLevel"
	_level.max_value = MAX_WBS_LEVEL
	_level.tooltip_text = tr("The level of the work breakdown the quantities are summed to; 0 keeps every level.")
	_level_row.add_child(_caption(tr("Summed to level")))
	_level_row.add_child(_level)
	add_child(_caption(tr("Columns")))
	_list = Tree.new()
	_list.name = "TableColumns"
	_list.hide_root = true
	_list.custom_minimum_size = Vector2(0, LIST_HEIGHT_PX)
	_list.item_selected.connect(_update_buttons)
	_list.item_edited.connect(_update_buttons)
	add_child(_list)
	var buttons := HBoxContainer.new()
	add_child(buttons)
	_up = _button("ColumnUp", tr("Move up"), func() -> void: move_column(-1))
	_down = _button("ColumnDown", tr("Move down"), func() -> void: move_column(1))
	buttons.add_child(_up)
	buttons.add_child(_down)
	show_options({})


static func source_name(source: String) -> String:
	match source:
		"alignment_elements":
			return TranslationServer.translate("Alignment elements")
		"key_points":
			return TranslationServer.translate("Key points")
		"profile_points":
			return TranslationServer.translate("Profile points")
		"junctions":
			return TranslationServer.translate("Junctions")
		"structures":
			return TranslationServer.translate("Structures")
		"objects":
			return TranslationServer.translate("Objects")
		"quantities":
			return TranslationServer.translate("Quantities")
		"cadastre_parcels":
			return TranslationServer.translate("Land parcels crossed")
		"project_data":
			return TranslationServer.translate("Project data")
		"sheets":
			return TranslationServer.translate("Sheets of the set")
	return source


static func column_name(column: String) -> String:
	match column:
		"number":
			return TranslationServer.translate("Number")
		"element":
			return TranslationServer.translate("Element")
		"point":
			return TranslationServer.translate("Point")
		"station":
			return TranslationServer.translate("Station")
		"station_from":
			return TranslationServer.translate("From station")
		"station_to":
			return TranslationServer.translate("To station")
		"length":
			return TranslationServer.translate("Length")
		"radius":
			return TranslationServer.translate("Radius")
		"hand":
			return TranslationServer.translate("Hand")
		"cant":
			return TranslationServer.translate("Cant")
		"parameter":
			return TranslationServer.translate("Parameter A")
		"easting":
			return TranslationServer.translate("Easting")
		"northing":
			return TranslationServer.translate("Northing")
		"height":
			return TranslationServer.translate("Height")
		"grade":
			return TranslationServer.translate("Grade after the point")
		"tangent":
			return TranslationServer.translate("Tangent length")
		"ordinate":
			return TranslationServer.translate("Ordinate")
		"name":
			return TranslationServer.translate("Name")
		"type":
			return TranslationServer.translate("Type")
		"track":
			return TranslationServer.translate("Track")
		"angle":
			return TranslationServer.translate("Angle")
		"offset":
			return TranslationServer.translate("Offset")
		"wbs":
			return TranslationServer.translate("Code")
		"item":
			return TranslationServer.translate("Item")
		"quantity":
			return TranslationServer.translate("Quantity")
		"unit":
			return TranslationServer.translate("Unit")
		"zone":
			return TranslationServer.translate("Cadastral area")
		"parcel":
			return TranslationServer.translate("Parcel")
		"area":
			return TranslationServer.translate("Area")
		"value":
			return TranslationServer.translate("Value")
		"code":
			return TranslationServer.translate("Sheet number")
		"title":
			return TranslationServer.translate("Title")
		"scale":
			return TranslationServer.translate("Scale")
		"paper":
			return TranslationServer.translate("Paper")
		"revision":
			return TranslationServer.translate("Revision")
		"date":
			return TranslationServer.translate("Date")
	return column


## The columns of `source` as the list shows them: the chosen ones (`columns`, names split by commas) in their order, then the others;
## each `{name, shown}`. Nothing known chosen shows them all.
static func listed(source: String, columns: String) -> Array[Dictionary]:
	var offered: Array = COLUMNS.get(source, [])
	var out: Array[Dictionary] = []
	var chosen: Array[String] = []
	for part: String in columns.split(",", false):
		var column := part.strip_edges()
		if column in offered and column not in chosen:
			chosen.append(column)
			out.append({"name": column, "shown": true})
	for column: String in offered:
		if column not in chosen:
			out.append({"name": column, "shown": chosen.is_empty()})
	return out


## The `columns` option for `entries` ([method listed]'s): "" when they are the source's own, all and in order.
static func option_of(source: String, entries: Array[Dictionary]) -> String:
	var shown: Array = entries.filter(func(entry: Dictionary) -> bool: return bool(entry["shown"])).map(func(entry: Dictionary) -> String: return entry["name"])
	return "" if shown == COLUMNS.get(source, []) else ",".join(shown)


## Shows the options of a table viewport.
func show_options(options: Dictionary, ranged := true) -> void:
	var source := String(options.get("source", DEFAULT_SOURCE))
	for index in _source.item_count:
		if String(_source.get_item_metadata(index)) == source:
			_source.select(index)
	DataText.show(_heading, String(options.get("title", "")))
	_ranged.set_pressed_no_signal(ranged)
	_level.set_value_no_signal(float(String(options.get("wbs_level", "0")).to_int()))
	_fill(listed(source, String(options.get("columns", ""))))
	_show_rows()


## `options` with the panel's choices: an option left at its default is not written.
func options_with(options: Dictionary) -> Dictionary:
	var out := options.duplicate()
	out["source"] = source()
	var written := {"title": _heading.text.strip_edges(), "columns": option_of(source(), entries()),
		"wbs_level": str(int(_level.value)) if source() == "quantities" and _level.value > 0.0 else ""}
	for key: String in written:
		if String(written[key]).is_empty():
			out.erase(key)
		else:
			out[key] = written[key]
	return out


func source() -> String:
	return String(_source.get_item_metadata(_source.selected)) if _source.selected >= 0 else DEFAULT_SOURCE


## Whether the table needs a track and a range, as chosen.
func needs_range() -> bool:
	return source() in TRACK_SOURCES or (source() in PLACED_SOURCES and _ranged.button_pressed)


## The list's columns in order: `{name, shown}`.
func entries() -> Array[Dictionary]:
	var out: Array[Dictionary] = []
	for item: TreeItem in _list.get_root().get_children():
		out.append({"name": String(item.get_metadata(0)), "shown": item.is_checked(0)})
	return out


func source_choice() -> OptionButton:
	return _source


func ranged_box() -> CheckBox:
	return _ranged


func column_list() -> Tree:
	return _list


## Chooses `source` as a click in the list does.
func choose_source(wanted: String) -> void:
	for index in _source.item_count:
		if String(_source.get_item_metadata(index)) == wanted:
			_source.select(index)
			_on_source()


## Moves the selected column `step` places.
func move_column(step: int) -> void:
	var item := _list.get_selected()
	if item == null:
		return
	var other := item.get_prev() if step < 0 else item.get_next()
	if other == null:
		return
	if step < 0:
		item.move_before(other)
	else:
		item.move_after(other)
	_update_buttons()


func _on_source() -> void:
	_fill(listed(source(), ""))
	if source() in PLACED_SOURCES:
		_ranged.set_pressed_no_signal(false)
	_show_rows()
	range_needed.emit(needs_range())


func _show_rows() -> void:
	_ranged.visible = source() in PLACED_SOURCES
	_level_row.visible = source() == "quantities"
	_update_buttons()


func _fill(shown: Array[Dictionary]) -> void:
	_list.clear()
	var root := _list.create_item()
	for entry: Dictionary in shown:
		var item := _list.create_item(root)
		item.set_cell_mode(0, TreeItem.CELL_MODE_CHECK)
		item.set_editable(0, true)
		item.set_checked(0, bool(entry["shown"]))
		item.set_text(0, column_name(String(entry["name"])))
		item.set_metadata(0, String(entry["name"]))


func _update_buttons() -> void:
	var item := _list.get_selected()
	_up.disabled = item == null or item.get_prev() == null
	_down.disabled = item == null or item.get_next() == null


static func _button(node_name: String, text: String, pressed: Callable) -> Button:
	var button := Button.new()
	button.name = node_name
	button.text = text
	button.pressed.connect(pressed)
	return button


static func _caption(text: String) -> Label:
	var label := Label.new()
	label.text = text
	label.custom_minimum_size = Vector2(90, 0)
	label.size_flags_vertical = Control.SIZE_SHRINK_CENTER
	return label
