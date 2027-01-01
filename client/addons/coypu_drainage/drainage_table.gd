class_name DrainageTable
extends VBoxContainer
## The table of the drainage (T-330, contract 8): the links with their inverts, length, fall and part, the nodes with their top, invert and
## depth, and under them what the checks find. The rows stand under a heading of their kind and part, so a narrow dock shows every column
## whole; the unit of the levels and the lengths stands over each list. The lists show all their rows, so only the panel scrolls. A row's choice selects its element, so the Inspector and the 3D view show it. **Copy as a table** puts both lists on the
## clipboard, with the kind and the part in each row. Every value is the backend's; one it does not know shows as a dash.

signal chosen(id: String)

## The least widths, which a head that takes more widens: together they fit the 278 px that the dock has in a window 1280 wide while a run
## is on the timeline.
const LINK_W: Array[int] = [48, 62, 62, 51, 53]
const NODE_W: Array[int] = [48, 68, 64, 60]

var _links := Tree.new()
var _nodes := Tree.new()
var _links_title := Label.new()
var _nodes_title := Label.new()
var _issues := VBoxContainer.new()
var _empty := StateNote.new()
var _copy := Button.new()
var _copy_seam := Callable()
var _items := {}
var _listed := {}
var _selecting := false
var _marked := ""
var _unseen := false  # the marked row has still to be brought into view


func _init() -> void:
	name = "DrainageTable"
	add_theme_constant_override(&"separation", 6)
	_empty.text = tr("No drainage yet. Draw it with Draw…, or take the ditches of a corridor with From the sections, on the Model tab.")
	add_child(_empty)
	_links_title.text = tr("Pipes, drains and ditches [m]")
	_nodes_title.text = tr("Manholes and other points [m]")
	for part: Array in [[_links_title, _links, link_titles(), LINK_W, "Links", link_heads()], [_nodes_title, _nodes, node_titles(), NODE_W, "Nodes", node_heads()]]:
		var tree := part[1] as Tree
		tree.name = part[4]
		_set_up(tree, part[5], part[2], part[3])
		add_child(part[0] as Label)
		add_child(tree)
	_copy.text = tr("Copy as a table")
	_copy.size_flags_horizontal = Control.SIZE_SHRINK_BEGIN
	_copy.pressed.connect(copy_table)
	add_child(_copy)
	_issues.name = "Issues"
	add_child(_issues)
	show_list({})


## `heads` stand over the columns; `titles` say the same in full in their tooltips and in the copied table.
func _set_up(tree: Tree, heads: PackedStringArray, titles: PackedStringArray, widths: Array[int]) -> void:
	tree.columns = heads.size()
	tree.hide_root = true
	tree.hide_folding = true
	tree.column_titles_visible = true
	tree.scroll_vertical_enabled = false
	tree.select_mode = Tree.SELECT_ROW
	tree.add_theme_constant_override(&"item_margin", 0)
	for column in heads.size():
		tree.set_column_title(column, heads[column])
		tree.set_column_title_tooltip_text(column, titles[column])
		tree.set_column_title_alignment(column, HORIZONTAL_ALIGNMENT_LEFT)
		tree.set_column_clip_content(column, true)
		tree.set_column_custom_minimum_width(column, widths[column])
		tree.set_column_expand(column, column == 0)
	tree.item_selected.connect(_on_selected.bind(tree))


static func link_titles() -> PackedStringArray:
	return PackedStringArray([TranslationServer.translate("Name"), TranslationServer.translate("Invert from [m]"),
		TranslationServer.translate("Invert to [m]"), TranslationServer.translate("Fall [‰]"), TranslationServer.translate("Length [m]"),
		TranslationServer.translate("Kind"), TranslationServer.translate("Part")])


## The heads of the links' columns, short enough for a narrow dock; the kind and the part stand in the headings of the rows.
static func link_heads() -> PackedStringArray:
	return PackedStringArray([TranslationServer.translate("Name"), TranslationServer.translate("From", "the level of the upper end"),
		TranslationServer.translate("To", "the level of the lower end"), "‰", TranslationServer.translate("Length")])


static func node_titles() -> PackedStringArray:
	return PackedStringArray([TranslationServer.translate("Name"), TranslationServer.translate("Invert [m]"), TranslationServer.translate("Top [m]"),
		TranslationServer.translate("Depth [m]"), TranslationServer.translate("Kind"), TranslationServer.translate("Part")])


