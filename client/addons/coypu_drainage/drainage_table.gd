class_name DrainageTable
extends VBoxContainer
## The table of the drainage (T-330, contract 8): the links with their inverts, length, fall and part, the nodes with their top, invert and
## depth, and under them what the checks find. A row's choice selects its element, so the Inspector and the 3D view show it. **Copy as a
## table** puts both lists on the clipboard. Every value is the backend's; one it does not know shows as a dash.

signal chosen(id: String)

const LINK_W: Array[int] = [62, 92, 78, 78, 72, 62, 110]
const NODE_W: Array[int] = [62, 92, 78, 78, 72, 172]
const TREE_H := 150.0

var _links := Tree.new()
var _nodes := Tree.new()
var _links_title := Label.new()
var _nodes_title := Label.new()
var _issues := VBoxContainer.new()
var _empty := CableForm.note("")
var _copy := Button.new()
var _copy_seam := Callable()
var _items := {}
var _listed := {}
var _selecting := false


func _init() -> void:
	name = "DrainageTable"
	add_theme_constant_override(&"separation", 6)
	_empty.text = tr("No drainage yet. Draw it with Draw…, or take the ditches of a corridor with From the sections, on the Model tab.")
	add_child(_empty)
	_links_title.text = tr("Pipes, drains and ditches")
	_nodes_title.text = tr("Manholes and other points")
	for part: Array in [[_links_title, _links, link_titles(), LINK_W, "Links"], [_nodes_title, _nodes, node_titles(), NODE_W, "Nodes"]]:
		var tree := part[1] as Tree
		tree.name = part[4]
		_set_up(tree, part[2], part[3])
		add_child(part[0] as Label)
		add_child(tree)
	_copy.text = tr("Copy as a table")
	_copy.size_flags_horizontal = Control.SIZE_SHRINK_BEGIN
	_copy.pressed.connect(copy_table)
	add_child(_copy)
	_issues.name = "Issues"
	add_child(_issues)
	show_list({})


func _set_up(tree: Tree, titles: PackedStringArray, widths: Array[int]) -> void:
	tree.columns = titles.size()
	tree.hide_root = true
	tree.column_titles_visible = true
	tree.custom_minimum_size.y = TREE_H
	tree.size_flags_vertical = Control.SIZE_EXPAND_FILL
	tree.select_mode = Tree.SELECT_ROW
	for column in titles.size():
		tree.set_column_title(column, titles[column])
		tree.set_column_title_tooltip_text(column, titles[column])
		tree.set_column_title_alignment(column, HORIZONTAL_ALIGNMENT_LEFT)
		tree.set_column_clip_content(column, true)
		tree.set_column_custom_minimum_width(column, widths[column])
		tree.set_column_expand(column, column == titles.size() - 1)
	tree.item_selected.connect(_on_selected.bind(tree))


static func link_titles() -> PackedStringArray:
	return PackedStringArray([TranslationServer.translate("Name"), TranslationServer.translate("Kind"), TranslationServer.translate("Invert from [m]"),
		TranslationServer.translate("Invert to [m]"), TranslationServer.translate("Length [m]"), TranslationServer.translate("Fall [‰]"),
		TranslationServer.translate("Part")])


static func node_titles() -> PackedStringArray:
	return PackedStringArray([TranslationServer.translate("Name"), TranslationServer.translate("Kind"), TranslationServer.translate("Top [m]"),
		TranslationServer.translate("Invert [m]"), TranslationServer.translate("Depth [m]"), TranslationServer.translate("Part")])


static func _number(value: Variant, decimals: int) -> String:
	return DrainageText.NONE if value == null else Fmt.number(float(value), decimals)


static func link_cells(row: Dictionary, parts: Array) -> PackedStringArray:
	var link: Dictionary = row["link"]
	return PackedStringArray([String(link["name"]), DrainageText.kind_name(String(link["kind"])), _number(row.get("invert_from"), 3),
		_number(row.get("invert_to"), 3), _number(row.get("length_m"), 1), _number(row.get("gradient"), 1), _part(link, parts)])


static func node_cells(row: Dictionary, parts: Array) -> PackedStringArray:
	var node: Dictionary = row["node"]
	return PackedStringArray([String(node["name"]), DrainageText.kind_name(String(node["kind"])), _number(row.get("top"), 3),
		_number(row.get("invert"), 3), _number(row.get("depth"), 2), _part(node, parts)])


