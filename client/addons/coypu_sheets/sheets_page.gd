class_name SheetsPage
extends Control
## The Sheets page (T-221 A, contract 3): it takes the 3D view's place ([method UiShell.show_view_page]) and holds the sheet list, the
## canvas and the issues strip. The canvas fills the page, so the paper may be panned under the cards that float over it (Sandbox); the
## list and the strip keep inside the page's free area ([method set_free_area]), where nothing covers them, and Fit frames the paper in
## what is left of it.
##
## The page sends the list's commands through [SheetsSession.send]: New set and Rename through a one-line prompt, New sheet through its
## dialog (the template and the style from `drawing.templates`), Delete after a confirmation, and the moves as `sheet.reorder`.
##
## The toolbar's Edit sheet ▾ edits the shown sheet (T-258, contract 8): Sheet properties… (its title-block fields and revision rows,
## `sheet.set`), Viewport options… (a viewport's scale, base map, context, legend and notes, `viewport.set`) and New viewport → Notes
## (`viewport.add` of a notes viewport, whose options then open). One menu keeps the toolbar inside the narrowest canvas. Each edit is
## a document revision, on which the session reads the list and composes the shown sheet again, as after a rename. Title block of the
## set… (also Title block… in the list's menu) fills the set's title block once for all its sheets (T-263, `sheet_set.set_title_block`).

## A sheet was asked for: the editor shows it.
signal sheet_requested(sheet_id: String)
## The list's Regenerate… asks for the set `set_id` to be generated again in place (T-268): the editor opens its Generate set dialog for it.
signal regenerate_requested(set_id: String)

const LIST_W_PX := 240.0
## T-268 (F359): 32 px wider than before, so more of a name shows at 1280 px; the toolbar still has its least width beside it.
const LIST_NARROW_W_PX := 232.0
## Below this width of the free area the list takes its narrow width.
const NARROW_AREA_PX := 760.0
const GAP_PX := 6.0
const TOOLBAR_H_PX := 32.0
const NEW_SHEET_W_PX := 460
const EDIT_PROPERTIES := 0
const EDIT_OPTIONS := 1
const EDIT_TITLE_BLOCK := 2
const NEW_VIEWPORT_NOTES := 10
## A new notes viewport's place on the paper, from its bottom-left corner, in millimetres; its size is at most the paper's fraction.
const NOTES_ORIGIN_MM := Vector2(25.0, 15.0)
const NOTES_SIZE_MM := Vector2(170.0, 60.0)
const NOTES_PAPER_FRACTION := 0.3

var _session: SheetsSession
var _canvas: SheetCanvas
var _side: PanelContainer
var _list: SheetList
var _menu_button: Button
var _strip: IssuesStrip
var _toolbar: HBoxContainer
var _zoom_label: Label
var _empty: Label
var _prompt: VariantTextPrompt
var _prompt_action := &""
var _prompt_target: Dictionary = {}
var _confirm: ConfirmationDialog
var _confirm_target: Dictionary = {}
var _new_sheet: ConfirmationDialog
var _new_sheet_title: LineEdit
var _new_sheet_template: OptionButton
var _new_sheet_style: OptionButton
var _new_sheet_set := ""
var _new_sheet_error: Label
var _free_area := Callable()
var _last_free := Rect2()
var _fit_pending := false
var _shown := ""
var _properties: SheetPropertiesDialog
var _options: ViewportOptionsDialog
var _title_block: TitleBlockDialog
var _edit: MenuButton
var _new_viewport: PopupMenu


func _init() -> void:
	name = "SheetsPage"
	mouse_filter = Control.MOUSE_FILTER_STOP
	clip_contents = true
	_canvas = SheetCanvas.new()
	add_child(_canvas)
	_empty = Label.new()
	_empty.name = "Empty"
	_empty.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	_empty.vertical_alignment = VERTICAL_ALIGNMENT_CENTER
	_empty.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_empty.mouse_filter = Control.MOUSE_FILTER_IGNORE
	add_child(_empty)
	_build_side()
	_build_toolbar()
	_strip = IssuesStrip.new()
	add_child(_strip)
	_build_dialogs()
	_canvas.view_changed.connect(_update_zoom_label)
	_canvas.set_fit_area(canvas_fit_area)
	resized.connect(_layout)


