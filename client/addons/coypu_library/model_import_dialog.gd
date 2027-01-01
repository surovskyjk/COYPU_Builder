class_name ModelImportDialog
extends ConfirmationDialog
## "Import model…" of the Model tab (T-193 Part B): a glTF, GLB, OBJ or IFC file becomes an item of the library. The dialog asks for
## the file, the up axis and the unit (each "the format's own" unless chosen), the item's name, kind, anchoring and height reference,
## and the licence and attribution, both required. Import runs `model.import` as a job (T-163), with its phases on a progress bar and
## Cancel sending `job.cancel`; then `model.make_item` makes the item. On success the dialog closes and [signal imported] names the
## item, which [LibraryEditor] chooses in the library.
##
## The backend decides: the licence and the attribution are sent as typed, and an empty one is refused by the backend
## (`model.licence_required`, `model.attribution_required`), which the dialog shows beside the field. Every refusal is shown from its
## key and its arguments through the dialog's own templates ([method refusal_text]); a key it does not know shows the backend's
## sentence. The client never reads the model file.
##
## [member requester] is the test seam: `(method: String, params: Dictionary) -> IpcEnvelope`, a coroutine.

## The model was imported and its item made: the item's SHA-256 (its catalogue entry) and its name.
signal imported(item_sha256: String, item_name: String)

const IMPORT_METHOD := "model.import"
const ITEM_METHOD := "model.make_item"
const PHASE_READING := "reading"
const PHASE_STORING := "storing"
## A model of millions of triangles may take minutes to read; the backend answers pings meanwhile, and a cancel ends it.
const IMPORT_TIMEOUT_SEC := 1800.0
const KEY_LICENCE := "model.licence_required"
const KEY_ATTRIBUTION := "model.attribution_required"
const KEY_CREDIT_TOO_LONG := "model.credit_too_long"
## The choices, as the wire names them (T-192: `model.import`'s `up_axis` and `unit`, `model.make_item`'s fields). Null is the
## format's own.
const UP_AXES := [null, "y", "z"]
const UNITS := [null, 1.0, 0.001, 0.01, 0.0254, 0.3048]
const KINDS: Array[String] = ["equipment", "furniture", "structure_part", "vegetation", "vehicle"]
const ANCHORINGS: Array[String] = ["world", "lrs"]
const HEIGHT_REFS: Array[String] = ["ground", "top_of_rail", "formation", "absolute"]
const LABEL_COLUMN_PX := 150
const WIDTH_PX := 520

## `func(method: String, params: Dictionary) -> IpcEnvelope` (a coroutine). Tests replace it.
var requester: Callable = _backend_request

var _path: LineEdit
var _choose: Button
var _file_dialog: FileDialog
var _name: LineEdit
var _up_axis: OptionButton
var _unit: OptionButton
var _kind: OptionButton
var _anchoring: OptionButton
var _height_ref: OptionButton
var _licence: LineEdit
var _attribution: LineEdit
var _progress_box: VBoxContainer
var _progress_label: Label
var _progress: ProgressBar
var _error: Label
var _fields: Array[Control] = []
var _running := false
var _stopping := false
var _job_id := ""
var _phase := ""
var _flagged: Control = null
## Each licence and attribution field's caption, which a refusal of that field marks.
var _captions := {}


func _init() -> void:
	title = tr("Import model")
	ok_button_text = tr("Import")
	cancel_button_text = tr("Cancel")
	dialog_hide_on_ok = false
	exclusive = true
	min_size = Vector2i(WIDTH_PX, 0)
	_build()
	confirmed.connect(_on_confirmed)
	canceled.connect(_on_canceled)
	Backend.job_progress.connect(_on_job_progress)


# --- pure helpers (unit-tested) ----------------------------------------------------------------------------

## The params of `model.import` for the file at `path`: the licence and the attribution exactly as typed, and the up axis and the unit
## only when one is chosen (null is the format's own).
static func import_params(path: String, licence: String, attribution: String, up_axis: Variant, unit: Variant) -> Dictionary:
	var params := {"path": path, "licence": licence, "attribution": attribution}
	if up_axis != null:
		params["up_axis"] = up_axis
	if unit != null:
		params["unit"] = float(unit)
	return params


