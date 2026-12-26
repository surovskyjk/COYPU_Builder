class_name VariantsDialog
extends AcceptDialog
## The Variants dialog (T-182, D17): the project's variants with their name, note, parent, creation time and design-object count, and
## the actions on the selected one. New copies it; Rename and Note ask for the text; Make preferred moves the mark; Delete asks first and
## says how many design objects go with it. Each action is one backend command, so it is one history entry that undo takes back. Compare
## opens the Compare dialog for the selected variant and the one chosen beside the button. A refusal shows its sentence in the dialog.
## Escape closes the dialog, and the focus returns where it came from.

## Emitted when Compare is pressed: the shell opens the Compare dialog for variants `a` and `b`.
signal compare_requested(a: String, b: String)

const COLUMN_NAME := 0
const COLUMN_NOTE := 1
const COLUMN_PARENT := 2
const COLUMN_CREATED := 3
const COLUMN_OBJECTS := 4
const SIZE := Vector2i(820, 460)
const NAME_MAX := 80
const NOTE_MAX := 500
## The longest line of a note's tooltip, in characters (T-264): a long note wraps there instead of running off the screen.
const NOTE_TIP_CHARS := 72

var _tree: Tree
var _problem: Label
var _buttons := {}
var _compare_with: OptionButton
var _prompt: VariantTextPrompt
var _confirm: ConfirmationDialog
var _prompt_action := &""
var _busy := false
var _return_focus: Control


func _init() -> void:
	name = "VariantsDialog"
	title = tr("Variants")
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
	column.size_flags_vertical = Control.SIZE_EXPAND_FILL
	margin.add_child(column)
	_tree = Tree.new()
	_tree.name = "Variants"
	_tree.columns = 5
	_tree.hide_root = true
	_tree.select_mode = Tree.SELECT_ROW
	_tree.column_titles_visible = true
	_tree.focus_mode = Control.FOCUS_ALL
	_tree.size_flags_vertical = Control.SIZE_EXPAND_FILL
	_tree.custom_minimum_size = Vector2(0, 180)
	for pair: Array in [[COLUMN_NAME, tr("Name")], [COLUMN_NOTE, tr("Note")], [COLUMN_PARENT, tr("Copied from")],
			[COLUMN_CREATED, tr("Created")], [COLUMN_OBJECTS, tr("Design objects")]]:
		_tree.set_column_title(int(pair[0]), String(pair[1]))
	_tree.set_column_expand(COLUMN_NAME, true)
	_tree.set_column_expand(COLUMN_NOTE, true)
	for fixed: Array in [[COLUMN_PARENT, 120], [COLUMN_CREATED, 140], [COLUMN_OBJECTS, 130]]:
		_tree.set_column_expand(int(fixed[0]), false)
		_tree.set_column_custom_minimum_width(int(fixed[0]), int(fixed[1]))
	_tree.item_selected.connect(_update_buttons)
	column.add_child(_tree)
	var row := HBoxContainer.new()
	row.name = "Actions"
	row.add_theme_constant_override(&"separation", 6)
	column.add_child(row)
	for spec: Array in [
		[&"new", tr("New", "variant"), tr("A copy of the selected variant, with its design objects.")],
		[&"rename", tr("Rename…"), tr("Give the selected variant another name.")],
		[&"note", tr("Note…"), tr("Write a note on the selected variant.")],
		[&"prefer", tr("Make preferred"), tr("The project opens on the preferred variant.")],
		[&"delete", tr("Delete…"), tr("Delete the selected variant and its design objects. Undo brings them back.")],
	]:
		var button := Button.new()
		button.name = "Button_%s" % String(spec[0])
		button.text = String(spec[1])
		button.tooltip_text = String(spec[2])
		button.focus_mode = Control.FOCUS_ALL
		button.pressed.connect(_on_action.bind(StringName(spec[0])))
		row.add_child(button)
		_buttons[spec[0]] = button
	var compare_row := HBoxContainer.new()
	compare_row.name = "CompareRow"
	compare_row.add_theme_constant_override(&"separation", 6)
	column.add_child(compare_row)
	var compare := Button.new()
	compare.name = "Button_compare"
	compare.text = tr("Compare with")
	compare.tooltip_text = tr("Compare the selected variant's design objects with those of the variant chosen beside.")
	compare.focus_mode = Control.FOCUS_ALL
	compare.pressed.connect(_on_compare)
	compare_row.add_child(compare)
	_buttons[&"compare"] = compare
	_compare_with = OptionButton.new()
	_compare_with.name = "CompareWith"
	_compare_with.fit_to_longest_item = false
	_compare_with.clip_text = true
	_compare_with.custom_minimum_size = Vector2(200, 0)
	_compare_with.focus_mode = Control.FOCUS_ALL
	compare_row.add_child(_compare_with)
	_problem = Label.new()
	_problem.name = "Problem"
	_problem.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_problem.theme_type_variation = &"ErrorLabel"
	_problem.visible = false
	column.add_child(_problem)
	_prompt = VariantTextPrompt.new()
	_prompt.text_confirmed.connect(_on_prompt_confirmed)
	add_child(_prompt)
	_confirm = ConfirmationDialog.new()
	_confirm.name = "DeleteConfirmation"
	_confirm.title = tr("Delete the variant")
	_confirm.ok_button_text = tr("Delete")
	_confirm.cancel_button_text = tr("Cancel")
	_confirm.dialog_close_on_escape = true
	_confirm.dialog_autowrap = true
	_confirm.confirmed.connect(_on_delete_confirmed)
	add_child(_confirm)
	EventBus.variants_changed.connect(_on_variants_changed)
	visibility_changed.connect(_on_visibility_changed)


