class_name MaterialsPage
extends VBoxContainer
## The Library's Materials page (T-278, contract item 4): the project's materials as tiles, each a lit sphere with its name; above them
## what can be done with the chosen one, below them what it is and what it is used for. "Use for" lists the material names of the project, with a mark at those the chosen
## material stands in for; choosing a name puts it there, choosing a marked one takes it away. "Import texture…" and "Edit…" open the
## [MaterialDialog]. Every change is one command, so Ctrl+Z undoes it.
##
## [TexturedMaterials] holds the list; the page rebuilds when it was read again.

signal import_requested()
signal edit_requested(sha256: String)

const COLUMNS := 3
const TILE_PX := 76
## The side of a tile's picture, and the height of its name, two lines.
const PICTURE_PX := 60
const NAME_PX := 40
const REFUSAL_COLOUR := Color(1.0, 0.45, 0.42)

var _send := Callable()
var _materials: TexturedMaterials
var _tiles: MaterialTiles
var _names: Array = []
var _chosen := ""
var _grid := GridContainer.new()
var _empty := Label.new()
var _about := Label.new()
var _credit := Label.new()
var _use := MenuButton.new()
var _edit := Button.new()
var _remove := Button.new()
var _memory := Label.new()
var _message := Label.new()
var _details := VBoxContainer.new()
var _actions := HBoxContainer.new()
var _group := ButtonGroup.new()


func _init() -> void:
	name = "MaterialsPage"
	size_flags_vertical = Control.SIZE_EXPAND_FILL
	var import_button := Button.new()
	import_button.name = "ImportTexture"
	import_button.text = tr("Import texture…")
	import_button.tooltip_text = tr("Make a material from a PNG or JPEG image, or from a folder with a colour, a normal and a roughness image.")
	import_button.clip_text = true
	import_button.pressed.connect(func() -> void: import_requested.emit())
	add_child(import_button)
	_empty.name = "Empty"
	_empty.text = tr("The project has no materials yet. Import a texture here, or the example materials with Import pack… on the Items page.")
	_empty.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	add_child(_empty)
	_actions.name = "Actions"
	_use.name = "UseFor"
	_use.text = tr("Use for ▾")
	_use.flat = false
	_use.tooltip_text = tr("Draw what the project makes of a material with this one instead.")
	_use.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_use.get_popup().hide_on_checkable_item_selection = false
	_use.get_popup().index_pressed.connect(_on_use_pressed)
	_actions.add_child(_use)
	_edit.name = "Edit"
	_edit.text = tr("Edit…")
	_edit.pressed.connect(func() -> void: edit_requested.emit(_chosen))
	_actions.add_child(_edit)
	_remove.name = "Remove"
	_remove.text = tr("Remove")
	_remove.tooltip_text = tr("Remove the material from the project. What used it looks as it did before.")
	_remove.pressed.connect(func() -> void: remove_chosen())
	_actions.add_child(_remove)
	add_child(_actions)
	_message.name = "Message"
	_message.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_message.add_theme_color_override(&"font_color", REFUSAL_COLOUR)
	add_child(_message)
	var scroll := ScrollContainer.new()
	scroll.name = "Scroll"
	scroll.size_flags_vertical = Control.SIZE_EXPAND_FILL
	scroll.custom_minimum_size = Vector2(0.0, 200.0)
	scroll.horizontal_scroll_mode = ScrollContainer.SCROLL_MODE_DISABLED
	_grid.name = "Tiles"
	_grid.columns = COLUMNS
	_grid.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	scroll.add_child(_grid)
	add_child(scroll)
	_details.name = "Details"
	add_child(_details)
	_about.name = "About"
	_about.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_details.add_child(_about)
	_credit.name = "Credit"
	_credit.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_credit.theme_type_variation = &"MutedLabel"
	_details.add_child(_credit)
	_memory.name = "Memory"
	_memory.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	add_child(_memory)
	_show_chosen()


## `send` is `(method, params) -> IpcEnvelope`.
func bind(send: Callable, materials: TexturedMaterials, tiles: MaterialTiles) -> void:
	_send = send
	_materials = materials
	_tiles = tiles
	_materials.changed.connect(rebuild)
	_tiles.ready_for.connect(_on_tile_ready)
	rebuild()


func set_request(send: Callable) -> void:
	_send = send


