class_name MarkDialog
extends ConfirmationDialog
## What a mark says (T-284, contract 4): the revision of a cloud, the text of a note, and the name, the shape and the target of a detail
## callout. [method open] takes the mark as [MarkTool] drew it or as `sheet.get` gives it, and OK gives it back with the values entered
## ([signal accepted]); [ViewportTool] sends it. A callout's target is a sheet of the shown sheet's set, and a viewport of it.

## OK was pressed: the mark with its values.
signal accepted(mark: Dictionary)

const WIDTH_PX := 460
const NOTE_HEIGHT_PX := 110.0

var _mark: Dictionary = {}
var _fetch := Callable()
var _wanted_viewport := ""
var _grid: GridContainer
var _rows := {}  # name -> [Label, Control]
var _revision: LineEdit
var _note: TextEdit
var _name: LineEdit
var _shape: OptionButton
var _sheet_choice: OptionButton
var _viewport_choice: OptionButton


func _init() -> void:
	name = "MarkDialog"
	ok_button_text = tr("OK")
	cancel_button_text = tr("Cancel")
	exclusive = true
	min_size = Vector2i(WIDTH_PX, 0)
	_grid = GridContainer.new()
	_grid.columns = 2
	_grid.add_theme_constant_override(&"h_separation", 12)
	_grid.add_theme_constant_override(&"v_separation", 8)
	add_child(_grid)
	_revision = LineEdit.new()
	_revision.max_length = 16
	_revision.placeholder_text = tr("The sheet's latest revision")
	_place_row("revision", tr("Revision"), _revision)
	_note = TextEdit.new()
	_note.custom_minimum_size = Vector2(0, NOTE_HEIGHT_PX)
	_place_row("note", tr("Note"), _note)
	_sheet_choice = _choice()
	_sheet_choice.tooltip_text = tr("The sheet that shows the detail, from this sheet's set.")
	_sheet_choice.item_selected.connect(func(_index: int) -> void:
		_wanted_viewport = ""
		_fill_viewports())
	_place_row("sheet", tr("Drawn on sheet"), _sheet_choice)
	_viewport_choice = _choice()
	_place_row("viewport", tr("Viewport"), _viewport_choice)
	_name = LineEdit.new()
	_name.max_length = 100
	_name.placeholder_text = tr("The detail's own name")
	_place_row("name", tr("Name"), _name)
	_shape = _choice()
	for entry: Array in [["rect", tr("Rectangle")], ["circle", tr("Circle")]]:
		_shape.add_item(String(entry[1]))
		_shape.set_item_metadata(_shape.item_count - 1, String(entry[0]))
	_place_row("shape", tr("Shape"), _shape)
	register_text_enter(_revision)
	register_text_enter(_name)
	confirmed.connect(func() -> void: accepted.emit(result()))


## Asks for the values of `mark`. `sheets` are the summaries of the set (`sheet_set.list`), and `fetch` is
## `func(sheet_id) -> Dictionary`, a coroutine giving a sheet as `sheet.get` does.
func open(mark: Dictionary, sheets: Array, fetch: Callable) -> void:
	_mark = mark.duplicate(true)
	_fetch = fetch
	var kind := String(mark.get("kind", ""))
	var titles := {"cloud": tr("Revision cloud"), "callout": tr("Detail callout"), "note": tr("Note")}
	title = String(titles.get(kind, ""))
	for row: String in _rows:
		var shown: bool = {"revision": "cloud", "note": "note"}.get(row, "callout") == kind
		for control: Control in _rows[row]:
			control.visible = shown
	var text := String(mark.get("text", ""))
	_revision.text = text
	_note.text = text
	_name.text = text
	_select(_shape, String(mark.get("shape", "rect")))
	_sheet_choice.clear()
	_add_choice(_sheet_choice, tr("None yet"), "")
	for summary: Variant in sheets:
		_add_choice(_sheet_choice, SheetList.sheet_label(summary), String((summary as Dictionary).get("id", "")))
	var target: Variant = mark.get("target_sheet")
	if target != null and not _select(_sheet_choice, String(target)):
		_add_choice(_sheet_choice, tr("A sheet the set does not hold"), String(target))
		_select(_sheet_choice, String(target))
	var viewport: Variant = mark.get("target_viewport")
	_wanted_viewport = String(viewport) if viewport != null else ""
	popup_centered(Vector2i(WIDTH_PX, 0))
	reset_size()
	var first: Dictionary = {"cloud": _revision, "note": _note, "callout": _sheet_choice}
	if first.has(kind):
		(first[kind] as Control).grab_focus()
	if kind == "callout":
		await _fill_viewports()


