class_name HiddenObjectsDialog
extends AcceptDialog
## "Hidden objects…" (T-156 B1): the context objects the user hid in one source, each with its note, or with a short id when it has none,
## and a "Show again" button. Overrides carry no anchor, so there is no fly-to here. The window does not block the application.

## Emitted when "Show again" is pressed for an object. The shell clears its hidden flag and keeps its height and note.
signal show_again_requested(object_id: String)

const TITLE_FORMAT := "Hidden objects in “%s”"
const EMPTY_TEXT := "No object is hidden in this source."
const SHOW_AGAIN_TEXT := "Show again"
const NO_NOTE_FORMAT := "Object %s"
const ID_PREFIX_LENGTH := 8
const WIDTH_PX := 420
const MIN_SIZE := Vector2i(360, 160)
const SCREEN_SHARE := 0.8
const OK_TEXT := "Close"
const OK_ROW_RESERVE_PX := 52.0
## The content's margins inside the AcceptDialog's child, on each side.
const MARGIN_PX := 12
## The rows scroll inside the window once they are taller than this, so many hidden objects cannot push Close out of view.
const ROWS_MAX_HEIGHT_PX := 320.0

var _scroll: ScrollContainer
var _rows: VBoxContainer
## Where the window was centred when it opened: a settle that finds it elsewhere leaves it where the user put it.
var _popup_position := Vector2i.ZERO


func _init() -> void:
	name = "HiddenObjectsDialog"
	title = "Hidden objects"
	visible = false
	exclusive = false
	dialog_hide_on_ok = true
	dialog_close_on_escape = true
	ok_button_text = OK_TEXT
	wrap_controls = false


func _ready() -> void:
	var margin := MarginContainer.new()
	margin.name = "Margin"
	for side: StringName in [&"margin_left", &"margin_right", &"margin_top", &"margin_bottom"]:
		margin.add_theme_constant_override(side, MARGIN_PX)
	margin.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	add_child(margin)
	_scroll = ScrollContainer.new()
	_scroll.name = "RowsScroll"
	_scroll.horizontal_scroll_mode = ScrollContainer.SCROLL_MODE_DISABLED
	margin.add_child(_scroll)
	_rows = VBoxContainer.new()
	_rows.name = "Rows"
	_rows.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_rows.add_theme_constant_override(&"separation", 8)
	_scroll.add_child(_rows)


## Lists the hidden objects of `source_name` (T-156 B1) from `overrides`: only those with `hidden` set are listed.
func show_for(source_name: String, overrides: Array[Dictionary]) -> void:
	title = TITLE_FORMAT % source_name
	# A row's "Show again" calls this from its own pressed signal, so a row is removed now and freed at the end of the frame.
	for child: Node in _rows.get_children():
		_rows.remove_child(child)
		child.queue_free()
	var hidden := hidden_only(overrides)
	if hidden.is_empty():
		var empty := Label.new()
		empty.name = "Empty"
		empty.text = EMPTY_TEXT
		_rows.add_child(empty)
	for entry: Dictionary in hidden:
		_rows.add_child(_row_for(entry))
	var opening := not visible
	var box := _fit_rows()
	# A refresh after "Show again" keeps an open window where the user put it.
	if opening:
		popup_centered(box)
		_popup_position = position
	# The popup may keep the size the window had before: the computed size is applied in full (fix round 2).
	_settle_after_layout()


## The rows fitted to the content width, and the window's box for them: the rows take the content's width, the scroll bar included,
## and their height is capped, so a longer list scrolls inside the window.
func _fit_rows() -> Vector2i:
	for row: Node in _rows.get_children():
		if row is HBoxContainer:
			_fit_text(row as HBoxContainer)
	var rows_min := _rows.get_combined_minimum_size()
	var body := Vector2(_content_width(), minf(rows_min.y, ROWS_MAX_HEIGHT_PX))
	_scroll.custom_minimum_size = body
	var wanted := Vector2(WIDTH_PX, body.y + 24.0 + OK_ROW_RESERVE_PX)
	var root_size := get_tree().root.size if is_inside_tree() else Vector2i(1280, 720)
	var cap := Vector2i(roundi(root_size.x * SCREEN_SHARE), roundi(root_size.y * SCREEN_SHARE))
	return Vector2i(mini(maxi(int(wanted.x), MIN_SIZE.x), cap.x), mini(maxi(int(wanted.y), MIN_SIZE.y), cap.y))