## Opens the dialog over the shell, with the active variant selected. The control that had the focus gets it back on close.
func open() -> void:
	_return_focus = get_parent().get_viewport().gui_get_focus_owner() if get_parent() != null else null
	_problem.visible = false
	popup_centered_clamped(SIZE, 0.95)
	_fill(Session.active_variant_id())
	_tree.grab_focus()


func tree() -> Tree:
	return _tree


func button(action: StringName) -> Button:
	return _buttons.get(action) as Button


func compare_with() -> OptionButton:
	return _compare_with


func prompt() -> VariantTextPrompt:
	return _prompt


func delete_confirmation() -> ConfirmationDialog:
	return _confirm


func problem_label() -> Label:
	return _problem


func is_busy() -> bool:
	return _busy


## The id of the selected variant, or "".
func selected_id() -> String:
	var item := _tree.get_selected()
	return String(item.get_metadata(COLUMN_NAME)) if item != null else ""


## Selects the row of `variant_id`, when it is listed.
func select_variant(variant_id: String) -> void:
	var root := _tree.get_root()
	if root == null:
		return
	for item: TreeItem in root.get_children():
		if String(item.get_metadata(COLUMN_NAME)) == variant_id:
			item.select(COLUMN_NAME)
			_tree.scroll_to_item(item)
	_update_buttons()


## The rows as the user sees them: `{"id", "name", "note", "parent", "created", "objects"}`, top to bottom.
func rows() -> Array[Dictionary]:
	var found: Array[Dictionary] = []
	var root := _tree.get_root()
	if root == null:
		return found
	for item: TreeItem in root.get_children():
		found.append({
			"id": String(item.get_metadata(COLUMN_NAME)), "name": item.get_text(COLUMN_NAME), "note": item.get_text(COLUMN_NOTE),
			"parent": item.get_text(COLUMN_PARENT), "created": item.get_text(COLUMN_CREATED), "objects": item.get_text(COLUMN_OBJECTS),
		})
	return found


## The question Delete asks for `variant`: it names the variant and the design objects that go with it.
static func delete_question(variant: Dictionary) -> String:
	var count := int(variant.get("design_rows", 0))
	var objects := TranslationServer.translate_plural("%s design object", "%s design objects", count) % Fmt.count(count)
	return TranslationServer.translate("Delete the variant “%s”? %s go with it. Undo brings them back.") % [String(variant.get("name", "")), objects]


## A note as its cell shows it: its lines joined by spaces, so the row keeps one line's height (T-264).
static func note_line(note: String) -> String:
	return " ".join(note.strip_edges().split("\n", false)).strip_edges()


## A note's tooltip (T-264): the whole note, each of its lines wrapped by words at [constant NOTE_TIP_CHARS] characters.
static func note_tooltip(note: String) -> String:
	var out := PackedStringArray()
	for paragraph: String in note.strip_edges().split("\n"):
		var line := ""
		for word: String in paragraph.split(" ", false):
			if not line.is_empty() and line.length() + 1 + word.length() > NOTE_TIP_CHARS:
				out.append(line)
				line = word
			else:
				line = word if line.is_empty() else line + " " + word
		out.append(line)
	return "\n".join(out).strip_edges()


