class_name ReviewPanel
extends VBoxContainer
## The review topics' panel (T-230, contract 5): the body of the Review dock panel. Above, the list: one row per topic with its status
## dot, its title, type and priority, its comment count and the date it was modified, filtered by status and label and searched by
## title. Below, the topic open: its fields, edited in place (each committed edit is one `review.update`, never one per keystroke), its
## components (a click selects and frames one; a GlobalId the project does not hold is greyed, with a tooltip), its viewpoints as
## thumbnails (a click goes to the viewpoint), its comments in order, and Add comment, optionally with the current view.
##
## Keys (contract 7): the panel is a focus region of the shell, so Tab and Shift+Tab cycle its list, fields and comment field; Enter on a
## row opens it; Ctrl+Enter in the comment field sends the comment. Escape is the editor's: it returns the focus to where it came from.

## A viewpoint thumbnail was pressed.
signal viewpoint_requested(guid: String)
## A component was pressed: the editor selects and frames it.
signal component_requested(entity_id: String)
## Show issue was pressed.
signal issue_requested(issue_id: String)
## Add comment (or Ctrl+Enter): `with_view` adds the current view as the comment's viewpoint.
signal comment_requested(text: String, with_view: bool)
## Delete was pressed with the rows selected.
signal delete_requested(ids: PackedStringArray)

const ANY := ""
const TYPES: Array[String] = ["Issue", "Request", "Comment", "Clash", "Remark"]
const STATUSES: Array[String] = ["Open", "In progress", "Resolved", "Closed"]
const PRIORITIES: Array[String] = ["Low", "Normal", "High", "Critical"]
const STATUS_COLOURS := {"Open": &"warning", "In progress": &"accent", "Resolved": &"ok", "Closed": &"ink_soft"}
const OTHER_STATUS_COLOUR := &"ink"
const DOT_PX := 10
const LIST_MIN_H := 96.0
## The list's columns: the status dot with the title, the comment count (no header: its tooltip names it), the type, the priority and
## the date of the last change. Their least widths fit the docked panel's 320 px.
const COL_TITLE := 0
const COL_COMMENTS := 1
const COL_TYPE := 2
const COL_PRIORITY := 3
const COL_MODIFIED := 4
const COLUMN_MIN_PX: Array[int] = [64, 26, 52, 54, 80]
const THUMB_SIZE := Vector2(112.0, 63.0)
const COMMENT_MIN_H := 56.0
const DATE_PATTERN := "^\\d{4}-\\d{2}-\\d{2}$"
const LABEL_SEPARATOR := ","

var _session: ReviewSession
var _components := Callable()  # (entity_id) -> {kind, name, position}
var _status_filter := OptionButton.new()
var _label_filter := OptionButton.new()
var _search := LineEdit.new()
var _tree := Tree.new()
var _delete := Button.new()
var _empty := Label.new()
var _scroll := ScrollContainer.new()
var _editor := VBoxContainer.new()
var _title := LineEdit.new()
var _type := OptionButton.new()
var _status := OptionButton.new()
var _priority := OptionButton.new()
var _labels := LineEdit.new()
var _assignee := LineEdit.new()
var _due := LineEdit.new()
var _description := LineEdit.new()
var _meta := Label.new()
var _components_box := VBoxContainer.new()
var _show_issue := Button.new()
var _viewpoints := HFlowContainer.new()
var _comments := VBoxContainer.new()
var _comment_field := TextEdit.new()
var _with_view := CheckBox.new()
var _send := Button.new()
var _filters := {"status": ANY, "label": ANY, "search": ""}
var _shown: Array[Dictionary] = []
var _updates := 0
var _rebuilds := 0
var _filling := false
var _in_flight := {}  # field -> true while its update is answered
var _shown_topic := ""
static var _dots := {}


func _init() -> void:
	name = "ReviewPanel"
	size_flags_vertical = Control.SIZE_EXPAND_FILL
	add_theme_constant_override(&"separation", 4)
	_build()


## Binds the panel to `session` and shows what it holds.
func setup(session: ReviewSession) -> void:
	_session = session
	session.topics_changed.connect(refresh_list)
	session.topic_changed.connect(refresh_topic)
	refresh_list()
	refresh_topic()


