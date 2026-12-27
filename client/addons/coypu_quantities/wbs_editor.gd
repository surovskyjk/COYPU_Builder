class_name WbsEditor
extends AcceptDialog
## The WBS editor (T-214 B, contract 6), opened from the Quantities group's menu: the project's work breakdown structure as `wbs.list`
## gives it, in the natural order of its codes, with the number of objects assigned to each node.
##
## - **Add**, **Add under** and **Rename** open the form under the tree: a code and a name, sent as `wbs.create` or `wbs.update`. A new
##   node's code is suggested: the first free number under its parent.
## - **Move**: drag a node onto another (it goes under it) or between two (it goes beside them), or press Alt+Up or Alt+Down (the nearest
##   free code before or after its own among its siblings), Alt+Right (under the node before it) or Alt+Left (beside its parent). A move
##   is one `wbs.move` with the node's new code; its descendants follow.
## - **Delete** sends `wbs.delete`. While objects use the node or its descendants the backend refuses with `wbs.in_use`, and **Move its
##   objects to…** offers the nodes outside them: the objects move there and the node goes, in one command.
## - **Apply template** applies the shipped example or a `coypu/wbs/1` file (`wbs.apply_template`).
## - **Assign selection** sends `entity.set_wbs` for the selected objects (the Quantities panel's row or the view's selection); **Clear**
##   sends it with no node, so the template's rules place them again.
##
## Each action is one command, so one Ctrl+Z undoes it; Ctrl+Z and Ctrl+Y work in the dialog too, and a step undone elsewhere reads the
## tree again. A refusal is shown through [Messages].

## A command of the editor was answered: the tree, the names and the effective codes may have changed.
signal changed()

const COL_CODE := 0
const COL_NAME := 1
const COL_OBJECTS := 2
const SIZE := Vector2i(560, 520)
const CODE_W := 96.0
const MODE_ADD := &"add"
const MODE_ADD_UNDER := &"add_under"
const MODE_RENAME := &"rename"
const TEMPLATE_EXAMPLE := 0
const TEMPLATE_FILE := 1
const TEMPLATE_PATTERNS := "*.yaml, *.yml"
const IN_USE := "wbs.in_use"
const ERROR_COLOUR := Color(0.9, 0.4, 0.35)
const MUTED_COLOUR := Color(0.7, 0.72, 0.76)

var _session: QuantitiesSession
var _selection := Callable()
var _tree := Tree.new()
var _add := Button.new()
var _add_under := Button.new()
var _rename := Button.new()
var _delete := Button.new()
var _template := MenuButton.new()
var _assign := Button.new()
var _clear := Button.new()
var _form := HBoxContainer.new()
var _code := LineEdit.new()
var _name_edit := LineEdit.new()
var _form_ok := Button.new()
var _form_cancel := Button.new()
var _move_row := HBoxContainer.new()
var _targets := OptionButton.new()
var _move_delete := Button.new()
var _status := Label.new()
var _template_label := Label.new()
var _file_dialog := FileDialog.new()
var _mode: StringName = &""
var _pending_delete := ""
var _busy := false


func _init() -> void:
	name = "WbsEditor"
	title = tr("Work breakdown structure")
	ok_button_text = tr("Close")
	exclusive = false
	visible = false
	_build()


func setup(session: QuantitiesSession) -> void:
	_session = session
	session.wbs_changed.connect(_fill)
	Backend.document_changed.connect(_on_document_changed)


## An undo from the shell, or another client's change, while the dialog is open: the tree is read again.
func _on_document_changed(_change: Dictionary) -> void:
	if visible and not _busy:
		reload()


## `(()) -> PackedStringArray`: the ids of the selected objects, as **Assign selection** sends them.
func set_selection_source(source: Callable) -> void:
	_selection = source
	_refresh_buttons()


func tree() -> Tree:
	return _tree


func code_field() -> LineEdit:
	return _code


func name_field() -> LineEdit:
	return _name_edit


func form() -> Control:
	return _form


func move_row() -> Control:
	return _move_row


func move_targets() -> OptionButton:
	return _targets


func status_text() -> String:
	return _status.text


func assign_button() -> Button:
	return _assign


func template_menu() -> MenuButton:
	return _template