func chosen() -> String:
	return _chosen


func grid() -> GridContainer:
	return _grid


func use_menu() -> PopupMenu:
	return _use.get_popup()


func message_text() -> String:
	return _message.text


func memory_text() -> String:
	return _memory.text if _memory.visible else ""


func about_text() -> String:
	return _about.text


## The tile of the material `sha`, or null.
func tile(sha: String) -> Button:
	for child: Button in _grid.get_children():
		if String(child.get_meta(&"sha", "")) == sha and not child.is_queued_for_deletion():
			return child
	return null


## The picture on the tile of the material `sha`, or null.
func picture_of(sha: String) -> TextureRect:
	var button := tile(sha)
	return null if button == null else button.get_child(0).get_node("Picture") as TextureRect


## Builds the tiles again from the materials as they were last read.
func rebuild() -> void:
	var items := _materials.definitions()
	for child in _grid.get_children():
		_grid.remove_child(child)
		child.queue_free()
	for item: Dictionary in items:
		_grid.add_child(_make_tile(item))
	_empty.visible = items.is_empty()
	if _materials.definition(_chosen).is_empty():
		_chosen = String(items[0]["sha256"]) if not items.is_empty() else ""
	_show_chosen()
	if is_visible_in_tree():
		_tiles.want(items)


func _notification(what: int) -> void:
	if what == NOTIFICATION_VISIBILITY_CHANGED and _tiles != null and is_visible_in_tree():
		_tiles.want(_materials.definitions())


func choose(sha: String) -> void:
	_chosen = sha
	_message.text = ""
	_show_chosen()


func _make_tile(item: Dictionary) -> Button:
	var sha := String(item["sha256"])
	var button := Button.new()
	button.name = "Tile_%s" % sha.left(12)
	button.toggle_mode = true
	button.button_group = _group
	button.set_meta(&"sha", sha)
	button.tooltip_text = String(item["name"])
	button.custom_minimum_size = Vector2(TILE_PX, PICTURE_PX + NAME_PX + 12)
	button.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	# Not the button's own icon and text: the theme draws an icon in the colour of the text.
	var content := VBoxContainer.new()
	content.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT, Control.PRESET_MODE_MINSIZE, 4)
	content.mouse_filter = Control.MOUSE_FILTER_IGNORE
	button.add_child(content)
	var picture := TextureRect.new()
	picture.name = "Picture"
	picture.texture = _tiles.cached(sha)
	picture.expand_mode = TextureRect.EXPAND_IGNORE_SIZE
	picture.stretch_mode = TextureRect.STRETCH_KEEP_ASPECT_CENTERED
	picture.custom_minimum_size = Vector2(0.0, PICTURE_PX)
	picture.mouse_filter = Control.MOUSE_FILTER_IGNORE
	content.add_child(picture)
	var label := Label.new()
	label.name = "Name"
	label.text = String(item["name"])
	label.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	label.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	label.max_lines_visible = 2
	label.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
	label.add_theme_constant_override(&"line_spacing", 0)
	label.size_flags_vertical = Control.SIZE_EXPAND_FILL
	label.mouse_filter = Control.MOUSE_FILTER_IGNORE
	content.add_child(label)
	button.pressed.connect(choose.bind(sha))
	button.gui_input.connect(func(event: InputEvent) -> void:
		var click := event as InputEventMouseButton
		if click != null and click.double_click and click.button_index == MOUSE_BUTTON_LEFT:
			edit_requested.emit(sha))
	return button


func _on_tile_ready(sha: String, texture: Texture2D) -> void:
	var picture := picture_of(sha)
	if picture != null:
		picture.texture = texture


func _show_chosen() -> void:
	var item := _materials.definition(_chosen) if _materials != null else {}
	_details.visible = not item.is_empty()
	_actions.visible = not item.is_empty()
	_message.visible = not _message.text.is_empty()
	var scaled := _materials.store().scaled_down() if _materials != null else 0
	_memory.visible = scaled > 0
	if scaled > 0:
		_memory.text = TranslationServer.translate_plural(
				"%s image is drawn smaller than it is, so that all fit in %s MB of texture memory.",
				"%s images are drawn smaller than they are, so that all fit in %s MB of texture memory.", scaled) \
				% [Fmt.count(scaled), Fmt.count(_materials.store().budget / (1024 * 1024))]
	if item.is_empty():
		return
	var button := tile(_chosen)
	if button != null:
		button.set_pressed_no_signal(true)
	_about.text = about(item)
	_credit.text = tr("%s. %s") % [String(item.get("licence", "")), String(item.get("source", ""))]
	_fill_use(item)


