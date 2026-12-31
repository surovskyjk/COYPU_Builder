class_name SheetPropertiesDialog
extends ConfirmationDialog
## "Sheet properties…" (T-258, contract 8): a sheet's title-block fields and its revision rows, sent by `sheet.set`.
##
## - [method open] reads the sheet with `sheet.get`; its template's user fields (`drawing.templates`, by the sheet's template hash) are
##   the editable fields, each a line labelled as the template labels it. The fields the backend derives are shown read-only beside them:
##   the title, the number, the revision and the date of issue (the newest revision row's), and the set.
## - The revision rows are edited in place: each row's revision, date (YYYY-MM-DD), description and author, with Remove; Add revision
##   appends a row dated today. The backend keeps the rows in the order sent, the newest last, as the revision table reads them.
## - Apply sends `sheet.set` with every field of the sheet (the edited ones, an emptied one left out, and the fields the template does
##   not list kept as they were) and the rows. A refusal keeps the dialog open with its reason; success closes it, and the document
##   revision it makes has the session read the list again and compose the shown sheet.

## `sheet.set` was answered for `sheet_id`.
signal applied(sheet_id: String)

const WIDTH_PX := 680
const REV_MAX_CHARS := 16
const FIELD_MAX_CHARS := 500
## The keys of a revision row, as `sheet.set` takes them, in the order of its editors.
const ROW_KEYS: Array[String] = ["rev", "date", "description", "by"]
const ROW_WIDTHS: Array[float] = [60.0, 110.0, 300.0, 120.0]
const DATE_PATTERN := "^[0-9]{4}-[0-9]{2}-[0-9]{2}$"

var _session: SheetsSession
var _sheet_id := ""
var _sheet: Dictionary = {}
var _field_grid: GridContainer
var _derived_grid: GridContainer
var _rows_box: VBoxContainer
var _error: Label
var _fields := {}  # key -> LineEdit
var _rows: Array[Dictionary] = []  # each {"rev", "date", "description", "by"}: LineEdit


func _init() -> void:
	name = "SheetPropertiesDialog"
	title = tr("Sheet properties")
	ok_button_text = tr("Apply")
	cancel_button_text = tr("Cancel")
	dialog_hide_on_ok = false
	exclusive = true
	min_size = Vector2i(WIDTH_PX, 0)
	_build()
	confirmed.connect(func() -> void: apply())


func setup(session: SheetsSession) -> void:
	_session = session


# --- static helpers (pure; unit-tested) ------------------------------------------------------------------

## The `sheet.set` params of a sheet from the dialog's form: `fields` (key -> text, the edited user fields) over `kept` (the sheet's
## other fields), and `revisions` (each a dictionary of `rev`, `date`, `description`, `by`). An empty field is left out. Returns
## `{"ok": true, "params": {...}}` or `{"ok": false, "error": sentence}`.
static func build_params(sheet_id: String, kept: Dictionary, fields: Dictionary, revisions: Array) -> Dictionary:
	var merged := {}
	for key: Variant in kept:
		merged[String(key)] = String(kept[key])
	for key: Variant in fields:
		var value := String(fields[key]).strip_edges()
		if value.is_empty():
			merged.erase(String(key))
		else:
			merged[String(key)] = value
	var pattern := RegEx.create_from_string(DATE_PATTERN)
	var rows: Array = []
	for index in revisions.size():
		var row: Dictionary = revisions[index]
		var rev := String(row.get("rev", "")).strip_edges()
		var date := String(row.get("date", "")).strip_edges()
		if rev.is_empty() or rev.length() > REV_MAX_CHARS:
			return {"ok": false, "error": TranslationServer.translate("Revision row %d: give the revision in 1 to %d characters.") % [index + 1, REV_MAX_CHARS]}
		if pattern.search(date) == null:
			return {"ok": false, "error": TranslationServer.translate("Revision row %d: give the date as YYYY-MM-DD.") % (index + 1)}
		rows.append({"rev": rev, "date": date, "description": String(row.get("description", "")).strip_edges(),
			"by": String(row.get("by", "")).strip_edges()})
	return {"ok": true, "params": {"sheet_id": sheet_id, "fields": merged, "revisions": rows}}