func setup(session: SheetsSession) -> void:
	_session = session
	_properties.setup(session)
	_options.setup(session)
	_title_block.setup(session)
	_list.setup(session)
	_list.sheet_activated.connect(func(sheet_id: String) -> void: sheet_requested.emit(sheet_id))
	_list.action_requested.connect(run_action)
	_list.reorder_requested.connect(reorder)
	_session.composition_changed.connect(_on_composition_changed)
	_session.compose_busy.connect(_on_compose_busy)
	_session.fonts_ready.connect(func() -> void: _canvas.set_fonts(_fonts()))
	_session.sets_changed.connect(_update_empty)
	_session.templates_changed.connect(_fill_new_sheet_choices)
	_update_empty()


## `func() -> Rect2`: the part of the page, in its own pixels, that nothing floats over. Empty uses the whole page.
func set_free_area(area: Callable) -> void:
	_free_area = area
	_layout()


func canvas() -> SheetCanvas:
	return _canvas


func sheet_list() -> SheetList:
	return _list


func strip() -> IssuesStrip:
	return _strip


func side_panel() -> Control:
	return _side


func toolbar() -> Control:
	return _toolbar


func menu_button() -> Button:
	return _menu_button


func prompt() -> VariantTextPrompt:
	return _prompt


func confirm_dialog() -> ConfirmationDialog:
	return _confirm


func new_sheet_dialog() -> ConfirmationDialog:
	return _new_sheet


func windows() -> Array[Window]:
	return [_prompt, _confirm, _new_sheet, _list.menu(), _properties, _options, _title_block, _edit.get_popup(), _new_viewport]


func properties_dialog() -> SheetPropertiesDialog:
	return _properties


func options_dialog() -> ViewportOptionsDialog:
	return _options


func title_block_dialog() -> TitleBlockDialog:
	return _title_block


func edit_button() -> MenuButton:
	return _edit


## The New viewport submenu of Edit sheet ▾.
func new_viewport_menu() -> PopupMenu:
	return _new_viewport


## The page's free area in its own pixels.
func free_area() -> Rect2:
	var whole := Rect2(Vector2.ZERO, size)
	if _free_area.is_valid():
		var given: Variant = _free_area.call()
		if given is Rect2 and (given as Rect2).has_area():
			return (given as Rect2).intersection(whole)
	return whole


## The part of the canvas that Fit frames the paper in: the free area right of the list and above the strip, under the toolbar.
func canvas_fit_area() -> Rect2:
	var free := free_area()
	var list_w := _list_width(free)
	var left := free.position.x + list_w + GAP_PX
	var top := free.position.y + TOOLBAR_H_PX
	var bottom := free.end.y - IssuesStrip.HEIGHT_PX - GAP_PX
	return Rect2(left, top, maxf(free.end.x - left, 0.0), maxf(bottom - top, 0.0))


## Shows `sheet_id`'s newest held composition, if any; the session composes it. A sheet shown for the first time is framed with Fit.
func show_sheet(sheet_id: String) -> void:
	if sheet_id != _shown:
		_fit_pending = true
	_shown = sheet_id
	_list.set_shown(sheet_id)
	_refresh_sheet()


func shown_sheet() -> String:
	return _shown


# --- the list's commands ----------------------------------------------------------------------------------------------