func file_dialog() -> FileDialog:
	return _file_dialog


## The windows the editor opens: while one is shown the keys are its own.
func windows() -> Array[Window]:
	return [self, _file_dialog, _template.get_popup(), _targets.get_popup()]


## Coroutine. Opens the dialog and reads the tree.
func open() -> void:
	popup_centered(SIZE)
	_end_form()
	_show_status("")
	await reload()


## Coroutine. Reads `wbs.list` again (and the names the panel shows).
func reload() -> void:
	if _session != null:
		await _session.refresh_names()


## The selected node's id, or "".
func selected_id() -> String:
	var item := _tree.get_selected()
	return String(item.get_metadata(COL_CODE)) if item != null else ""


## Selects the node `id`, as a click does. False when the tree has no such node.
func select_node(id: String) -> bool:
	var item := _item_of(id)
	if item == null:
		return false
	item.select(COL_CODE)
	_tree.scroll_to_item(item)
	_refresh_buttons()
	return true


func _item_of(id: String) -> TreeItem:
	var root := _tree.get_root()
	return _find(root, id) if root != null else null


func _find(item: TreeItem, id: String) -> TreeItem:
	for child: TreeItem in item.get_children():
		if String(child.get_metadata(COL_CODE)) == id:
			return child
		var deeper := _find(child, id)
		if deeper != null:
			return deeper
	return null


func _fill() -> void:
	if _session == null:
		return
	var selected := selected_id()
	_tree.clear()
	var root := _tree.create_item()
	var items := {}
	for node: Dictionary in _session.wbs_nodes():
		var parent_id: Variant = node.get("parent_id")
		var parent: TreeItem = items.get(String(parent_id), root) if parent_id != null else root
		var item := _tree.create_item(parent)
		item.set_text(COL_CODE, String(node.get("code", "")))
		item.set_text(COL_NAME, String(node.get("name", "")))
		item.set_tooltip_text(COL_NAME, String(node.get("name", "")))
		var explicit := int(node.get("explicit", 0))
		item.set_text(COL_OBJECTS, Fmt.count(explicit) if explicit > 0 else "")
		item.set_text_alignment(COL_OBJECTS, HORIZONTAL_ALIGNMENT_RIGHT)
		item.set_tooltip_text(COL_OBJECTS, node_objects_text(explicit))
		item.set_metadata(COL_CODE, String(node.get("id", "")))
		items[String(node.get("id", ""))] = item
	var template := _session.wbs_template_name()
	_template_label.text = tr("Template: %s") % template if not template.is_empty() else tr("No template is active")
	if not selected.is_empty():
		select_node(selected)
	_refresh_buttons()


# --- codes ----------------------------------------------------------------------------------------------------------

## The codes of every node.
func codes() -> PackedStringArray:
	var out := PackedStringArray()
	if _session != null:
		for node: Dictionary in _session.wbs_nodes():
			out.append(String(node.get("code", "")))
	return out


## The number a code ends with (`3.12` ends with 12), or -1 when its last part is not a number.
static func last_number(code: String) -> int:
	var last := code.get_slice(".", code.get_slice_count(".") - 1)
	return last.to_int() if last.is_valid_int() and not last.begins_with("-") else -1


## The code `n` under `parent_code` ("" for the top level).
static func child_code(parent_code: String, n: int) -> String:
	return str(n) if parent_code.is_empty() else "%s.%d" % [parent_code, n]


## The first free code under `parent_code` whose number is above `after`.
static func free_code(parent_code: String, taken: PackedStringArray, after := 0) -> String:
	var n := maxi(after, 0) + 1
	while taken.has(child_code(parent_code, n)):
		n += 1
	return child_code(parent_code, n)


## The nearest free code under `parent_code` whose number is below `below`, at least 1; "" when every one is taken.
static func free_code_below(parent_code: String, taken: PackedStringArray, below: int) -> String:
	var n := below - 1
	while n >= 1:
		if not taken.has(child_code(parent_code, n)):
			return child_code(parent_code, n)
		n -= 1
	return ""


func _code_of(id: String) -> String:
	return String(_session.wbs_node(id).get("code", "")) if _session != null else ""


func _parent_of(id: String) -> Variant:
	return _session.wbs_node(id).get("parent_id") if _session != null else null


