class_name MaterialDialog
extends ConfirmationDialog
## "Import texture…" and "Edit material" (T-278, contract item 4). An image, or a folder whose images' names end in `_color`, `_normal`
## and `_roughness`, is read by the backend (`material.inspect`), which says what it is; the dialog draws it on the [MaterialPreview], where
## the length one image covers and its mapping are set against a grid of 1 m. Import sends `material.import`, which copies the images into
## the project; for a material the project holds, Save sends `material.set`, and its uses move to the changed one.
##
## The licence and the source are required: a project may be given on, and what its images may be used for goes with it.
##
## [member requester] is the test seam: `(method: String, params: Dictionary) -> IpcEnvelope`, a coroutine.

## The material `sha256` was imported or changed.
signal saved(sha256: String)

const MAPPINGS: Array[String] = ["world", "surface", "item"]
const LABEL_COLUMN_PX := 130
const FIELD_PX := 230
## The side an image is halved to for the preview.
const PREVIEW_PX := 1024
const ERROR_COLOUR := Color(0.85, 0.3, 0.25)

var requester: Callable = func(method: String, params: Dictionary) -> IpcEnvelope: return await Backend.request(method, params)

var _path := ""
var _sha := ""  # the material that is edited; "" for an import
var _images: Array = []
var _textures := {}
var _mean := Color.WHITE
var _running := false
var _reads := 0
var _store := TextureStore.new()
var _preview := MaterialPreview.new()
var _choose_row := HBoxContainer.new()
var _found := Label.new()
var _name := LineEdit.new()
var _size := NumberField.new()
var _mapping := OptionButton.new()
var _colour := ColorPickerButton.new()
var _roughness := NumberField.new()
var _metallic := NumberField.new()
var _opacity := NumberField.new()
var _glow := NumberField.new()
var _licence := LineEdit.new()
var _source := LineEdit.new()
var _error := Label.new()
var _file_dialog := FileDialog.new()
var _grid := GridContainer.new()


func _init() -> void:
	name = "MaterialDialog"
	cancel_button_text = tr("Cancel")
	dialog_hide_on_ok = false
	exclusive = true
	_build()
	confirmed.connect(func() -> void: save())


func _build() -> void:
	var body := VBoxContainer.new()
	body.name = "Body"
	add_child(body)
	_choose_row.name = "Choose"
	var image := Button.new()
	image.name = "ChooseImage"
	image.text = tr("Choose image…")
	image.tooltip_text = tr("A PNG or JPEG image, the colour of the material.")
	image.pressed.connect(_pick.bind(FileDialog.FILE_MODE_OPEN_FILE))
	_choose_row.add_child(image)
	var folder := Button.new()
	folder.name = "ChooseFolder"
	folder.text = tr("Choose folder…")
	folder.tooltip_text = tr("A folder with images whose names end in _color, _normal and _roughness.")
	folder.pressed.connect(_pick.bind(FileDialog.FILE_MODE_OPEN_DIR))
	_choose_row.add_child(folder)
	body.add_child(_choose_row)
	_found.name = "Found"
	_found.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_found.theme_type_variation = &"MutedLabel"
	_found.custom_minimum_size.x = 200.0
	body.add_child(_found)
	var columns := HBoxContainer.new()
	columns.add_theme_constant_override(&"separation", 16)
	body.add_child(columns)
	var left := VBoxContainer.new()
	left.add_child(_preview)
	var note := Label.new()
	note.name = "GridNote"
	note.text = tr("The grid is 1 m. The road is 3 m wide, the box 1 m.")
	note.theme_type_variation = &"MutedLabel"
	left.add_child(note)
	columns.add_child(left)
	_grid.name = "Fields"
	_grid.columns = 2
	columns.add_child(_grid)
	_row(tr("Name"), _name)
	_size.minimum = 0.01
	_size.maximum = 1000.0
	_size.arrow_step = 0.1
	_row(tr("Image covers [m]"), _size, tr("The length of the ground or the wall one image covers, both ways."))
	for mapping: String in MAPPINGS:
		_mapping.add_item(mapping_text(mapping))
	_mapping.fit_to_longest_item = false
	_mapping.clip_text = true
	_mapping.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
	_mapping.item_selected.connect(func(_index: int) -> void: _show_preview())
	_row(tr("Mapping"), _mapping, tr("How the image lies on a surface: fixed to the ground, along the track or road, or fixed to each object."))
	_colour.edit_alpha = false
	_colour.custom_minimum_size.y = 26.0
	_colour.color_changed.connect(func(_new: Color) -> void: _show_preview())
	_row(tr("Colour"), _colour, tr("White leaves the image as it is; another colour tints it."))
	for pair: Array in [[_roughness, 1.0], [_metallic, 1.0], [_opacity, 1.0], [_glow, 16.0]]:
		(pair[0] as NumberField).minimum = 0.0
		(pair[0] as NumberField).maximum = float(pair[1])
		(pair[0] as NumberField).arrow_step = 0.05
	_row(tr("Roughness, 0 to 1"), _roughness, tr("0 shines like a mirror, 1 is matt."))
	_row(tr("Metal, 0 to 1"), _metallic)
	_row(tr("Opacity, 0 to 1"), _opacity)
	_row(tr("Glow"), _glow, tr("The light the material gives by itself, 0 for none."))
	_licence.placeholder_text = tr("For example CC0-1.0 or own work")
	_row(tr("Licence"), _licence, tr("What the images may be used for. It goes with the project."))
	_source.placeholder_text = tr("Who made it, and where it is from")
	_row(tr("Source"), _source)
	for field: NumberField in [_size, _roughness, _metallic, _opacity, _glow]:
		field.value_edited.connect(func(_value: float) -> void: _show_preview())
	_error.name = "Error"
	_error.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_error.custom_minimum_size.x = 200.0
	_error.add_theme_color_override(&"font_color", ERROR_COLOUR)
	_error.visible = false
	body.add_child(_error)
	_file_dialog.access = FileDialog.ACCESS_FILESYSTEM
	_file_dialog.file_selected.connect(func(chosen: String) -> void: inspect(chosen))
	_file_dialog.dir_selected.connect(func(chosen: String) -> void: inspect(chosen))
	add_child(_file_dialog)