## Runs the list's menu entry `action` on `target` (the row's `kind`, `id` and `set`).
func run_action(action: StringName, target: Dictionary) -> void:
	_strip.show_error("")
	match action:
		SheetList.ACTION_NEW_SET:
			_ask(action, target, tr("New sheet set"), tr("The name of the new sheet set:"), "")
		SheetList.ACTION_NEW_SHEET:
			open_new_sheet(String(target.get("set", "")))
		SheetList.ACTION_TITLE_BLOCK:
			open_title_block(String(target.get("set", "")))
		SheetList.ACTION_REGENERATE:
			regenerate_requested.emit(String(target.get("set", "")))
		SheetList.ACTION_RENAME:
			var is_set := String(target.get("kind", "")) == "set"
			var current := String(_session.sheet_set(String(target.get("id", ""))).get("name", "")) if is_set else String(_session.sheet(String(target.get("id", ""))).get("title", ""))
			_ask(action, target, tr("Rename sheet set") if is_set else tr("Rename sheet"), tr("The new name:") if is_set else tr("The new title:"), current)
		SheetList.ACTION_DELETE:
			_confirm_target = target
			var is_set := String(target.get("kind", "")) == "set"
			_confirm.dialog_text = tr("Delete the sheet set \"%s\" and its sheets? Undo brings them back.") % String(_session.sheet_set(String(target.get("id", ""))).get("name", "")) if is_set else tr("Delete the sheet \"%s\"? Undo brings it back.") % SheetList.sheet_label(_session.sheet(String(target.get("id", ""))))
			_confirm.popup_centered()


## Coroutine: the command a prompt was confirmed for, with `text`.
func submit_prompt(action: StringName, target: Dictionary, text: String) -> IpcEnvelope:
	var reply: IpcEnvelope = null
	match action:
		SheetList.ACTION_NEW_SET:
			reply = await _session.send("sheet_set.create", {"name": text})
		SheetList.ACTION_RENAME:
			if String(target.get("kind", "")) == "set":
				reply = await _session.send("sheet_set.set", {"sheet_set_id": String(target.get("id", "")), "name": text})
			else:
				reply = await _session.send("sheet.set", {"sheet_id": String(target.get("id", "")), "title": text})
	_show_refusal(reply)
	return reply


## Coroutine: deletes the set or the sheet of `target` (after the confirmation).
func delete_target(target: Dictionary) -> IpcEnvelope:
	var reply: IpcEnvelope
	if String(target.get("kind", "")) == "set":
		reply = await _session.send("sheet_set.delete", {"sheet_set_id": String(target.get("id", ""))})
	else:
		reply = await _session.send("sheet.delete", {"sheet_id": String(target.get("id", ""))})
	_show_refusal(reply)
	return reply


## Coroutine: sends `sheet_ids` as the new order of `set_id`.
func reorder(set_id: String, sheet_ids: PackedStringArray) -> IpcEnvelope:
	var reply := await _session.send("sheet.reorder", {"sheet_set_id": set_id, "sheet_ids": Array(sheet_ids)})
	_show_refusal(reply)
	return reply


## Opens the New sheet dialog for `set_id` (the list's current set when empty). With no set at all, the strip says to make one.
func open_new_sheet(set_id: String) -> void:
	_new_sheet_set = set_id if not set_id.is_empty() else _list.current_set()
	if _new_sheet_set.is_empty():
		_strip.show_error(tr("Make a sheet set first: New set… in the list's menu, or Generate set…."))
		return
	_new_sheet_error.visible = false
	_new_sheet_title.text = ""
	_fill_new_sheet_choices()
	_new_sheet.popup_centered(Vector2i(NEW_SHEET_W_PX, 0))
	_new_sheet_title.grab_focus()
	_session.refresh_templates()


## Coroutine: the New sheet dialog's command: `sheet.create` in the dialog's set with its title, template and style.
func create_sheet() -> IpcEnvelope:
	var params := {
		"sheet_set_id": _new_sheet_set,
		"title": _new_sheet_title.text.strip_edges(),
		"template": _chosen(_new_sheet_template),
		"style": _chosen(_new_sheet_style),
	}
	var reply := await _session.send("sheet.create", params)
	if reply != null and reply.type != "res":
		_new_sheet_error.text = Messages.of_error(reply.error)
		_new_sheet_error.visible = true
		return reply
	_new_sheet.hide()
	if reply != null and reply.type == "res":
		sheet_requested.emit(String(reply.result.get("sheet_id", "")))
	return reply