## The siblings of `id`, itself included, in the tree's order.
func _siblings(id: String) -> Array[Dictionary]:
	var parent: Variant = _parent_of(id)
	var out: Array[Dictionary] = []
	for node: Dictionary in _session.wbs_nodes():
		if node.get("parent_id") == parent:
			out.append(node)
	return out


# --- the form: add, add under, rename -------------------------------------------------------------------------------

## Opens the form for `mode`: a new node beside the selected one (or at the top), under it, or the selected node's own code and name.
func begin(mode: StringName) -> void:
	var id := selected_id()
	if (mode == MODE_RENAME or mode == MODE_ADD_UNDER) and id.is_empty():
		return
	_mode = mode
	var parent_code := ""
	match mode:
		MODE_RENAME:
			_code.text = _code_of(id)
			_name_edit.text = String(_session.wbs_node(id).get("name", ""))
		MODE_ADD_UNDER:
			_code.text = free_code(_code_of(id), codes())
			_name_edit.text = ""
		_:
			var parent: Variant = _parent_of(id) if not id.is_empty() else null
			parent_code = _code_of(String(parent)) if parent != null else ""
			_code.text = free_code(parent_code, codes())
			_name_edit.text = ""
	_form_ok.text = tr("Rename") if mode == MODE_RENAME else tr("Create")
	_form.visible = true
	_name_edit.grab_focus.call_deferred()


## Coroutine. Sends the form: `wbs.create` or `wbs.update`. Returns the reply, or null when nothing was sent.
func apply_form() -> IpcEnvelope:
	if _mode.is_empty():
		return null
	var code := _code.text.strip_edges()
	var title_text := _name_edit.text.strip_edges()
	var id := selected_id()
	var envelope: IpcEnvelope
	match _mode:
		MODE_RENAME:
			var node := _session.wbs_node(id)
			var params := {"id": id}
			if code != String(node.get("code", "")):
				params["code"] = code
			if title_text != String(node.get("name", "")):
				params["name"] = title_text
			if params.size() == 1:
				_end_form()
				return null
			envelope = await _command("wbs.update", params)
		MODE_ADD_UNDER:
			envelope = await _command("wbs.create", {"code": code, "name": title_text, "parent_id": id})
		_:
			var parent: Variant = _parent_of(id) if not id.is_empty() else null
			envelope = await _command("wbs.create", {"code": code, "name": title_text, "parent_id": parent})
	if envelope != null and envelope.type == "res":
		_end_form()
		var made := String(envelope.result.get("id", id))
		select_node(made)
	return envelope


func _end_form() -> void:
	_mode = &""
	_form.visible = false


# --- move -----------------------------------------------------------------------------------------------------------

## Coroutine. `wbs.move` of `id` under `parent_id` (null for the top) with `code`.
func move(id: String, parent_id: Variant, code: String) -> IpcEnvelope:
	var envelope := await _command("wbs.move", {"id": id, "code": code, "parent_id": parent_id})
	if envelope != null and envelope.type == "res":
		select_node(id)
	return envelope


## Coroutine. The move an Alt+arrow asks for on the selected node: Up and Down to the nearest free code before or after its own,
## Right under the node before it, Left beside its parent. Returns the reply, or null when there is no such move (said in the status).
func move_by(keycode: Key) -> IpcEnvelope:
	var id := selected_id()
	if id.is_empty() or _session == null:
		return null
	var code := _code_of(id)
	var parent: Variant = _parent_of(id)
	var parent_code := _code_of(String(parent)) if parent != null else ""
	var taken := codes()
	match keycode:
		KEY_UP, KEY_DOWN:
			var number := last_number(code)
			if number < 0:
				_show_status(tr("A code that does not end with a number keeps its place: rename it instead"), true)
				return null
			var target := free_code_below(parent_code, taken, number) if keycode == KEY_UP else free_code(parent_code, taken, number)
			if target.is_empty():
				_show_status(tr("No free code before %s: rename a node to make room") % code, true)
				return null
			return await move(id, parent, target)
		KEY_RIGHT:
			var siblings := _siblings(id)
			var index := -1
			for at in siblings.size():
				if String(siblings[at].get("id", "")) == id:
					index = at
			if index <= 0:
				_show_status(tr("There is no node before %s to go under") % code, true)
				return null
			var under := siblings[index - 1]
			return await move(id, String(under.get("id", "")), free_code(String(under.get("code", "")), taken))
		KEY_LEFT:
			if parent == null:
				_show_status(tr("%s is already at the top") % code, true)
				return null
			var grandparent: Variant = _parent_of(String(parent))
			var grand_code := _code_of(String(grandparent)) if grandparent != null else ""
			return await move(id, grandparent, free_code(grand_code, taken, maxi(last_number(parent_code), 0)))
	return null


