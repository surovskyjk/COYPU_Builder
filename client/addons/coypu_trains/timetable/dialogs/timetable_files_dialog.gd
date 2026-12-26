class_name TimetableFilesDialog
extends TimetableDialog
## Import… and Export… of a timetable (T-311): the CSV or XLSX tables of the two printed forms and a GTFS feed both ways, and a PDF to print. An
## import into the open timetable tells what it added, changed and deleted, asks before it deletes anything, and lists each cell it could not read.

## A timetable was read from a file.
signal imported(timetable_id: String)

const FORMATS: Array[String] = ["xlsx", "csv", "gtfs", "pdf"]
const FORMS: Array[String] = ["all", "line", "vehicle"]
const ENDINGS := {"xlsx": ".xlsx", "csv": ".csv", "gtfs": ".zip", "pdf": ".pdf"}

const READ_TYPES := "*.xlsx, *.csv, *.zip, *.txt"

var _importing := false
var _line := ""
var _day := ""
var _format := option()
var _form := option()
var _lines := option()
var _days := option()
var _path := LineEdit.new()
var _replace := CheckBox.new()
var _skipped := ItemList.new()
var _files := FileDialog.new()
var _done := false
var _confirmed := ""  # the path the user agreed to replace
var _looked := ""  # the path of the import whose name and origin are known
var _chosen := false  # the user set where to read it, so the file does not
var _agreed := ""  # the path whose deletions the user agreed to


func _init() -> void:
	super()
	name = "TimetableFilesDialog"
	for format: Array in [[tr("Workbook (XLSX)")], [tr("Table (CSV)")], [tr("Open exchange format (GTFS)")], [tr("PDF to print")]]:
		_format.add_item(format[0])
	for form: Array in [[tr("Both timetables")], [tr("Line timetable")], [tr("Vehicle timetable")]]:
		_form.add_item(form[0])
	add_field(tr("Format"), _format)
	add_field(tr("Contents"), _form)
	add_field(tr("Lines"), _lines)
	add_field(tr("Days", "timetable"), _days)
	var row := HBoxContainer.new()
	_path.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_path.text_changed.connect(func(_text: String) -> void: _forget())
	_replace.toggled.connect(func(_on: bool) -> void:
		_chosen = true
		_ask_again())
	row.add_child(_path)
	var browse := Button.new()
	browse.text = tr("Browse…")
	browse.pressed.connect(func() -> void: _files.popup_centered_ratio(0.6))
	row.add_child(browse)
	add_field(tr("File"), row)
	register_text_enter(_path)
	_replace.text = tr("Read it into the open timetable")
	_replace.tooltip_text = tr("The file's trips and duties take the place of those with their numbers. What the file does not hold stays: other lines, directions and days.")
	_skipped.custom_minimum_size.y = 170.0
	_skipped.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
	_body.add_child(_replace)
	_body.move_child(_replace, 1)
	_body.add_child(_skipped)
	_files.access = FileDialog.ACCESS_FILESYSTEM
	_files.file_selected.connect(_on_file)
	add_child(_files)
	_format.item_selected.connect(func(_index: int) -> void: _follow_format())


func path_field() -> LineEdit:
	return _path


func format_option() -> OptionButton:
	return _format


func open_import() -> void:
	_open(true)
	title = tr("Import a timetable")
	ok_button_text = tr("Import")
	_replace.set_pressed_no_signal(false)
	_replace.visible = store.data != null
	_files.title = tr("Choose the file to read")
	_files.file_mode = FileDialog.FILE_MODE_OPEN_FILE
	_files.filters = PackedStringArray(["%s ; %s" % [READ_TYPES, tr("Timetables")]])
	tell(tr("Reads the tables Export writes, also after a spreadsheet program changed them, and GTFS feeds."))
	popup_here()


func open_export(line_id: String, day: String) -> void:
	_line = line_id
	_day = day
	_open(false)
	title = tr("Export the timetable")
	ok_button_text = tr("Export")
	_replace.visible = false
	for choice: Array in [[_lines, tr("All lines"), tr("Only line %s") % store.data.line_of(line_id).get("number", ""), line_id],
			[_days, tr("Every day type"), tr("Only day type %s") % day, day]]:
		var button: OptionButton = choice[0]
		button.clear()
		button.add_item(choice[1])
		button.set_item_metadata(0, "")
		if not String(choice[3]).is_empty():
			button.add_item(choice[2])
			button.set_item_metadata(1, choice[3])
		button.select(0)
	_files.title = tr("Where to write the timetable")
	_files.file_mode = FileDialog.FILE_MODE_SAVE_FILE
	_follow_format()
	tell("")
	popup_here()