## The params of `model.make_item` for the model of `result` (a `model.import` reply). An empty `item_name` takes the model's name.
static func item_params(
		result: Dictionary, item_name: String, kind: String, anchoring: String, height_ref: String, licence: String, attribution: String
) -> Dictionary:
	return {
		"model": String(result.get("sha256", "")),
		"name": item_name if not item_name.strip_edges().is_empty() else String(result.get("name", "")),
		"kind": kind,
		"anchoring": anchoring,
		"height_ref": height_ref,
		"licence": licence,
		"attribution": attribution,
	}


## The sentence a refusal of `model.import` or `model.make_item` shows: the dialog's template of its key with its arguments filled, else
## a sentence for its code, else the backend's own. Read by key and code, never by the English.
static func refusal_text(error: Dictionary) -> String:
	var key := String(error.get("key", "")) if error.get("key") is String else ""
	var args: Dictionary = error.get("args", {}) if error.get("args") is Dictionary else {}
	var template := template_of(key, args)
	if not template.is_empty():
		return Messages.fill(template, args)
	match String(error.get("code", "")):
		"E_NO_PROJECT":
			return TranslationServer.translate("Open or create a project first.")
		"E_READ_ONLY":
			return TranslationServer.translate("The project is open read-only, so no model can be imported into it.")
		"E_DEADLINE":
			return TranslationServer.translate("Reading the model took too long, so it was stopped. Nothing was stored.")
		"E_BUSY":
			return TranslationServer.translate("The calculation service is busy. Try again in a moment.")
		"E_TIMEOUT", "E_DISCONNECTED":
			return TranslationServer.translate("The calculation service did not answer. Wait for it to reconnect, then try again.")
	return Messages.of_error(error)


## The dialog's template of a refusal key, with `{name}` for each argument; "" for a key it does not know.
static func template_of(key: String, args: Dictionary) -> String:
	match key:
		KEY_LICENCE:
			return TranslationServer.translate("Enter the model's licence, such as CC-BY-4.0. A model is imported only with its licence.")
		KEY_ATTRIBUTION:
			return TranslationServer.translate("Enter the model's attribution: who made it, as its licence asks you to credit them.")
		KEY_CREDIT_TOO_LONG:
			return TranslationServer.translate("The licence may have at most {licence_limit} characters and the attribution at most {attribution_limit}.")
		"model.not_found":
			if args.has("uri"):
				return TranslationServer.translate("The model names a file, {uri}, that is not beside it.")
			if args.has("name"):
				return TranslationServer.translate("The file {name} cannot be found. Choose it again.")
			return TranslationServer.translate("The file cannot be found. Choose it again.")
		"model.format":
			return TranslationServer.translate("The import reads glTF (.gltf, .glb), OBJ (.obj) and IFC (.ifc) files. Choose one of those.")
		"model.up_axis":
			return TranslationServer.translate("The up axis must be y or z.")
		"model.unit":
			return TranslationServer.translate("The unit is not one the import takes.")
		"model.path_outside":
			return TranslationServer.translate("The model names a file outside its own folder, {uri}, which the import does not read.")
		"model.malformed":
			return TranslationServer.translate("The file is damaged, or is not a valid glTF, OBJ or IFC model.")
		"model.truncated":
			return TranslationServer.translate("The file is shorter than it says it is: it may have been cut off. Copy it again.")
		"model.accessor_range", "model.index_range":
			return TranslationServer.translate("The model's data points past its own end, so the file is damaged.")
		"model.too_many_triangles":
			return TranslationServer.translate("The model has too many triangles. Simplify it, or import a part of it.")
		"model.buffers_too_large":
			return TranslationServer.translate("The model's data is too large to import. Simplify it.")
		"model.hierarchy_too_deep":
			return TranslationServer.translate("The model's parts are nested more than {limit} levels deep.")
		"model.too_many_materials":
			return TranslationServer.translate("The model has too many materials.")
		"model.extension_unsupported":
			return TranslationServer.translate("The model needs the glTF extension {extension}, which the import does not read. Export it without compression.")
		"model.not_finite":
			return TranslationServer.translate("The model holds a value that is not a number.")
		"model.empty":
			return TranslationServer.translate("The model has no triangles to import.")
		"model.ifc_unavailable":
			return TranslationServer.translate("This installation cannot read IFC files.")
		"model.ifc_element":
			return TranslationServer.translate("The IFC file has no such element.")
		"model.read_failed":
			return TranslationServer.translate("The file {name} could not be read as a model.")
		"model.worker_failed", "model.blob":
			return TranslationServer.translate("The import failed. The log of the calculation service has the details.")
		"model.item_field":
			return TranslationServer.translate("The item's {field} cannot be “{value}”.")
		"model.unknown":
			return TranslationServer.translate("The project no longer holds that model. Import it again.")
	return ""


