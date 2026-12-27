class_name LibraryPanel
extends VBoxContainer
## The library browser (T-193, contract: the library panel): a search field, the kind, mode and group filters, Favourites only, and the
## entries as rows. A row shows the entry's thumbnail and title (T-289), on two lines at most, its licence under the title (T-286), and a
## star that marks it as a favourite; favourites come first. Choosing a row picks the item the placement tools place; a double click starts the Place tool with it. The panel is
## the body of a dock panel in the Engineering preset and of a pop-over in the Sandbox one; [LibraryEditor] moves it.
##
## New assembly… and Edit assembly… (T-194) open the assembly editor: the second, and a right click on an assembly's row, edit the
## chosen assembly's text. Import pack… (T-261) opens [PackImportDialog].

## A row was chosen: the item the tools place.
signal entry_chosen(sha256: String)
## A row was double-clicked: place it.
signal entry_activated(sha256: String)
## New assembly… was pressed.
signal new_assembly_requested()
## Edit assembly… was chosen for the assembly `sha256`.
signal edit_assembly_requested(sha256: String)
## Import pack… was pressed (T-261).
signal import_pack_requested()

const STAR_BUTTON := 1
const MENU_EDIT_ASSEMBLY := 1
const THUMB_PX := 40
## The width of a row beside its text: the thumbnail and the gaps around it.
const ROW_SPARE_PX := 24.0

var _catalogue: LibraryCatalogue
var _thumbnails: LibraryThumbnails
var _search := LineEdit.new()
var _kind := OptionButton.new()
var _mode := OptionButton.new()
var _group := OptionButton.new()
var _favourites := CheckBox.new()
var _tree := Tree.new()
var _empty := Label.new()
var _new_assembly := Button.new()
var _edit_assembly := Button.new()
var _import_pack := Button.new()
var _row_menu := PopupMenu.new()
var _menu_sha := ""
var _rows: Array[String] = []
var _chosen := ""


func _init() -> void:
	name = "LibraryPanel"
	size_flags_vertical = Control.SIZE_EXPAND_FILL
	_search.name = "Search"
	_search.placeholder_text = tr("Search the library")
	_search.clear_button_enabled = true
	_search.text_changed.connect(_on_search_changed)
	add_child(_search)
	var filters := HBoxContainer.new()
	filters.name = "Filters"
	_kind.name = "Kind"
	_kind.tooltip_text = tr("Show one kind of item")
	_kind.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_kind.fit_to_longest_item = false
	_kind.clip_text = true
	_kind.item_selected.connect(_on_kind_selected)
	_mode.name = "Mode"
	_mode.tooltip_text = tr("Show the items of one mode")
	_mode.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_mode.fit_to_longest_item = false
	_mode.clip_text = true
	_mode.item_selected.connect(_on_mode_selected)
	filters.add_child(_kind)
	filters.add_child(_mode)
	add_child(filters)
	var groups := HBoxContainer.new()
	groups.name = "Groups"
	_group.name = "Group"
	_group.tooltip_text = tr("Show one group of items: track, platform, signals, signs, street or vegetation")
	_group.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_group.fit_to_longest_item = false
	_group.clip_text = true
	_group.item_selected.connect(func(index: int) -> void: _catalogue.set_group(String(_group.get_item_metadata(index))))
	groups.add_child(_group)
	_favourites.name = "FavouritesOnly"
	_favourites.text = tr("Favourites")
	_favourites.tooltip_text = tr("Show only the favourites")
	_favourites.toggled.connect(_on_favourites_toggled)
	groups.add_child(_favourites)
	add_child(groups)
	_tree.name = "Entries"
	_tree.columns = 2
	_tree.hide_root = true
	_tree.select_mode = Tree.SELECT_ROW
	_tree.size_flags_vertical = Control.SIZE_EXPAND_FILL
	_tree.custom_minimum_size = Vector2(0.0, 160.0)
	_tree.set_column_expand(0, true)
	_tree.set_column_expand(1, false)
	_tree.set_column_custom_minimum_width(1, 32)
	_tree.item_selected.connect(_on_item_selected)
	_tree.item_activated.connect(_on_item_activated)
	_tree.button_clicked.connect(_on_button_clicked)
	add_child(_tree)
	_empty.name = "Empty"
	_empty.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_empty.visible = false
	add_child(_empty)
	var assemblies := HBoxContainer.new()
	assemblies.name = "Assemblies"
	_new_assembly.name = "NewAssembly"
	_new_assembly.text = tr("New assembly…")
	_new_assembly.tooltip_text = tr("Build an assembly from the library's items in the assembly editor.")
	_new_assembly.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_new_assembly.clip_text = true
	_new_assembly.pressed.connect(func() -> void: new_assembly_requested.emit())
	assemblies.add_child(_new_assembly)
	_edit_assembly.name = "EditAssembly"
	_edit_assembly.text = tr("Edit assembly…")
	_edit_assembly.tooltip_text = tr("Open the chosen assembly in the assembly editor. Saving it adds the edited assembly to the project.")
	_edit_assembly.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_edit_assembly.clip_text = true
	_edit_assembly.disabled = true
	_edit_assembly.pressed.connect(func() -> void: edit_assembly_requested.emit(_chosen))
	assemblies.add_child(_edit_assembly)
	add_child(assemblies)
	_import_pack.name = "ImportPack"
	_import_pack.text = tr("Import pack…")
	_import_pack.tooltip_text = tr("Import a catalogue pack, a folder or a ZIP of sections, items, assemblies, layout rules, rule packs and materials, into the project.")
	_import_pack.clip_text = true
	_import_pack.pressed.connect(func() -> void: import_pack_requested.emit())
	add_child(_import_pack)
	_row_menu.name = "RowMenu"
	_row_menu.add_item(tr("Edit assembly…"), MENU_EDIT_ASSEMBLY)
	_row_menu.id_pressed.connect(func(id: int) -> void:
		if id == MENU_EDIT_ASSEMBLY:
			edit_assembly_requested.emit(_menu_sha))
	add_child(_row_menu)
	_tree.resized.connect(_fit_titles)
	_tree.allow_rmb_select = true
	_tree.item_mouse_selected.connect(_on_item_mouse_selected)


