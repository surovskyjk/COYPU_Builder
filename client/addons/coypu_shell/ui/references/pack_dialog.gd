class_name PackDialog
extends ConfirmationDialog
## "Pack project…" (T-312, ADR 0032 point 7): writes the project with the files it links, to send or to archive, with `project.pack`, a
## job with its progress and Cancel. Three forms: one ZIP file, a folder, or a single project file with everything in it. What could not
## be packed is listed with its reason. The project the user works in is not changed.

## The pack is written. `summary` is the status-bar line.
signal packed(result: Dictionary, summary: String)

const ZIP := "zip"
const FOLDER := "folder"
const SINGLE := "single"
const FORMS: Array[String] = [ZIP, FOLDER, SINGLE]
const EXTENSIONS := {ZIP: "zip", SINGLE: "coypub"}
const JOB := "pack"
const EXISTS_KEY := "reference.pack_exists"  # the backend's refusal to replace a file unasked
const WIDTH_PX := 680
const LEFT_OUT_HEIGHT_PX := 110.0

var _store: ReferenceStore
var _forms := {}  # form -> CheckBox
var _path: LineEdit
var _browse: Button
var _error: Label
var _summary: Label
var _left_out: ItemList
var _progress_row: HBoxContainer
var _progress: ProgressBar
var _cancel_job: Button
var _show: Button
var _file_dialog: FileDialog
var _replace: ConfirmationDialog
var _agreed := ""  # the file the system's own dialog has already asked about
var _busy := false
var _written := ""


func _init(store: ReferenceStore) -> void:
	_store = store
	name = "PackDialog"
	title = tr("Pack project")
	visible = false
	exclusive = true
	dialog_hide_on_ok = false
	dialog_close_on_escape = true
	ok_button_text = tr("Pack", "to write a project pack")
	cancel_button_text = tr("Close")
	min_size = Vector2i(WIDTH_PX, 0)
	_build()
	confirmed.connect(run_pack)


func _ready() -> void:
	Backend.job_progress.connect(_on_job_progress)


# --- static helpers (pure; unit-tested) ------------------------------------------------------------------

## What each form is, for the choice: its name, and in one sentence whom it is for.
static func form_texts() -> Dictionary:
	return {
		ZIP: [TranslationServer.translate("One ZIP file"),
			TranslationServer.translate("The project and its linked files in one file, to send or to archive. The one who gets it unpacks it and opens the project.")],
		FOLDER: [TranslationServer.translate("A folder"),
			TranslationServer.translate("The same in a new or empty folder, for a shared drive.")],
		SINGLE: [TranslationServer.translate("A single project file"),
			TranslationServer.translate("Everything is embedded in one project file. It needs no folder beside it, but it can be very large.")],
	}


## `path` for the form `form`: its ending is swapped, and a folder has none.
static func path_for(path: String, form: String) -> String:
	var base := path.get_basename() if path.get_extension().to_lower() in EXTENSIONS.values() else path
	return "%s.%s" % [base, EXTENSIONS[form]] if EXTENSIONS.has(form) else base


## Why the pack cannot be written to `path`, or "".
static func path_refusal(path: String, form: String) -> String:
	if path.is_empty():
		return TranslationServer.translate("Choose where to write the pack first.")
	if not path.is_absolute_path() or path.begins_with("res://") or path.begins_with("user://"):
		return TranslationServer.translate("Enter the full path, including its folder.")
	if EXTENSIONS.has(form) and path.get_extension().to_lower() != EXTENSIONS[form]:
		return TranslationServer.translate("The file name must end in .%s.") % EXTENSIONS[form]
	return ""


## The sentence about a finished pack.
static func summary_of(result: Dictionary) -> String:
	# The project file and the pack's own list belong to no source.
	var linked := (result.get("files", []) as Array).filter(func(file: Dictionary) -> bool: return not String(file.get("source_id", "")).is_empty()).size()
	return TranslationServer.translate("Packed: %s with %s, %s.") % [
		String(result.get("path", "")).replace("\\", "/").trim_suffix("/").get_file(),
		TranslationServer.translate_plural("%s linked file", "%s linked files", linked) % Fmt.count(linked),
		ReferenceText.size(int(result.get("bytes", 0))),
	]


# --- dialog -----------------------------------------------------------------------------------------------

func form() -> String:
	for id: String in FORMS:
		if (_forms[id] as CheckBox).button_pressed:
			return id
	return ZIP


func form_choice(id: String) -> CheckBox:
	return _forms[id]


func path_field() -> LineEdit:
	return _path


func error_text() -> String:
	return _error.text if _error.visible else ""


func summary_text() -> String:
	return _summary.text if _summary.visible else ""