## `(entity_id) -> Dictionary` with the component's `kind`, `name` and `position`; empty when the project does not hold it.
func set_component_source(source: Callable) -> void:
	_components = source


func session() -> ReviewSession:
	return _session


func tree() -> Tree:
	return _tree


func title_field() -> LineEdit:
	return _title


func type_choice() -> OptionButton:
	return _type


func status_choice() -> OptionButton:
	return _status


func priority_choice() -> OptionButton:
	return _priority


func labels_field() -> LineEdit:
	return _labels


func assignee_field() -> LineEdit:
	return _assignee


func due_field() -> LineEdit:
	return _due


func description_field() -> LineEdit:
	return _description


func comment_field() -> TextEdit:
	return _comment_field


func with_view_box() -> CheckBox:
	return _with_view


func send_button() -> Button:
	return _send


func show_issue_button() -> Button:
	return _show_issue


func delete_button() -> Button:
	return _delete


func filter_controls() -> Array[Control]:
	return [_status_filter, _label_filter, _search]


func components_box() -> VBoxContainer:
	return _components_box


func viewpoints_box() -> HFlowContainer:
	return _viewpoints


func comments_box() -> VBoxContainer:
	return _comments


## Scrolls the open topic so its viewpoints show.
func reveal_viewpoints() -> void:
	_scroll.ensure_control_visible(_viewpoints)


## The windows the panel opens (its dropdowns): the shell counts them as open dialogs.
func windows() -> Array[Window]:
	return [_status_filter.get_popup(), _label_filter.get_popup(), _type.get_popup(), _status.get_popup(), _priority.get_popup()]


## How many field edits the panel has sent: a test sees one per commit, none per keystroke.
func updates_sent() -> int:
	return _updates


func rebuilds() -> int:
	return _rebuilds


## The topics the rows show, in their order.
func shown() -> Array[Dictionary]:
	return _shown


func row_text(index: int, column := 0) -> String:
	var root := _tree.get_root()
	if root == null or index < 0 or index >= root.get_child_count():
		return ""
	return root.get_child(index).get_text(column)


## The filters: `status`, `label` (each "" for any) and `search` (a part of the title).
func set_filter(kind: String, value: String) -> void:
	_filters[kind] = value
	if kind == "search" and _search.text != value:
		_search.text = value
	refresh_list()


func filters() -> Dictionary:
	return _filters.duplicate()


## The ids of the selected rows, in their order.
func selected_ids() -> PackedStringArray:
	var ids := PackedStringArray()
	var item := _tree.get_next_selected(null)
	while item != null:
		ids.append(String(item.get_metadata(0)))
		item = _tree.get_next_selected(item)
	return ids


## Selects row `index` alone.
func select_row(index: int) -> void:
	var root := _tree.get_root()
	if root == null or index < 0 or index >= root.get_child_count():
		return
	_tree.deselect_all()
	var item := root.get_child(index)
	item.select(0)
	_tree.set_selected(item, 0)
	_tree.scroll_to_item(item)


## Coroutine. Opens row `index`'s topic (Enter, a double click).
func open_row(index: int) -> void:
	var root := _tree.get_root()
	if root == null or index < 0 or index >= root.get_child_count():
		return
	await _session.open_topic(String(root.get_child(index).get_metadata(0)))


## The display name of a topic value (a type, a status, a priority): translated when it is one of the standard values, else as it is.
static func value_title(value: String) -> String:
	match value:
		"Issue":
			return TranslationServer.translate("Issue", "review topic type")
		"Request":
			return TranslationServer.translate("Request")
		"Comment":
			return TranslationServer.translate("Comment", "review topic type")
		"Clash":
			return TranslationServer.translate("Clash")
		"Remark":
			return TranslationServer.translate("Remark")
		"Open":
			return TranslationServer.translate("Open", "review topic status")
		"In progress":
			return TranslationServer.translate("In progress")
		"Resolved":
			return TranslationServer.translate("Resolved")
		"Closed":
			return TranslationServer.translate("Closed")
		"Low":
			return TranslationServer.translate("Low")
		"Normal":
			return TranslationServer.translate("Normal")
		"High":
			return TranslationServer.translate("High")
		"Critical":
			return TranslationServer.translate("Critical")
	return value


static func status_colour(status: String, on: Control = null) -> Color:
	return CoypuLook.of(on, STATUS_COLOURS.get(status, OTHER_STATUS_COLOUR))


