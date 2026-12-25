class_name NewProjectDialog
extends ConfirmationDialog
## The New project dialog (T-176): five ways to start a design.
##
## - Blank: the user chooses the CRS; the new project opens with the Draw design tool.
## - Template: a project template (`template.list`) gives the CRS and the defaults of the curves; the Draw design tool opens.
## - From a COYPU run: the `.coypu` is imported and a design derived from its alignment.
## - From LandXML: the file is imported in its own CRS, or in the one the user chooses when it names none (T-297), and a design derived from the alignment the user picks.
## - From IFC 4.3 alignments (T-227): the file's alignments are imported with `import.ifc_alignments` into a project of the CRS
##   the user chooses, and a design derived from the alignment the user picks.
##
## A template that does not load is listed, disabled, with its error. [method ask] is a coroutine that resolves to the
## choice ([method choice_of]), or to an empty Dictionary when the user cancels. [ProjectFiles] carries the choice out.

## Where the project lies (T-299): a blank or a template start takes a place, E and N in its CRS, typed or read from the middle of a
## terrain or drawing file. It becomes the project's base point. It may stay empty, and the drawing then warns once.

signal chosen(choice: Dictionary)

const START_BLANK := &"blank"
const START_TEMPLATE := &"template"
const START_COYPU := &"coypu"
const START_LANDXML := &"landxml"
const START_IFC := &"ifc"
const STARTS: Array[StringName] = [START_BLANK, START_TEMPLATE, START_COYPU, START_LANDXML, START_IFC]
const DEFAULT_CRS := "EPSG:5514"
const KROVAK_CRS: Array[String] = ["EPSG:5514", "EPSG:5513", "EPSG:2065"]
const WIDTH_PX := 640

## `func(method: String, params: Dictionary) -> IpcEnvelope` (a coroutine), for the CRS search. Tests replace it.
var requester: Callable = func(method: String, params: Dictionary) -> IpcEnvelope:
	return await Backend.request(method, params)

var _start: StringName = START_BLANK
var _start_buttons: Dictionary = {}
var _crs: CrsPicker
var _crs_row: Control
var _crs_note: Label
var _templates: OptionButton
var _template_row: Control
var _template_note: Label
var _path: LineEdit
var _path_row: Control
var _path_label: Label
var _picker: FileDialog
var _place_row: Control
var _place_e: LineEdit
var _place_n: LineEdit
var _place_picker: FileDialog
var _error: Label
var _entries: Array[Dictionary] = []
var _answered := true


func _init() -> void:
	name = "NewProjectDialog"
	title = tr("New project")
	ok_button_text = tr("Create")
	cancel_button_text = tr("Cancel")
	dialog_hide_on_ok = false
	exclusive = true
	min_size = Vector2i(WIDTH_PX, 0)
	_build()
	confirmed.connect(_on_confirmed)
	canceled.connect(_answer.bind({}))


# --- pure helpers (unit-tested) ----------------------------------------------------------------------------

## A place typed as two texts, in the CRS `crs`: `{"place": [E, N]}`, `{}` when both are empty, or `{"error": sentence}`. A decimal comma
## and spaces between thousands are accepted. In a Křovák CRS two positive values are Y (west) and X (south), so the signs change.
static func place_of(e_text: String, n_text: String, crs: String) -> Dictionary:
	var texts := PackedStringArray()
	for text: String in [e_text, n_text]:
		texts.append(text.replace(" ", "").replace("\u00a0", "").replace("\u202f", "").replace(",", ".").replace("−", "-"))
	if texts[0].is_empty() and texts[1].is_empty():
		return {}
	if not (texts[0].is_valid_float() and texts[1].is_valid_float()):
		return {"error": TranslationServer.translate("The place needs two numbers, E and N in metres. Leave both empty to go without.")}
	var e := texts[0].to_float()
	var n := texts[1].to_float()
	if KROVAK_CRS.has(crs.to_upper()) and e > 0.0 and n > 0.0:
		e = -e
		n = -n
	return {"place": [e, n]}


## The start a form asks for, or `{"error": sentence}`. `form` holds `start`, `crs`, `template` and `path`.
static func choice_of(form: Dictionary) -> Dictionary:
	var choice := _start_of(form)
	if choice.has("error") or not StringName(choice["start"]) in [START_BLANK, START_TEMPLATE]:
		return choice
	var place := place_of(String(form.get("place_e", "")), String(form.get("place_n", "")), String(form.get("place_crs", form.get("crs", ""))))
	choice.merge(place)
	return choice