## The progress line of a `job.progress` phase.
static func phase_text(phase: String) -> String:
	match phase:
		PHASE_STORING:
			return TranslationServer.translate("Storing the model in the project…")
	return TranslationServer.translate("Reading the model…")


## The file dialog's filters: every format together, then each one.
static func file_filters() -> PackedStringArray:
	return PackedStringArray([
		"*.gltf, *.glb, *.obj, *.ifc ; " + TranslationServer.translate("3D models"),
		"*.gltf, *.glb ; " + TranslationServer.translate("glTF models"),
		"*.obj ; " + TranslationServer.translate("OBJ models"),
		"*.ifc ; " + TranslationServer.translate("IFC models"),
	])


# --- the dialog --------------------------------------------------------------------------------------------

## Opens the dialog for a new model: the file, the name, the credit and any message are cleared; the other choices stay. While an
## import runs, it only shows the dialog again.
func open() -> void:
	if not _running:
		_path.text = ""
		_name.text = ""
		_licence.text = ""
		_attribution.text = ""
		_show_error("")
		_refresh()
	popup_centered(Vector2i(WIDTH_PX, 0))


## Takes the model's file, as the file dialog gives it.
func set_file(path: String) -> void:
	_path.text = path
	# The end of a long path is the file's name: the field shows it, and the tooltip the whole path.
	_path.caret_column = path.length()
	_path.tooltip_text = path
	_show_error("")
	_refresh()


func path_field() -> LineEdit:
	return _path


func choose_button() -> Button:
	return _choose


func file_dialog() -> FileDialog:
	return _file_dialog


func name_field() -> LineEdit:
	return _name


func up_axis_choice() -> OptionButton:
	return _up_axis


func unit_choice() -> OptionButton:
	return _unit


func kind_choice() -> OptionButton:
	return _kind


func anchoring_choice() -> OptionButton:
	return _anchoring


func height_choice() -> OptionButton:
	return _height_ref


func licence_field() -> LineEdit:
	return _licence


func attribution_field() -> LineEdit:
	return _attribution


func progress_bar() -> ProgressBar:
	return _progress


func progress_text() -> String:
	return _progress_label.text if _progress_box.visible else ""


func error_text() -> String:
	return _error.text if _error.visible else ""


## The field a refusal named (the licence or the attribution), or null.
func flagged_field() -> Control:
	return _flagged


func is_running() -> bool:
	return _running


func is_stopping() -> bool:
	return _stopping


## The `job_id` of the import in flight, "" when none runs.
func job_id() -> String:
	return _job_id


## Coroutine. Imports the model and makes its item. True when the item was made; a refusal shows its sentence and keeps the dialog
## open, and a cancel closes it with nothing made.
func submit() -> bool:
	if _running:
		return false
	var path := _path.text.strip_edges()
	if path.is_empty():
		_show_error(tr("Choose the model's file first."))
		return false
	var licence := _licence.text
	var attribution := _attribution.text
	var params := import_params(path, licence, attribution, UP_AXES[_up_axis.selected], UNITS[_unit.selected])
	_job_id = Backend.new_job_id()
	params["job_id"] = _job_id
	_stopping = false
	_show_error("")
	_set_running(true)
	_show_phase(PHASE_READING, 0, null)
	var reply: IpcEnvelope = await requester.call(IMPORT_METHOD, params)
	_job_id = ""
	# A cancel the backend saw too late finds the import done: the item is made of it as if no cancel had come.
	_stopping = false
	if Backend.is_cancelled(reply):
		_set_running(false)
		hide()
		EventBus.status_message.emit(tr("The model import was stopped. Nothing was stored."))
		return false
	if reply == null or reply.type != "res":
		_set_running(false)
		_show_refusal(reply.error if reply != null else {})
		return false
	_progress_label.text = tr("Adding the item to the library…")
	var item := item_params(
		reply.result, _name.text.strip_edges(), KINDS[_kind.selected], ANCHORINGS[_anchoring.selected], HEIGHT_REFS[_height_ref.selected],
		licence, attribution)
	var made: IpcEnvelope = await requester.call(ITEM_METHOD, item)
	_set_running(false)
	if made == null or made.type != "res":
		_show_refusal(made.error if made != null else {})
		return false
	var item_sha := String(made.result.get("sha256", ""))
	var item_name := String(made.result.get("name", item["name"]))
	hide()
	EventBus.status_message.emit(tr("“%s” is in the library.") % item_name)
	imported.emit(item_sha, item_name)
	return true


