class_name StructureInspectorSection
extends VBoxContainer
## The Structures section of the Inspector (T-195): under a design's rows, each structure on its track with its kind, family and
## range, a note when it is flagged (its range left the track, or its track was deleted), and a button that deletes it. The rows are
## those of `structure.list`; the deletion is `structure.delete`, one history entry.
##
## T-257: each row also has Edit, which opens its [StructureEditForm] above the list: its family, range and parameters. The form stays
## open while the rows are shown again, until the [StructureEditor] closes it.

signal delete_requested(structure_id: String)
signal edit_requested(structure_id: String)

var _rows: Array = []
var _list: VBoxContainer
var _buttons: Dictionary = {}
var _edit_buttons: Dictionary = {}
var _edit_form: StructureEditForm


func _init() -> void:
	name = "StructureInspectorSection"
	add_theme_constant_override(&"separation", 4)
	var title := Label.new()
	title.name = "Title"
	title.theme_type_variation = &"PanelTitle"
	title.text = tr("Structures")
	add_child(title)
	_edit_form = StructureEditForm.new()
	_edit_form.visible = false
	add_child(_edit_form)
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


## One structure that was picked: the panel's header names it, so the section has no heading of its own (T-350).
func hide_title() -> void:
	(get_node("Title") as Label).visible = false


## The edit form above the list (T-257): hidden until [method open_edit].
func edit_form() -> StructureEditForm:
	return _edit_form


## Opens the edit form on the structure `row` of the family `family`.
func open_edit(row: Dictionary, family: Dictionary) -> StructureEditForm:
	_edit_form.show_structure(row, family)
	_edit_form.visible = true
	return _edit_form


func close_edit() -> void:
	_edit_form.visible = false


func is_editing() -> bool:
	return _edit_form.visible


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
	_edit_buttons.clear()
	for child: Node in _list.get_children():
		_list.remove_child(child)
		child.free()
	if rows.is_empty():
		var none := Label.new()
		none.text = tr("No structure on this track. Place one with Structure… on the Model tab.")
		none.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
		_list.add_child(none)
		return
	for row: Dictionary in rows:
		var id := String(row.get("id", ""))
		# T-257: the text over the whole width, its two buttons under it, so a long family name does not squeeze it.
		var line := VBoxContainer.new()
		line.name = "Row_%s" % id.left(8)
		var label := Label.new()
		label.text = row_text(row)
		label.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		var note := flag_text(row.get("flags", []) as Array)
		if not note.is_empty():
			label.text += "\n" + note
		label.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
		line.add_child(label)
		var actions := HBoxContainer.new()
		actions.name = "Actions"
		actions.alignment = BoxContainer.ALIGNMENT_END
		var edit := Button.new()
		edit.text = tr("Edit")
		edit.tooltip_text = tr("Change this structure's range and parameters.")
		edit.pressed.connect(func() -> void: edit_requested.emit(id))
		actions.add_child(edit)
		_edit_buttons[id] = edit
		var remove := Button.new()
		remove.text = tr("Delete")
		remove.tooltip_text = tr("Delete this structure. Undo brings it back.")
		remove.pressed.connect(func() -> void: delete_requested.emit(id))
		actions.add_child(remove)
		_buttons[id] = remove
		line.add_child(actions)
		_list.add_child(line)


func rows() -> Array:
	return _rows


func delete_button(structure_id: String) -> Button:
	return _buttons.get(structure_id) as Button


func edit_button(structure_id: String) -> Button:
	return _edit_buttons.get(structure_id) as Button