func new_sheet_fields() -> Dictionary:
	return {"title": _new_sheet_title, "template": _new_sheet_template, "style": _new_sheet_style, "error": _new_sheet_error}


# --- the shown sheet's properties and viewports (T-258) ---------------------------------------------------------------

## The rectangle [x, y, w, h] in paper millimetres of a new notes viewport on a sheet of `paper` millimetres.
static func notes_rect(paper: Vector2) -> Array:
	var size_mm := Vector2(minf(NOTES_SIZE_MM.x, paper.x * NOTES_PAPER_FRACTION), minf(NOTES_SIZE_MM.y, paper.y * NOTES_PAPER_FRACTION))
	return [NOTES_ORIGIN_MM.x, NOTES_ORIGIN_MM.y, size_mm.x, size_mm.y]


## Opens Sheet properties… for the shown sheet; with none shown, the strip says to show one.
func open_sheet_properties() -> void:
	if not _require_shown():
		return
	await _properties.open(_shown)


## Opens Title block… for `set_id` (the list's current set when empty: the selection's, else the shown sheet's). With no set at all,
## the strip says to make one.
func open_title_block(set_id := "") -> void:
	var chosen := set_id if not set_id.is_empty() else _list.current_set()
	if chosen.is_empty():
		_strip.show_error(tr("Make a sheet set first: New set… in the list's menu, or Generate set…."))
		return
	await _title_block.open(chosen)


## Opens Viewport options… for `viewport_id` of the shown sheet (its first viewport when empty).
func open_viewport_options(viewport_id := "") -> void:
	if not _require_shown():
		return
	await _options.open(_shown, viewport_id)


## Coroutine: New viewport → Notes: adds an empty notes viewport to the shown sheet and opens its options.
func add_notes_viewport() -> IpcEnvelope:
	if not _require_shown():
		return null
	var paper := _canvas.paper_size() if _canvas.has_sheet() else Vector2(420.0, 297.0)
	var viewport := {"kind": "notes", "rect": notes_rect(paper), "scale_n": 1, "target": {"kind": "none"}, "options": {"text": ""}}
	var reply := await _session.send("viewport.add", {"sheet_id": _shown, "viewport": viewport})
	_show_refusal(reply)
	if reply != null and reply.type == "res":
		await open_viewport_options(String(reply.result.get("viewport_id", "")))
	return reply


func _require_shown() -> bool:
	if _shown.is_empty():
		_strip.show_error(tr("Show a sheet first: double-click it in the list."))
		return false
	return true


# --- layout -----------------------------------------------------------------------------------------------------------

func _process(_delta: float) -> void:
	if not is_visible_in_tree():
		return
	var free := free_area()
	if free != _last_free:
		_layout()


func _layout() -> void:
	var free := free_area()
	_last_free = free
	_canvas.position = Vector2.ZERO
	_canvas.size = size
	var list_w := _list_width(free)
	_side.position = free.position
	_side.size = Vector2(list_w, free.size.y)
	var fit := canvas_fit_area()
	_strip.position = Vector2(fit.position.x, free.end.y - IssuesStrip.HEIGHT_PX)
	_strip.size = Vector2(fit.size.x, IssuesStrip.HEIGHT_PX)
	_toolbar.position = Vector2(fit.position.x, free.position.y)
	_toolbar.size = Vector2(fit.size.x, TOOLBAR_H_PX)
	_empty.position = fit.position
	_empty.size = fit.size
	if _fit_pending and _canvas.has_sheet() and fit.has_area():
		_fit_pending = false
		_canvas.fit()


func _list_width(free: Rect2) -> float:
	return LIST_NARROW_W_PX if free.size.x < NARROW_AREA_PX else LIST_W_PX