static func _start_of(form: Dictionary) -> Dictionary:
	var start := StringName(form.get("start", START_BLANK))
	var crs := String(form.get("crs", "")).strip_edges()
	var path := String(form.get("path", "")).strip_edges()
	match start:
		START_BLANK:
			if crs.is_empty():
				return {"error": TranslationServer.translate("Choose the coordinate reference system of the project.")}
			return {"start": START_BLANK, "crs": crs}
		START_TEMPLATE:
			var template := String(form.get("template", ""))
			if template.is_empty():
				return {"error": TranslationServer.translate("Choose a template that loads.")}
			return {"start": START_TEMPLATE, "template": template}
		START_COYPU:
			if path.is_empty():
				return {"error": TranslationServer.translate("Choose the COYPU run (.coypu) to start from.")}
			return {"start": START_COYPU, "path": path}
		START_LANDXML:
			if path.is_empty():
				return {"error": TranslationServer.translate("Choose the LandXML file to start from.")}
			if crs.is_empty():
				return {"error": TranslationServer.translate("Choose the coordinate reference system of the project.")}
			return {"start": START_LANDXML, "path": path, "crs": crs}
		START_IFC:
			if path.is_empty():
				return {"error": TranslationServer.translate("Choose the IFC 4.3 file to start from.")}
			if crs.is_empty():
				return {"error": TranslationServer.translate("Choose the coordinate reference system of the project.")}
			return {"start": START_IFC, "path": path, "crs": crs}
	return {"error": TranslationServer.translate("Choose how to start.")}


## The label of a template in the list: its name and number of tracks, or its name and error when it does not load.
static func template_label(entry: Dictionary) -> String:
	var name_text := String(entry.get("name", ""))
	var error: Variant = entry.get("error")
	if error != null and not String(error).is_empty():
		return TranslationServer.translate("%s (does not load)") % name_text
	var source := TranslationServer.translate("built-in") if String(entry.get("source", "")) == "builtin" else TranslationServer.translate("yours")
	return "%s — %s" % [name_text, source]


# --- the dialog --------------------------------------------------------------------------------------------

## The templates `template.list` gave, each a `TemplateDTO` dictionary. The first one that loads is chosen.
func set_templates(entries: Array) -> void:
	_entries.clear()
	_templates.clear()
	var first := -1
	for entry: Dictionary in entries:
		_entries.append(entry)
		var index := _templates.item_count
		_templates.add_item(template_label(entry))
		var error: Variant = entry.get("error")
		var broken := error != null and not String(error).is_empty()
		_templates.set_item_disabled(index, broken)
		_templates.set_item_tooltip(index, String(error) if broken else String(entry.get("description", "")))
		if not broken and first < 0:
			first = index
	if first >= 0:
		_templates.select(first)
	_start_buttons[START_TEMPLATE].disabled = first < 0
	_update_template_note()


## Shows the dialog and waits for the user's choice; an empty Dictionary when cancelled.
func ask() -> Dictionary:
	show_dialog()
	var choice: Dictionary = await chosen
	return choice


## Shows the dialog without waiting (the capture driver poses it).
func show_dialog() -> void:
	_answered = false
	_show_error("")
	if _crs.code().is_empty():
		_crs.set_code(DEFAULT_CRS)
	select_start(_start)
	popup_centered(Vector2i(WIDTH_PX, 0))
	_fit()


## Hides the dialog as a cancel.
func dismiss() -> void:
	if visible:
		hide()
	_answer({})


func select_start(start: StringName) -> void:
	_start = start
	for key: StringName in _start_buttons:
		(_start_buttons[key] as CheckBox).set_pressed_no_signal(key == start)
	_crs_row.visible = start == START_BLANK or start == START_LANDXML or start == START_IFC
	_crs_note.visible = start == START_LANDXML
	_template_row.visible = start == START_TEMPLATE
	_template_note.visible = start == START_TEMPLATE and not _template_note.text.is_empty()
	_place_row.visible = start == START_BLANK or start == START_TEMPLATE
	_path_row.visible = start == START_COYPU or start == START_LANDXML or start == START_IFC
	_picker.clear_filters()
	if start == START_COYPU:
		_path_label.text = tr("COYPU run")
		_picker.add_filter("*.coypu", tr("COYPU run"))
	elif start == START_IFC:
		_path_label.text = tr("IFC file")
		_picker.add_filter("*.ifc", tr("IFC file"))
	else:
		_path_label.text = tr("LandXML file")
		_picker.add_filter("*.xml", tr("LandXML file"))
	_show_error("")
	_fit()