## What a material is and where it is used, in two or three short sentences.
static func about(item: Dictionary) -> String:
	var lines := PackedStringArray([
		TranslationServer.translate("One image covers %s, %s.") % [Fmt.length_m(float(item.get("size_m", 1.0))), mapping_label(String(item.get("mapping", "world")))]
			if not (item.get("images", []) as Array).is_empty() else TranslationServer.translate("A colour without images."),
	])
	var names := PackedStringArray()
	for material_name: Variant in item.get("names", []):
		names.append(surface_label(String(material_name)))
	if not names.is_empty():
		lines.append(TranslationServer.translate("Used for: %s.") % ", ".join(names))
	var objects := int(item.get("objects", 0))
	if objects > 0:
		lines.append(TranslationServer.translate_plural("%s object has it as its own.", "%s objects have it as their own.", objects) % Fmt.count(objects))
	return " ".join(lines)


static func mapping_label(mapping: String) -> String:
	match mapping:
		"surface":
			return TranslationServer.translate("along the track or road")
		"item":
			return TranslationServer.translate("fixed to each object")
	return TranslationServer.translate("fixed to the ground")


## The name of a surface as the interface shows it; the material's own name for one it does not know.
static func surface_label(material_name: String) -> String:
	match material_name:
		"ballast":
			return TranslationServer.translate("Ballast")
		"sleeper":
			return TranslationServer.translate("Sleepers")
		"rail":
			return TranslationServer.translate("Rails")
		"asphalt":
			return TranslationServer.translate("Asphalt roads")
		"grass":
			return TranslationServer.translate("Grass")
		"gravel":
			return TranslationServer.translate("Gravel")
		"concrete":
			return TranslationServer.translate("Concrete")
		"steel":
			return TranslationServer.translate("Steel")
		"wood":
			return TranslationServer.translate("Wood")
		"galvanised":
			return TranslationServer.translate("Galvanised steel")
		"cast_iron":
			return TranslationServer.translate("Cast iron")
		"bark":
			return TranslationServer.translate("Bark")
		"foliage":
			return TranslationServer.translate("Foliage")
		"top":
			return TranslationServer.translate("Top of the earthworks")
		"slope":
			return TranslationServer.translate("Slopes")
		"berm":
			return TranslationServer.translate("Berms")
		"ditch":
			return TranslationServer.translate("Ditches")
		"formation":
			return TranslationServer.translate("Formation")
		"structure":
			return TranslationServer.translate("Bridges, walls and tunnels")
	return material_name.capitalize()


func _fill_use(item: Dictionary) -> void:
	var popup := _use.get_popup()
	popup.clear()
	_names = _materials.names()
	var held := _materials.overrides()
	for index in _names.size():
		var material_name := String(_names[index])
		popup.add_check_item(surface_label(material_name), index)
		popup.set_item_checked(index, String(held.get(material_name, "")) == String(item["sha256"]))
		var other := _materials.definition(String(held.get(material_name, "")))
		if not other.is_empty() and other != item:
			popup.set_item_tooltip(index, tr("Now %s") % String(other["name"]))


func _on_use_pressed(index: int) -> void:
	var on := not _use.get_popup().is_item_checked(index)
	use_for(String(_names[index]), on)


## Coroutine. Puts the chosen material in place of `material_name`, or takes it away.
func use_for(material_name: String, on: bool) -> IpcEnvelope:
	return await _commit("material.use", {"name": material_name, "sha256": _chosen if on else null})


## Coroutine. Removes the chosen material.
func remove_chosen() -> IpcEnvelope:
	return await _commit("material.remove", {"sha256": _chosen})


func _commit(method: String, params: Dictionary) -> IpcEnvelope:
	var envelope: IpcEnvelope = await _send.call(method, params)
	var done := envelope != null and envelope.type == "res"
	if done:
		_message.text = ""
		await _materials.refresh()
	else:
		_message.text = Messages.of_error(envelope.error if envelope != null else {})
	_message.visible = not done
	return envelope
