class_name AddTopicDialog
extends ConfirmationDialog
## Add topic (T-230, contract 4): the title (required), the type, the priority, the labels, the description, the assignee and the due
## date; the user's name, kept as the setting `review.author`; the selection as the topic's components, with a toggle; and the view the
## topic keeps, its picture taken when the dialog opened. OK emits [signal topic_confirmed]; the editor uploads the picture and sends
## `review.create`.

## OK was pressed: `fields` are the topic's fields as `review.create` takes them; `with_components` keeps the selection.
signal topic_confirmed(fields: Dictionary, with_components: bool, author: String)

const PREVIEW_SIZE := Vector2(240.0, 135.0)
const FIELD_W := 300.0

var _title := LineEdit.new()
var _type := OptionButton.new()
var _priority := OptionButton.new()
var _labels := LineEdit.new()
var _description := LineEdit.new()
var _assignee := LineEdit.new()
var _due := LineEdit.new()
var _author := LineEdit.new()
var _with_components := CheckBox.new()
var _components := Label.new()
var _view := Label.new()
var _preview := TextureRect.new()
var _component_count := 0


func _init() -> void:
	name = "AddTopicDialog"
	title = tr("Add topic")
	ok_button_text = tr("Add topic")
	exclusive = true
	var column := VBoxContainer.new()
	column.add_theme_constant_override(&"separation", 6)
	add_child(column)
	var grid := GridContainer.new()
	grid.columns = 2
	grid.add_theme_constant_override(&"h_separation", 8)
	column.add_child(grid)
	_title.name = "TitleField"
	_title.placeholder_text = tr("What should be looked at")
	_title.text_changed.connect(func(_text: String) -> void: _sync_ok())
	_title.text_submitted.connect(func(_text: String) -> void: _submit())
	for entry: Array in [[tr("Title"), _title], [tr("Type"), _type], [tr("Priority"), _priority], [tr("Labels"), _labels],
			[tr("Description"), _description], [tr("Assignee"), _assignee], [tr("Due date"), _due], [tr("Your name"), _author]]:
		var label := Label.new()
		label.text = entry[0]
		grid.add_child(label)
		var control: Control = entry[1]
		control.custom_minimum_size.x = FIELD_W
		control.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		grid.add_child(control)
	_labels.placeholder_text = tr("Labels, separated by commas")
	_due.placeholder_text = tr("2027-03-31")
	_author.placeholder_text = tr("The name your topics and comments carry")
	_author.tooltip_text = tr("Kept for your next topics and comments. Without a name they carry \"unknown\".")
	for value: String in ReviewPanel.TYPES:
		_type.add_item(ReviewPanel.value_title(value))
		_type.set_item_metadata(_type.item_count - 1, value)
	for value: String in ReviewPanel.PRIORITIES:
		_priority.add_item(ReviewPanel.value_title(value))
		_priority.set_item_metadata(_priority.item_count - 1, value)
	_with_components.name = "WithComponents"
	column.add_child(_with_components)
	_components.name = "Components"
	_components.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_components.custom_minimum_size.x = FIELD_W
	_components.modulate = ReviewPanel.UNRESOLVED_COLOUR
	column.add_child(_components)
	_view.name = "View"
	column.add_child(_view)
	_preview.name = "Preview"
	_preview.custom_minimum_size = PREVIEW_SIZE
	_preview.expand_mode = TextureRect.EXPAND_IGNORE_SIZE
	_preview.stretch_mode = TextureRect.STRETCH_KEEP_ASPECT_CENTERED
	column.add_child(_preview)
	confirmed.connect(_on_confirmed)


func title_field() -> LineEdit:
	return _title


func type_choice() -> OptionButton:
	return _type


func priority_choice() -> OptionButton:
	return _priority


func labels_field() -> LineEdit:
	return _labels


func description_field() -> LineEdit:
	return _description


func assignee_field() -> LineEdit:
	return _assignee


func due_field() -> LineEdit:
	return _due


func author_field() -> LineEdit:
	return _author


func components_box() -> CheckBox:
	return _with_components


func view_text() -> String:
	return _view.text


## Opens the dialog for a topic of the view: `names` are the selection's components, `orthogonal` says the plan view is the one kept,
## `preview` is its picture (null when none could be taken), `author` the setting.
func open_for(names: PackedStringArray, orthogonal: bool, preview: Texture2D, author: String) -> void:
	_title.text = ""
	_labels.text = ""
	_description.text = ""
	_assignee.text = ""
	_due.text = ""
	_type.select(0)
	_priority.select(ReviewPanel.PRIORITIES.find("Normal"))
	_author.text = author
	_component_count = names.size()
	_with_components.text = tr_n("Attach the selection (%s object)", "Attach the selection (%s objects)", names.size()) % Fmt.count(names.size())
	_with_components.button_pressed = not names.is_empty()
	_with_components.disabled = names.is_empty()
	_components.text = ", ".join(names) if not names.is_empty() else tr("Nothing is selected: select objects in the view to attach them.")
	_view.text = tr("The view kept: the plan view (orthogonal)") if orthogonal else tr("The view kept: the 3D view (perspective)")
	_preview.texture = preview
	_preview.visible = preview != null
	_sync_ok()
	popup_centered()
	_title.grab_focus()


## The topic's fields as typed: `title`, `topic_type`, `priority`, `labels`, `description`, `assignee` and `due_date` (null when empty).
func fields() -> Dictionary:
	var assignee := _assignee.text.strip_edges()
	var due := _due.text.strip_edges()
	return {
		"title": _title.text.strip_edges(),
		"topic_type": String(_type.get_item_metadata(_type.selected)),
		"priority": String(_priority.get_item_metadata(_priority.selected)),
		"labels": Array(ReviewPanel.parse_labels(_labels.text)),
		"description": _description.text.strip_edges(),
		"assignee": null if assignee.is_empty() else assignee,
		"due_date": null if due.is_empty() else due,
	}


## Whether the typed fields can be sent: a title, and a due date written as year-month-day when one is given.
func is_valid() -> bool:
	var due := _due.text.strip_edges()
	return not _title.text.strip_edges().is_empty() and (due.is_empty() or RegEx.create_from_string(ReviewPanel.DATE_PATTERN).search(due) != null)


func _sync_ok() -> void:
	get_ok_button().disabled = _title.text.strip_edges().is_empty()


func _submit() -> void:
	if is_valid():
		hide()
		_on_confirmed()


func _on_confirmed() -> void:
	if not is_valid():
		EventBus.status_message.emit(tr("A topic needs a title, and a due date is written as year-month-day, as 2027-03-31"))
		return
	topic_confirmed.emit(fields(), _with_components.button_pressed and _component_count > 0, _author.text.strip_edges())