func _row(caption: String, field: Control, tip := "") -> void:
	var label := Label.new()
	label.text = caption
	label.custom_minimum_size.x = LABEL_COLUMN_PX
	label.tooltip_text = tip
	label.mouse_filter = Control.MOUSE_FILTER_PASS
	_grid.add_child(label)
	field.custom_minimum_size.x = FIELD_PX
	field.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	field.tooltip_text = tip
	_grid.add_child(field)


static func mapping_text(mapping: String) -> String:
	match mapping:
		"surface":
			return TranslationServer.translate("Along the track or road")
		"item":
			return TranslationServer.translate("Fixed to each object")
	return TranslationServer.translate("Fixed to the ground")


# --- opening ------------------------------------------------------------------------------------------------

## Coroutine. Opens for a new material, on the image or the folder at `path` when it is given.
func open_import(path := "") -> void:
	_start("", {"name": "", "size_m": 1.0, "mapping": "world", "base_colour": [1.0, 1.0, 1.0], "roughness": 0.9, "metallic": 0.0, "opacity": 1.0, "glow": 0.0})
	title = tr("Import texture")
	ok_button_text = tr("Import")
	get_ok_button().disabled = true
	_found.text = tr("Choose an image, or a folder with the images of one material.")
	_choose_row.visible = true
	popup_centered()
	if not path.is_empty():
		await inspect(path)


## Coroutine. Opens for the material `item` (a `material.list` entry) of the project.
func open_edit(item: Dictionary) -> void:
	_start(String(item["sha256"]), item)
	title = tr("Edit material")
	ok_button_text = tr("Save")
	get_ok_button().disabled = false
	_choose_row.visible = false
	_images = item.get("images", [])
	_found.text = images_text(_images)
	popup_centered()
	await _read_textures(func(image: Dictionary, halvings: int) -> Image:
		return await _store.image_of(String(image["sha256"]), String(image["role"]), halvings))


func _start(sha: String, item: Dictionary) -> void:
	_store.set_request(requester)
	_sha = sha
	_path = ""
	_images = []
	_textures = {}
	_mean = Color.WHITE
	_reads += 1
	_name.text = String(item.get("name", ""))
	_size.set_value(float(item.get("size_m", 1.0)))
	_mapping.select(maxi(MAPPINGS.find(String(item.get("mapping", "world"))), 0))
	var colour: Array = item.get("base_colour", [1.0, 1.0, 1.0])
	_colour.color = Color(float(colour[0]), float(colour[1]), float(colour[2]))
	_roughness.set_value(float(item.get("roughness", 0.9)))
	_metallic.set_value(float(item.get("metallic", 0.0)))
	_opacity.set_value(float(item.get("opacity", 1.0)))
	_glow.set_value(float(item.get("glow", 0.0)))
	if not sha.is_empty():
		_licence.text = String(item.get("licence", ""))
		_source.text = String(item.get("source", ""))
	_show_error("")
	_show_preview()


func _pick(mode: FileDialog.FileMode) -> void:
	_file_dialog.file_mode = mode
	_file_dialog.filters = PackedStringArray(["*.png,*.jpg,*.jpeg ; %s" % tr("Images")]) if mode == FileDialog.FILE_MODE_OPEN_FILE else PackedStringArray()
	_file_dialog.popup_centered_ratio(0.7)