## The read-only rows of a sheet's derived fields, as [label, value] pairs: its title, number, newest revision and date of issue, and
## its set's name.
static func derived_rows(sheet: Dictionary, set_name: String) -> Array:
	var revisions: Array = sheet.get("revisions", [])
	var latest: Dictionary = revisions[-1] if not revisions.is_empty() and revisions[-1] is Dictionary else {}
	return [
		[TranslationServer.translate("Title"), String(sheet.get("title", ""))],
		[TranslationServer.translate("Number"), str(int(sheet.get("number", 0)))],
		[TranslationServer.translate("Revision"), String(latest.get("rev", ""))],
		[TranslationServer.translate("Date of issue"), String(latest.get("date", ""))],
		[TranslationServer.translate("Set", "sheet set"), set_name],
	]


# --- dialog -----------------------------------------------------------------------------------------------

## Coroutine: reads `sheet_id` and shows its fields and rows.
func open(sheet_id: String) -> void:
	_sheet_id = sheet_id
	_error.visible = false
	if _session == null or sheet_id.is_empty():
		return
	var reply := await _session.send("sheet.get", {"sheet_id": sheet_id})
	if reply == null or reply.type != "res":
		_show_error(Messages.of_error(reply.error) if reply != null else tr("The sheet could not be read."))
		popup_centered(Vector2i(WIDTH_PX, 0))
		return
	_sheet = reply.result
	if _session.templates("sheet").is_empty():
		await _session.refresh_templates()
	_fill()
	popup_centered(Vector2i(WIDTH_PX, 0))


func sheet_id() -> String:
	return _sheet_id


## The editable fields by key.
func field_edits() -> Dictionary:
	return _fields


## The revision rows' editors, each {"rev", "date", "description", "by"}.
func revision_rows() -> Array[Dictionary]:
	return _rows


func derived_grid() -> GridContainer:
	return _derived_grid


func error_label() -> Label:
	return _error


## Appends a revision row, dated today, with the next number after the last one when it is a number.
func add_revision() -> void:
	var next := "1"
	if not _rows.is_empty():
		var last := (_rows[-1]["rev"] as LineEdit).text.strip_edges()
		if last.is_valid_int():
			next = str(int(last) + 1)
	var today := Time.get_date_string_from_system()
	var row := {}
	row[ROW_KEYS[0]] = next
	row[ROW_KEYS[1]] = today
	_add_row(row)


func remove_revision(index: int) -> void:
	if index < 0 or index >= _rows.size():
		return
	var row: Dictionary = _rows[index]
	_rows.remove_at(index)
	((row["rev"] as Control).get_parent() as Node).queue_free()


## Coroutine: sends `sheet.set` with the dialog's fields and rows.
func apply() -> IpcEnvelope:
	var fields := {}
	for key: Variant in _fields:
		fields[key] = (_fields[key] as LineEdit).text
	var kept: Dictionary = (_sheet.get("fields", {}) as Dictionary).duplicate()
	var rows: Array = []
	for row: Dictionary in _rows:
		rows.append({"rev": (row["rev"] as LineEdit).text, "date": (row["date"] as LineEdit).text,
			"description": (row["description"] as LineEdit).text, "by": (row["by"] as LineEdit).text})
	var built := build_params(_sheet_id, kept, fields, rows)
	if not bool(built.get("ok", false)):
		_show_error(String(built.get("error", "")))
		return null
	var reply := await _session.send("sheet.set", built["params"])
	if reply == null or reply.type != "res":
		_show_error(Messages.of_error(reply.error) if reply != null else tr("The calculation service did not answer."))
		return reply
	hide()
	applied.emit(_sheet_id)
	return reply


func _show_error(text: String) -> void:
	_error.text = text
	_error.visible = not text.is_empty()