# --- sheet ------------------------------------------------------------------------------------------------------------

func _refresh_sheet() -> void:
	var held := _session.composition(_shown) if _session != null and not _shown.is_empty() else {}
	if held != _canvas.composition():
		_canvas.set_composition(held)
		if _session != null:
			_canvas.set_fonts(_fonts())
		if _fit_pending and _canvas.has_sheet() and canvas_fit_area().has_area():
			_fit_pending = false
			_canvas.fit()
	var busy := _session != null and _session.composing_sheet() == _shown and not _shown.is_empty()
	_strip.show_sheet(held, busy)
	var error := _session.compose_error(_shown) if _session != null else {}
	_strip.show_error(Messages.of_error(error) if not error.is_empty() else "")
	_update_empty()


func _fonts() -> Dictionary:
	var fonts := {}
	for face: String in SheetsSession.FACES:
		var loaded := _session.font(face)
		if loaded != null:
			fonts[face] = loaded
	return fonts


func _on_composition_changed(sheet_id: String) -> void:
	if sheet_id == _shown:
		_refresh_sheet()


func _on_compose_busy(sheet_id: String, _busy: bool) -> void:
	if sheet_id == _shown:
		_refresh_sheet()


func _update_empty() -> void:
	if _canvas.has_sheet():
		_empty.visible = false
		return
	_empty.visible = true
	if _session != null and _session.composing_sheet() == _shown and not _shown.is_empty():
		_empty.text = tr("Composing the sheet…")
	elif _session != null and _session.sets().is_empty():
		_empty.text = tr("This variant has no sheets yet. Generate set… on the Drawings tab draws an alignment's set.")
	else:
		_empty.text = tr("Double-click a sheet in the list to show it.")


func _update_zoom_label() -> void:
	_zoom_label.text = tr("%s %%") % Fmt.number(_canvas.zoom() / SheetCanvas.actual_size_zoom(float(DisplayServer.screen_get_dpi()), 1.0) * 100.0, 0)


func _show_refusal(reply: IpcEnvelope) -> void:
	if reply != null and reply.type != "res":
		_strip.show_error(Messages.of_error(reply.error))


# --- building ---------------------------------------------------------------------------------------------------------

func _build_side() -> void:
	_side = PanelContainer.new()
	_side.name = "SidePanel"
	add_child(_side)
	var column := VBoxContainer.new()
	column.add_theme_constant_override(&"separation", 4)
	_side.add_child(column)
	var header := HBoxContainer.new()
	column.add_child(header)
	var caption := Label.new()
	caption.text = tr("Sheets")
	caption.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	header.add_child(caption)
	_menu_button = Button.new()
	_menu_button.name = "ListMenu"
	_menu_button.text = tr("Sheet menu ▾")
	_menu_button.tooltip_text = tr("New set, new sheet, rename, delete and move the selected sheet.")
	_menu_button.flat = true
	_menu_button.pressed.connect(func() -> void:
		_list.open_menu(Vector2i(_menu_button.get_screen_position() + Vector2(0.0, _menu_button.size.y))))
	header.add_child(_menu_button)
	_list = SheetList.new()
	_list.size_flags_vertical = Control.SIZE_EXPAND_FILL
	column.add_child(_list)