static func _number(value: Variant, decimals: int) -> String:
	return DrainageText.NONE if value == null else Fmt.number(float(value), decimals)


static func node_heads() -> PackedStringArray:
	return PackedStringArray([TranslationServer.translate("Name"), TranslationServer.translate("Invert"), TranslationServer.translate("Top"),
		TranslationServer.translate("Depth")])


static func link_cells(row: Dictionary, parts: Array) -> PackedStringArray:
	var link: Dictionary = row["link"]
	return PackedStringArray([String(link["name"]), _number(row.get("invert_from"), 3), _number(row.get("invert_to"), 3),
		_number(row.get("gradient"), 1), _number(row.get("length_m"), 1), DrainageText.kind_name(String(link["kind"])), _part(link, parts)])


static func node_cells(row: Dictionary, parts: Array) -> PackedStringArray:
	var node: Dictionary = row["node"]
	return PackedStringArray([String(node["name"]), _number(row.get("invert"), 3), _number(row.get("top"), 3), _number(row.get("depth"), 2),
		DrainageText.kind_name(String(node["kind"])), _part(node, parts)])


static func _part(spec: Dictionary, parts: Array) -> String:
	var sha := String(spec.get("part", ""))
	return DrainageText.NONE if sha.is_empty() else DrainageText.part_name(DrainageText.part_of(parts, sha))


## Shows a `drainage.list` result.
func show_list(listed: Dictionary) -> void:
	_selecting = true
	_listed = listed
	_items.clear()
	var parts: Array = listed.get("parts", [])
	var links := by_name(listed.get("links", []), "link")
	var nodes := by_name(listed.get("nodes", []), "node")
	_fill(_links, links, func(row: Dictionary) -> PackedStringArray: return link_cells(row, parts))
	_fill(_nodes, nodes, func(row: Dictionary) -> PackedStringArray: return node_cells(row, parts))
	var any := not nodes.is_empty()
	_empty.visible = not any
	for part: Control in [_links, _links_title, _nodes, _nodes_title, _copy]:
		part.visible = any
	_show_issues(listed)
	_selecting = false


## The rows in the order of their names, P2 before P10.
static func by_name(rows: Array, kind: String) -> Array:
	var sorted := rows.duplicate()
	sorted.sort_custom(func(a: Dictionary, b: Dictionary) -> bool:
		return String((a[kind] as Dictionary)["name"]).naturalnocasecmp_to(String((b[kind] as Dictionary)["name"])) < 0)
	return sorted


## The rows under a heading for each kind and part, in the order of their first names. A row's last two cells are its kind and its part;
## those after the name hold numbers and stand to the right. A row that stays where it is keeps its item, so a change of one link does not lay
## out the texts of all the others again.
func _fill(tree: Tree, rows: Array, cells_of: Callable) -> void:
	tree.deselect_all()
	var root := tree.get_root()
	if root == null:
		root = tree.create_item()
	var headings := PackedStringArray()
	var under := {}
	for row: Dictionary in rows:
		var cells: PackedStringArray = cells_of.call(row)
		var heading := heading_of(cells)
		if not under.has(heading):
			headings.append(heading)
			under[heading] = {}
		under[heading][String(row["id"])] = [row, cells]
	var heads := _match(tree, root, headings)
	for index in headings.size():
		var shown: Dictionary = under[headings[index]]
		if heads[index].get_text(0) != headings[index]:
			_dress_heading(tree, heads[index], headings[index])
		var items := _match(tree, heads[index], PackedStringArray(shown.keys()))
		for place in items.size():
			var item := items[place]
			var id := String(item.get_metadata(0))
			_show_row(tree, item, shown[id][0], shown[id][1])
			_items[id] = item