## The files that were left out, as the list shows them.
func left_out_texts() -> PackedStringArray:
	var texts := PackedStringArray()
	for index in _left_out.item_count:
		texts.append(_left_out.get_item_text(index))
	return texts


func cancel_job_button() -> Button:
	return _cancel_job


func show_button() -> Button:
	return _show


func open() -> void:
	prepare()
	popup_centered(Vector2i(WIDTH_PX, 0))
	get_ok_button().grab_focus()


## [method open] without showing the window: a target beside the project, or in the documents folder.
func prepare() -> void:
	_show_result({})
	_say("")
	_agreed = ""
	var project := _store.project_path().replace("\\", "/")
	var folder := project.get_base_dir() if not project.is_empty() else OS.get_system_dir(OS.SYSTEM_DIR_DOCUMENTS)
	var stem := project.get_file().get_basename() if not project.is_empty() else tr("project", "file name")
	_path.text = path_for(folder.path_join("%s_pack" % stem), form())


## Coroutine: checks the target, writes the pack and shows what is in it. Resolves to the store's outcome. A file that is there already is
## replaced only with `overwrite`: without it the dialog asks first.
func run_pack(overwrite := false) -> Dictionary:
	if _busy:
		return {"ok": false, "note": ""}
	_show_result({})
	var path := _path.text.strip_edges()
	var refusal := path_refusal(path, form())
	_say(refusal)
	if not refusal.is_empty():
		return {"ok": false, "note": refusal}
	_set_busy(true)
	var done := await _store.pack(path, form(), overwrite or path == _agreed)
	_set_busy(false)
	if String(done["key"]) == EXISTS_KEY:
		_ask_replace(path)
		return done
	if not bool(done["ok"]):
		_say(String(done["note"]))
		return done
	_agreed = ""  # the next pack to the same file asks again
	_show_result(done["result"])
	packed.emit(done["result"], summary_of(done["result"]))
	return done


## The question about a file that is there already.
func replace_dialog() -> ConfirmationDialog:
	return _replace


func _ask_replace(path: String) -> void:
	_replace.dialog_text = tr("%s exists. Replace it?") % path.get_file()
	_replace.popup_centered()


func _show_result(result: Dictionary) -> void:
	_summary.visible = not result.is_empty()
	_written = String(result.get("path", ""))
	_show.visible = not result.is_empty()
	_left_out.clear()
	var missing: Array = result.get("left_out", [])
	_left_out.visible = not missing.is_empty()
	if not result.is_empty():
		_summary.text = summary_of(result)
		if not missing.is_empty():
			_summary.text += " " + tr_n("%s file is not in the pack. Whoever opens it will miss it:", "%s files are not in the pack. Whoever opens it will miss them:", missing.size()) \
				% Fmt.count(missing.size())
		_summary.theme_type_variation = &"WarningLabel" if not missing.is_empty() else &""
	for entry: Dictionary in missing:
		var reason := ReferenceText.reason(String(entry.get("reason_key", "")), Messages.text("", {}, String(entry.get("message", ""))))
		_left_out.add_item(tr("%s: %s") % [String(entry.get("name", "")), reason], null, false)
		_left_out.set_item_tooltip(_left_out.item_count - 1, reason)
	_fit.call_deferred()


func _on_job_progress(job: String, progress: Dictionary) -> void:
	if _busy and job == _store.job_of(JOB):
		var known: Variant = progress.get("total")
		var total := float(known) if known != null else 0.0
		_progress.indeterminate = total <= 0.0
		_progress.value = float(progress.get("done", 0.0)) / total if total > 0.0 else 0.0


func _set_busy(busy: bool) -> void:
	_busy = busy
	get_ok_button().disabled = busy
	get_cancel_button().disabled = busy
	_progress_row.visible = busy
	_progress.indeterminate = true
	_path.editable = not busy
	_browse.disabled = busy
	for choice: CheckBox in _forms.values():
		choice.disabled = busy
	_fit.call_deferred()


func _say(sentence: String) -> void:
	_error.text = sentence
	_error.visible = not sentence.is_empty()
	_fit.call_deferred()


## Shrinks the dialog to its rows after one is shown or hidden, and centres it again.
func _fit() -> void:
	if not visible:
		return
	size = Vector2i(WIDTH_PX, 0)
	reset_size()
	var area := Vector2i(get_tree().root.get_visible_rect().size)
	position = Vector2i(maxi((area.x - size.x) / 2, 0), maxi((area.y - size.y) / 2, 0))