func _fill(select_id: String) -> void:
	_tree.clear()
	var root := _tree.create_item()
	_compare_with.clear()
	for variant: Dictionary in Session.variants():
		var item := _tree.create_item(root)
		var variant_id := String(variant.get("id", ""))
		item.set_metadata(COLUMN_NAME, variant_id)
		DataText.set_cell(item, COLUMN_NAME, VariantPicker.item_text(variant))
		# T-264: the note on one line, cut with an ellipsis where the column ends; its tooltip holds the whole note, wrapped
		var note := String(variant.get("note", ""))
		item.set_text(COLUMN_NOTE, note_line(note))
		item.set_text_overrun_behavior(COLUMN_NOTE, TextServer.OVERRUN_TRIM_ELLIPSIS)
		item.set_tooltip_text(COLUMN_NOTE, note_tooltip(note))
		var parent: Variant = variant.get("parent_id")
		DataText.set_cell(item, COLUMN_PARENT, String(Session.variant_by_id(String(parent)).get("name", "")) if parent is String else "—")
		item.set_text(COLUMN_CREATED, Fmt.local_time(String(variant.get("created", ""))))
		item.set_text(COLUMN_OBJECTS, Fmt.count(int(variant.get("design_rows", 0))))
		item.set_text_alignment(COLUMN_OBJECTS, HORIZONTAL_ALIGNMENT_CENTER)
		DataText.add_item(_compare_with, String(variant.get("name", "")))
		_compare_with.set_item_metadata(_compare_with.item_count - 1, variant_id)
	select_variant(select_id if not select_id.is_empty() else Session.active_variant_id())


func _update_buttons() -> void:
	var selected := Session.variant_by_id(selected_id())
	var has := not selected.is_empty()
	var several := Session.variants().size() > 1
	for action: StringName in [&"new", &"rename", &"note"]:
		(_buttons[action] as Button).disabled = not has or _busy
	(_buttons[&"prefer"] as Button).disabled = not has or bool(selected.get("preferred", false)) or _busy
	(_buttons[&"delete"] as Button).disabled = not has or not several or bool(selected.get("preferred", false)) or _busy
	(_buttons[&"compare"] as Button).disabled = not has or not several or _busy
	if has and several:
		var index := -1
		for position in _compare_with.item_count:
			if String(_compare_with.get_item_metadata(position)) != selected_id():
				index = position
				break
		var chosen := _compare_with.selected
		if chosen < 0 or String(_compare_with.get_item_metadata(chosen)) == selected_id():
			_compare_with.select(index)


func _on_action(action: StringName) -> void:
	var variant := Session.variant_by_id(selected_id())
	if variant.is_empty() or _busy:
		return
	match action:
		&"new":
			_prompt_action = &"new"
			_prompt.ask(tr("New variant"), tr("A copy of “%s” with its design objects, named:") % String(variant.get("name", "")),
				tr("%s copy") % String(variant.get("name", "")), NAME_MAX)
		&"rename":
			_prompt_action = &"rename"
			_prompt.ask(tr("Rename the variant"), tr("The new name of “%s”:") % String(variant.get("name", "")),
				String(variant.get("name", "")), NAME_MAX)
		&"note":
			_prompt_action = &"note"
			_prompt.ask(tr("Variant note"), tr("The note on “%s”:") % String(variant.get("name", "")), String(variant.get("note", "")), NOTE_MAX)
		&"prefer":
			_run("variant.set_preferred", {"id": selected_id()}, selected_id())
		&"delete":
			_confirm.dialog_text = delete_question(variant)
			_confirm.popup_centered(Vector2i(440, 0))
			_confirm.get_cancel_button().grab_focus()


func _on_prompt_confirmed(text: String) -> void:
	var variant_id := selected_id()
	match _prompt_action:
		&"new":
			_run("variant.create", {"name": text, "parent_id": variant_id}, "")
		&"rename":
			_run("variant.rename", {"id": variant_id, "name": text}, variant_id)
		&"note":
			_run("variant.set_note", {"id": variant_id, "note": text}, variant_id)
	_prompt_action = &""


func _on_delete_confirmed() -> void:
	_run("variant.delete", {"id": selected_id()}, Session.active_variant_id())


## Coroutine. Sends one command and draws the list again; a refusal shows its sentence under the list.
func _run(method: String, params: Dictionary, select_after: String) -> void:
	_busy = true
	_update_buttons()
	_problem.visible = false
	var envelope := await Session.variant_command(method, params)
	_busy = false
	if envelope.type != "res":
		var error: Dictionary = envelope.error
		_problem.text = Messages.of_error(error)
		_problem.visible = true
		_update_buttons()
		return
	var created := String(envelope.result.get("id", "")) if method == "variant.create" else ""
	if visible:
		_fill(created if not created.is_empty() else select_after)
	EventBus.status_message.emit(tr("Done. Ctrl+Z undoes it."))


func _on_compare() -> void:
	var chosen := _compare_with.selected
	if chosen < 0:
		return
	var other := String(_compare_with.get_item_metadata(chosen))
	if other == selected_id() or selected_id().is_empty():
		return
	compare_requested.emit(selected_id(), other)


func _on_variants_changed() -> void:
	if visible and not _busy:
		_fill(selected_id())


func _on_visibility_changed() -> void:
	if not visible:
		_prompt.hide()
		_confirm.hide()
		if is_instance_valid(_return_focus) and _return_focus.is_visible_in_tree():
			_return_focus.grab_focus.call_deferred()
		_return_focus = null
