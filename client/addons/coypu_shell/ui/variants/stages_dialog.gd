class_name StagesDialog
extends AcceptDialog
## The Stages dialog (T-182, D52): the construction stages in order, with the design objects in each. New adds one at the end, Rename
## renames the selected one, Up and Down reorder, and Delete asks first; when objects are in the stage, it asks which stage receives
## them, or none (`stage.delete {reassign_to}`). Each action is one backend command, so it is one history entry. Escape closes the
## dialog, and the focus returns where it came from.

const COLUMN_NAME := 0
const COLUMN_OBJECTS := 1
const SIZE := Vector2i(560, 400)
const NAME_MAX := 120

var _tree: Tree
var _problem: Label
var _buttons := {}
var _prompt: VariantTextPrompt
var _prompt_action := &""
var _confirm: ConfirmationDialog
var _reassign: OptionButton
var _reassign_row: HBoxContainer
var _question: Label
var _stages: Array[Dictionary] = []
var _busy := false
var _return_focus: Control


func _init() -> void:
	name = "StagesDialog"
	title = tr("Construction stages")
	visible = false
	exclusive = false
	dialog_hide_on_ok = true
	dialog_close_on_escape = true
	ok_button_text = tr("Close")
	wrap_controls = false


func _ready() -> void:
	var margin := MarginContainer.new()
	margin.name = "Margin"
	for side: StringName in [&"margin_left", &"margin_right", &"margin_top", &"margin_bottom"]:
		margin.add_theme_constant_override(side, 12)
	margin.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	add_child(margin)
	var column := VBoxContainer.new()
	column.name = "Column"
	column.add_theme_constant_override(&"separation", 8)
	margin.add_child(column)
	_tree = Tree.new()
	_tree.name = "Stages"
	_tree.columns = 2
	_tree.hide_root = true
	_tree.select_mode = Tree.SELECT_ROW
	_tree.column_titles_visible = true
	_tree.focus_mode = Control.FOCUS_ALL
	_tree.size_flags_vertical = Control.SIZE_EXPAND_FILL
	_tree.custom_minimum_size = Vector2(0, 180)
	_tree.set_column_title(COLUMN_NAME, tr("Stage"))
	_tree.set_column_title(COLUMN_OBJECTS, tr("Design objects"))
	_tree.set_column_expand(COLUMN_OBJECTS, false)
	_tree.set_column_custom_minimum_width(COLUMN_OBJECTS, 140)
	_tree.item_selected.connect(_update_buttons)
	column.add_child(_tree)
	var row := HBoxContainer.new()
	row.name = "Actions"
	row.add_theme_constant_override(&"separation", 6)
	column.add_child(row)
	for spec: Array in [
		[&"new", tr("New…"), tr("Add a stage at the end of the list.")],
		[&"rename", tr("Rename…"), tr("Give the selected stage another name.")],
		[&"up", tr("Up"), tr("Move the selected stage one place earlier.")],
		[&"down", tr("Down"), tr("Move the selected stage one place later.")],
		[&"delete", tr("Delete…"), tr("Delete the selected stage. Undo brings it back.")],
	]:
		var button := Button.new()
		button.name = "Button_%s" % String(spec[0])
		button.text = String(spec[1])
		button.tooltip_text = String(spec[2])
		button.focus_mode = Control.FOCUS_ALL
		button.pressed.connect(_on_action.bind(StringName(spec[0])))
		row.add_child(button)
		_buttons[spec[0]] = button
	_problem = Label.new()
	_problem.name = "Problem"
	_problem.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_problem.add_theme_color_override(&"font_color", Color(0.7059, 0.1373, 0.0941))
	_problem.visible = false
	column.add_child(_problem)
	_prompt = VariantTextPrompt.new()
	_prompt.text_confirmed.connect(_on_prompt_confirmed)
	add_child(_prompt)
	_confirm = ConfirmationDialog.new()
	_confirm.name = "DeleteConfirmation"
	_confirm.title = tr("Delete the stage")
	_confirm.ok_button_text = tr("Delete")
	_confirm.cancel_button_text = tr("Cancel")
	_confirm.dialog_close_on_escape = true
	var box := VBoxContainer.new()
	box.name = "Box"
	box.add_theme_constant_override(&"separation", 8)
	_confirm.add_child(box)
	_question = Label.new()
	_question.name = "Question"
	_question.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_question.custom_minimum_size = Vector2(400, 0)
	box.add_child(_question)
	_reassign_row = HBoxContainer.new()
	_reassign_row.name = "Reassign"
	box.add_child(_reassign_row)
	var caption := Label.new()
	caption.text = tr("Move its objects to")
	_reassign_row.add_child(caption)
	_reassign = OptionButton.new()
	_reassign.name = "ReassignTo"
	_reassign.focus_mode = Control.FOCUS_ALL
	_reassign.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_reassign_row.add_child(_reassign)
	_confirm.confirmed.connect(_on_delete_confirmed)
	add_child(_confirm)
	visibility_changed.connect(_on_visibility_changed)