## Coroutine. A node dropped on `target` (`section` 0) goes under it; dropped above or below it (-1, 1) it goes beside it.
func drop_on(id: String, target: String, section: int) -> IpcEnvelope:
	if id.is_empty() or target.is_empty() or id == target or _is_inside(target, id):
		return null
	if section == 0:
		return await move(id, target, free_code(_code_of(target), codes()))
	var parent: Variant = _parent_of(target)
	var parent_code := _code_of(String(parent)) if parent != null else ""
	var number := last_number(_code_of(target))
	var code := free_code(parent_code, codes(), maxi(number, 0)) if section > 0 else free_code_below(parent_code, codes(), number)
	if code.is_empty():
		code = free_code(parent_code, codes(), maxi(number, 0))
	return await move(id, parent, code)


## Whether `id` lies under `ancestor`.
func _is_inside(id: String, ancestor: String) -> bool:
	var at: Variant = _parent_of(id)
	while at != null:
		if String(at) == ancestor:
			return true
		at = _parent_of(String(at))
	return false


func _drag_data(at_position: Vector2) -> Variant:
	var item := _tree.get_item_at_position(at_position)
	if item == null:
		return null
	_tree.drop_mode_flags = Tree.DROP_MODE_ON_ITEM | Tree.DROP_MODE_INBETWEEN
	var preview := Label.new()
	preview.text = item.get_text(COL_CODE)
	_tree.set_drag_preview(preview)
	return {"wbs_node": String(item.get_metadata(COL_CODE))}


func _can_drop(at_position: Vector2, data: Variant) -> bool:
	var item := _tree.get_item_at_position(at_position)
	if not data is Dictionary or not (data as Dictionary).has("wbs_node") or item == null:
		return false
	var id := String(data["wbs_node"])
	var target := String(item.get_metadata(COL_CODE))
	return id != target and not _is_inside(target, id)


func _drop(at_position: Vector2, data: Variant) -> void:
	_tree.drop_mode_flags = Tree.DROP_MODE_DISABLED
	var item := _tree.get_item_at_position(at_position)
	if item == null or not data is Dictionary:
		return
	await drop_on(String(data.get("wbs_node", "")), String(item.get_metadata(COL_CODE)), _tree.get_drop_section_at_position(at_position))


# --- delete ---------------------------------------------------------------------------------------------------------

## Coroutine. Deletes the selected node and its descendants; refused while objects use them, it offers **Move its objects to…**.
func delete_selected() -> IpcEnvelope:
	var id := selected_id()
	if id.is_empty():
		return null
	_move_row.visible = false
	var envelope := await _command("wbs.delete", {"id": id}, false)
	if envelope != null and envelope.type != "res" and String(envelope.error.get("key", "")) == IN_USE:
		_offer_targets(id)
		_show_status(Messages.of_error(envelope.error), true)
	elif envelope != null and envelope.type != "res":
		_show_status(Messages.of_error(envelope.error), true)
	return envelope


## Coroutine. **Move its objects to…**: the node of the last refused delete goes, and its objects move to `target`, in one command.
func delete_moving_to(target: String) -> IpcEnvelope:
	if _pending_delete.is_empty() or target.is_empty():
		return null
	var envelope := await _command("wbs.delete", {"id": _pending_delete, "reassign_to": target})
	if envelope != null and envelope.type == "res":
		_pending_delete = ""
		_move_row.visible = false
	return envelope


func _offer_targets(id: String) -> void:
	_pending_delete = id
	_targets.clear()
	for node: Dictionary in _session.wbs_nodes():
		var other := String(node.get("id", ""))
		if other == id or _is_inside(other, id):
			continue
		_targets.add_item(tr("%s %s") % [String(node.get("code", "")), String(node.get("name", ""))])
		_targets.set_item_metadata(_targets.item_count - 1, other)
	_move_delete.disabled = _targets.item_count == 0
	_move_row.visible = true