## Shrinks the dialog to its rows after a row is shown or hidden, at its fixed width.
func _fit() -> void:
	if visible:
		size = Vector2i(WIDTH_PX, 0)
		reset_size()


func start() -> StringName:
	return _start


func start_button(start_id: StringName) -> CheckBox:
	return _start_buttons.get(start_id)


func crs_picker() -> CrsPicker:
	return _crs


func template_choice() -> OptionButton:
	return _templates


func path_field() -> LineEdit:
	return _path


func error_text() -> String:
	return _error.text


## The form as the fields hold it.
func form() -> Dictionary:
	var template := ""
	var index := _templates.selected
	if index >= 0 and index < _entries.size() and not _templates.is_item_disabled(index):
		template = String(_entries[index].get("name", ""))
	return {
		"start": _start, "crs": _crs.code(), "template": template, "path": _path.text,
		"place_e": _place_e.text, "place_n": _place_n.text, "place_crs": place_crs(),
	}


## The CRS the place is given in: the template's in a template start, the chosen one otherwise.
func place_crs() -> String:
	var index := _templates.selected
	if _start == START_TEMPLATE and index >= 0 and index < _entries.size():
		var crs: Variant = _entries[index].get("crs")
		return String(crs) if crs != null else ""
	return _crs.code()


func place_fields() -> Array[LineEdit]:
	return [_place_e, _place_n]


## Coroutine. Fills the place with the middle of the file at `path` (`import.inspect`): a terrain, a drawing or any other source file.
func take_place_from(path: String) -> void:
	_show_error("")
	var envelope: IpcEnvelope = await requester.call("import.inspect", {"path": path})
	if envelope == null or envelope.type != "res":
		_show_error(Messages.of_error(envelope.error) if envelope != null else tr("The file could not be read."))
		return
	var extent: Variant = envelope.result.get("extent")
	if not extent is Array or (extent as Array).size() != 4:
		_show_error(tr("The file does not say where it lies."))
		return
	var declared: Variant = envelope.result.get("declared_crs")
	if declared is String and not String(declared).is_empty() and String(declared) != place_crs():
		if _start != START_BLANK:
			_show_error(tr("The file is in %s and the template in %s. Type the place, or choose a blank project.") % [String(declared), place_crs()])
			return
		_crs.set_code(String(declared))
	var box := extent as Array
	_place_e.text = String.num_int64(roundi((float(box[0]) + float(box[2])) * 0.5))
	_place_n.text = String.num_int64(roundi((float(box[1]) + float(box[3])) * 0.5))


## Presses Create: the choice is sent when the form is complete, and the dialog says what is missing otherwise.
func submit() -> void:
	var choice := choice_of(form())
	if choice.has("error"):
		_show_error(String(choice["error"]))
		return
	hide()
	_answer(choice)


func _on_confirmed() -> void:
	submit()


func _answer(choice: Dictionary) -> void:
	if _answered:
		return
	_answered = true
	chosen.emit(choice)


func _show_error(text: String) -> void:
	_error.text = text
	_error.visible = not text.is_empty()


static func tracks_text(count: int) -> String:
	return TranslationServer.translate_plural("%s track", "%s tracks", count) % Fmt.count(count)


func _update_template_note() -> void:
	var index := _templates.selected
	var text := ""
	if index >= 0 and index < _entries.size():
		var entry := _entries[index]
		var crs: Variant = entry.get("crs")
		var tracks: Variant = entry.get("tracks")
		var parts := PackedStringArray()
		if crs != null:
			parts.append(tr("CRS %s") % String(crs))
		if tracks != null:
			parts.append(tracks_text(int(tracks)))
		var description := String(entry.get("description", ""))
		if not description.is_empty():
			parts.append(description)
		text = " · ".join(parts)
	_template_note.text = text
	_template_note.visible = _start == START_TEMPLATE and not text.is_empty()


