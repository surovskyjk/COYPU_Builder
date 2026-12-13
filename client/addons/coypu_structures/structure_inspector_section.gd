class_name StructureInspectorSection
extends VBoxContainer
## The Structures section of the Inspector (T-195): under a design's rows, each structure on its track with its kind, family and
## range, a note when it is flagged (its range left the track, or its track was deleted), and a button that deletes it. The rows are
## those of `structure.list`; the deletion is `structure.delete`, one history entry.

signal delete_requested(structure_id: String)

var _rows: Array = []
var _list: VBoxContainer
var _buttons: Dictionary = {}


func _init() -> void:
	name = "StructureInspectorSection"
	add_theme_constant_override(&"separation", 4)
	var title := Label.new()
	title.name = "Title"
	title.theme_type_variation = &"PanelTitle"
	title.text = tr("Structures")
	add_child(title)
	_list = VBoxContainer.new()
	_list.name = "Rows"
	add_child(_list)


static func kind_text(kind: String) -> String:
	match kind:
		"bridge":
			return TranslationServer.translate("Bridge")
		"tunnel":
			return TranslationServer.translate("Tunnel")
		"culvert":
			return TranslationServer.translate("Culvert")
		"wall":
			return TranslationServer.translate("Wall")
	return TranslationServer.translate("Structure")


## The text of one structure's row: its kind and family, then its range in metres.
static func row_text(row: Dictionary) -> String:
	var range_text := "%s – %s" % [Fmt.number(float(row.get("s_from", 0.0)), 3), Fmt.length_m(float(row.get("s_to", 0.0)), 3)]
	var family := String(row.get("family_name", ""))
	var heading := kind_text(String(row.get("kind", "")))
	if not family.is_empty():
		heading = "%s · %s" % [heading, family]
	return "%s\n%s" % [heading, range_text]


static func flag_text(flags: Array) -> String:
	if flags.has("structure.alignment_missing"):
		return TranslationServer.translate("Its track was deleted: it is kept, and not shown.")
	if flags.has("structure.station_outside"):
		return TranslationServer.translate("Its range left the track: move it back onto the track to show it.")
	return ""


## Shows the structures `rows` (rows of `structure.list`, all on one design).
func show_rows(rows: Array) -> void:
	_rows = rows
	_buttons.clear()
	for child: Node in _list.get_children():
		_list.remove_child(child)
		child.free()
	if rows.is_empty():
		var none := Label.new()
		none.text = tr("No structure on this track. Place one with Structure… on the Construct tab.")
		none.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
		_list.add_child(none)
		return
	for row: Dictionary in rows:
		var id := String(row.get("id", ""))
		var line := HBoxContainer.new()
		line.name = "Row_%s" % id.left(8)
		var label := Label.new()
		label.text = row_text(row)
		label.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		var note := flag_text(row.get("flags", []) as Array)
		if not note.is_empty():
			label.text += "\n" + note
		label.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
		line.add_child(label)
		var remove := Button.new()
		remove.text = tr("Delete")
		remove.tooltip_text = tr("Delete this structure. Undo brings it back.")
		remove.pressed.connect(func() -> void: delete_requested.emit(id))
		line.add_child(remove)
		_buttons[id] = remove
		_list.add_child(line)


func rows() -> Array:
	return _rows


func delete_button(structure_id: String) -> Button:
	return _buttons.get(structure_id) as Button