func _build() -> void:
	var column := VBoxContainer.new()
	column.add_theme_constant_override(&"separation", 8)
	add_child(column)
	column.add_child(_wrapped("Hint", &"", WIDTH_PX - 40, tr("Writes a copy of the project together with the files it links. Your own project is not changed.")))
	var group := ButtonGroup.new()
	var texts := form_texts()
	for id: String in FORMS:
		var choice := CheckBox.new()
		choice.name = "Form_" + id
		choice.text = texts[id][0]
		choice.button_group = group
		choice.button_pressed = id == ZIP
		choice.toggled.connect(func(on: bool) -> void:
			if on:
				_path.text = path_for(_path.text.strip_edges(), id))
		column.add_child(choice)
		_forms[id] = choice
		var indent := MarginContainer.new()
		indent.add_theme_constant_override(&"margin_left", 30)
		indent.add_child(_wrapped("About_" + id, &"HintLabel", WIDTH_PX - 70, texts[id][1]))
		column.add_child(indent)
	var row := HBoxContainer.new()
	row.add_theme_constant_override(&"separation", 8)
	column.add_child(row)
	var caption := Label.new()
	caption.text = tr("Write to")
	row.add_child(caption)
	_path = LineEdit.new()
	_path.name = "Path"
	_path.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	row.add_child(_path)
	_browse = Button.new()
	_browse.text = tr("Browse…")
	_browse.pressed.connect(_on_browse_pressed)
	row.add_child(_browse)
	_progress_row = HBoxContainer.new()
	_progress_row.visible = false
	_progress = ProgressBar.new()
	_progress.max_value = 1.0
	_progress.step = 0.0
	_progress.show_percentage = false
	_progress.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_progress.size_flags_vertical = Control.SIZE_SHRINK_CENTER
	_progress.custom_minimum_size = Vector2(0, 12)
	_progress_row.add_child(_progress)
	_cancel_job = Button.new()
	_cancel_job.name = "CancelJob"
	_cancel_job.text = tr("Cancel")
	_cancel_job.tooltip_text = tr("Stop packing; nothing is written.")
	_cancel_job.pressed.connect(func() -> void: _store.cancel(JOB))
	_progress_row.add_child(_cancel_job)
	column.add_child(_progress_row)
	_error = _wrapped("Error", &"ErrorLabel", WIDTH_PX - 40, "")
	_error.visible = false
	column.add_child(_error)
	_summary = _wrapped("Summary", &"", WIDTH_PX - 40, "")
	_summary.visible = false
	column.add_child(_summary)
	_left_out = ItemList.new()
	_left_out.name = "LeftOut"
	_left_out.custom_minimum_size = Vector2(0, LEFT_OUT_HEIGHT_PX)
	_left_out.visible = false
	column.add_child(_left_out)
	_show = Button.new()
	_show.name = "Show"
	_show.text = tr("Show in folder")
	_show.size_flags_horizontal = Control.SIZE_SHRINK_BEGIN
	_show.visible = false
	_show.pressed.connect(func() -> void: ReferencesPanel.show_file(_written))
	column.add_child(_show)
	_replace = ConfirmationDialog.new()
	_replace.name = "Replace"
	_replace.title = tr("Replace the file?")
	_replace.ok_button_text = tr("Replace")
	_replace.confirmed.connect(func() -> void: run_pack(true))
	add_child(_replace)


func _on_browse_pressed() -> void:
	if _file_dialog == null:
		_file_dialog = FileDialog.new()
		_file_dialog.access = FileDialog.ACCESS_FILESYSTEM
		_file_dialog.use_native_dialog = true
		_file_dialog.title = tr("Where to write the pack")
		_file_dialog.file_selected.connect(_on_file_picked)
		_file_dialog.dir_selected.connect(func(path: String) -> void: _path.text = path)
		add_child(_file_dialog)
	_file_dialog.clear_filters()
	if form() == FOLDER:
		_file_dialog.file_mode = FileDialog.FILE_MODE_OPEN_DIR
	else:
		_file_dialog.file_mode = FileDialog.FILE_MODE_SAVE_FILE
		_file_dialog.add_filter("*.%s" % EXTENSIONS[form()], String(form_texts()[form()][0]))
	var folder := _path.text.strip_edges().get_base_dir()
	if DirAccess.dir_exists_absolute(folder):
		_file_dialog.current_dir = folder
	_file_dialog.popup_centered_ratio(0.6)


func _on_file_picked(path: String) -> void:
	_path.text = path_for(path, form())
	_agreed = path if _path.text == path else ""  # another ending is another file, which nobody was asked about


static func _wrapped(node_name: String, variation: StringName, width: float, text: String) -> Label:
	var label := Label.new()
	label.name = node_name
	label.text = text
	label.theme_type_variation = variation
	label.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	label.custom_minimum_size = Vector2(width, 0)
	return label