static func _part(spec: Dictionary, parts: Array) -> String:
	var sha := String(spec.get("part", ""))
	return DrainageText.NONE if sha.is_empty() else DrainageText.part_name(DrainageText.part_of(parts, sha))


## Shows a `drainage.list` result.
func show_list(listed: Dictionary) -> void:
	_selecting = true
	_listed = listed
	_items.clear()
	var parts: Array = listed.get("parts", [])
	var links: Array = listed.get("links", [])
	var nodes: Array = listed.get("nodes", [])
	_fill(_links, links, func(row: Dictionary) -> PackedStringArray: return link_cells(row, parts), 2, 5)
	_fill(_nodes, nodes, func(row: Dictionary) -> PackedStringArray: return node_cells(row, parts), 2, 4)
	var any := not nodes.is_empty()
	_empty.visible = not any
	for part: Control in [_links, _links_title, _nodes, _nodes_title, _copy]:
		part.visible = any
	_show_issues(listed)
	_selecting = false


## The columns from `first` to `last` hold numbers and stand to the right.
func _fill(tree: Tree, rows: Array, cells_of: Callable, first: int, last: int) -> void:
	tree.clear()
	var root := tree.create_item()
	for row: Dictionary in rows:
		var item := tree.create_item(root)
		var cells: PackedStringArray = cells_of.call(row)
		for column in cells.size():
			item.set_text(column, cells[column])
			item.set_tooltip_text(column, cells[column])
			if column >= first and column <= last:
				item.set_text_alignment(column, HORIZONTAL_ALIGNMENT_RIGHT)
		var reason := DrainageText.reason_text(String(row.get("reason", "")))
		if not reason.is_empty():
			item.set_tooltip_text(first, reason)
		item.set_metadata(0, String(row["id"]))
		_items[String(row["id"])] = item


func _show_issues(listed: Dictionary) -> void:
	for child in _issues.get_children():
		_issues.remove_child(child)
		child.free()
	var issues: Array = listed.get("issues", [])
	for issue: Dictionary in issues:
		var button := Button.new()
		button.text = Messages.ref_text(issue["message"] as Dictionary)
		button.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
		button.alignment = HORIZONTAL_ALIGNMENT_LEFT
		button.flat = true
		var target := String(issue.get("link_id", ""))
		if target.is_empty():
			target = String(issue.get("node_id", ""))
		button.pressed.connect(func() -> void: chosen.emit(target))
		_issues.add_child(button)
	if (listed.get("nodes", []) as Array).is_empty():
		return
	if not (listed.get("not_checked", []) as Array).is_empty():
		_issues.add_child(CableForm.note(tr("The cover over the pipes was not checked: no ground is known.")))
	elif issues.is_empty():
		_issues.add_child(CableForm.note(tr("The checks found nothing.")))


## Both lists with tabs between the cells, a head over each.
func table_text() -> String:
	var parts: Array = _listed.get("parts", [])
	var lines := PackedStringArray(["\t".join(link_titles())])
	for row: Dictionary in _listed.get("links", []):
		lines.append("\t".join(link_cells(row, parts)))
	lines.append("")
	lines.append("\t".join(node_titles()))
	for row: Dictionary in _listed.get("nodes", []):
		lines.append("\t".join(node_cells(row, parts)))
	return "\n".join(lines)


## Test seam: takes the text **Copy as a table** would put on the clipboard.
func set_copy_seam(seam: Callable) -> void:
	_copy_seam = seam


func copy_table() -> void:
	if _copy_seam.is_valid():
		_copy_seam.call(table_text())
	else:
		DisplayServer.clipboard_set(table_text())
	EventBus.status_message.emit(tr("The drainage was copied as a table."))


## Marks the row of `id` without emitting.
func select(id: String) -> void:
	_selecting = true
	_links.deselect_all()
	_nodes.deselect_all()
	if _items.has(id):
		var item := _items[id] as TreeItem
		item.select(0)
		item.get_tree().scroll_to_item(item)
	_selecting = false


func _on_selected(tree: Tree) -> void:
	if not _selecting and tree.get_selected() != null:
		chosen.emit(String(tree.get_selected().get_metadata(0)))


func item_of(id: String) -> TreeItem:
	return _items.get(id)


func issue_texts() -> PackedStringArray:
	var texts := PackedStringArray()
	for child in _issues.get_children():
		texts.append(String(child.get(&"text")))
	return texts