## The items under `parent` for `keys`, in their order: an item whose key stands in the right order is kept, the others are freed and made anew.
## An item's key is its metadata.
static func _match(tree: Tree, parent: TreeItem, keys: PackedStringArray) -> Array[TreeItem]:
	var place_of := {}
	for place in keys.size():
		place_of[keys[place]] = place
	var kept := {}
	var last := -1
	for item: TreeItem in parent.get_children():
		var place: int = place_of.get(String(item.get_metadata(0)), -1)
		if place > last:
			kept[place] = item
			last = place
		else:
			item.free()
	var items: Array[TreeItem] = []
	for place in keys.size():
		var item: TreeItem = kept.get(place)
		if item == null:
			item = tree.create_item(parent, place)
			item.set_metadata(0, keys[place])
		items.append(item)
	return items


static func _show_row(tree: Tree, item: TreeItem, row: Dictionary, cells: PackedStringArray) -> void:
	for column in tree.columns:
		if item.get_text(column) != cells[column]:
			item.set_text(column, cells[column])
		item.set_tooltip_text(column, cells[column])
		if column >= 1:
			item.set_text_alignment(column, HORIZONTAL_ALIGNMENT_RIGHT)
	var reason := DrainageText.reason_text(String(row.get("reason", "")))
	if not reason.is_empty():
		item.set_tooltip_text(1, reason)


## "Pipe, Pipe 300", or the kind alone for what has no part.
static func heading_of(cells: PackedStringArray) -> String:
	var kind := cells[-2]
	return kind if cells[-1] == DrainageText.NONE else "%s, %s" % [kind, cells[-1]]


func _dress_heading(tree: Tree, item: TreeItem, text: String) -> void:
	item.set_text(0, text)
	item.set_tooltip_text(0, text)
	item.set_expand_right(0, true)
	item.set_custom_color(0, get_theme_color(&"font_color", &"Label"))
	for column in tree.columns:
		item.set_selectable(column, false)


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
	for row: Dictionary in by_name(_listed.get("links", []), "link"):
		lines.append("\t".join(link_cells(row, parts)))
	lines.append("")
	lines.append("\t".join(node_titles()))
	for row: Dictionary in by_name(_listed.get("nodes", []), "node"):
		lines.append("\t".join(node_cells(row, parts)))
	return "\n".join(lines)


## Test seam: takes the text **Copy as a table** would put on the clipboard.
func set_copy_seam(seam: Callable) -> void:
	_copy_seam = seam


func copy_table() -> void:
	if _copy_seam.is_valid():
		_copy_seam.call(table_text())
	else:
		DisplayServer.clipboard_set(table_text().replace(Fmt.MINUS, "-"))
	EventBus.status_message.emit(tr("The drainage was copied as a table."))


## Marks the row of `id` without emitting.
func select(id: String) -> void:
	_selecting = true
	_links.deselect_all()
	_nodes.deselect_all()
	if _items.has(id):
		var item := _items[id] as TreeItem
		item.select(0)
	if id != _marked:
		_marked = id
		_unseen = true
	_reveal_soon()
	_selecting = false


func _notification(what: int) -> void:
	if what == NOTIFICATION_VISIBILITY_CHANGED:
		_reveal_soon()
	elif what == NOTIFICATION_THEME_CHANGED:
		for tree: Tree in [_links, _nodes]:
			if tree != null and tree.get_root() != null:
				for heading: TreeItem in tree.get_root().get_children():
					heading.set_custom_color(0, get_theme_color(&"font_color", &"Label"))


## The rows have their places in the next frame.
func _reveal_soon() -> void:
	if _unseen and is_visible_in_tree() and not get_tree().process_frame.is_connected(_reveal):
		get_tree().process_frame.connect(_reveal, CONNECT_ONE_SHOT)


## Scrolls the panel the table stands in until the row chosen now is in sight. A table that left the tree meanwhile stays as it is.
func _reveal() -> void:
	if not is_inside_tree() or not is_visible_in_tree() or not _items.has(_marked):
		return
	var item := _items[_marked] as TreeItem
	var scroll: Node = get_parent()
	while scroll != null and not scroll is ScrollContainer:
		scroll = scroll.get_parent()
	if scroll == null:
		return
	_unseen = false
	var panel := scroll as ScrollContainer
	var tree := item.get_tree()
	var row := tree.get_item_area_rect(item)
	var top := tree.global_position.y + row.position.y - panel.global_position.y
	if top < 0.0:
		panel.scroll_vertical += int(floorf(top))
	elif top + row.size.y > panel.size.y:
		panel.scroll_vertical += int(ceilf(top + row.size.y - panel.size.y))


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