## The mark with the values entered.
func result() -> Dictionary:
	var out := _mark.duplicate(true)
	match String(_mark.get("kind", "")):
		"cloud":
			out["text"] = _revision.text.strip_edges()
		"note":
			out["text"] = _note.text.strip_edges().left(MarkTool.MAX_TEXT_CHARS)
		"callout":
			out["text"] = _name.text.strip_edges()
			out["shape"] = _metadata(_shape)
			var sheet := _metadata(_sheet_choice)
			var viewport := _metadata(_viewport_choice)
			out["target_sheet"] = sheet if not sheet.is_empty() else null
			out["target_viewport"] = viewport if not sheet.is_empty() and not viewport.is_empty() else null
	return out


func sheet_choice() -> OptionButton:
	return _sheet_choice


func viewport_choice() -> OptionButton:
	return _viewport_choice


func note_edit() -> TextEdit:
	return _note


func revision_edit() -> LineEdit:
	return _revision


func name_edit() -> LineEdit:
	return _name


## Coroutine: lists the viewports of the chosen sheet; the whole sheet stays the choice until one is picked.
func _fill_viewports() -> void:
	var sheet := _metadata(_sheet_choice)
	_viewport_choice.clear()
	_add_choice(_viewport_choice, tr("The whole sheet"), "")
	_viewport_choice.disabled = sheet.is_empty()
	if sheet.is_empty() or not _fetch.is_valid():
		return
	if not _wanted_viewport.is_empty():  # kept if OK comes before the answer
		_add_choice(_viewport_choice, _wanted_viewport, _wanted_viewport)
		_viewport_choice.select(1)
	var record: Dictionary = await _fetch.call(sheet)
	if _metadata(_sheet_choice) != sheet or record.is_empty():
		return
	_viewport_choice.clear()
	_add_choice(_viewport_choice, tr("The whole sheet"), "")
	for viewport: Variant in record.get("viewports", []):
		_add_choice(_viewport_choice, ViewportOptionsDialog.viewport_label(viewport), String((viewport as Dictionary).get("id", "")))
	_select(_viewport_choice, _wanted_viewport)


func _place_row(key: String, caption: String, control: Control) -> void:
	var label := Label.new()
	label.text = caption
	label.size_flags_vertical = Control.SIZE_SHRINK_CENTER
	_grid.add_child(label)
	control.name = key.capitalize().replace(" ", "")
	control.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_grid.add_child(control)
	_rows[key] = [label, control]


static func _choice() -> OptionButton:
	var choice := OptionButton.new()
	choice.fit_to_longest_item = false
	choice.clip_text = true
	choice.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
	choice.custom_minimum_size = Vector2(260, 0)
	return choice


static func _add_choice(choice: OptionButton, text: String, value: String) -> void:
	choice.add_item(text)
	choice.set_item_metadata(choice.item_count - 1, value)
	choice.set_item_tooltip(choice.item_count - 1, text)


static func _select(choice: OptionButton, value: String) -> bool:
	for index in choice.item_count:
		if String(choice.get_item_metadata(index)) == value:
			choice.select(index)
			return true
	return false


static func _metadata(choice: OptionButton) -> String:
	return String(choice.get_item_metadata(choice.selected)) if choice.selected >= 0 else ""