# --- templates and the assignment -----------------------------------------------------------------------------------

## Coroutine. Applies the example template the backend ships, by its name (T-251): the backend reads it from its own package.
func apply_example() -> IpcEnvelope:
	return await _apply({"builtin": QuantitiesSession.EXAMPLE_WBS})


## Coroutine. Applies the `coypu/wbs/1` template in the file at `path`.
func apply_file(path: String) -> IpcEnvelope:
	var text := FileAccess.get_file_as_string(path)
	if text.is_empty():
		_show_status(tr("%s could not be read") % path.get_file(), true)
		return null
	return await _apply({"text": text})


func _apply(params: Dictionary) -> IpcEnvelope:
	var envelope := await _command("wbs.apply_template", params)
	if envelope != null and envelope.type == "res":
		_show_status(applied_text(String(envelope.result.get("name", "")), int(envelope.result.get("created", 0))))
	return envelope


# --- the count sentences (T-272, F389) -------------------------------------------------------------------------

static func applied_text(template: String, created: int) -> String:
	return TranslationServer.translate("Template applied: %s, %s") % [template,
		TranslationServer.translate_plural("%s new node", "%s new nodes", created) % Fmt.count(created)]


static func node_objects_text(count: int) -> String:
	return TranslationServer.translate_plural("%s object of the active variant is assigned to this node",
		"%s objects of the active variant are assigned to this node", count) % Fmt.count(count)


## The status line after **Assign selection**, or after **Clear** with `clear`.
static func assigned_text(count: int, clear: bool) -> String:
	if clear:
		return TranslationServer.translate_plural("%s object is placed by the template's rules again",
			"%s objects are placed by the template's rules again", count) % Fmt.count(count)
	return TranslationServer.translate_plural("%s object assigned", "%s objects assigned", count) % Fmt.count(count)


static func assign_tip(count: int) -> String:
	return TranslationServer.translate_plural("Assign the %s selected object to the selected node",
		"Assign the %s selected objects to the selected node", count) % Fmt.count(count)


## The ids **Assign selection** sends: the selection's, each once.
func selection_ids() -> PackedStringArray:
	var found := PackedStringArray()
	var given: Variant = _selection.call() if _selection.is_valid() else PackedStringArray()
	if given is PackedStringArray or given is Array:
		for id: Variant in given:
			if not String(id).is_empty() and not found.has(String(id)):
				found.append(String(id))
	return found


## Coroutine. **Assign selection**: `entity.set_wbs` of the selected objects to the selected node; with `clear`, to none.
func assign_selection(clear := false) -> IpcEnvelope:
	var ids := selection_ids()
	var node := selected_id()
	if ids.is_empty() or (node.is_empty() and not clear):
		return null
	var envelope := await _command("entity.set_wbs", {"ids": Array(ids), "wbs_id": null if clear else node})
	if envelope != null and envelope.type == "res":
		_show_status(assigned_text(int(envelope.result.get("changed", 0)), clear))
	return envelope


## Coroutine. Ctrl+Z in the dialog: one step back, then the tree is read again.
func undo() -> IpcEnvelope:
	return await _command("history.undo", {})


func redo() -> IpcEnvelope:
	return await _command("history.redo", {})


func _command(method: String, params: Dictionary, report := true) -> IpcEnvelope:
	if _session == null or _busy:
		return null
	_busy = true
	var envelope := await _session.send(method, params)
	_busy = false
	if envelope != null and envelope.type == "res":
		_show_status("")
		await reload()
		changed.emit()
	elif envelope != null and report:
		_show_status(Messages.of_error(envelope.error), true)
	_refresh_buttons()
	return envelope


func _show_status(text: String, problem := false) -> void:
	_status.text = text
	_status.visible = not text.is_empty()
	if problem:
		_status.add_theme_color_override(&"font_color", ERROR_COLOUR)
	else:
		_status.remove_theme_color_override(&"font_color")