## The rows are measured before their labels have laid out, so the first size is too tall. One frame later the window is sized
## again from the laid-out rows and re-centred, unless the user has moved it (T-156 B1, fix round 4).
func _settle_after_layout() -> void:
	await get_tree().process_frame
	if not visible:
		return
	var box := _fit_rows()
	# popup_centered on a window that is already shown resets its size, so the centre is set by hand.
	if position == _popup_position:
		size = box
		position = _centred_position(box)
		_popup_position = position
	else:
		size = box


func _centred_position(box: Vector2i) -> Vector2i:
	var root_size := get_tree().root.size
	return Vector2i(roundi(float(root_size.x - box.x) / 2.0), roundi(float(root_size.y - box.y) / 2.0))


## The text of each row drawn, in order: one per hidden object.
func entry_texts() -> PackedStringArray:
	var texts := PackedStringArray()
	for row: Node in _rows.get_children():
		if row is HBoxContainer:
			texts.append((row.get_child(0) as Label).text)
	return texts


## The "Show again" button of the row `index`, for a test that presses it.
func show_again_button(index: int) -> Button:
	return _rows.get_child(index).get_child(1) as Button


## The hidden entries of `overrides`, in their order (a pure filter, for the tests).
static func hidden_only(overrides: Array[Dictionary]) -> Array[Dictionary]:
	var hidden: Array[Dictionary] = []
	for entry: Dictionary in overrides:
		if bool(entry.get("hidden", false)):
			hidden.append(entry)
	return hidden


## The text of one row: the note, or "Object <first 8 characters of the id>" when there is no note.
static func entry_text(entry: Dictionary) -> String:
	var note := String(entry.get("note", "")).strip_edges()
	if not note.is_empty():
		return note
	return NO_NOTE_FORMAT % String(entry.get("object_id", "")).substr(0, ID_PREFIX_LENGTH)


func _row_for(entry: Dictionary) -> HBoxContainer:
	var row := HBoxContainer.new()
	row.name = "Row"
	var label := Label.new()
	label.name = "Text"
	label.text = entry_text(entry)
	label.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	label.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	row.add_child(label)
	var button := Button.new()
	button.name = "ShowAgain"
	button.text = SHOW_AGAIN_TEXT
	button.pressed.connect(show_again_requested.emit.bind(String(entry.get("object_id", ""))))
	row.add_child(button)
	return row


## The text takes what the row leaves of the content's width: the scroll bar, the button and the separation (T-156 B1, fix round 3). Its
## minimum is that width, so the first layout is the real one and the button stays inside the window.
func _fit_text(row: HBoxContainer) -> void:
	var label := row.get_child(0) as Label
	var button := row.get_child(1) as Control
	var separation := float(row.get_theme_constant(&"separation"))
	var width := _content_width() - _scroll_bar_width() - button.get_combined_minimum_size().x - separation
	label.custom_minimum_size = Vector2(width, 0.0)


## The width of the content inside the window: the window's width less the dialog panel's content margins and the content's own margins.
func _content_width() -> float:
	var panel := get_theme_stylebox(&"panel", &"AcceptDialog")
	var inset := panel.get_content_margin(SIDE_LEFT) + panel.get_content_margin(SIDE_RIGHT)
	return WIDTH_PX - inset - 2.0 * MARGIN_PX


func _scroll_bar_width() -> float:
	return _scroll.get_v_scroll_bar().get_combined_minimum_size().x