func _build_toolbar() -> void:
	_toolbar = HBoxContainer.new()
	_toolbar.name = "CanvasToolbar"
	_toolbar.add_theme_constant_override(&"separation", 4)
	_toolbar.mouse_filter = Control.MOUSE_FILTER_IGNORE
	add_child(_toolbar)
	for spec: Array in [
		["Fit", tr("Fit"), tr("Frame the whole sheet (Ctrl+0)."), _canvas.fit],
		["ActualSize", tr("100 %"), tr("Show the sheet at its printed size: one paper millimetre is one millimetre of the screen."), _canvas.actual_size],
		["ZoomOut", tr("−"), tr("Zoom out (Ctrl+-)."), _canvas.zoom_out],
		["ZoomIn", tr("+"), tr("Zoom in (Ctrl+=)."), _canvas.zoom_in],
	]:
		var button := Button.new()
		button.name = String(spec[0])
		button.text = String(spec[1])
		button.tooltip_text = String(spec[2])
		button.focus_mode = Control.FOCUS_NONE
		button.pressed.connect(spec[3] as Callable)
		_toolbar.add_child(button)
	_zoom_label = Label.new()
	_zoom_label.name = "Zoom"
	_zoom_label.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_zoom_label.vertical_alignment = VERTICAL_ALIGNMENT_CENTER
	_toolbar.add_child(_zoom_label)
	_edit = MenuButton.new()
	_edit.name = "EditSheet"
	_edit.text = tr("Edit sheet ▾")
	_edit.tooltip_text = tr("Edit the shown sheet: its title block, its viewports, or a new viewport.")
	_edit.flat = false
	var menu := _edit.get_popup()
	menu.add_item(tr("Sheet properties…"), EDIT_PROPERTIES)
	menu.set_item_tooltip(0, tr("The shown sheet's title-block fields and revision rows."))
	menu.add_item(tr("Viewport options…"), EDIT_OPTIONS)
	menu.set_item_tooltip(1, tr("A viewport's scale, base map, context, legend and notes."))
	menu.add_item(tr("Title block of the set…"), EDIT_TITLE_BLOCK)
	menu.set_item_tooltip(2, tr("The title-block values the shown sheet's set gives all its sheets."))
	_new_viewport = PopupMenu.new()
	_new_viewport.name = "NewViewport"
	_new_viewport.add_item(tr("Notes"), NEW_VIEWPORT_NOTES)
	_new_viewport.id_pressed.connect(func(id: int) -> void:
		if id == NEW_VIEWPORT_NOTES:
			add_notes_viewport())
	menu.add_submenu_node_item(tr("New viewport"), _new_viewport)
	menu.id_pressed.connect(func(id: int) -> void:
		if id == EDIT_PROPERTIES:
			open_sheet_properties()
		elif id == EDIT_OPTIONS:
			open_viewport_options()
		elif id == EDIT_TITLE_BLOCK:
			open_title_block(_session.set_of_sheet(_shown) if _session != null and not _shown.is_empty() else ""))
	_toolbar.add_child(_edit)


## The zoom readout sits on the page's backdrop, which no preset colours: it takes the buttons' face and text colour beside it, so it
## reads in every preset.
func _style_zoom_label() -> void:
	if _zoom_label == null:
		return
	if has_theme_stylebox(&"normal", &"Button"):
		_zoom_label.add_theme_stylebox_override(&"normal", get_theme_stylebox(&"normal", &"Button"))
	if has_theme_color(&"font_color", &"Button"):
		_zoom_label.add_theme_color_override(&"font_color", get_theme_color(&"font_color", &"Button"))


func _notification(what: int) -> void:
	if what == NOTIFICATION_THEME_CHANGED or what == NOTIFICATION_ENTER_TREE:
		_style_zoom_label()