func bind(catalogue: LibraryCatalogue, thumbnails: LibraryThumbnails = null) -> void:
	if _catalogue != null and _catalogue.changed.is_connected(rebuild):
		_catalogue.changed.disconnect(rebuild)
	_catalogue = catalogue
	_thumbnails = thumbnails
	_catalogue.changed.connect(rebuild)
	rebuild()


func catalogue() -> LibraryCatalogue:
	return _catalogue


func search_field() -> LineEdit:
	return _search


func kind_option() -> OptionButton:
	return _kind


func mode_option() -> OptionButton:
	return _mode


func group_option() -> OptionButton:
	return _group


func favourites_check() -> CheckBox:
	return _favourites


func tree() -> Tree:
	return _tree


## The SHA-256 of each row, top to bottom.
func rows() -> Array[String]:
	return _rows.duplicate()


## The row of `sha256`, or null.
func row(sha256: String) -> TreeItem:
	var root := _tree.get_root()
	if root == null:
		return null
	for item in root.get_children():
		if String(item.get_metadata(0)) == sha256:
			return item
	return null


func chosen() -> String:
	return _chosen


## Chooses the row of `sha256` as a click would.
func choose(sha256: String) -> void:
	var item := row(sha256)
	if item != null:
		item.select(0)
		_tree.scroll_to_item(item)
	_chosen = sha256
	_edit_assembly.disabled = not is_editable_assembly(sha256)
	entry_chosen.emit(sha256)


func new_assembly_button() -> Button:
	return _new_assembly


func edit_assembly_button() -> Button:
	return _edit_assembly


func import_pack_button() -> Button:
	return _import_pack


func row_menu() -> PopupMenu:
	return _row_menu


## Whether the entry `sha256` is an assembly whose text the editor can open.
func is_editable_assembly(sha256: String) -> bool:
	if _catalogue == null:
		return false
	var entry := _catalogue.entry(sha256)
	return String(entry.get("definition", "")) == "assembly" and not String(entry.get("text", "")).is_empty()


## Marks or unmarks the row's entry as a favourite, as its star does.
func toggle_favourite(sha256: String) -> void:
	_catalogue.set_favourite(sha256, not _catalogue.is_favourite(sha256))