func _build() -> void:
	var box := VBoxContainer.new()
	box.add_theme_constant_override(&"separation", 8)
	add_child(box)
	var heading := Label.new()
	heading.text = tr("How do you want to start?")
	box.add_child(heading)
	var group := ButtonGroup.new()
	var labels := {
		START_BLANK: tr("Blank: choose the CRS, then draw the design"),
		START_TEMPLATE: tr("From a template: its CRS and curve defaults, then draw the design"),
		START_COYPU: tr("From a COYPU run: import it and derive a design from its alignment"),
		START_LANDXML: tr("From LandXML: import it and derive a design from an alignment"),
		START_IFC: tr("From IFC 4.3 alignments: import them and derive a design from an alignment"),
	}
	for start_id: StringName in STARTS:
		var option := CheckBox.new()
		option.name = "Start_%s" % String(start_id)
		option.button_group = group
		option.text = String(labels[start_id])
		option.pressed.connect(select_start.bind(start_id))
		box.add_child(option)
		_start_buttons[start_id] = option
	box.add_child(HSeparator.new())

	var crs_row := HBoxContainer.new()
	crs_row.name = "CrsRow"
	crs_row.add_child(_row_label(tr("CRS")))
	_crs = CrsPicker.new()
	_crs.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_crs.requester = func(method: String, params: Dictionary) -> IpcEnvelope:
		return await requester.call(method, params)
	crs_row.add_child(_crs)
	box.add_child(crs_row)
	_crs_row = crs_row
	_crs_note = Label.new()
	_crs_note.name = "CrsNote"
	_crs_note.text = tr("Used only when the file names no CRS of its own.")
	_crs_note.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_crs_note.custom_minimum_size.x = WIDTH_PX - 48
	box.add_child(_crs_note)

	var template_row := HBoxContainer.new()
	template_row.name = "TemplateRow"
	template_row.add_child(_row_label(tr("Template")))
	_templates = OptionButton.new()
	_templates.name = "Templates"
	_templates.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_templates.item_selected.connect(func(_index: int) -> void: _update_template_note())
	template_row.add_child(_templates)
	box.add_child(template_row)
	_template_row = template_row
	_template_note = Label.new()
	_template_note.name = "TemplateNote"
	_template_note.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	# A wrapped label with no width asks for one word per line, which would make the dialog as tall as the screen.
	_template_note.custom_minimum_size.x = WIDTH_PX - 48
	box.add_child(_template_note)

	var place_row := HBoxContainer.new()
	place_row.name = "PlaceRow"
	place_row.add_child(_row_label(tr("Place", "project")))
	_place_e = _place_field(place_row, tr("E"), "PlaceE")
	_place_n = _place_field(place_row, tr("N"), "PlaceN")
	var from_file := Button.new()
	from_file.name = "PlaceFromFile"
	from_file.text = tr("From a file…")
	from_file.tooltip_text = tr("Take the middle of a terrain, imagery or drawing file")
	from_file.pressed.connect(func() -> void: _place_picker.popup_file_dialog())
	place_row.add_child(from_file)
	box.add_child(place_row)
	_place_row = place_row

	var path_row := HBoxContainer.new()
	path_row.name = "PathRow"
	_path_label = _row_label(tr("File"))
	path_row.add_child(_path_label)
	_path = LineEdit.new()
	_path.name = "Path"
	_path.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	path_row.add_child(_path)
	var browse := Button.new()
	browse.text = tr("Browse…")
	browse.pressed.connect(_browse)
	path_row.add_child(browse)
	box.add_child(path_row)
	_path_row = path_row

	_error = Label.new()
	_error.name = "Error"
	_error.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_error.custom_minimum_size.x = WIDTH_PX - 48
	_error.theme_type_variation = &"ErrorLabel"
	_error.visible = false
	box.add_child(_error)

	_picker = FileDialog.new()
	_picker.access = FileDialog.ACCESS_FILESYSTEM
	_picker.file_mode = FileDialog.FILE_MODE_OPEN_FILE
	_picker.use_native_dialog = true
	_picker.file_selected.connect(func(path: String) -> void: _path.text = path)
	add_child(_picker)
	_place_picker = FileDialog.new()
	_place_picker.access = FileDialog.ACCESS_FILESYSTEM
	_place_picker.file_mode = FileDialog.FILE_MODE_OPEN_FILE
	_place_picker.use_native_dialog = true
	_place_picker.title = tr("Choose a file that lies at the place")
	_place_picker.file_selected.connect(take_place_from)
	add_child(_place_picker)


func _place_field(row: HBoxContainer, caption: String, node_name: String) -> LineEdit:
	var label := Label.new()
	label.text = caption
	row.add_child(label)
	var field := LineEdit.new()
	field.name = node_name
	field.placeholder_text = tr("metres")
	field.tooltip_text = tr("Where the project lies, in its CRS. The model is drawn around this place.")
	field.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	row.add_child(field)
	return field


func _row_label(text: String) -> Label:
	var label := Label.new()
	label.text = text
	label.custom_minimum_size.x = 110.0
	return label


func _browse() -> void:
	_picker.title = tr("Choose the file to start from")
	_picker.popup_file_dialog()