static func status_icon(status: String, on: Control = null) -> Texture2D:
	var colour := status_colour(status, on)
	var key := colour.to_html()
	if _dots.has(key):
		return _dots[key]
	var image := Image.create(DOT_PX, DOT_PX, false, Image.FORMAT_RGBA8)
	var centre := Vector2(DOT_PX - 1, DOT_PX - 1) * 0.5
	for y in DOT_PX:
		for x in DOT_PX:
			var inside := Vector2(x, y).distance_to(centre) <= DOT_PX * 0.5 - 0.5
			image.set_pixel(x, y, colour if inside else Color(colour, 0.0))
	var texture := ImageTexture.create_from_image(image)
	_dots[key] = texture
	return texture


## Labels typed as one line: split at commas, trimmed, empty ones and repeats dropped.
static func parse_labels(text: String) -> PackedStringArray:
	var labels := PackedStringArray()
	for part: String in text.split(LABEL_SEPARATOR):
		var label := part.strip_edges()
		if not label.is_empty() and not labels.has(label):
			labels.append(label)
	return labels


# --- the list -------------------------------------------------------------------------------------------------------

## A dot's colour is copied into the row, so it is read again when the style changes.
func _notification(what: int) -> void:
	if what != NOTIFICATION_THEME_CHANGED or _tree == null or _tree.get_root() == null:
		return
	for item in _tree.get_root().get_children():
		for topic: Dictionary in _shown:
			if String(topic.get("id", "")) == String(item.get_metadata(COL_TITLE)):
				item.set_icon(COL_TITLE, status_icon(String(topic.get("status", "")), self))


func refresh_list() -> void:
	if _session == null:
		return
	_rebuilds += 1
	_fill_filter(_status_filter, _session.statuses(), "status", tr("Any status"), true)
	_fill_filter(_label_filter, _session.labels(), "label", tr("Any label"), false)
	var selected := selected_ids()
	_shown = ReviewSession.filter_topics(_session.topics(), _filters["status"], _filters["label"], _filters["search"])
	_filling = true
	_tree.clear()
	var root := _tree.create_item()
	for topic: Dictionary in _shown:
		var item := _tree.create_item(root)
		var topic_id := String(topic.get("id", ""))
		var status := String(topic.get("status", ""))
		var comments := int(topic.get("comments", 0))
		var comment_count := tr_n("%s comment", "%s comments", comments) % Fmt.count(comments)
		item.set_metadata(COL_TITLE, topic_id)
		item.set_icon(COL_TITLE, status_icon(status, self))
		DataText.set_cell(item, COL_TITLE, String(topic.get("title", "")))
		item.set_text(COL_COMMENTS, Fmt.count(comments))
		item.set_tooltip_text(COL_COMMENTS, comment_count)
		item.set_text(COL_TYPE, value_title(String(topic.get("topic_type", ""))))
		item.set_text(COL_PRIORITY, value_title(String(topic.get("priority", ""))))
		item.set_text(COL_MODIFIED, Fmt.local_time(String(topic.get("modified", ""))).left(10))
		item.set_tooltip_text(COL_TITLE, tr("%s\n%s, %s priority, %s\nModified %s") % [
			String(topic.get("title", "")), value_title(status), value_title(String(topic.get("priority", ""))), comment_count,
			Fmt.local_time(String(topic.get("modified", "")))])
		if topic_id == _session.open_id() or (selected.has(topic_id) and (selected.has(_session.open_id()) or _session.open_id().is_empty())):
			item.select(COL_TITLE)
	_filling = false
	_empty.visible = _shown.is_empty()
	_empty.text = tr("No review topics yet. Add topic, on the Review tab, takes the current view.") if _session.topics().is_empty() \
		else tr("No topic matches the filters.")
	_delete.disabled = _session.topics().is_empty()


func _fill_filter(button: OptionButton, values: PackedStringArray, kind: String, any_text: String, standard: bool) -> void:
	button.clear()
	button.add_item(any_text)
	button.set_item_metadata(0, ANY)
	var listed := PackedStringArray(STATUSES) if standard else PackedStringArray()
	for value: String in values:
		if not listed.has(value) and not value.is_empty():
			listed.append(value)
	for value: String in listed:
		button.add_item(value_title(value) if standard else value)
		button.set_item_metadata(button.item_count - 1, value)
		if value == _filters[kind]:
			button.select(button.item_count - 1)
	if String(_filters[kind]).is_empty():
		button.select(0)