func _open(importing: bool) -> void:
	_importing = importing
	_done = false
	_forget()
	_chosen = false
	_path.text = ""
	get_ok_button().visible = true
	cancel_button_text = tr("Cancel")
	for control: Control in [_format, _form, _lines, _days]:
		control.visible = not importing
		(_grid.get_child(control.get_index() - 1) as Control).visible = not importing


func format() -> String:
	return FORMATS[maxi(_format.selected, 0)]


func _follow_format() -> void:
	if _importing:
		return
	# A feed always holds both timetables of every line.
	for control: OptionButton in [_form, _lines, _days]:
		control.disabled = format() == "gtfs"
	_files.filters = PackedStringArray(["*%s ; %s" % [ENDINGS[format()], _format.get_item_text(maxi(_format.selected, 0))]])
	var path := _path.text.strip_edges()
	if not path.is_empty():
		_path.text = path.get_basename() + ENDINGS[format()]
		_confirmed = ""


func _forget() -> void:
	_skipped.visible = false
	_confirmed = ""
	_looked = ""
	_ask_again()


## What an import would delete is asked anew.
func _ask_again() -> void:
	_agreed = ""
	if _importing and not _done:
		ok_button_text = tr("Import")


func _on_file(path: String) -> void:
	_path.text = path
	_forget()
	if _importing:
		await _look(path)
	else:
		_confirmed = path  # the file dialog asked before


## Coroutine. Tells what the file holds. An export of the open timetable is read into it, unless the user chose otherwise.
func _look(path: String) -> bool:
	var found := await store.result_of("timetable.import", {"path": path, "format": "auto", "dry_run": true})
	if _path.text.strip_edges() != path:
		return false  # another file was chosen meanwhile
	if found.has("error"):
		refuse(String(found["error"]))
		return false
	refuse("")
	_looked = path
	if not _chosen and _replace.visible:
		_replace.set_pressed_no_signal(bool(found.get("from_export", false)) and String(found["name"]) == store.data.name)
	tell(tr("The file holds %s: %s.") % [found["name"], parts_text(found)])
	return true


func _submit() -> bool:
	if _done:
		return true
	var path := _path.text.strip_edges()
	if not path.is_absolute_path():
		refuse(tr("Choose a file."))
		return false
	return await _import(path) if _importing else await _export(path)


func _import(path: String) -> bool:
	if _looked != path:
		var was := _replace.button_pressed
		if not await _look(path):
			return false
		if _replace.button_pressed != was:
			popup_here()
			return false  # the user sees first where a typed path would be read into
	var params := {"path": path, "format": "auto"}
	var into := _replace.visible and _replace.button_pressed
	if into:
		params["id"] = store.data.id
		if _agreed != path:
			var would := await store.result_of("timetable.import", params.merged({"dry_run": true}))
			if would.has("error"):
				refuse(String(would["error"]))
				return false
			if removes(would.get("changes", {})):
				_agreed = path
				tell(tr("This import deletes something. %s") % changes_text(would["changes"]))
				_list(would)
				ok_button_text = tr("Import and delete")
				popup_here()
				return false
	var found := await store.result_of("timetable.import", params)
	if found.has("error"):
		refuse(String(found["error"]))
		return false
	imported.emit(String(found["id"]))
	var text := read_text(found) if not into else tr("Read into %s. %s") % [found["name"], changes_text(found.get("changes", {}))]
	tell(text)
	EventBus.status_message.emit(text)
	_list(found)
	if not into and not _skipped.visible:
		return true
	_done = true
	ok_button_text = tr("Close")
	popup_here()
	return false


## Lists the cells that were not read, and what was read and changes nothing.
func _list(found: Dictionary) -> void:
	_skipped.clear()
	var texts := PackedStringArray()
	for note: Dictionary in found.get("notes", []):
		texts.append(Messages.ref_text(note))
	for row: Dictionary in found.get("skipped", []):
		texts.append(skipped_text(row))
	for text in texts:
		_skipped.set_item_tooltip(_skipped.add_item(text), text)
	_skipped.visible = not texts.is_empty()