func _backend_request(method: String, params: Dictionary) -> IpcEnvelope:
	var timeout := IMPORT_TIMEOUT_SEC if method == IMPORT_METHOD else Backend.REQUEST_TIMEOUT_SEC
	if method == "job.cancel":
		timeout = Backend.JOB_CANCEL_TIMEOUT_SEC
	return await Backend.request(method, params, timeout)


func _on_confirmed() -> void:
	submit()


## Cancel, Escape or the close button. With no import running the dialog closes. While one runs, `job.cancel` is sent, the dialog
## stays open showing "Stopping…", and the import's reply closes it.
func _on_canceled() -> void:
	if _job_id.is_empty():
		return
	# The dialog hides itself after this signal; it is shown again once that has happened.
	_show_while_running.call_deferred()
	if _stopping:
		return
	_stopping = true
	_progress_label.text = tr("Stopping…")
	_refresh()
	requester.call("job.cancel", {"job_id": _job_id})


func _show_while_running() -> void:
	if _running and not visible:
		show()


func _on_job_progress(job: String, progress: Dictionary) -> void:
	if job.is_empty() or job != _job_id or _stopping:
		return
	var phase := String(progress.get("phase", "")) if progress.get("phase") is String else ""
	_show_phase(phase, int(progress.get("done", 0)), progress.get("total"))


func _show_phase(phase: String, done: int, total: Variant) -> void:
	_phase = phase
	_progress_label.text = phase_text(phase)
	var known := (total is int or total is float) and float(total) > 0.0
	_progress.indeterminate = not known
	_progress.value = 100.0 * clampf(float(done) / float(total), 0.0, 1.0) if known else 0.0


func _show_refusal(error: Dictionary) -> void:
	_show_error(refusal_text(error))
	var key := String(error.get("key", "")) if error.get("key") is String else ""
	match key:
		KEY_LICENCE:
			_flag(_licence)
		KEY_ATTRIBUTION:
			_flag(_attribution)
		KEY_CREDIT_TOO_LONG:
			_flag(_licence if _licence.text.strip_edges().length() > _attribution.text.strip_edges().length() else _attribution)


## Marks the field a refusal named: its caption turns the error colour, and it takes the focus.
func _flag(field: LineEdit) -> void:
	_unflag()
	_flagged = field
	(_captions[field] as Label).theme_type_variation = &"ErrorLabel"
	if field.is_inside_tree() and field.is_visible_in_tree():
		field.grab_focus()


func _unflag() -> void:
	if _flagged != null:
		(_captions[_flagged] as Label).theme_type_variation = &""
		_flagged = null


func _show_error(text: String) -> void:
	_error.text = text
	_error.visible = not text.is_empty()
	if text.is_empty():
		_unflag()


func _set_running(on: bool) -> void:
	_running = on
	_progress_box.visible = on
	if not on:
		_progress.indeterminate = false
		_progress.value = 0.0
	_refresh()


func _refresh() -> void:
	for field in _fields:
		if field is LineEdit:
			(field as LineEdit).editable = not _running
		elif field is BaseButton:
			(field as BaseButton).disabled = _running
	get_ok_button().disabled = _running
	get_cancel_button().disabled = _stopping