func _refresh_buttons() -> void:
	var has_node := not selected_id().is_empty()
	_add_under.disabled = not has_node
	_rename.disabled = not has_node
	_delete.disabled = not has_node
	var count := selection_ids().size()
	_assign.disabled = not has_node or count == 0
	_clear.disabled = count == 0
	_assign.tooltip_text = assign_tip(count) if count > 0 \
		else tr("Select objects in the view or a row of the Quantities panel first")
	_clear.tooltip_text = tr("Clear the selected objects' own node: the template's rules place them again")


# --- keys -----------------------------------------------------------------------------------------------------------

func _on_tree_input(event: InputEvent) -> void:
	var key := event as InputEventKey
	if key == null or not key.pressed:
		return
	if key.alt_pressed and [KEY_UP, KEY_DOWN, KEY_LEFT, KEY_RIGHT].has(key.keycode):
		_tree.accept_event()
		move_by(key.keycode)
	elif key.keycode == KEY_DELETE and not key.echo:
		_tree.accept_event()
		delete_selected()
	elif key.keycode == KEY_F2 and not key.echo:
		_tree.accept_event()
		begin(MODE_RENAME)


func _input(event: InputEvent) -> void:
	var key := event as InputEventKey
	if key == null or not key.pressed or key.echo or not visible or not key.ctrl_pressed:
		return
	var owner := get_viewport().gui_get_focus_owner()
	if owner is LineEdit:
		return
	if key.keycode == KEY_Z and not key.shift_pressed:
		set_input_as_handled()
		undo()
	elif key.keycode == KEY_Y or (key.keycode == KEY_Z and key.shift_pressed):
		set_input_as_handled()
		redo()


# --- building -------------------------------------------------------------------------------------------------------