static func parts_text(found: Dictionary) -> String:
	var lines := int(found["lines"])
	var trips := int(found["trips"])
	var blocks := int(found["blocks"])
	return ", ".join([TranslationServer.translate_plural("%s line", "%s lines", lines) % Fmt.count(lines),
		TranslationServer.translate_plural("%s trip", "%s trips", trips) % Fmt.count(trips),
		TranslationServer.translate_plural("%s duty", "%s duties", blocks) % Fmt.count(blocks)])


static func removes(changes: Dictionary) -> bool:
	return changes.values().any(func(part: Dictionary) -> bool: return int(part["removed"]) > 0)


## What an import adds, changes and deletes: "Added: 1 trip. Changed: none. Deleted: 2 trips (3, 5)."
static func changes_text(changes: Dictionary) -> String:
	var out := PackedStringArray()
	for verb: Array in [["added", TranslationServer.translate("Added: %s.")], ["changed", TranslationServer.translate("Changed: %s.")],
			["removed", TranslationServer.translate("Deleted: %s.")]]:
		var parts := PackedStringArray()
		for kind: String in ["lines", "stops", "trips", "blocks"]:
			var part: Dictionary = changes.get(kind, {})
			var count := int(part.get(verb[0], 0))
			if count > 0:
				parts.append(_count_text(kind, count) + (_names_text(part) if verb[0] == "removed" else ""))
		out.append(String(verb[1]) % (", ".join(parts) if not parts.is_empty() else String(TranslationServer.translate("nothing"))))
	return " ".join(out)


static func _count_text(kind: String, count: int) -> String:
	var text := ""
	match kind:
		"lines":
			text = TranslationServer.translate_plural("%s line", "%s lines", count)
		"stops":
			text = TranslationServer.translate_plural("%s stop", "%s stops", count)
		"trips":
			text = TranslationServer.translate_plural("%s trip", "%s trips", count)
		_:
			text = TranslationServer.translate_plural("%s duty", "%s duties", count)
	return text % Fmt.count(count)


static func _names_text(part: Dictionary) -> String:
	var names: Array = part.get("removed_names", [])
	if names.is_empty():
		return ""
	return " (%s%s)" % [", ".join(PackedStringArray(names)), ", …" if int(part["removed"]) > names.size() else ""]


static func read_text(found: Dictionary) -> String:
	var out := TranslationServer.translate("Read %s: %s.") % [found.get("name", ""), parts_text(found)]
	var left_out := int(found.get("skipped_count", 0))
	if left_out > 0:
		out += " " + TranslationServer.translate_plural("%s row or cell was not read:", "%s rows or cells were not read:", left_out) % Fmt.count(left_out)
	return out


static func skipped_text(row: Dictionary) -> String:
	var place := PackedStringArray()
	if not String(row.get("sheet", "")).is_empty():
		place.append(String(row["sheet"]))
	var line := int(row.get("line", 0))
	if line > 0 and int(row.get("column", 0)) > 0:
		place.append(TranslationServer.translate("cell %s") % (LineSheet.letters(int(row["column"]) - 1) + str(line)))
	elif line > 0:
		place.append(TranslationServer.translate("row %s") % Fmt.count(line))
	var reason := Messages.text(String(row["key"]), row.get("args", {}), String(row.get("message", "")))
	if bool(row.get("kept", false)):
		reason += ". " + String(TranslationServer.translate("The timetable keeps what it had."))
	return "%s: %s" % [", ".join(place), reason] if not place.is_empty() else reason


func _export(path: String) -> bool:
	if FileAccess.file_exists(path) and _confirmed != path:
		_confirmed = path
		refuse(tr("The file is there already. Export again to replace it."))
		return false
	var params := {"id": store.data.id, "path": path, "format": format(), "form": FORMS[maxi(_form.selected, 0)] if format() != "gtfs" else "all",
		"language": "cs" if TranslationServer.get_locale().to_lower().begins_with("cs") else "en", "overwrite": _confirmed == path}
	if format() != "gtfs" and not chosen(_lines).is_empty():
		params["line_id"] = _line
	if format() != "gtfs" and not chosen(_days).is_empty():
		params["day_type"] = _day
	var found := await store.result_of("timetable.export", params)
	if found.has("error"):
		refuse(String(found["error"]))
		return false
	var told := PackedStringArray([tr("The timetable was written: %s") % found["path"]])
	for ref: Dictionary in found.get("warning_refs", []):
		told.append(Messages.ref_text(ref))
	EventBus.status_message.emit(" ".join(told))
	return true
