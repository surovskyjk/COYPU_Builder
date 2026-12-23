class_name TopologyDialog
extends AcceptDialog
## "Validate topology" (T-188, contract item 7): the warnings of the network of one mode, one row each. A click on a row asks its owner
## to go to the node or the link it names ([signal row_chosen]): the Junctions addon selects it and moves the station cursor there. The
## rows are the sentences the owner translated from each warning's key (ADR 0019); the dialog parses nothing. It does not block the
## application.

## A row was clicked or activated: `index` is its place in the rows last shown.
signal row_chosen(index: int)

const WIDTH_PX := 560
const HEIGHT_PX := 320
const MARGIN_PX := 12

var _summary: Label
var _list: ItemList


func _init() -> void:
	name = "TopologyDialog"
	title = tr("Topology")
	visible = false
	exclusive = false
	dialog_hide_on_ok = true
	dialog_close_on_escape = true
	ok_button_text = tr("Close")
	wrap_controls = false


func _ready() -> void:
	if _list != null:
		return
	var margin := MarginContainer.new()
	margin.name = "Margin"
	for side: StringName in [&"margin_left", &"margin_right", &"margin_top", &"margin_bottom"]:
		margin.add_theme_constant_override(side, MARGIN_PX)
	margin.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	add_child(margin)
	var column := VBoxContainer.new()
	column.name = "Column"
	margin.add_child(column)
	_summary = Label.new()
	_summary.name = "Summary"
	_summary.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	column.add_child(_summary)
	_list = ItemList.new()
	_list.name = "Warnings"
	_list.size_flags_vertical = Control.SIZE_EXPAND_FILL
	_list.custom_minimum_size = Vector2(0.0, 200.0)
	_list.item_clicked.connect(func(index: int, _at: Vector2, _button: int) -> void: row_chosen.emit(index))
	_list.item_activated.connect(func(index: int) -> void: row_chosen.emit(index))
	column.add_child(_list)


## Shows the warnings of the network of `mode_title`: `rows` are the sentences, in order. No warning says the network is sound.
func show_rows(mode_title: String, rows: PackedStringArray) -> void:
	if _list == null:
		_ready_now()
	title = tr("Topology of %s") % mode_title
	_list.clear()
	for text in rows:
		var index := _list.add_item(text)
		_list.set_item_tooltip(index, text)
	_colour_rows()
	if rows.is_empty():
		_summary.text = tr("The network has no topology warnings.")
	else:
		_summary.text = tr_n("%s warning. Click one to go to it.", "%s warnings. Click one to go to it.", rows.size()) % Fmt.count(rows.size())
	if not visible and is_inside_tree():
		popup_centered_clamped(Vector2i(WIDTH_PX, HEIGHT_PX), 0.9)  # clamped: it never spills over a small window


func _colour_rows() -> void:
	for index in _list.item_count:
		_list.set_item_custom_fg_color(index, ThemeText.colour(_list, ThemeText.WARNING))


func _notification(what: int) -> void:
	if what == NOTIFICATION_THEME_CHANGED and _list != null:
		_colour_rows.call_deferred()  # the list has the new theme only after its window


## The rows shown, as text, in order.
func row_texts() -> PackedStringArray:
	var out := PackedStringArray()
	if _list == null:
		return out
	for index in _list.item_count:
		out.append(_list.get_item_text(index))
	return out


func summary_text() -> String:
	return _summary.text if _summary != null else ""


func list() -> ItemList:
	return _list


## Builds the content before the dialog is in the tree, so it can be filled at once.
func _ready_now() -> void:
	_ready()