func _fill() -> void:
	for child in _field_grid.get_children():
		child.queue_free()
	for child in _derived_grid.get_children():
		child.queue_free()
	for child in _rows_box.get_children():
		child.queue_free()
	_fields.clear()
	_rows.clear()
	var values: Dictionary = _sheet.get("fields", {})
	for spec: Dictionary in _user_fields():
		var key := String(spec.get("key", ""))
		var caption := Label.new()
		caption.text = String(spec.get("label", key))
		_field_grid.add_child(caption)
		var edit := LineEdit.new()
		edit.name = "Field_" + key.replace(".", "_")
		edit.max_length = FIELD_MAX_CHARS
		edit.text = String(values.get(key, ""))
		edit.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		_field_grid.add_child(edit)
		_fields[key] = edit
	var set_name := String(_session.sheet_set(String(_sheet.get("sheet_set_id", ""))).get("name", "")) if _session != null else ""
	for pair: Array in derived_rows(_sheet, set_name):
		var caption := Label.new()
		caption.text = String(pair[0])
		_derived_grid.add_child(caption)
		var value := LineEdit.new()
		value.text = String(pair[1])
		value.editable = false
		value.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		_derived_grid.add_child(value)
	for row: Variant in _sheet.get("revisions", []):
		if row is Dictionary:
			_add_row(row)


## The template's user fields of the sheet, each {key, label}, from `drawing.templates`.
func _user_fields() -> Array[Dictionary]:
	var found: Array[Dictionary] = []
	var template := String(_sheet.get("template", ""))
	for entry: Dictionary in _session.templates("sheet"):
		if String(entry.get("hash", "")) == template:
			for spec: Variant in entry.get("user_fields", []):
				if spec is Dictionary:
					found.append(spec)
	return found


func _add_row(values: Dictionary) -> void:
	var line := HBoxContainer.new()
	line.add_theme_constant_override(&"separation", 4)
	_rows_box.add_child(line)
	var editors := {}
	var keys := ROW_KEYS
	for index in keys.size():
		var edit := LineEdit.new()
		edit.text = String(values.get(keys[index], ""))
		edit.custom_minimum_size = Vector2(ROW_WIDTHS[index], 0)
		edit.max_length = REV_MAX_CHARS if keys[index] == "rev" else FIELD_MAX_CHARS
		if keys[index] == "description":
			edit.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		line.add_child(edit)
		editors[keys[index]] = edit
	var remove := Button.new()
	remove.text = tr("Remove")
	remove.tooltip_text = tr("Remove this revision row.")
	line.add_child(remove)
	_rows.append(editors)
	remove.pressed.connect(func() -> void: remove_revision(_rows.find(editors)))


func _build() -> void:
	var column := VBoxContainer.new()
	column.add_theme_constant_override(&"separation", 8)
	add_child(column)
	var fields_caption := Label.new()
	fields_caption.text = tr("Title block")
	fields_caption.theme_type_variation = &"HeaderSmall"
	column.add_child(fields_caption)
	var grids := HBoxContainer.new()
	grids.add_theme_constant_override(&"separation", 16)
	column.add_child(grids)
	_field_grid = GridContainer.new()
	_field_grid.name = "Fields"
	_field_grid.columns = 2
	_field_grid.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	grids.add_child(_field_grid)
	_derived_grid = GridContainer.new()
	_derived_grid.name = "Derived"
	_derived_grid.columns = 2
	_derived_grid.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_derived_grid.tooltip_text = tr("These fields come from the sheet, its set and its revision rows.")
	grids.add_child(_derived_grid)
	var rows_caption := Label.new()
	rows_caption.text = tr("Revisions: revision, date (YYYY-MM-DD), description, by; the newest last")
	rows_caption.theme_type_variation = &"HeaderSmall"
	column.add_child(rows_caption)
	_rows_box = VBoxContainer.new()
	_rows_box.name = "Revisions"
	column.add_child(_rows_box)
	var add := Button.new()
	add.name = "AddRevision"
	add.text = tr("Add revision")
	add.size_flags_horizontal = Control.SIZE_SHRINK_BEGIN
	add.pressed.connect(add_revision)
	column.add_child(add)
	_error = Label.new()
	_error.name = "Error"
	_error.theme_type_variation = &"ErrorLabel"
	_error.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_error.custom_minimum_size = Vector2(WIDTH_PX - 40, 0)
	_error.visible = false
	column.add_child(_error)
