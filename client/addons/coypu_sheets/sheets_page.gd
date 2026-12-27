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
##
## Editing on paper (T-221 B): Edit sheet ▾ also holds **Arrange viewports and labels**, a checkable item rather than a toolbar button,
## so the toolbar keeps inside its fit area at 1280 px. It turns on the [ViewportTool] over the canvas: frames are selected, moved and
## resized there, labels dragged, hidden and reset, and dimensions placed (**Dimension** ▸, the seven kinds) and edited. **New
## viewport** ▸ adds a plan, a profile, a cross-section, a detail, a legend or notes by dragging its rectangle. A hint over the canvas
## says what a click does. The mode ends when the page hides. Every edit is one `viewport.*` command, which Undo takes back.

## A sheet was asked for: the editor shows it.
signal sheet_requested(sheet_id: String)
## The list's Regenerate… asks for the set `set_id` to be generated again in place (T-268): the editor opens its Generate set dialog for it.
signal regenerate_requested(set_id: String)
## The user dragged the list's edge to `width` pixels, or double-clicked it to have the default width again (0).
signal list_width_chosen(width: float)

const LIST_W_PX := 320.0
## T-284 (F359): at 1280 px the list takes what the toolbar leaves it, so 24 characters of a sheet's name show.
const LIST_NARROW_W_PX := 292.0
const LIST_LEAST_W_PX := 160.0
const LIST_EDGE_W_PX := 6.0
## Below this width of the free area the list takes its narrow width.
const NARROW_AREA_PX := 760.0
const GAP_PX := 6.0
const TOOLBAR_H_PX := 32.0
const NEW_SHEET_W_PX := 460
const EDIT_PROPERTIES := 0
const EDIT_OPTIONS := 1
const EDIT_TITLE_BLOCK := 2
## The ids of the two submenus and of the Arrange item: an item added without an id takes its index as its id.
const EDIT_NEW_VIEWPORT := 3
const EDIT_DIMENSION := 4
const EDIT_ARRANGE := 6
const EDIT_MARK := 7
## New viewport ▸: the kinds of [constant ViewportTool.ADD_KINDS], from this id on.
const NEW_VIEWPORT_FIRST := 10
## Dimension ▸: the kinds of [constant DimensionTool.KINDS], from this id on.
const DIMENSION_FIRST := 20
## The Mark submenu's ids start here, in [constant MarkTool.KINDS]'s order (T-284).
const MARK_FIRST := 40
const CONTEXT_OPTIONS := 100
const CONTEXT_DELETE_VIEWPORT := 101
const CONTEXT_HIDE_LABEL := 110
const CONTEXT_RESET_LABEL := 111
const CONTEXT_DIMENSION_TEXT := 120
const CONTEXT_DELETE_DIMENSION := 121
const CONTEXT_EDIT_MARK := 130
const CONTEXT_DELETE_MARK := 131
const HINT_MARGIN_PX := 8.0
## The lines the hint has room for whatever it says, so the paper does not jump from one step of a tool to the next.
const HINT_LINES := 2
## A new notes viewport's place on the paper, from its bottom-left corner, in millimetres; its size is at most the paper's fraction.
const NOTES_ORIGIN_MM := Vector2(25.0, 15.0)
const NOTES_SIZE_MM := Vector2(170.0, 60.0)
const NOTES_PAPER_FRACTION := 0.3

var _session: SheetsSession
var _canvas: SheetCanvas
var _side: PanelContainer
var _side_edge: Control
var _chosen_list_w := 0.0  # the width the user dragged the list to, or 0 for the default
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
var _dimension_menu: PopupMenu
var _mark_menu: PopupMenu
var _mark_dialog: MarkDialog
var _tool: ViewportTool
var _hint: PanelContainer
var _hint_label: Label
var _context: PopupMenu
var _context_target: Dictionary = {}
var _viewport_confirm: ConfirmationDialog
var _confirm_viewport := ""
var _dimension_prompt: VariantTextPrompt
var _prompt_dimension: Dictionary = {}