## Coroutine. Has the backend read the image or the folder at `path`, and shows what it found on the preview.
func inspect(path: String) -> void:
	_path = path
	_images = []
	_textures = {}
	_reads += 1
	get_ok_button().disabled = true
	_show_error("")
	var envelope: IpcEnvelope = await requester.call("material.inspect", {"path": path})
	if path != _path:
		return
	if envelope == null or envelope.type != "res":
		_found.text = ""
		_show_error(Messages.of_error(envelope.error if envelope != null else {}))
		_show_preview()
		return
	_images = envelope.result.get("images", [])
	_name.text = String(envelope.result.get("name", ""))
	_found.text = images_text(_images, envelope.result.get("ignored", []))
	var roles := _images.map(func(image: Dictionary) -> String: return String(image["role"]))
	if roles.has(TextureStore.ROUGHNESS):
		_roughness.set_value(1.0)
	get_ok_button().disabled = false
	await _read_textures(func(image: Dictionary, halvings: int) -> Image:
		var file := path if FileAccess.file_exists(path) else path.path_join(String(image["file"]))
		return TextureStore.decoded(FileAccess.get_file_as_bytes(file), String(image["role"]), halvings))


## What was found, one image a line; the images of the folder that no role takes are counted.
static func images_text(images: Array, ignored: Array = []) -> String:
	var lines := PackedStringArray()
	for image: Dictionary in images:
		var size := TranslationServer.translate("%s x %s pixels") % [Fmt.count(int(image["width"])), Fmt.count(int(image["height"]))]
		var file := String(image.get("file", ""))
		var parts := PackedStringArray([size] if file.is_empty() else [size, file])
		lines.append("%s: %s" % [role_text(String(image["role"])), ", ".join(parts)])
	if not ignored.is_empty():
		lines.append(TranslationServer.translate_plural("%s other image of the folder is left out.", "%s other images of the folder are left out.",
				ignored.size()) % Fmt.count(ignored.size()))
	return "\n".join(lines) if not lines.is_empty() else TranslationServer.translate("A colour without images.")


static func role_text(role: String) -> String:
	match role:
		"normal":
			return TranslationServer.translate("Normals")
		"roughness":
			return TranslationServer.translate("Roughness")
	return TranslationServer.translate("Colour")


## Coroutine. Reads the images for the preview, each through `read(image, halvings) -> Image`; a later read replaces this one.
func _read_textures(read: Callable) -> void:
	var mine := _reads
	var made := {}
	var mean := Color.WHITE
	for image: Dictionary in _images:
		var by := MaterialTiles.halvings_for(int(image["width"]), int(image["height"]), PREVIEW_PX)
		var got: Image = await read.call(image, by)
		if mine != _reads:
			return
		if got == null:
			continue
		made[String(image["role"])] = ImageTexture.create_from_image(got)
		if String(image["role"]) == TextureStore.COLOUR:
			mean = TextureStore.mean_of(got)
	_textures = made
	_mean = mean
	_show_preview()


func _show_preview() -> void:
	_preview.show_material(values(), _textures, _mean)


# --- saving -------------------------------------------------------------------------------------------------

## The fields as the wire takes them.
func values() -> Dictionary:
	return {
		"name": _name.text.strip_edges(),
		"size_m": _size.value(),
		"mapping": MAPPINGS[_mapping.selected],
		"base_colour": [snappedf(_colour.color.r, 0.0001), snappedf(_colour.color.g, 0.0001), snappedf(_colour.color.b, 0.0001)],
		"roughness": _roughness.value(),
		"metallic": _metallic.value(),
		"opacity": _opacity.value(),
		"glow": _glow.value(),
		"licence": _licence.text.strip_edges(),
		"source": _source.text.strip_edges(),
	}


## Coroutine. Sends the material; on success the dialog closes and [signal saved] fires.
func save() -> void:
	if _running or (_sha.is_empty() and _images.is_empty()):
		return
	for field: NumberField in [_size, _roughness, _metallic, _opacity, _glow]:
		if not field.is_valid():
			_show_error(tr("One of the values is not a number in its range."))
			field.grab_focus()
			return
	for field: LineEdit in [_licence, _source]:
		if field.text.strip_edges().is_empty():
			_show_error(tr("Give the licence and the source of the images."))
			field.grab_focus()
			return
	var params := values()
	params["path" if _sha.is_empty() else "sha256"] = _path if _sha.is_empty() else _sha
	_running = true
	get_ok_button().disabled = true
	var envelope: IpcEnvelope = await requester.call("material.import" if _sha.is_empty() else "material.set", params)
	_running = false
	get_ok_button().disabled = false
	if envelope == null or envelope.type != "res":
		_show_error(Messages.of_error(envelope.error if envelope != null else {}))
		return
	hide()
	saved.emit(String(envelope.result.get("sha256", "")))


func _show_error(text: String) -> void:
	_error.text = text
	_error.visible = not text.is_empty()


func error_text() -> String:
	return _error.text


func found_text() -> String:
	return _found.text


func preview() -> MaterialPreview:
	return _preview


func textures() -> Dictionary:
	return _textures


func name_field() -> LineEdit:
	return _name


func size_field() -> NumberField:
	return _size


func mapping_option() -> OptionButton:
	return _mapping


func licence_field() -> LineEdit:
	return _licence


func source_field() -> LineEdit:
	return _source