# --- the topic ------------------------------------------------------------------------------------------------------

func refresh_topic() -> void:
	if _session == null:
		return
	var topic := _session.topic()
	_editor.visible = not topic.is_empty()
	if topic.is_empty():
		_shown_topic = ""
		return
	var same := _shown_topic == String(topic.get("id", ""))
	_shown_topic = String(topic.get("id", ""))
	_set_line(_title, String(topic.get("title", "")), same)
	_fill_choice(_type, TYPES, String(topic.get("topic_type", "")))
	_fill_choice(_status, STATUSES, String(topic.get("status", "")))
	_fill_choice(_priority, PRIORITIES, String(topic.get("priority", "")))
	_set_line(_labels, (LABEL_SEPARATOR + " ").join(PackedStringArray(topic.get("labels", []))), same)
	_set_line(_assignee, _text_or_empty(topic.get("assignee")), same)
	_set_line(_due, _text_or_empty(topic.get("due_date")), same)
	_set_line(_description, String(topic.get("description", "")), same)
	_meta.text = tr("By %s, %s. Modified by %s, %s.") % [String(topic.get("author", "")), Fmt.local_time(String(topic.get("created", ""))),
		String(topic.get("modified_author", "")), Fmt.local_time(String(topic.get("modified", "")))]
	_fill_components(topic)
	var issue: Variant = topic.get("related_issue")
	_show_issue.visible = issue != null and not String(issue).is_empty()
	_fill_viewpoints(topic)
	_fill_comments(topic)


static func _text_or_empty(value: Variant) -> String:
	return "" if value == null else String(value)


## A field keeps what is being typed into it while its topic is read again; another topic replaces it.
func _set_line(field: LineEdit, text: String, same_topic := false) -> void:
	if same_topic and field.has_focus():
		return
	if field.text != text:
		field.text = text


func _fill_choice(button: OptionButton, standard: Array[String], value: String) -> void:
	button.clear()
	var values := standard.duplicate()
	if not value.is_empty() and not values.has(value):
		values.append(value)
	for entry: String in values:
		button.add_item(value_title(entry))
		button.set_item_metadata(button.item_count - 1, entry)
		if entry == value:
			button.select(button.item_count - 1)


## Frees a box's rows at once, so none lingers outside the tree until the frame ends. A refill always follows a backend
## read, never a press of one of these rows, so no row is freed while it emits.
static func _free_rows(box: Node) -> void:
	for child: Node in box.get_children():
		box.remove_child(child)
		child.free()


func _fill_components(topic: Dictionary) -> void:
	_free_rows(_components_box)
	var ids: Array = topic.get("components", [])
	var unresolved: Array = topic.get("unresolved_global_ids", [])
	for entity_id: Variant in ids:
		var info: Dictionary = _components.call(String(entity_id)) if _components.is_valid() else {}
		var button := Button.new()
		button.flat = true
		button.alignment = HORIZONTAL_ALIGNMENT_LEFT
		DataText.show(button, String(info.get("name", "")) if not String(info.get("name", "")).is_empty() else String(entity_id).left(8))
		button.tooltip_text = tr("Select it and frame it in the view")
		button.pressed.connect(func() -> void: component_requested.emit(String(entity_id)))
		_components_box.add_child(button)
	for global_id: Variant in unresolved:
		var label := Label.new()
		label.text = String(global_id)
		label.theme_type_variation = &"MutedLabel"
		label.mouse_filter = Control.MOUSE_FILTER_PASS
		label.tooltip_text = tr("Not found in the project: an IFC GlobalId from a BCF file that names no object of this project")
		_components_box.add_child(label)
	if ids.is_empty() and unresolved.is_empty():
		var none := Label.new()
		none.text = tr("No components")
		none.theme_type_variation = &"MutedLabel"
		_components_box.add_child(none)