## Rebuilds the filters' lists and the rows from the catalogue.
func rebuild() -> void:
	if _catalogue == null:
		return
	_fill_option(_kind, tr("All kinds"), _catalogue.kinds(), _catalogue.kind(), Callable(self, "_kind_title"))
	_fill_option(_mode, tr("All modes"), _catalogue.modes(), _catalogue.mode(), Callable(self, "_mode_title"))
	_fill_option(_group, tr("All groups"), _catalogue.groups(), _catalogue.group(), Callable(self, "_group_title"))
	_favourites.set_pressed_no_signal(_catalogue.favourites_only())
	if _search.text != _catalogue.search():
		_search.text = _catalogue.search()
	_tree.clear()
	_rows.clear()
	var root := _tree.create_item()
	for entry: Dictionary in _catalogue.filtered():
		var sha := String(entry.get("sha256", ""))
		var item := _tree.create_item(root)
		item.set_metadata(0, sha)
		# T-286: the licence stands under the title, so titles that start alike still differ in the narrow dock. Both are in the theme's
		# text colour: the placeholder grey was too faint on the light surface (T-199 item 4, at least 4.5 to 1).
		item.set_text(0, _row_text(entry))
		item.set_custom_color(0, get_theme_color(&"font_color", &"Tree"))
		item.set_tooltip_text(0, _tooltip(entry))
		item.set_tooltip_text(1, _tooltip(entry))
		var favourite := _catalogue.is_favourite(sha)
		item.add_button(1, _star_icon(favourite), STAR_BUTTON, false,
			tr("Remove from the favourites") if favourite else tr("Add to the favourites"))
		item.set_icon_max_width(0, THUMB_PX)
		if _thumbnails != null:
			var texture := _thumbnails.cached(entry)
			if texture != null:
				item.set_icon(0, texture)
			else:
				_load_thumbnail(sha, entry)
		if sha == _chosen:
			item.select(0)
		_rows.append(sha)
	_empty.visible = _rows.is_empty()
	_empty.text = tr("No item matches the search and the filters.") if not _catalogue.entries().is_empty() else tr("The library is empty.")
	_edit_assembly.disabled = not is_editable_assembly(_chosen)


## The WCAG contrast ratio of two colours, from 1 to 21 (T-199 item 4).
static func contrast_ratio(a: Color, b: Color) -> float:
	var light := maxf(_luminance(a), _luminance(b))
	var dark := minf(_luminance(a), _luminance(b))
	return (light + 0.05) / (dark + 0.05)


static func _luminance(colour: Color) -> float:
	var linear := PackedFloat32Array()
	for channel: float in [colour.r, colour.g, colour.b]:
		linear.append(channel / 12.92 if channel <= 0.03928 else pow((channel + 0.055) / 1.055, 2.4))
	return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]


## The licence text a row shows for `sha256`.
func licence_text(sha256: String) -> String:
	var item := row(sha256)
	return item.get_text(0).get_slice("\n", item.get_text(0).get_slice_count("\n") - 1) if item != null else ""


## A row's text: the title on at most two lines, then the licence.
func _row_text(entry: Dictionary) -> String:
	var title := ItemTitle.of_entry(entry)
	var width := _tree.get_column_width(0) - THUMB_PX - ROW_SPARE_PX
	if width > THUMB_PX:
		title = ItemTitle.two_lines(title, _tree.get_theme_font(&"font"), _tree.get_theme_font_size(&"font_size"), width)
	return title + "\n" + String(entry.get("licence", ""))


## Breaks the titles again for the tree's new width.
func _fit_titles() -> void:
	if _catalogue == null or _tree.get_root() == null:
		return
	for item in _tree.get_root().get_children():
		var text := _row_text(_catalogue.entry(String(item.get_metadata(0))))
		if item.get_text(0) != text:
			item.set_text(0, text)


func _notification(what: int) -> void:
	if what == NOTIFICATION_TRANSLATION_CHANGED and _catalogue != null:
		rebuild()


func is_star_on(sha256: String) -> bool:
	var item := row(sha256)
	return item != null and item.get_button_tooltip_text(1, 0) == tr("Remove from the favourites")


func _tooltip(entry: Dictionary) -> String:
	var lines := PackedStringArray([ItemTitle.of_entry(entry), tr("Name: %s") % String(entry.get("name", ""))])
	if not String(entry.get("description", "")).is_empty():
		lines.append(String(entry.get("description", "")))
	lines.append(tr("Kind: %s") % _kind_title(String(entry.get("kind", ""))))
	if not String(entry.get("group", "")).is_empty():
		lines.append(tr("Group: %s") % _group_title(String(entry.get("group", ""))))
	lines.append(ItemTitle.pack_text(entry))
	lines.append(tr("Licence: %s") % String(entry.get("licence", "")))
	if not String(entry.get("attribution", "")).is_empty():
		lines.append(tr("Attribution: %s") % String(entry.get("attribution", "")))
	return "\n".join(lines)