## Coroutine. Opens the dialog and lists the stages. The control that had the focus gets it back on close.
func open() -> void:
	_return_focus = get_parent().get_viewport().gui_get_focus_owner() if get_parent() != null else null
	_problem.visible = false
	popup_centered_clamped(SIZE, 0.95)
	_tree.grab_focus()
	await reload("")


func tree() -> Tree:
	return _tree


func button(action: StringName) -> Button:
	return _buttons.get(action) as Button


func prompt() -> VariantTextPrompt:
	return _prompt


func delete_confirmation() -> ConfirmationDialog:
	return _confirm


func delete_question_label() -> Label:
	return _question


func reassign_picker() -> OptionButton:
	return _reassign


func problem_label() -> Label:
	return _problem


func stages() -> Array[Dictionary]:
	return _stages


func is_busy() -> bool:
	return _busy


func selected_id() -> String:
	var item := _tree.get_selected()
	return String(item.get_metadata(COLUMN_NAME)) if item != null else ""


func select_stage(stage_id: String) -> void:
	var root := _tree.get_root()
	if root == null:
		return
	for item: TreeItem in root.get_children():
		if String(item.get_metadata(COLUMN_NAME)) == stage_id:
			item.select(COLUMN_NAME)
	_update_buttons()


## Coroutine. Lists the stages again (`stage.list`) and selects `select_id`, or the first.
func reload(select_id: String) -> void:
	var envelope := await Session.design_request("stage.list", {})
	if envelope.type != "res":
		_show_problem(envelope.error)
		return
	_stages.clear()
	for stage: Variant in envelope.result.get("stages", []):
		if stage is Dictionary:
			_stages.append(stage)
	_tree.clear()
	var root := _tree.create_item()
	for stage: Dictionary in _stages:
		var item := _tree.create_item(root)
		item.set_metadata(COLUMN_NAME, String(stage.get("id", "")))
		item.set_text(COLUMN_NAME, String(stage.get("name", "")))
		item.set_text(COLUMN_OBJECTS, Fmt.count(int(stage.get("objects", 0))))
		item.set_text_alignment(COLUMN_OBJECTS, HORIZONTAL_ALIGNMENT_CENTER)
	if not select_id.is_empty():
		select_stage(select_id)
	elif not _stages.is_empty():
		select_stage(String(_stages[0].get("id", "")))
	_update_buttons()


## The question Delete asks: the stage's name, and, when objects are in it, that they move to the stage chosen below.
static func delete_question(stage: Dictionary) -> String:
	var count := int(stage.get("objects", 0))
	if count == 0:
		return TranslationServer.translate("Delete the stage “%s”?") % String(stage.get("name", ""))
	var objects := TranslationServer.translate_plural("%s design object is", "%s design objects are", count) % Fmt.count(count)
	return TranslationServer.translate("Delete the stage “%s”? %s in it: choose where they go.") % [String(stage.get("name", "")), objects]