func _fill_viewpoints(topic: Dictionary) -> void:
	_free_rows(_viewpoints)
	var index := 0
	for viewpoint: Dictionary in topic.get("viewpoints", []):
		index += 1
		var guid := String(viewpoint.get("guid", ""))
		var button := Button.new()
		button.name = "Viewpoint%d" % index
		button.custom_minimum_size = THUMB_SIZE
		button.text = "" if viewpoint.get("snapshot") != null else tr("View %s") % Fmt.count(index)
		# The picture fills the button: a button's own icon is capped at the theme's icon width.
		var picture := TextureRect.new()
		picture.name = "Picture"
		picture.expand_mode = TextureRect.EXPAND_IGNORE_SIZE
		picture.stretch_mode = TextureRect.STRETCH_KEEP_ASPECT_CENTERED
		picture.mouse_filter = Control.MOUSE_FILTER_IGNORE
		picture.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT, Control.PRESET_MODE_MINSIZE, 3)
		button.add_child(picture)
		var camera: Dictionary = viewpoint.get("camera", {})
		var orthogonal := String(camera.get("kind", "")) == ReviewCamera.ORTHOGONAL
		var view_name := tr("plan view") if orthogonal else tr("3D view")
		button.tooltip_text = tr("Go to viewpoint %s (%s)\nEsc returns to the view before.") % [Fmt.count(index), view_name]
		button.pressed.connect(func() -> void: viewpoint_requested.emit(guid))
		_viewpoints.add_child(button)
		var sha: Variant = viewpoint.get("snapshot")
		if sha != null:
			_load_thumbnail(button, String(sha))


func _load_thumbnail(button: Button, sha256: String) -> void:
	var texture := await _session.snapshot_texture(sha256)
	if is_instance_valid(button) and texture != null:
		(button.get_node(^"Picture") as TextureRect).texture = texture


## The picture a viewpoint's thumbnail shows, or null while it loads or when it has none.
static func thumbnail_of(button: Button) -> Texture2D:
	var picture := button.get_node_or_null(^"Picture") as TextureRect
	return picture.texture if picture != null else null


func _fill_comments(topic: Dictionary) -> void:
	_free_rows(_comments)
	var list: Array = topic.get("comments", [])
	if list.is_empty():
		var none := Label.new()
		none.text = tr("No comments yet")
		none.theme_type_variation = &"MutedLabel"
		_comments.add_child(none)
	for comment: Dictionary in list:
		var head := HBoxContainer.new()
		var who := Label.new()
		who.text = tr("%s, %s") % [String(comment.get("author", "")), Fmt.local_time(String(comment.get("date", "")))]
		who.theme_type_variation = &"HeaderSmall"
		who.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		head.add_child(who)
		var viewpoint: Variant = comment.get("viewpoint")
		if viewpoint != null and not String(viewpoint).is_empty():
			var go := Button.new()
			go.flat = true
			go.text = tr("Its view")
			go.tooltip_text = tr("Go to the view this comment was written in")
			go.pressed.connect(func() -> void: viewpoint_requested.emit(String(viewpoint)))
			head.add_child(go)
		_comments.add_child(head)
		var text := Label.new()
		text.text = String(comment.get("text", ""))
		text.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
		text.custom_minimum_size.x = 120.0
		_comments.add_child(text)


# --- edits ----------------------------------------------------------------------------------------------------------

## Coroutine. Sends the field `field` when its control's value differs from the topic's: one `review.update` per commit.
func commit_field(field: String) -> void:
	var topic := _session.topic() if _session != null else {}
	if topic.is_empty() or _in_flight.has(field):
		return
	var value: Variant = null
	var held: Variant = topic.get(field)
	match field:
		"title":
			value = _title.text.strip_edges()
			if String(value).is_empty():
				EventBus.status_message.emit(tr("A topic needs a title"))
				_title.text = String(held)
				return
		"topic_type", "status", "priority":
			var button: OptionButton = {"topic_type": _type, "status": _status, "priority": _priority}[field]
			value = String(button.get_item_metadata(button.selected)) if button.selected >= 0 else String(held)
		"labels":
			value = Array(parse_labels(_labels.text))
			held = Array(PackedStringArray(held if held != null else []))
		"assignee":
			value = null if _assignee.text.strip_edges().is_empty() else _assignee.text.strip_edges()
		"due_date":
			var typed := _due.text.strip_edges()
			if not typed.is_empty() and not RegEx.create_from_string(DATE_PATTERN).search(typed):
				EventBus.status_message.emit(tr("A due date is written as year-month-day, as 2027-03-31"))
				_due.text = _text_or_empty(held)
				return
			value = null if typed.is_empty() else typed
		"description":
			value = _description.text.strip_edges()
	if value == held or (value is Array and held is Array and value == held):
		return
	_updates += 1
	_in_flight[field] = true
	var envelope := await _session.update_field(field, value)
	_in_flight.erase(field)
	if envelope != null and envelope.type != "res":
		EventBus.status_message.emit(Messages.of_error(envelope.error))
		refresh_topic()