func _init() -> void:
	name = "SheetsPage"
	mouse_filter = Control.MOUSE_FILTER_STOP
	clip_contents = true
	_canvas = SheetCanvas.new()
	add_child(_canvas)
	_tool = ViewportTool.new()
	_tool.attach(_canvas, shown_sheet)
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
	_build_hint()
	_build_dialogs()
	_connect_tool()
	_canvas.view_changed.connect(_update_zoom_label)
	_canvas.set_fit_area(canvas_fit_area)
	resized.connect(_layout)


func setup(session: SheetsSession) -> void:
	_session = session
	_tool.set_session(session)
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


## The list's right edge, dragged to change the list's width; a double click brings the default back.
func side_edge() -> Control:
	return _side_edge


func toolbar() -> Control:
	return _toolbar


func zoom_label() -> Label:
	return _zoom_label


## Gives the list the width `width` (0: the default); the page keeps it inside what the toolbar leaves.
func set_list_width(width: float) -> void:
	_chosen_list_w = maxf(width, 0.0)
	_layout()


func menu_button() -> Button:
	return _menu_button


func prompt() -> VariantTextPrompt:
	return _prompt


func confirm_dialog() -> ConfirmationDialog:
	return _confirm


func new_sheet_dialog() -> ConfirmationDialog:
	return _new_sheet


func windows() -> Array[Window]:
	return [_prompt, _confirm, _new_sheet, _list.menu(), _properties, _options, _title_block, _edit.get_popup(), _new_viewport, _dimension_menu,
		_context, _viewport_confirm, _dimension_prompt, _mark_menu, _mark_dialog]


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


## The Dimension submenu of Edit sheet ▾.
func dimension_menu() -> PopupMenu:
	return _dimension_menu


## The Mark submenu of Edit sheet ▾ (T-284).
func mark_menu() -> PopupMenu:
	return _mark_menu


func mark_dialog() -> MarkDialog:
	return _mark_dialog


## Arrange mode's tool over the canvas.
func viewport_tool() -> ViewportTool:
	return _tool


## The hint shown over the canvas while Arrange mode is on.
func arrange_hint() -> Label:
	return _hint_label


## The menu of a frame, a label or a dimension right-clicked in Arrange mode.
func context_menu() -> PopupMenu:
	return _context


func viewport_confirm_dialog() -> ConfirmationDialog:
	return _viewport_confirm


func dimension_prompt() -> VariantTextPrompt:
	return _dimension_prompt


## Turns Arrange mode on or off (Edit sheet ▾ → Arrange viewports and labels).
func set_arranging(on: bool) -> void:
	if on and not _require_shown():
		return
	_tool.set_active(on)


func is_arranging() -> bool:
	return _tool.is_active()


## The page's free area in its own pixels.
func free_area() -> Rect2:
	var whole := Rect2(Vector2.ZERO, size)
	if _free_area.is_valid():
		var given: Variant = _free_area.call()
		if given is Rect2 and (given as Rect2).has_area():
			return (given as Rect2).intersection(whole)
	return whole


## The part of the canvas that Fit frames the paper in: the free area right of the list, under the toolbar, and above the strip and
## Arrange's hint (F426).
func canvas_fit_area() -> Rect2:
	var above := above_strip_area()
	var taken := minf(_hint_room(above.size.x), above.size.y)
	return Rect2(above.position, Vector2(above.size.x, above.size.y - taken))


## The free area right of the list, under the toolbar and above the strip: the paper's, and Arrange's hint along its bottom.
func above_strip_area() -> Rect2:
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
		_tool.clear_selection()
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


## Coroutine: adds an empty notes viewport to the shown sheet at `rect` ([x, y, w, h] in mm; empty: [method notes_rect]'s place) and
## opens its options. New viewport → Notes drags its rectangle in Arrange mode instead.
func add_notes_viewport(rect: Array = []) -> IpcEnvelope:
	if not _require_shown():
		return null
	var paper := _canvas.paper_size() if _canvas.has_sheet() else Vector2(420.0, 297.0)
	var viewport := {"kind": "notes", "rect": rect if rect.size() == 4 else notes_rect(paper), "scale_n": 1, "target": {"kind": "none"},
		"options": {"text": ""}}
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
	_side_edge.position = Vector2(free.position.x + list_w, free.position.y)
	_side_edge.size = Vector2(LIST_EDGE_W_PX, free.size.y)
	var fit := above_strip_area()
	_strip.position = Vector2(fit.position.x, free.end.y - IssuesStrip.HEIGHT_PX)
	_strip.size = Vector2(fit.size.x, IssuesStrip.HEIGHT_PX)
	_toolbar.position = Vector2(fit.position.x, free.position.y)
	_toolbar.size = Vector2(fit.size.x, TOOLBAR_H_PX)
	_layout_hint()
	_empty.position = fit.position
	_empty.size = fit.size
	if _fit_pending and _canvas.has_sheet() and fit.has_area():
		_fit_pending = false
		_canvas.fit()