func _build() -> void:
	var box := VBoxContainer.new()
	box.name = "Fields"
	box.add_theme_constant_override(&"separation", 8)
	add_child(box)
	var file_row := _row(box, tr("File"))
	_path = LineEdit.new()
	_path.name = "Path"
	_path.placeholder_text = tr("A .gltf, .glb, .obj or .ifc file")
	_path.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_path.text_changed.connect(func(_text: String) -> void: _show_error(""))
	file_row.add_child(_path)
	_choose = Button.new()
	_choose.name = "Choose"
	_choose.text = tr("Choose…")
	_choose.pressed.connect(func() -> void: _file_dialog.popup_centered_ratio(0.6))
	file_row.add_child(_choose)
	_up_axis = _choice(box, tr("Up axis"), [tr("The format's own"), tr("Y is up"), tr("Z is up")],
		tr("Which axis of the file points up. glTF and OBJ files are usually y-up, IFC files z-up."))
	_unit = _choice(box, tr("Unit"),
		[tr("The format's own"), tr("Metres"), tr("Millimetres"), tr("Centimetres"), tr("Inches"), tr("Feet")],
		tr("The length of one unit of the file. glTF, OBJ and IFC files are read in metres unless you choose another unit."))
	var name_row := _row(box, tr("Name"))
	_name = LineEdit.new()
	_name.name = "ItemName"
	_name.placeholder_text = tr("The file's name")
	_name.tooltip_text = tr("The item's name in the library: small letters, digits and underscores.")
	_name.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	name_row.add_child(_name)
	var kind_titles := LayersPanel.object_kind_titles()
	var kinds: Array = []
	for kind in KINDS:
		kinds.append(String(kind_titles.get(kind, kind)))
	_kind = _choice(box, tr("Kind"), kinds, tr("The kind of item: the library's filter and the Objects layer group it."))
	_anchoring = _choice(box, tr("Placed"), [tr("Anywhere"), tr("Along a track")],
		tr("Anywhere keeps the object where it is placed. Along a track keeps its station and offset, so it follows the track."))
	_height_ref = _choice(box, tr("Height"), [tr("Ground"), tr("Top of rail"), tr("Formation"), tr("Pointer height")],
		tr("The height the item is placed at unless the Place tool chooses another."))
	var licence_row := _row(box, tr("Licence (required)"))
	_licence = LineEdit.new()
	_licence.name = "Licence"
	_licence.placeholder_text = tr("Such as CC-BY-4.0 or CC0-1.0")
	_licence.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_licence.text_changed.connect(func(_text: String) -> void: _show_error(""))
	licence_row.add_child(_licence)
	_captions[_licence] = licence_row.get_child(0)
	var attribution_row := _row(box, tr("Attribution (required)"))
	_attribution = LineEdit.new()
	_attribution.name = "Attribution"
	_attribution.placeholder_text = tr("Who made the model")
	_attribution.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_attribution.text_changed.connect(func(_text: String) -> void: _show_error(""))
	attribution_row.add_child(_attribution)
	_captions[_attribution] = attribution_row.get_child(0)
	var note := Label.new()
	note.name = "CreditNote"
	note.text = tr("The licence and the attribution go with every object made of the model, into the saved project.")
	note.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	note.custom_minimum_size.x = WIDTH_PX - 48
	note.theme_type_variation = &"MutedLabel"
	box.add_child(note)
	_progress_box = VBoxContainer.new()
	_progress_box.name = "Progress"
	_progress_box.visible = false
	_progress_label = Label.new()
	_progress_label.name = "Phase"
	_progress_box.add_child(_progress_label)
	_progress = ProgressBar.new()
	_progress.name = "Bar"
	_progress.show_percentage = false
	_progress.custom_minimum_size.y = 8.0
	_progress_box.add_child(_progress)
	box.add_child(_progress_box)
	_error = Label.new()
	_error.name = "Error"
	_error.theme_type_variation = &"ErrorLabel"
	_error.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	# A wrapped label with no width asks for one word per line, which would make the dialog as tall as the screen.
	_error.custom_minimum_size.x = WIDTH_PX - 48
	_error.visible = false
	box.add_child(_error)
	_fields = [_path, _choose, _name, _up_axis, _unit, _kind, _anchoring, _height_ref, _licence, _attribution]
	_file_dialog = FileDialog.new()
	_file_dialog.access = FileDialog.ACCESS_FILESYSTEM
	_file_dialog.file_mode = FileDialog.FILE_MODE_OPEN_FILE
	_file_dialog.use_native_dialog = true
	_file_dialog.title = tr("Choose a model to import")
	_file_dialog.filters = file_filters()
	_file_dialog.file_selected.connect(set_file)
	add_child(_file_dialog)


func _row(box: VBoxContainer, caption: String) -> HBoxContainer:
	var row := HBoxContainer.new()
	var label := Label.new()
	label.text = caption
	label.custom_minimum_size.x = LABEL_COLUMN_PX
	row.add_child(label)
	box.add_child(row)
	return row


func _choice(box: VBoxContainer, caption: String, items: Array, tip: String) -> OptionButton:
	var row := _row(box, caption)
	var option := OptionButton.new()
	for item: Variant in items:
		option.add_item(String(item))
	option.select(0)
	option.tooltip_text = tip
	option.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	row.add_child(option)
	return option