func _index_of(stage_id: String) -> int:
	for index in _stages.size():
		if String(_stages[index].get("id", "")) == stage_id:
			return index
	return -1


func _update_buttons() -> void:
	var index := _index_of(selected_id())
	var has := index >= 0
	(_buttons[&"new"] as Button).disabled = _busy
	(_buttons[&"rename"] as Button).disabled = not has or _busy
	(_buttons[&"delete"] as Button).disabled = not has or _busy
	(_buttons[&"up"] as Button).disabled = not has or index == 0 or _busy
	(_buttons[&"down"] as Button).disabled = not has or index == _stages.size() - 1 or _busy


func _on_action(action: StringName) -> void:
	if _busy:
		return
	var index := _index_of(selected_id())
	match action:
		&"new":
			_prompt_action = &"new"
			_prompt.ask(tr("New stage"), tr("The name of the new stage:"), "", NAME_MAX)
		&"rename":
			if index < 0:
				return
			_prompt_action = &"rename"
			_prompt.ask(tr("Rename the stage"), tr("The new name of “%s”:") % String(_stages[index].get("name", "")),
				String(_stages[index].get("name", "")), NAME_MAX)
		&"up", &"down":
			if index < 0:
				return
			var ids := PackedStringArray()
			for stage: Dictionary in _stages:
				ids.append(String(stage.get("id", "")))
			var other := index - 1 if action == &"up" else index + 1
			if other < 0 or other >= ids.size():
				return
			var moved := ids[index]
			ids[index] = ids[other]
			ids[other] = moved
			_run("stage.reorder", {"ids": Array(ids)}, moved)
		&"delete":
			if index < 0:
				return
			var stage := _stages[index]
			_question.text = delete_question(stage)
			_reassign.clear()
			_reassign.add_item(tr("No stage"))
			_reassign.set_item_metadata(0, null)
			for other_stage: Dictionary in _stages:
				if other_stage == stage:
					continue
				_reassign.add_item(String(other_stage.get("name", "")))
				_reassign.set_item_metadata(_reassign.item_count - 1, String(other_stage.get("id", "")))
			_reassign.select(0)
			_reassign_row.visible = int(stage.get("objects", 0)) > 0
			_confirm.popup_centered(Vector2i(440, 0))
			_confirm.get_cancel_button().grab_focus()


func _on_prompt_confirmed(text: String) -> void:
	match _prompt_action:
		&"new":
			_run("stage.create", {"name": text}, "")
		&"rename":
			_run("stage.update", {"id": selected_id(), "name": text}, selected_id())
	_prompt_action = &""


func _on_delete_confirmed() -> void:
	var stage_id := selected_id()
	var params := {"id": stage_id}
	var index := _index_of(stage_id)
	if index >= 0 and int(_stages[index].get("objects", 0)) > 0:
		params["reassign_to"] = _reassign.get_item_metadata(maxi(_reassign.selected, 0))
	_run("stage.delete", params, "")


## Coroutine. Sends one command and lists the stages again; a refusal shows its sentence under the list.
func _run(method: String, params: Dictionary, select_after: String) -> void:
	_busy = true
	_update_buttons()
	_problem.visible = false
	var envelope := await Session.design_request(method, params)
	_busy = false
	if envelope.type != "res":
		_show_problem(envelope.error)
		_update_buttons()
		return
	var created := String(envelope.result.get("id", "")) if method == "stage.create" else select_after
	await reload(created)
	EventBus.status_message.emit(tr("Done. Ctrl+Z undoes it."))


func _show_problem(error: Dictionary) -> void:
	_problem.text = Messages.text(String(error.get("key", "")), error.get("args", {}), String(error.get("message", "")))
	_problem.visible = true


func _on_visibility_changed() -> void:
	if not visible:
		_prompt.hide()
		_confirm.hide()
		if is_instance_valid(_return_focus) and _return_focus.is_visible_in_tree():
			_return_focus.grab_focus.call_deferred()
		_return_focus = null