func send_comment() -> void:
	var text := _comment_field.text.strip_edges()
	if text.is_empty():
		return
	comment_requested.emit(text, _with_view.button_pressed)


## The comment was added: the field empties.
func clear_comment() -> void:
	_comment_field.text = ""


func _on_comment_key(event: InputEvent) -> void:
	var key := event as InputEventKey
	if key != null and key.pressed and not key.echo and key.ctrl_pressed and (key.keycode == KEY_ENTER or key.keycode == KEY_KP_ENTER):
		_comment_field.accept_event()
		send_comment()


# --- building -------------------------------------------------------------------------------------------------------

func _build() -> void:
	var filters := HBoxContainer.new()
	filters.name = "Filters"
	filters.add_theme_constant_override(&"separation", 4)
	add_child(filters)
	for entry: Array in [[_status_filter, "StatusFilter", "status", tr("Only topics with this status")],
			[_label_filter, "LabelFilter", "label", tr("Only topics with this label")]]:
		var button: OptionButton = entry[0]
		button.name = entry[1]
		button.clip_text = true
		button.fit_to_longest_item = false
		button.custom_minimum_size.x = 64.0
		# The filters share the row's spare width with the search field, so "Any" shows whole in the docked panel.
		button.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		button.size_flags_stretch_ratio = 0.9
		button.tooltip_text = entry[3]
		var kind: String = entry[2]
		button.item_selected.connect(func(index: int) -> void: set_filter(kind, String(button.get_item_metadata(index))))
		filters.add_child(button)
	_search.name = "Search"
	_search.placeholder_text = tr("Search titles")
	_search.clear_button_enabled = true
	_search.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_search.custom_minimum_size.x = 64.0
	_search.text_changed.connect(func(text: String) -> void: set_filter("search", text))
	filters.add_child(_search)

	_tree.name = "Topics"
	_tree.columns = 5
	_tree.hide_root = true
	_tree.select_mode = Tree.SELECT_MULTI
	_tree.column_titles_visible = true
	_tree.custom_minimum_size.y = LIST_MIN_H
	_tree.size_flags_vertical = Control.SIZE_EXPAND_FILL
	_tree.size_flags_stretch_ratio = 0.45
	var titles := [tr("Title"), "", tr("Type"), tr("Priority"), tr("Modified", "review topic")]
	for column: int in 5:
		_tree.set_column_title(column, titles[column])
		_tree.set_column_expand(column, column == COL_TITLE)
		_tree.set_column_clip_content(column, true)
		_tree.set_column_custom_minimum_width(column, COLUMN_MIN_PX[column])
	_tree.item_activated.connect(_on_row_activated)
	_tree.multi_selected.connect(_on_row_selected)
	add_child(_tree)
	_empty.name = "Empty"
	_empty.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_empty.theme_type_variation = &"MutedLabel"
	add_child(_empty)
	var actions := HBoxContainer.new()
	actions.name = "Actions"
	actions.alignment = BoxContainer.ALIGNMENT_END
	add_child(actions)
	_delete.name = "Delete"
	_delete.text = tr("Delete")
	_delete.tooltip_text = tr("Delete the selected topics. One undo brings them back.")
	_delete.pressed.connect(func() -> void:
		var ids := selected_ids()
		if not ids.is_empty():
			delete_requested.emit(ids))
	actions.add_child(_delete)

	_scroll.name = "TopicScroll"
	_scroll.size_flags_vertical = Control.SIZE_EXPAND_FILL
	_scroll.horizontal_scroll_mode = ScrollContainer.SCROLL_MODE_DISABLED
	add_child(_scroll)
	_editor.name = "Topic"
	_editor.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_editor.add_theme_constant_override(&"separation", 4)
	_scroll.add_child(_editor)
	_title.name = "TitleField"
	_title.placeholder_text = tr("Title")
	_title.tooltip_text = tr("The topic's title. Enter or leaving the field saves it.")
	_editor.add_child(_title)
	var grid := GridContainer.new()
	grid.name = "Fields"
	grid.columns = 2
	grid.add_theme_constant_override(&"h_separation", 6)
	_editor.add_child(grid)
	for entry: Array in [[tr("Type"), _type, "topic_type"], [tr("Status"), _status, "status"], [tr("Priority"), _priority, "priority"]]:
		_add_row(grid, entry[0], entry[1])
		var choice: OptionButton = entry[1]
		var field: String = entry[2]
		choice.fit_to_longest_item = false
		choice.item_selected.connect(func(_index: int) -> void: commit_field(field))
	for entry: Array in [[tr("Labels"), _labels, "labels", tr("Labels, separated by commas")],
			[tr("Assignee"), _assignee, "assignee", tr("Nobody")], [tr("Due date"), _due, "due_date", tr("2027-03-31")],
			[tr("Description"), _description, "description", tr("What the topic is about")]]:
		var line: LineEdit = entry[1]
		var field: String = entry[2]
		line.placeholder_text = entry[3]
		_add_row(grid, entry[0], line)
		line.text_submitted.connect(func(_text: String) -> void: commit_field(field))
		line.focus_exited.connect(func() -> void: commit_field(field))
	_title.text_submitted.connect(func(_text: String) -> void: commit_field("title"))
	_title.focus_exited.connect(func() -> void: commit_field("title"))
	_meta.name = "Meta"
	_meta.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_meta.theme_type_variation = &"MutedLabel"
	_editor.add_child(_meta)
	_editor.add_child(_heading(tr("Components")))
	_components_box.name = "Components"
	_editor.add_child(_components_box)
	_show_issue.name = "ShowIssue"
	_show_issue.text = tr("Show issue")
	_show_issue.tooltip_text = tr("Show the check issue this topic was made from in the issue list")
	_show_issue.pressed.connect(func() -> void:
		var issue: Variant = _session.topic().get("related_issue")
		if issue != null:
			issue_requested.emit(String(issue)))
	_editor.add_child(_show_issue)
	_editor.add_child(_heading(tr("Viewpoints")))
	_viewpoints.name = "Viewpoints"
	_editor.add_child(_viewpoints)
	_editor.add_child(_heading(tr("Comments")))
	_comments.name = "Comments"
	_editor.add_child(_comments)
	_comment_field.name = "CommentField"
	_comment_field.placeholder_text = tr("Write a comment. Ctrl+Enter sends it.")
	_comment_field.custom_minimum_size.y = COMMENT_MIN_H
	_comment_field.wrap_mode = TextEdit.LINE_WRAPPING_BOUNDARY
	_comment_field.gui_input.connect(_on_comment_key)
	_editor.add_child(_comment_field)
	# The box and the button on rows of their own: side by side they are wider than the docked panel.
	_with_view.name = "WithView"
	_with_view.text = tr("With the current view")
	_with_view.tooltip_text = tr("Add the view's camera and picture to the comment as a viewpoint")
	_editor.add_child(_with_view)
	_send.name = "Send"
	_send.text = tr("Add comment")
	_send.size_flags_horizontal = Control.SIZE_SHRINK_END
	_send.pressed.connect(send_comment)
	_editor.add_child(_send)
	_editor.visible = false


func _add_row(grid: GridContainer, caption: String, control: Control) -> void:
	var label := Label.new()
	label.text = caption
	grid.add_child(label)
	control.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	grid.add_child(control)


func _heading(text: String) -> Label:
	var label := Label.new()
	label.text = text
	label.theme_type_variation = &"HeaderSmall"
	return label


func _on_row_activated() -> void:
	var item := _tree.get_selected()
	if item != null and _session != null:
		await _session.open_topic(String(item.get_metadata(0)))


func _on_row_selected(item: TreeItem, _column: int, selected: bool) -> void:
	if _filling or not selected or item == null or _session == null or String(item.get_metadata(0)) == _session.open_id():
		return
	if selected_ids().size() == 1:
		await _session.open_topic(String(item.get_metadata(0)))