func _build_dialogs() -> void:
	_prompt = VariantTextPrompt.new()
	_prompt.name = "SheetPrompt"
	_prompt.text_confirmed.connect(func(text: String) -> void: submit_prompt(_prompt_action, _prompt_target, text))
	add_child(_prompt)
	_confirm = ConfirmationDialog.new()
	_confirm.name = "SheetDeleteConfirm"
	_confirm.title = tr("Delete")
	_confirm.ok_button_text = tr("Delete")
	_confirm.cancel_button_text = tr("Cancel")
	_confirm.confirmed.connect(func() -> void: delete_target(_confirm_target))
	add_child(_confirm)

	_new_sheet = ConfirmationDialog.new()
	_new_sheet.name = "NewSheetDialog"
	_new_sheet.title = tr("New sheet")
	_new_sheet.ok_button_text = tr("Create")
	_new_sheet.cancel_button_text = tr("Cancel")
	_new_sheet.dialog_hide_on_ok = false
	_new_sheet.exclusive = true
	var grid := GridContainer.new()
	grid.columns = 2
	grid.add_theme_constant_override(&"h_separation", 12)
	grid.add_theme_constant_override(&"v_separation", 8)
	var column := VBoxContainer.new()
	column.add_child(grid)
	_new_sheet.add_child(column)
	var title_caption := Label.new()
	title_caption.text = tr("Title")
	grid.add_child(title_caption)
	_new_sheet_title = LineEdit.new()
	_new_sheet_title.name = "Title"
	_new_sheet_title.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_new_sheet_title.max_length = 200
	grid.add_child(_new_sheet_title)
	var template_caption := Label.new()
	template_caption.text = tr("Template")
	grid.add_child(template_caption)
	_new_sheet_template = OptionButton.new()
	_new_sheet_template.name = "Template"
	_new_sheet_template.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	grid.add_child(_new_sheet_template)
	var style_caption := Label.new()
	style_caption.text = tr("Style")
	grid.add_child(style_caption)
	_new_sheet_style = OptionButton.new()
	_new_sheet_style.name = "Style"
	_new_sheet_style.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	grid.add_child(_new_sheet_style)
	_new_sheet_error = Label.new()
	_new_sheet_error.name = "Error"
	_new_sheet_error.theme_type_variation = &"ErrorLabel"
	_new_sheet_error.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_new_sheet_error.custom_minimum_size = Vector2(NEW_SHEET_W_PX - 40, 0)
	_new_sheet_error.visible = false
	column.add_child(_new_sheet_error)
	_new_sheet.register_text_enter(_new_sheet_title)
	_new_sheet.confirmed.connect(func() -> void: create_sheet())
	add_child(_new_sheet)

	_properties = SheetPropertiesDialog.new()
	add_child(_properties)
	_options = ViewportOptionsDialog.new()
	add_child(_options)
	_title_block = TitleBlockDialog.new()
	add_child(_title_block)


func _fill_new_sheet_choices() -> void:
	if _session == null:
		return
	_fill_choice(_new_sheet_template, _session.templates("sheet"), true)
	_fill_choice(_new_sheet_style, _session.templates("drawing_style"), false)


## Fills `choice` with `entries` (each `hash`, `name`, `builtin`, and for a sheet its `paper`), keeping the chosen hash.
func _fill_choice(choice: OptionButton, entries: Array[Dictionary], with_paper: bool) -> void:
	var kept := _chosen(choice)
	choice.clear()
	for entry: Dictionary in entries:
		var label := String(entry.get("name", ""))
		var paper: Variant = entry.get("paper")
		if with_paper and paper != null:
			label = tr("%s (%s)") % [label, String(paper)]
		if not bool(entry.get("builtin", false)):
			label = tr("%s, imported") % label
		choice.add_item(label)
		choice.set_item_metadata(choice.item_count - 1, String(entry.get("hash", "")))
		if String(entry.get("hash", "")) == kept:
			choice.select(choice.item_count - 1)


static func _chosen(choice: OptionButton) -> String:
	if choice.selected < 0 or choice.item_count == 0:
		return ""
	return String(choice.get_item_metadata(choice.selected))


func _ask(action: StringName, target: Dictionary, heading: String, caption: String, text: String) -> void:
	_prompt_action = action
	_prompt_target = target
	_prompt.ask(heading, caption, text, 200)


## The canvas's three actions while the page is shown and no field or dialog holds the keys.
func _unhandled_key_input(event: InputEvent) -> void:
	if not is_visible_in_tree():
		return
	var key := event as InputEventKey
	if key == null:
		return
	var focus := get_viewport().gui_get_focus_owner()
	if focus is LineEdit or focus is TextEdit:
		return
	if _canvas.handle_action_key(key):
		get_viewport().set_input_as_handled()
