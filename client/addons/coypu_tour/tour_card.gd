class_name TourCard
extends PanelContainer
## The tutorial's card (T-323): where in the lesson the user is, what to do in at most three sentences, a note when something is in the
## way, and the buttons. It owns no behaviour: [GuidedTour] fills it and hears [signal pressed].

signal pressed(id: StringName)

const BACK := &"back"
const SHOW_ME := &"show_me"
const SKIP := &"skip"
const NEXT := &"next"
const END := &"end"
const HIDE := &"hide"
const PREPARE := &"prepare"
const NEXT_LESSON := &"next_lesson"
const WIDTH_PX := 304.0
const MARGIN_PX := 12

var _heading := _label(ThemeText.MUTED)
var _title := _label(&"PanelTitle")
var _text := _label(&"")
var _note := _label(ThemeText.HINT)
var _actions := HFlowContainer.new()
var _always := HFlowContainer.new()
var _buttons := {}
var _shown := {}


func _init() -> void:
	name = "TourCard"
	theme_type_variation = &"PanelContainer"
	auto_translate_mode = Node.AUTO_TRANSLATE_MODE_DISABLED
	mouse_filter = Control.MOUSE_FILTER_STOP
	top_level = true
	custom_minimum_size.x = WIDTH_PX
	var margin := MarginContainer.new()
	for side: StringName in [&"margin_left", &"margin_right", &"margin_top", &"margin_bottom"]:
		margin.add_theme_constant_override(side, MARGIN_PX)
	add_child(margin)
	var column := VBoxContainer.new()
	column.add_theme_constant_override(&"separation", 6)
	margin.add_child(column)
	for each: Control in [_heading, _title, _text, _note, _actions, _always]:
		column.add_child(each)
	_heading.name = "Heading"
	_title.name = "Title"
	_text.name = "Text"
	_note.name = "Note"
	_actions.name = "Actions"
	_always.name = "Always"


## `model`: `heading`, `title`, `text`, `note`, `warns` (the note is about something in the way), `actions` and `always` (rows of
## `{id, text, tip, disabled}`). A model equal to the last one changes nothing, so the card can be given one every frame.
func show_model(model: Dictionary) -> void:
	if model == _shown:
		return
	var rows_changed: bool = model.get("actions") != _shown.get("actions") or model.get("always") != _shown.get("always")
	_shown = model.duplicate(true)
	_heading.text = model.get("heading", "")
	DataText.show(_title, model.get("title", ""))  # already in the language of the app
	_text.text = model.get("text", "")
	_note.text = model.get("note", "")
	_note.visible = not _note.text.is_empty()
	_note.theme_type_variation = ThemeText.WARNING if model.get("warns", false) else ThemeText.HINT
	if rows_changed:
		_buttons.clear()
		_fill(_actions, model.get("actions", []))
		_fill(_always, model.get("always", []))
	reset_size.call_deferred()


func shown_model() -> Dictionary:
	return _shown


func button(id: StringName) -> Button:
	return _buttons.get(id)


## Whether the pointer is on the card.
func is_pointed_at() -> bool:
	var under := get_viewport().gui_get_hovered_control()
	return under != null and (under == self or is_ancestor_of(under))


## The size the card needs for its texts and buttons now.
func needed_size() -> Vector2:
	return get_combined_minimum_size().max(Vector2(WIDTH_PX, 0.0))


func _fill(row: HFlowContainer, entries: Array) -> void:
	for child in row.get_children():
		row.remove_child(child)
		child.queue_free()
	for entry: Dictionary in entries:
		var made := Button.new()
		made.name = String(entry["id"]).to_pascal_case()
		made.text = entry["text"]
		made.tooltip_text = entry.get("tip", "")
		made.disabled = entry.get("disabled", false)
		made.flat = entry.get("quiet", false)
		# A click leaves the keys with the 3D view, so Space goes on playing the train and does not press the button again.
		made.set_meta(UiShell.KEEPS_VIEW_FOCUS_META, true)
		made.pressed.connect(func() -> void: pressed.emit(entry["id"]))
		row.add_child(made)
		_buttons[entry["id"]] = made


static func _label(kind: StringName) -> Label:
	var label := Label.new()
	label.theme_type_variation = kind
	label.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	label.custom_minimum_size.x = WIDTH_PX - 2.0 * MARGIN_PX - 8.0
	return label