func _build() -> void:
	var margin := MarginContainer.new()
	margin.name = "Margin"
	for side: StringName in [&"margin_left", &"margin_right", &"margin_top", &"margin_bottom"]:
		margin.add_theme_constant_override(side, 12)
	add_child(margin)
	var column := VBoxContainer.new()
	column.name = "Column"
	column.add_theme_constant_override(&"separation", 6)
	margin.add_child(column)
	_template_label.name = "Template"
	_template_label.theme_type_variation = &"MutedLabel"
	column.add_child(_template_label)
	var tools := HFlowContainer.new()
	tools.name = "Tools"
	tools.add_theme_constant_override(&"h_separation", 4)
	column.add_child(tools)
	for entry: Array in [[_add, "Add", tr("Add"), tr("Add a node beside the selected one, or at the top")],
			[_add_under, "AddUnder", tr("Add under"), tr("Add a node under the selected one")],
			[_rename, "Rename", tr("Rename"), tr("Rename\nChange the selected node's code or name (F2). Its descendants' codes follow.")],
			[_delete, "Delete", tr("Delete"), tr("Delete\nDelete the selected node and its descendants (Delete).")]]:
		var button: Button = entry[0]
		button.name = entry[1]
		button.text = entry[2]
		button.tooltip_text = entry[3]
		tools.add_child(button)
	_add.pressed.connect(begin.bind(MODE_ADD))
	_add_under.pressed.connect(begin.bind(MODE_ADD_UNDER))
	_rename.pressed.connect(begin.bind(MODE_RENAME))
	_delete.pressed.connect(func() -> void: delete_selected())
	_template.name = "ApplyTemplate"
	_template.text = tr("Apply template") + " ▾"
	_template.tooltip_text = tr("Apply a WBS template: its nodes the project lacks are added and its rules place the objects")
	_template.flat = false
	_template.get_popup().add_item(tr("Example (made up)"), TEMPLATE_EXAMPLE)
	_template.get_popup().add_item(tr("From a file…"), TEMPLATE_FILE)
	_template.get_popup().id_pressed.connect(func(id: int) -> void:
		if id == TEMPLATE_EXAMPLE:
			apply_example()
		else:
			_file_dialog.popup_centered_ratio(0.6))
	tools.add_child(_template)
	_tree.name = "Nodes"
	_tree.columns = 3
	_tree.hide_root = true
	_tree.column_titles_visible = true
	_tree.select_mode = Tree.SELECT_ROW
	_tree.size_flags_vertical = Control.SIZE_EXPAND_FILL
	_tree.custom_minimum_size.y = 240.0
	_tree.set_column_title(COL_CODE, tr("Code"))
	_tree.set_column_title(COL_NAME, tr("Name"))
	_tree.set_column_title(COL_OBJECTS, tr("Objects"))
	_tree.set_column_title_tooltip_text(COL_OBJECTS, tr("The objects of the active variant assigned to the node itself"))
	_tree.set_column_expand(COL_CODE, false)
	_tree.set_column_custom_minimum_width(COL_CODE, int(CODE_W * 1.5))
	_tree.set_column_expand(COL_OBJECTS, false)
	_tree.set_column_custom_minimum_width(COL_OBJECTS, 72)
	_tree.item_selected.connect(_refresh_buttons)
	_tree.item_activated.connect(begin.bind(MODE_RENAME))
	_tree.gui_input.connect(_on_tree_input)
	_tree.set_drag_forwarding(_drag_data, _can_drop, _drop)
	_tree.tooltip_text = tr("Drag a node onto another to put it under it, or between two to put it beside them; Alt+arrows move it too")
	column.add_child(_tree)
	_form.name = "Form"
	_form.add_theme_constant_override(&"separation", 4)
	_form.visible = false
	column.add_child(_form)
	_code.name = "Code"
	_code.custom_minimum_size.x = CODE_W
	_code.placeholder_text = tr("Code")
	_code.max_length = 32
	_code.tooltip_text = tr("1 to 32 characters: a letter or a digit, then letters, digits, '.', '_' or '-'; it starts with its parent's code")
	_form.add_child(_code)
	_name_edit.name = "Name"
	_name_edit.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_name_edit.placeholder_text = tr("Name")
	_name_edit.max_length = 200
	_name_edit.text_submitted.connect(func(_text: String) -> void: apply_form())
	_form.add_child(_name_edit)
	_form_ok.name = "FormOk"
	_form_ok.text = tr("Create")
	_form_ok.pressed.connect(func() -> void: apply_form())
	_form.add_child(_form_ok)
	_form_cancel.name = "FormCancel"
	_form_cancel.text = tr("Cancel")
	_form_cancel.pressed.connect(_end_form)
	_form.add_child(_form_cancel)
	_move_row.name = "MoveObjects"
	_move_row.add_theme_constant_override(&"separation", 4)
	_move_row.visible = false
	column.add_child(_move_row)
	var move_caption := Label.new()
	move_caption.text = tr("Move its objects to")
	_move_row.add_child(move_caption)
	_targets.name = "Targets"
	_targets.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_targets.clip_text = true
	_targets.fit_to_longest_item = false
	_move_row.add_child(_targets)
	_move_delete.name = "MoveAndDelete"
	_move_delete.text = tr("Move and delete")
	_move_delete.tooltip_text = tr("The objects move to the chosen node and the node goes, as one step")
	_move_delete.pressed.connect(func() -> void:
		if _targets.selected >= 0:
			delete_moving_to(String(_targets.get_item_metadata(_targets.selected))))
	_move_row.add_child(_move_delete)
	var assign_row := HBoxContainer.new()
	assign_row.name = "AssignRow"
	assign_row.add_theme_constant_override(&"separation", 4)
	column.add_child(assign_row)
	_assign.name = "AssignSelection"
	_assign.text = tr("Assign selection")
	_assign.pressed.connect(func() -> void: assign_selection())
	assign_row.add_child(_assign)
	_clear.name = "ClearAssignment"
	_clear.text = tr("Clear assignment")
	_clear.pressed.connect(func() -> void: assign_selection(true))
	assign_row.add_child(_clear)
	_status.name = "Status"
	_status.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_status.visible = false
	column.add_child(_status)
	_file_dialog.name = "WbsTemplateFile"
	_file_dialog.title = tr("Apply a WBS template")
	_file_dialog.file_mode = FileDialog.FILE_MODE_OPEN_FILE
	_file_dialog.access = FileDialog.ACCESS_FILESYSTEM
	_file_dialog.filters = PackedStringArray(["%s ; %s" % [TEMPLATE_PATTERNS, tr("WBS templates")]])
	_file_dialog.file_selected.connect(func(path: String) -> void: apply_file(path))
	add_child(_file_dialog)
	_refresh_buttons()
