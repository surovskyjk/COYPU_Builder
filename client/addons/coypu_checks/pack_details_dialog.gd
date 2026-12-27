class_name PackDetailsDialog
extends AcceptDialog
## "Pack details…" of the Checks group's rule-pack menu (T-266, contract 3): the active pack's description, each limit with its value
## as the pack writes it and its source, and each gauge outline by name with its source. A source is a reference (a document, its
## edition and the article, table, figure or annex), or "typical value" for a value no cited source gives; a row's tooltip holds the
## whole reference and the entry's note. Read-only: the pack is read with `rules.details` ([ChecksSession.pack_details]) and nothing
## is changed. Copy puts the rows on the clipboard, tab-separated, for a spreadsheet.

const WIDTH_PX := 760
const HEIGHT_PX := 520
const VALUE_COLUMN_PX := 110
const KEY_COLUMN_PX := 230
const COLUMNS := 3
const COPY_ACTION := &"copy"
## The `sources` key of a gauge is its name after this prefix (ADR 0030): an identifier, shown as the pack writes it.
const GAUGES_PREFIX := "gauges."

## `func(text: String) -> void`: where Copy puts its text. Tests replace it; the clipboard otherwise.
var copier: Callable

var _details := {}
var _intro: Label
var _description: Label
var _tree: Tree
var _copy: Button
var _error: Label


func _init() -> void:
	title = tr("Pack details")
	ok_button_text = tr("Close")
	exclusive = true
	min_size = Vector2i(WIDTH_PX, HEIGHT_PX)
	_build()


## Shows the `rules.details` reply `details`.
func show_details(details: Dictionary) -> void:
	_details = details
	_error.visible = false
	_intro.text = tr("%s: its limits and gauges with their sources") % String(details.get("name", ""))
	_description.text = String(details.get("description", ""))
	_description.visible = not _description.text.is_empty()
	_fill()
	_copy.disabled = rows(details).is_empty()


## Shows a refusal instead of the details.
func show_error(text: String) -> void:
	_details = {}
	_tree.clear()
	_description.visible = false
	_error.text = text
	_error.visible = true
	_copy.disabled = true


func tree() -> Tree:
	return _tree


func copy_button() -> Button:
	return _copy


func description_text() -> String:
	return _description.text


## The rows the dialog shows and copies, in order: each limit, then each gauge, as
## `{key, value, source, note, typical}`; `source` is the reference, or "typical value".
static func rows(details: Dictionary) -> Array[Dictionary]:
	var out: Array[Dictionary] = []
	for limit: Dictionary in details.get("limits", []):
		out.append(_row(String(limit.get("key", "")), String(limit.get("text", "")), limit.get("source")))
	for gauge: Dictionary in details.get("gauges", []):
		var count := int(gauge.get("points", 0))
		var points := TranslationServer.translate_plural("%s point", "%s points", count) % Fmt.count(count)
		if bool(gauge.get("default", false)):
			points += " · " + TranslationServer.translate("default")
		out.append(_row(GAUGES_PREFIX + String(gauge.get("name", "")), points, gauge.get("source")))
	return out


## The text Copy puts on the clipboard: a header line, then one line per row, the fields separated by tabs.
static func clipboard_text(details: Dictionary) -> String:
	var lines := PackedStringArray()
	lines.append("\t".join(PackedStringArray([
		TranslationServer.translate("Entry"), TranslationServer.translate("Value"), TranslationServer.translate("Source"),
		TranslationServer.translate("Note"),
	])))
	for row: Dictionary in rows(details):
		lines.append("\t".join(PackedStringArray([
			_cell(row["key"]), _cell(row["value"]), _cell(row["source"]), _cell(row["note"]),
		])))
	return "\n".join(lines) + "\n"


## A row's tooltip: the whole reference (or "typical value") and the note.
static func row_tooltip(row: Dictionary) -> String:
	var lines := PackedStringArray([String(row["key"])])
	if not String(row["source"]).is_empty():
		lines.append(TranslationServer.translate("Source: %s") % String(row["source"]))
	else:
		lines.append(TranslationServer.translate("The pack names no source for it"))
	if not String(row["note"]).is_empty():
		lines.append(String(row["note"]))
	return "\n".join(lines)


func copy_rows() -> void:
	var text := clipboard_text(_details)
	if copier.is_valid():
		copier.call(text)
	else:
		DisplayServer.clipboard_set(text)
	EventBus.status_message.emit(copied_text(rows(_details).size()))


## The status line after Copy, for `count` rows.
static func copied_text(count: int) -> String:
	return TranslationServer.translate_plural("Copied %s row of the pack", "Copied %s rows of the pack", count) % Fmt.count(count)


static func _row(key: String, value: String, source: Variant) -> Dictionary:
	var entry: Dictionary = source if source is Dictionary else {}
	var typical := bool(entry.get("typical", false))
	var reference := String(entry.get("ref", ""))
	var shown := TranslationServer.translate("typical value") if typical else reference
	if typical and not reference.is_empty():
		shown = "%s (%s)" % [shown, reference]
	return {"key": key, "value": value, "source": shown, "note": String(entry.get("note", "")), "typical": typical}


static func _cell(value: Variant) -> String:
	return String(value).replace("\t", " ").replace("\n", " ")


func _fill() -> void:
	_tree.clear()
	var root := _tree.create_item()
	for row: Dictionary in rows(_details):
		var item := _tree.create_item(root)
		item.set_text(0, String(row["key"]))
		item.set_text(1, String(row["value"]))
		item.set_text(2, String(row["source"]))
		var tip := row_tooltip(row)
		for column in COLUMNS:
			item.set_tooltip_text(column, tip)
		if bool(row["typical"]):
			item.set_custom_color(2, ThemeText.colour(_tree, ThemeText.MUTED))


func _build() -> void:
	var box := VBoxContainer.new()
	box.name = "Body"
	box.add_theme_constant_override(&"separation", 6)
	add_child(box)
	_intro = Label.new()
	_intro.name = "Intro"
	_intro.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	box.add_child(_intro)
	_description = Label.new()
	_description.name = "Description"
	_description.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	box.add_child(_description)
	_error = Label.new()
	_error.name = "Error"
	_error.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_error.visible = false
	box.add_child(_error)
	_tree = Tree.new()
	_tree.name = "Entries"
	_tree.columns = COLUMNS
	_tree.hide_root = true
	_tree.column_titles_visible = true
	_tree.set_column_title(0, tr("Entry"))
	_tree.set_column_title(1, tr("Value"))
	_tree.set_column_title(2, tr("Source"))
	_tree.set_column_expand(0, false)
	_tree.set_column_custom_minimum_width(0, KEY_COLUMN_PX)
	_tree.set_column_expand(1, false)
	_tree.set_column_custom_minimum_width(1, VALUE_COLUMN_PX)
	_tree.set_column_clip_content(2, true)
	_tree.size_flags_vertical = Control.SIZE_EXPAND_FILL
	_tree.custom_minimum_size = Vector2(0.0, 360.0)
	box.add_child(_tree)
	var note := Label.new()
	note.name = "Note"
	note.text = tr("Read-only. A typical value is one no cited source gives: check it before relying on it.")
	note.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	box.add_child(note)
	_copy = add_button(tr("Copy"), false, COPY_ACTION)
	_copy.name = "Copy"
	_copy.tooltip_text = tr("Copy the rows to the clipboard, tab-separated, for a spreadsheet")
	_copy.disabled = true
	custom_action.connect(func(action: StringName) -> void:
		if action == COPY_ACTION:
			copy_rows())
