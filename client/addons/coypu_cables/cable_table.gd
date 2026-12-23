class_name CableTable
extends VBoxContainer
## The table of the cables (T-282, contract 8): each route with its length, its cables under it (their system, their ends, their cores and
## their length), and under the table what the checks find, with the limits no active rule pack gives. A row's choice selects the route
## or the cable, so the Inspector shows it.

signal chosen(id: String)

enum Column { NAME, SYSTEM, LENGTH, ENDS, CORES }

const SWATCH_PX := 10
## The columns' least widths, so a narrow dock shows a cable's name, system and length whole and scrolls to the rest.
const COLUMN_W := {Column.NAME: 78, Column.SYSTEM: 100, Column.LENGTH: 80, Column.ENDS: 150, Column.CORES: 52}

var _tree := Tree.new()
var _issues := VBoxContainer.new()
var _empty := CableForm.note("")
var _total := Label.new()
var _items := {}
var _selecting := false
var _swatches := {}


func _init() -> void:
	name = "CableTable"
	add_theme_constant_override(&"separation", 6)
	_empty.text = tr("No cable route yet. Draw one with Draw route on the Model tab.")
	add_child(_empty)
	_tree.name = "Rows"
	_tree.columns = Column.size()
	_tree.hide_root = true
	_tree.column_titles_visible = true
	_tree.custom_minimum_size.y = 180.0
	_tree.size_flags_vertical = Control.SIZE_EXPAND_FILL
	_tree.select_mode = Tree.SELECT_ROW
	var titles := {
		Column.NAME: tr("Name"), Column.SYSTEM: tr("System"), Column.ENDS: tr("From, to"), Column.CORES: tr("Cores"),
		Column.LENGTH: tr("Length [m]"),
	}
	for column: int in titles:
		_tree.set_column_title(column, titles[column])
		_tree.set_column_title_alignment(column, HORIZONTAL_ALIGNMENT_LEFT)
		_tree.set_column_clip_content(column, true)
		_tree.set_column_custom_minimum_width(column, COLUMN_W[column])
		_tree.set_column_expand(column, column == Column.ENDS)
	_tree.item_selected.connect(_on_selected)
	add_child(_tree)
	add_child(_total)
	_issues.name = "Issues"
	add_child(_issues)


## Shows a `cable.list` result.
func show_list(listed: Dictionary) -> void:
	_selecting = true
	_tree.clear()
	_items.clear()
	var routes: Array = listed.get("routes", [])
	var cables: Array = listed.get("cables", [])
	_empty.visible = routes.is_empty()
	_tree.visible = not routes.is_empty()
	var root := _tree.create_item()
	var laid := 0.0
	for route: Dictionary in routes:
		var item := _tree.create_item(root)
		_fill(item, String(route["id"]), [String(route["name"]), tr("Route"), Fmt.number(float(route["length_m"]), 1), "", ""])
		for cable: Dictionary in cables:
			var spec: Dictionary = cable["cable"]
			if String(spec["route_id"]) != String(route["id"]):
				continue
			laid += float(cable["length_m"])
			var row := _tree.create_item(item)
			_fill(row, String(cable["id"]), [String(spec["name"]), CableText.system_name(String(spec["system"])),
				Fmt.number(float(cable["length_m"]), 1), ends_text(cable), Fmt.count(int(spec["cores"]))])
			row.set_icon(Column.SYSTEM, _swatch(String(spec["system"])))
	_total.visible = not cables.is_empty()
	_total.text = tr_n("%d cable, %s in all.", "%d cables, %s in all.", cables.size()) % [cables.size(), Fmt.length_m(laid, 1)]
	_show_issues(listed)
	_selecting = false


func _fill(item: TreeItem, id: String, texts: Array) -> void:
	for column in texts.size():
		item.set_text(column, String(texts[column]))
		item.set_tooltip_text(column, String(texts[column]))
	for column: int in [Column.CORES, Column.LENGTH]:
		item.set_text_alignment(column, HORIZONTAL_ALIGNMENT_RIGHT)
	item.set_metadata(Column.NAME, id)
	_items[id] = item


static func ends_text(cable: Dictionary) -> String:
	var open := TranslationServer.translate("open end")
	var from := CableText.readable(String(cable.get("from_name", "")))
	var to := CableText.readable(String(cable.get("to_name", "")))
	return "%s → %s" % [open if from.is_empty() else from, open if to.is_empty() else to]


func _swatch(system: String) -> Texture2D:
	if not _swatches.has(system):
		var image := Image.create(SWATCH_PX, SWATCH_PX, false, Image.FORMAT_RGBA8)
		image.fill(CableText.colour(system))
		_swatches[system] = ImageTexture.create_from_image(image)
	return _swatches[system]


func _show_issues(listed: Dictionary) -> void:
	for child in _issues.get_children():
		_issues.remove_child(child)
		child.free()
	for issue: Dictionary in listed.get("issues", []):
		var button := Button.new()
		button.text = Messages.ref_text(issue["message"] as Dictionary)
		button.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
		button.alignment = HORIZONTAL_ALIGNMENT_LEFT
		button.flat = true
		var id := String(issue.get("cable_id", ""))
		var target := id if not id.is_empty() else String(issue["route_id"])
		button.pressed.connect(func() -> void: chosen.emit(target))
		_issues.add_child(button)
	var routes: Array = listed.get("routes", [])
	if not routes.is_empty() and (listed.get("issues", []) as Array).is_empty() and (listed.get("not_checked", []) as Array).is_empty():
		_issues.add_child(CableForm.note(tr("The checks found nothing.")))
	if not routes.is_empty() and not (listed.get("not_checked", []) as Array).is_empty():
		_issues.add_child(CableForm.note(tr("Some depths and distances were not checked: the active rule pack gives no limit for them.")))


## Marks the row of `id` without emitting.
func select(id: String) -> void:
	_selecting = true
	if _items.has(id):
		(_items[id] as TreeItem).select(Column.NAME)
	else:
		_tree.deselect_all()
	_selecting = false


func _on_selected() -> void:
	if not _selecting and _tree.get_selected() != null:
		chosen.emit(String(_tree.get_selected().get_metadata(Column.NAME)))


func tree() -> Tree:
	return _tree


func item_of(id: String) -> TreeItem:
	return _items.get(id)


func issue_texts() -> PackedStringArray:
	var texts := PackedStringArray()
	for child in _issues.get_children():
		texts.append(String(child.get(&"text")))
	return texts
