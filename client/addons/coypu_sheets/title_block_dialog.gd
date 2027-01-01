class_name TitleBlockDialog
extends ConfirmationDialog
## "Title block…" (T-263, contract 1): the title-block values a sheet set gives all its sheets, sent by one `sheet_set.set_title_block`.
##
## - [method open] lists the user fields of the templates the set's sheets use (`drawing.templates`, by each sheet's template hash),
##   each once, labelled as its template labels it, with the set's value. A sheet's code is its own and is not listed. The date of issue
##   is listed too: a sheet with no revision row takes it.
## - Nothing is filled in for the user: a field left empty stays empty, and the sheets report it.
## - Apply sends every listed field, an emptied one as an empty value, which clears it. A refusal keeps the dialog open with its
##   reason; success closes it, and the document revision it makes has the session read the list again and compose the shown sheet.

## `sheet_set.set_title_block` was answered for `set_id`.
signal applied(set_id: String)

const WIDTH_PX := 540
const FIELD_MAX_CHARS := 500
## The sheet's own code, which a set does not give.
const CODE_FIELD := "sheet.code"
## The date of issue of a sheet with no revision row, which a set may give.
const DATE_FIELD := "sheet.date"
const DATE_PATTERN := "^[0-9]{4}-[0-9]{2}-[0-9]{2}$"

var _session: SheetsSession
var _set_id := ""
var _grid: GridContainer
var _note: Label
var _error: Label
var _fields := {}  # key -> LineEdit


func _init() -> void:
	name = "TitleBlockDialog"
	title = tr("Title block of the set")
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

## The fields the form lists for a set: the user fields of `templates` (each `hash` and `user_fields`) that the set's sheets use
## (`template_hashes`), each key once in the order first met, without the sheet's code; then the date of issue. Each is {key, label}.
static func form_fields(templates: Array[Dictionary], template_hashes: PackedStringArray) -> Array[Dictionary]:
	var found: Array[Dictionary] = []
	var seen := {}
	for template_hash: String in template_hashes:
		for entry: Dictionary in templates:
			if String(entry.get("hash", "")) != template_hash:
				continue
			for spec: Variant in entry.get("user_fields", []):
				if not spec is Dictionary:
					continue
				var key := String((spec as Dictionary).get("key", ""))
				if key.is_empty() or key == CODE_FIELD or seen.has(key):
					continue
				seen[key] = true
				found.append({"key": key, "label": String((spec as Dictionary).get("label", key))})
	found.append({"key": DATE_FIELD, "label": TranslationServer.translate("Date of issue (YYYY-MM-DD)")})
	return found


## The `sheet_set.set_title_block` params of the form: every listed field (key -> text), trimmed, an empty one sent empty so that it
## clears. Returns `{"ok": true, "params": {...}}` or `{"ok": false, "error": sentence}` for a date of issue that is not YYYY-MM-DD.
static func build_params(set_id: String, fields: Dictionary) -> Dictionary:
	var values := {}
	for key: Variant in fields:
		values[String(key)] = String(fields[key]).strip_edges()
	var date := String(values.get(DATE_FIELD, ""))
	if not date.is_empty() and RegEx.create_from_string(DATE_PATTERN).search(date) == null:
		return {"ok": false, "error": TranslationServer.translate("Give the date of issue as YYYY-MM-DD, or leave it empty.")}
	return {"ok": true, "params": {"sheet_set_id": set_id, "title_block": values}}


# --- dialog -----------------------------------------------------------------------------------------------

## Coroutine: shows the title block of `set_id`.
func open(set_id: String) -> void:
	_set_id = set_id
	_show_error("")
	if _session == null or set_id.is_empty():
		return
	if _session.templates("sheet").is_empty():
		await _session.refresh_templates()
	_fill()
	popup_centered(Vector2i(WIDTH_PX, 0))


func set_id() -> String:
	return _set_id


## The form's editors by field key.
func field_edits() -> Dictionary:
	return _fields


func error_label() -> Label:
	return _error


## Coroutine: sends `sheet_set.set_title_block` with the form.
func apply() -> IpcEnvelope:
	var fields := {}
	for key: Variant in _fields:
		fields[key] = (_fields[key] as LineEdit).text
	var built := build_params(_set_id, fields)
	if not bool(built.get("ok", false)):
		_show_error(String(built.get("error", "")))
		return null
	var reply := await _session.send("sheet_set.set_title_block", built["params"])
	if reply == null or reply.type != "res":
		_show_error(Messages.of_error(reply.error) if reply != null else tr("The calculation service did not answer."))
		return reply
	hide()
	applied.emit(_set_id)
	return reply


func _show_error(text: String) -> void:
	_error.text = text
	_error.visible = not text.is_empty()


func _fill() -> void:
	for child in _grid.get_children():
		child.queue_free()
	_fields.clear()
	var entry := _session.sheet_set(_set_id)
	var values: Dictionary = entry.get("fields", {})
	var hashes := PackedStringArray()
	for summary: Variant in entry.get("sheets", []):
		if summary is Dictionary:
			var template_hash := String((summary as Dictionary).get("template", ""))
			if not hashes.has(template_hash):
				hashes.append(template_hash)
	title = tr("Title block of %s") % String(entry.get("name", ""))
	for spec: Dictionary in form_fields(_session.templates("sheet"), hashes):
		var key := String(spec.get("key", ""))
		var caption := Label.new()
		caption.text = String(spec.get("label", key))
		_grid.add_child(caption)
		var edit := LineEdit.new()
		edit.name = "Field_" + key.replace(".", "_")
		edit.max_length = FIELD_MAX_CHARS
		edit.text = String(values.get(key, ""))
		edit.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		if key == DATE_FIELD:
			edit.placeholder_text = tr("YYYY-MM-DD")
			edit.tooltip_text = tr("The date of issue of a sheet that has no revision row.")
		_grid.add_child(edit)
		_fields[key] = edit


func _build() -> void:
	var column := VBoxContainer.new()
	column.add_theme_constant_override(&"separation", 8)
	add_child(column)
	_note = Label.new()
	_note.name = "Note"
	_note.text = tr("These values fill the title block of every sheet of the set. A sheet's own value wins; a field left empty stays empty and is reported.")
	_note.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_note.custom_minimum_size = Vector2(WIDTH_PX - 40, 0)
	column.add_child(_note)
	_grid = GridContainer.new()
	_grid.name = "Fields"
	_grid.columns = 2
	_grid.add_theme_constant_override(&"h_separation", 12)
	_grid.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	column.add_child(_grid)
	_error = Label.new()
	_error.name = "Error"
	_error.theme_type_variation = &"ErrorLabel"
	_error.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_error.custom_minimum_size = Vector2(WIDTH_PX - 40, 0)
	_error.visible = false
	column.add_child(_error)
