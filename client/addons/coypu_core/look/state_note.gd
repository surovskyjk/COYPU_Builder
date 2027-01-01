class_name StateNote
extends PanelContainer
## What a panel says in place of its content or above it when there is none yet, it is being worked on, it is out of date or it failed
## (T-354), after the manual's parts *Nothing here yet*, *Out of date* and *Messages*: the state's sign, the words, and the way on.
##
## [member text] works as a label's, so a panel writes its sentence and shows or hides the note as it did with one.

## There is nothing yet: a quiet ground and no sign. The words say what to do first.
const EMPTY := &"empty"
## The answer is on its way.
const WORKING := &"running"
## The result shown is older than what it came from. It is no error: a dashed edge and the circular arrow.
const OUTDATED := &"outdated"
## It works, but something is to be looked at.
const WARNING := &"warning"
## It did not work.
const FAILED := &"error"

const SIGN_PX := 16
const WORDS_MIN_PX := 130.0
const _GAP_PX := 8

var kind := EMPTY:
	set(value):
		if kind != value:
			kind = value
			_dress()
## The sentence, under the title where there is one.
var text := "":
	set(value):
		text = value
		_words.text = value
		_words.visible = not value.is_empty()
var title := "":
	set(value):
		title = value
		_title.text = value
		_title.visible = not value.is_empty()

var _sign := TextureRect.new()
var _title := Label.new()
var _words := Label.new()
var _actions := HBoxContainer.new()
var _dressing := false


func _init(kind_ := EMPTY, text_ := "") -> void:
	mouse_filter = Control.MOUSE_FILTER_PASS
	size_flags_horizontal = Control.SIZE_EXPAND_FILL
	var row := HBoxContainer.new()
	row.add_theme_constant_override(&"separation", _GAP_PX)
	add_child(row)
	_sign.name = "Sign"
	_sign.custom_minimum_size = Vector2.ONE * SIGN_PX
	_sign.expand_mode = TextureRect.EXPAND_IGNORE_SIZE
	_sign.stretch_mode = TextureRect.STRETCH_KEEP_ASPECT_CENTERED
	_sign.size_flags_vertical = Control.SIZE_SHRINK_BEGIN
	row.add_child(_sign)
	var column := VBoxContainer.new()
	column.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	column.add_theme_constant_override(&"separation", 4)
	row.add_child(column)
	_title.name = "Title"
	_title.theme_type_variation = &"PanelTitle"
	_words.name = "Words"
	for label: Label in [_title, _words]:
		label.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
		label.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		label.visible = false
	# The way on stands beside short words in a wide panel, and under them in a narrow one.
	_words.custom_minimum_size.x = WORDS_MIN_PX
	var line := HFlowContainer.new()
	line.add_theme_constant_override(&"h_separation", _GAP_PX)
	line.add_theme_constant_override(&"v_separation", 4)
	column.add_child(_title)
	column.add_child(line)
	line.add_child(_words)
	_actions.name = "Actions"
	_actions.add_theme_constant_override(&"separation", _GAP_PX)
	_actions.visible = false
	_actions.size_flags_vertical = Control.SIZE_SHRINK_CENTER
	line.add_child(_actions)
	kind = kind_
	text = text_
	_dress()


## Writes what the panel has to say and hides the note when that is nothing.
func say(kind_: StringName, text_: String) -> void:
	kind = kind_
	text = text_
	visible = not text_.is_empty()


## The way on, after the words. A button that the note gets shows with it.
func add_action(button: Button) -> Button:
	_actions.add_child(button)
	_actions.visible = true
	return button


## Numbers that are out of date stand in grey (the manual's rule for a whole table).
static func fade(table: Tree, old: bool) -> void:
	table.theme_type_variation = &"OutdatedTree" if old else &""


func sign_texture() -> Texture2D:
	return _sign.texture


func _notification(what: int) -> void:
	if what == NOTIFICATION_THEME_CHANGED and not _dressing:
		_dress()


func _dress() -> void:
	_dressing = true  # the overrides below send the same notification
	_sign.texture = CoypuLook.sign_of(kind)
	_sign.visible = _sign.texture != null
	_sign.modulate = CoypuLook.of(self, kind if [WARNING, FAILED].has(kind) else &"accent" if kind == WORKING else &"ink")
	_words.add_theme_color_override(&"font_color", CoypuLook.of(self, &"ink_soft" if kind == EMPTY else &"ink"))
	add_theme_stylebox_override(&"panel", _ground())
	_dressing = false


func _ground() -> StyleBox:
	match kind:
		WORKING:
			return _box(Color.TRANSPARENT, Color.TRANSPARENT, 0, 4)
		OUTDATED:
			return CoypuTokens.DashedBox.new(CoypuLook.of(self, &"surface"), CoypuLook.of(self, &"line_strong"), 10, 6)
		WARNING, FAILED:
			return _box(CoypuLook.of(self, StringName(kind + "_soft")), CoypuLook.of(self, kind), 12, 9)
	return _box(CoypuLook.of(self, &"sunken"), Color.TRANSPARENT, 12, 12)


static func _box(ground: Color, edge: Color, across: int, down: int) -> StyleBoxFlat:
	var box := StyleBoxFlat.new()
	box.bg_color = ground
	box.border_color = edge
	box.set_border_width_all(1 if edge.a > 0.0 else 0)
	box.set_corner_radius_all(CoypuTokens.RADIUS_PANEL)
	box.content_margin_left = across
	box.content_margin_right = across
	box.content_margin_top = down
	box.content_margin_bottom = down
	return box