## The list's width: the chosen one, else the default for the free area; never so wide that the toolbar loses a button.
func _list_width(free: Rect2) -> float:
	var wanted := _chosen_list_w
	if wanted <= 0.0:
		wanted = LIST_NARROW_W_PX if free.size.x < NARROW_AREA_PX else LIST_W_PX
	var least := maxf(LIST_LEAST_W_PX, _side.get_combined_minimum_size().x)
	return clampf(wanted, least, maxf(free.size.x - GAP_PX - _toolbar.get_combined_minimum_size().x, least))


func _on_edge_input(event: InputEvent) -> void:
	var button := event as InputEventMouseButton
	if button != null and button.button_index == MOUSE_BUTTON_LEFT:
		if button.double_click:
			set_list_width(0.0)
			list_width_chosen.emit(0.0)
		elif not button.pressed and _chosen_list_w > 0.0:
			list_width_chosen.emit(_chosen_list_w)
		_side_edge.accept_event()
		return
	var motion := event as InputEventMouseMotion
	if motion != null and motion.button_mask & MOUSE_BUTTON_MASK_LEFT:
		var free := free_area()
		set_list_width(maxf(_side_edge.position.x + motion.position.x - free.position.x, LIST_LEAST_W_PX))
		# What is kept is the width shown, so a drag past the most the page allows leaves no slack to drag back.
		_chosen_list_w = _side.size.x
		_side_edge.accept_event()


# --- sheet ------------------------------------------------------------------------------------------------------------

func _refresh_sheet() -> void:
	var held := _session.composition(_shown) if _session != null and not _shown.is_empty() else {}
	if held != _canvas.composition():
		_canvas.set_composition(held)
		_tool.composition_changed()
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
	_side_edge = Control.new()
	_side_edge.name = "SideEdge"
	_side_edge.mouse_default_cursor_shape = Control.CURSOR_HSIZE
	_side_edge.tooltip_text = tr("Drag to change the list's width; double-click for the default width.")
	_side_edge.gui_input.connect(_on_edge_input)
	add_child(_side_edge)