func _load_thumbnail(sha: String, entry: Dictionary) -> void:
	var texture := await _thumbnails.thumbnail(entry)
	if texture == null or not is_instance_valid(self):
		return
	var item := row(sha)
	if item != null:
		item.set_icon(0, texture)


func _star_icon(on: bool) -> Texture2D:
	var image := Image.create(16, 16, false, Image.FORMAT_RGBA8)
	image.fill(Color(0, 0, 0, 0))
	var colour := Color(1.0, 0.8, 0.25) if on else Color(0.6, 0.62, 0.66)
	# A five-pointed star drawn into the image, filled when on.
	var points := PackedVector2Array()
	for corner in 10:
		var radius := 7.5 if corner % 2 == 0 else 3.2
		var angle := -PI / 2.0 + corner * PI / 5.0
		points.append(Vector2(8.0, 8.3) + Vector2(cos(angle), sin(angle)) * radius)
	for y in 16:
		for x in 16:
			var at := Vector2(x + 0.5, y + 0.5)
			var inside := Geometry2D.is_point_in_polygon(at, points)
			var edge := false
			if not inside:
				continue
			if not on:
				for offset: Vector2 in [Vector2(1.2, 0), Vector2(-1.2, 0), Vector2(0, 1.2), Vector2(0, -1.2)]:
					if not Geometry2D.is_point_in_polygon(at + offset, points):
						edge = true
				if not edge:
					continue
			image.set_pixel(x, y, colour)
	return ImageTexture.create_from_image(image)


func _fill_option(option: OptionButton, all_text: String, values: PackedStringArray, current: String, title: Callable) -> void:
	option.clear()
	option.add_item(all_text)
	option.set_item_metadata(0, "")
	for value in values:
		option.add_item(String(title.call(value)))
		option.set_item_metadata(option.item_count - 1, value)
	var at := values.find(current)
	option.select(at + 1 if at >= 0 else 0)


func _kind_title(kind: String) -> String:
	var titles := LayersPanel.object_kind_titles()
	return String(titles.get(kind, kind.capitalize()))


func _group_title(group: String) -> String:
	match group:
		"track":
			return tr("Track")
		"platform":
			return tr("Platform")
		"signals":
			return tr("Signals")
		"signs":
			return tr("Signs")
		"street":
			return tr("Street")
		"vegetation":
			return tr("Vegetation")
	return group.capitalize()


func _mode_title(mode: String) -> String:
	match mode:
		"heavy_rail":
			return tr("Heavy rail")
		"light_rail_tram":
			return tr("Tram")
		"trolleybus":
			return tr("Trolleybus")
		"road_service":
			return tr("Service road")
	return mode.capitalize()


func _on_search_changed(text: String) -> void:
	_catalogue.set_search(text)


func _on_kind_selected(index: int) -> void:
	_catalogue.set_kind(String(_kind.get_item_metadata(index)))


func _on_mode_selected(index: int) -> void:
	_catalogue.set_mode(String(_mode.get_item_metadata(index)))


func _on_favourites_toggled(on: bool) -> void:
	_catalogue.set_favourites_only(on)


func _on_item_selected() -> void:
	var item := _tree.get_selected()
	if item == null:
		return
	_chosen = String(item.get_metadata(0))
	_edit_assembly.disabled = not is_editable_assembly(_chosen)
	entry_chosen.emit(_chosen)


func _on_item_activated() -> void:
	var item := _tree.get_selected()
	if item != null:
		entry_activated.emit(String(item.get_metadata(0)))


func _on_button_clicked(item: TreeItem, _column: int, id: int, _mouse_button: int) -> void:
	if id == STAR_BUTTON:
		toggle_favourite(String(item.get_metadata(0)))


## A right click on an assembly's row offers Edit assembly….
func _on_item_mouse_selected(at: Vector2, mouse_button: int) -> void:
	var item := _tree.get_selected()
	if mouse_button != MOUSE_BUTTON_RIGHT or item == null:
		return
	var sha := String(item.get_metadata(0))
	if not is_editable_assembly(sha):
		return
	_menu_sha = sha
	_row_menu.position = Vector2i(_tree.get_screen_position() + at)
	_row_menu.reset_size()
	_row_menu.popup()
