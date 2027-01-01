class_name LookMenu
extends Button
## The menu Appearance (T-362), at the right end of every tab of the ribbon: a small window with [LookRows] that stays open while the user
## tries the choices, and a way to the other settings.

signal about_to_show
signal settings_requested

## A press that closes the window by being outside it must not open it again.
const REOPEN_GUARD_MSEC := 200

var _popup := PopupPanel.new()
var _rows := LookRows.new()
var _hidden_msec := -REOPEN_GUARD_MSEC


func _init() -> void:
	name = "LookMenu"
	auto_translate_mode = Node.AUTO_TRANSLATE_MODE_DISABLED
	theme_type_variation = &"RibbonButton"
	focus_mode = Control.FOCUS_NONE
	toggle_mode = true
	text = tr("Appearance") + RibbonMenu.MARK
	icon = Ribbon.load_icon("look")
	set_meta(&"title", tr("Appearance"))
	tooltip_text = tr("Appearance: the language, the theme and the colours")
	pressed.connect(toggle)
	_popup.name = "LookPopup"
	_popup.popup_hide.connect(_on_hidden)
	add_child(_popup)
	var margin := MarginContainer.new()
	for side: StringName in [&"margin_left", &"margin_right", &"margin_top", &"margin_bottom"]:
		margin.add_theme_constant_override(side, 14)
	_popup.add_child(margin)
	var column := VBoxContainer.new()
	column.add_theme_constant_override(&"separation", 6)
	margin.add_child(column)
	column.add_child(_rows)
	var more := LinkButton.new()
	more.name = "MoreSettings"
	more.text = tr("More settings…")
	more.size_flags_horizontal = Control.SIZE_SHRINK_BEGIN
	more.focus_mode = Control.FOCUS_ALL
	more.pressed.connect(func() -> void:
		_popup.hide()
		settings_requested.emit())
	column.add_child(more)
	_rows.minimum_size_changed.connect(_fit)


func rows() -> LookRows:
	return _rows


func popup() -> PopupPanel:
	return _popup


func is_open() -> bool:
	return _popup.visible


## Opens the window under the button, or closes it.
func toggle() -> void:
	if _popup.visible:
		_popup.hide()
		return
	if Time.get_ticks_msec() - _hidden_msec < REOPEN_GUARD_MSEC:
		set_pressed_no_signal(false)
		return
	about_to_show.emit()
	_popup.popup(_place())
	set_pressed_no_signal(true)
	_rows.focus_first()


## Under the button, inside the window; it opens also while the button is out of sight, from the command field.
func _place() -> Rect2i:
	var window := get_window()
	var wanted := Vector2(_popup.get_contents_minimum_size())
	var room := get_viewport_rect().size
	var rect := get_global_rect()
	var at := Vector2(clampf(rect.end.x - wanted.x, 0.0, maxf(room.x - wanted.x, 0.0)), clampf(rect.end.y + 2.0, 0.0, maxf(room.y - wanted.y, 0.0)))
	return Rect2i(Vector2i(at) + (Vector2i.ZERO if window.gui_embed_subwindows else window.position), Vector2i(wanted))


## The window follows its rows: the translucency comes and goes with the panels' place, and the ribbon moves with it.
func _fit() -> void:
	if not _popup.visible:
		return
	await get_tree().process_frame
	if _popup.visible:
		var place := _place()
		_popup.position = place.position
		_popup.size = place.size


func _on_hidden() -> void:
	_hidden_msec = Time.get_ticks_msec()
	set_pressed_no_signal(false)