func _build_toolbar() -> void:
	_toolbar = HBoxContainer.new()
	_toolbar.name = "CanvasToolbar"
	_toolbar.add_theme_constant_override(&"separation", 4)
	_toolbar.mouse_filter = Control.MOUSE_FILTER_IGNORE
	add_child(_toolbar)
	for spec: Array in [
		["Fit", tr("Fit", "sheet"), tr("Frame the whole sheet (Ctrl+0)."), _canvas.fit],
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
	# The canvas tells of a change of view only: without this the readout is empty until a sheet is shown (F390).
	_update_zoom_label()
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
	for index in ViewportTool.ADD_KINDS.size():
		var kind := ViewportTool.ADD_KINDS[index]
		_new_viewport.add_item(ViewportTool.kind_label(kind), NEW_VIEWPORT_FIRST + index)
		_new_viewport.set_item_tooltip(index, tr("Drag the new viewport's rectangle on the sheet."))
	_new_viewport.id_pressed.connect(func(id: int) -> void: start_add_viewport(ViewportTool.ADD_KINDS[id - NEW_VIEWPORT_FIRST]))
	menu.add_submenu_node_item(tr("New viewport"), _new_viewport, EDIT_NEW_VIEWPORT)
	menu.set_item_tooltip(3, tr("A plan, a profile, a cross-section, a detail, a legend, notes, a table or a key plan, drawn by dragging its rectangle."))
	_dimension_menu = PopupMenu.new()
	_dimension_menu.name = "Dimension"
	for index in DimensionTool.KINDS.size():
		_dimension_menu.add_item(DimensionTool.kind_label(DimensionTool.KINDS[index]), DIMENSION_FIRST + index)
	_dimension_menu.id_pressed.connect(func(id: int) -> void: start_dimension(DimensionTool.KINDS[id - DIMENSION_FIRST]))
	menu.add_submenu_node_item(tr("Dimension"), _dimension_menu, EDIT_DIMENSION)
	menu.set_item_tooltip(4, tr("Place a dimension on a plan viewport: click its points, then where its line goes."))
	_mark_menu = PopupMenu.new()
	_mark_menu.name = "Mark"
	for index in MarkTool.KINDS.size():
		_mark_menu.add_item(MarkTool.kind_label(MarkTool.KINDS[index]), MARK_FIRST + index)
		_mark_menu.set_item_tooltip(index, MarkTool.hint(MarkTool.KINDS[index]))
	_mark_menu.id_pressed.connect(func(id: int) -> void: start_mark(MarkTool.KINDS[id - MARK_FIRST]))
	menu.add_submenu_node_item(tr("Mark"), _mark_menu, EDIT_MARK)
	menu.set_item_tooltip(5, tr("A revision cloud, a detail callout or a note with a leader, drawn on the sheet itself."))
	menu.add_separator("", 5)
	menu.add_check_item(tr("Arrange viewports and labels"), EDIT_ARRANGE)
	menu.set_item_tooltip(menu.get_item_index(EDIT_ARRANGE), tr("Select, move and resize the viewports on the paper, drag labels, and edit dimensions. Panning and zooming work as before."))
	menu.id_pressed.connect(func(id: int) -> void:
		if id == EDIT_PROPERTIES:
			open_sheet_properties()
		elif id == EDIT_OPTIONS:
			open_viewport_options(String(_tool.selection().get("id", "")) if String(_tool.selection().get("kind", "")) == "frame" else "")
		elif id == EDIT_TITLE_BLOCK:
			open_title_block(_session.set_of_sheet(_shown) if _session != null and not _shown.is_empty() else "")
		elif id == EDIT_ARRANGE:
			set_arranging(not _tool.is_active()))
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
	# Arrange mode ends when the page hides (the 3D view shown again, or the page's tab left).
	if what == NOTIFICATION_VISIBILITY_CHANGED and _tool != null and not is_visible_in_tree():
		_tool.set_active(false)


# --- Arrange mode (T-221 B) -------------------------------------------------------------------------------------------

## New viewport ▸ `kind`: Arrange mode turns on and the next drag on the sheet draws the viewport.
func start_add_viewport(kind: String) -> void:
	if not _require_shown():
		return
	_tool.start_add(kind)


## Dimension ▸ `kind`: Arrange mode turns on and the dimension's points are clicked on a plan viewport.
func start_dimension(kind: String) -> void:
	if not _require_shown():
		return
	_tool.start_dimension(kind)


## Mark ▸ `kind`: Arrange mode turns on and the next drag on the sheet draws the mark.
func start_mark(kind: String) -> void:
	if not _require_shown():
		return
	_tool.start_mark(kind)


## Coroutine: asks what `mark` says; its callout may name the sheets of the shown sheet's set.
func ask_mark(mark: Dictionary) -> void:
	var fetch := func(sheet_id: String) -> Dictionary:
		var got := await _session.send("sheet.get", {"sheet_id": sheet_id})
		return got.result if got != null and got.type == "res" else {}
	await _mark_dialog.open(mark, _session.sheet_set(_session.set_of_sheet(_shown)).get("sheets", []), fetch)


## Asks to delete the viewport `viewport_id`, naming it; Delete in the dialog sends `viewport.delete`.
func confirm_delete_viewport(viewport_id: String) -> void:
	var frame := ViewportTool.frame_of(ViewportTool.frames_of(_canvas.composition()), viewport_id)
	_confirm_viewport = viewport_id
	_viewport_confirm.dialog_text = tr("Delete the viewport %s from this sheet? Undo brings it back.") % ViewportOptionsDialog.viewport_label(frame if not frame.is_empty() else {"id": viewport_id})
	_viewport_confirm.popup_centered()


## Runs the context menu's entry `id` on the target it was opened for.
func run_context(id: int) -> void:
	var target := _context_target
	match id:
		CONTEXT_OPTIONS:
			open_viewport_options(String(target.get("id", "")))
		CONTEXT_DELETE_VIEWPORT:
			confirm_delete_viewport(String(target.get("id", "")))
		CONTEXT_HIDE_LABEL:
			_tool.hide_label(String(target.get("viewport", "")), String(target.get("key", "")))
		CONTEXT_RESET_LABEL:
			_tool.reset_label(String(target.get("viewport", "")), String(target.get("key", "")))
		CONTEXT_DIMENSION_TEXT:
			ask_dimension_text(String(target.get("viewport", "")), String(target.get("id", "")))
		CONTEXT_DELETE_DIMENSION:
			_tool.delete_dimension(String(target.get("viewport", "")), String(target.get("id", "")))
		CONTEXT_EDIT_MARK:
			_tool.edit_mark(String(target.get("id", "")))
		CONTEXT_DELETE_MARK:
			_tool.delete_mark(String(target.get("id", "")))


## Coroutine: asks for the text of the dimension `id` of `viewport_id`, its current override in the field.
func ask_dimension_text(viewport_id: String, id: String) -> void:
	var current := await _tool.dimension_text(viewport_id, id)
	_prompt_dimension = {"viewport": viewport_id, "id": id}
	_dimension_prompt.ask(tr("Dimension text"), tr("The text the dimension shows: <> stands for its value. Empty shows the value alone."), current,
		DimensionTool.MAX_TEXT_CHARS)


## Fills the context menu for `target` (a [method ViewportTool.selection]) and opens it at `at` (screen pixels).
func open_context(target: Dictionary, at: Vector2) -> void:
	_context_target = target
	_context.clear()
	match String(target.get("kind", "")):
		"frame":
			_context.add_item(tr("Viewport options…"), CONTEXT_OPTIONS)
			_context.add_item(tr("Delete viewport…"), CONTEXT_DELETE_VIEWPORT)
		"label":
			_context.add_item(tr("Hide label"), CONTEXT_HIDE_LABEL)
			_context.set_item_tooltip(0, tr("Leave the label out of the sheet; Viewport options… lists it to show it again."))
			_context.add_item(tr("Reset label"), CONTEXT_RESET_LABEL)
			_context.set_item_tooltip(1, tr("Put the label back where the composer places it."))
		"dimension":
			_context.add_item(tr("Dimension text…"), CONTEXT_DIMENSION_TEXT)
			_context.add_item(tr("Delete dimension"), CONTEXT_DELETE_DIMENSION)
		"mark":
			_context.add_item(tr("Edit mark…"), CONTEXT_EDIT_MARK)
			_context.add_item(tr("Delete mark"), CONTEXT_DELETE_MARK)
		_:
			return
	_context.position = Vector2i(at)
	_context.reset_size()
	_context.popup()


func _connect_tool() -> void:
	_tool.active_alignment = func() -> String:
		var selected := Session.selection()
		return selected.id() if selected.kind() == SelectionState.KIND_ALIGNMENT else ""
	_tool.options_requested.connect(func(viewport_id: String) -> void: open_viewport_options(viewport_id))
	_tool.delete_requested.connect(confirm_delete_viewport)
	_tool.context_requested.connect(open_context)
	_tool.message.connect(func(text: String) -> void: _strip.show_error(text))
	_tool.viewport_added.connect(func(viewport_id: String, kind: String) -> void:
		if kind in ["notes", "table"]:
			open_viewport_options(viewport_id))
	_tool.mark_edit_requested.connect(ask_mark)
	_tool.state_changed.connect(_update_hint)
	_tool.mode_changed.connect(func(on: bool) -> void:
		var menu := _edit.get_popup()
		menu.set_item_checked(menu.get_item_index(EDIT_ARRANGE), on)
		_update_hint())


func _build_hint() -> void:
	_hint = PanelContainer.new()
	_hint.name = "ArrangeHint"
	_hint.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_hint.visible = false
	add_child(_hint)
	_hint_label = Label.new()
	_hint_label.name = "Text"
	_hint_label.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_hint_label.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_hint.add_child(_hint_label)


## The hint's text and its place. A paper that was fitted is fitted again when the hint takes or gives back its room; one the user has
## zoomed or panned stays where it is.
func _update_hint() -> void:
	var before := canvas_fit_area()
	var fitted := _canvas.has_sheet() and _canvas.is_fitted()
	_hint_label.text = _tool.hint()
	_hint.visible = _tool.is_active()
	_layout_hint()
	if fitted and canvas_fit_area() != before:
		_canvas.fit()


## The hint sits along the bottom of the area above the strip, under the fitted paper.
func _layout_hint() -> void:
	if _hint == null or not _hint.visible:
		return
	var above := above_strip_area()
	var shown := _hint_size(above.size.x)
	_hint.size = shown
	_hint.position = Vector2(above.position.x + HINT_MARGIN_PX, above.end.y - shown.y - HINT_MARGIN_PX)


## The height the hint takes from the paper in an area `width` wide, its margins included: that of [constant HINT_LINES] lines, or of
## the text when it is longer. 0 while it is hidden.
func _hint_room(width: float) -> float:
	if _hint == null or not _hint.visible:
		return 0.0
	var lines := HINT_LINES * _hint_label.get_line_height() + (HINT_LINES - 1) * _hint_label.get_theme_constant(&"line_spacing")
	return maxf(_hint_size(width).y, lines + _hint_margins().y) + 2.0 * HINT_MARGIN_PX


## The hint's size in an area `width` wide. A wrapping label's least height follows its width, so the label is given its width before
## it is measured.
func _hint_size(width: float) -> Vector2:
	var outer := maxf(width - 2.0 * HINT_MARGIN_PX, 0.0)
	var margins := _hint_margins()
	var inner := maxf(outer - margins.x, 0.0)
	if not is_equal_approx(_hint_label.custom_minimum_size.x, inner):
		_hint_label.custom_minimum_size = Vector2(inner, 0.0)
		_hint_label.size = Vector2(inner, _hint_label.size.y)
	return Vector2(outer, _hint_label.get_minimum_size().y + margins.y)


func _hint_margins() -> Vector2:
	var panel := _hint.get_theme_stylebox(&"panel")
	return panel.get_minimum_size() if panel != null else Vector2.ZERO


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
	_context = PopupMenu.new()
	_context.name = "ArrangeMenu"
	_context.id_pressed.connect(run_context)
	add_child(_context)
	_viewport_confirm = ConfirmationDialog.new()
	_viewport_confirm.name = "ViewportDeleteConfirm"
	_viewport_confirm.title = tr("Delete viewport")
	_viewport_confirm.ok_button_text = tr("Delete")
	_viewport_confirm.cancel_button_text = tr("Cancel")
	_viewport_confirm.confirmed.connect(func() -> void: _tool.delete_viewport(_confirm_viewport))
	add_child(_viewport_confirm)
	_dimension_prompt = VariantTextPrompt.new()
	_dimension_prompt.name = "DimensionTextPrompt"
	_dimension_prompt.text_confirmed.connect(func(text: String) -> void:
		_tool.set_dimension_text(String(_prompt_dimension.get("viewport", "")), String(_prompt_dimension.get("id", "")), text))
	add_child(_dimension_prompt)
	_mark_dialog = MarkDialog.new()
	_mark_dialog.accepted.connect(func(mark: Dictionary) -> void: _tool.put_mark(mark))
	add_child(_mark_dialog)


func _fill_new_sheet_choices() -> void:
	if _session == null:
		return
	_fill_choice(_new_sheet_template, _session.templates("sheet"), true)
	var chosen_before := not _chosen(_new_sheet_style).is_empty()
	_fill_choice(_new_sheet_style, _session.templates("drawing_style"), false)
	if not chosen_before:
		SheetsSession.select_language(_new_sheet_style, _session.templates("drawing_style"))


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
	if _canvas.handle_action_key(key) or _tool.handle_key(key):
		get_viewport().set_input_as_handled()
