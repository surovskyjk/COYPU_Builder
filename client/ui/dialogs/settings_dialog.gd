class_name SettingsDialog
extends AcceptDialog
## "Settings..." (T-140): the interface style and the translucency of floating panels. Changes apply as they
## are made (the shell listens to the two signals) and are stored by the shell through [UserSettings]; the
## window only has a Close button.

signal preset_selected(id: StringName)
signal opacity_changed(value: float)
## The user chose an anti-aliasing count (0, 2, 4 or 8), or switched temporal anti-aliasing on or off (T-144 A).
signal msaa_selected(samples: int)
signal taa_toggled(on: bool)

var _style: OptionButton
var _style_note: Label
var _opacity: HSlider
var _opacity_value: Label
var _opacity_note: Label
var _msaa: OptionButton
var _taa: CheckBox


func _init() -> void:
	title = "Settings"
	ok_button_text = "Close"
	min_size = Vector2i(520, 0)
	exclusive = true
	_build()


## Shows the current choices without emitting anything.
func show_values(preset_id: StringName, opacity: float) -> void:
	for index in _style.item_count:
		if _style.get_item_metadata(index) == preset_id:
			_style.select(index)
	_opacity.set_value_no_signal(UiPreset.clamp_opacity(opacity))
	_refresh_labels()


## Shows the render choices without emitting anything (T-144 A).
func show_render(samples: int, taa: bool) -> void:
	for index in _msaa.item_count:
		if _msaa.get_item_metadata(index) == samples:
			_msaa.select(index)
	_taa.set_pressed_no_signal(taa)


func msaa_choice() -> OptionButton:
	return _msaa


func taa_box() -> CheckBox:
	return _taa


func style_choice() -> OptionButton:
	return _style


func opacity_slider() -> HSlider:
	return _opacity


func _build() -> void:
	var column := VBoxContainer.new()
	column.add_theme_constant_override(&"separation", 12)
	add_child(column)

	var grid := GridContainer.new()
	grid.columns = 2
	grid.add_theme_constant_override(&"h_separation", 16)
	grid.add_theme_constant_override(&"v_separation", 10)
	column.add_child(grid)

	var style_label := Label.new()
	style_label.text = "Interface style"
	grid.add_child(style_label)
	_style = OptionButton.new()
	_style.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	for preset_id in UiPreset.ids():
		_style.add_item(UiPreset.builtin(preset_id).display_name)
		_style.set_item_metadata(_style.item_count - 1, preset_id)
	_style.item_selected.connect(_on_style_selected)
	grid.add_child(_style)

	var spacer := Control.new()
	grid.add_child(spacer)
	_style_note = Label.new()
	_style_note.theme_type_variation = &"HintLabel"
	_style_note.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_style_note.custom_minimum_size = Vector2(300, 0)
	_style_note.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	grid.add_child(_style_note)

	var opacity_label := Label.new()
	opacity_label.text = "Panel translucency"
	grid.add_child(opacity_label)
	var slider_row := HBoxContainer.new()
	slider_row.add_theme_constant_override(&"separation", 10)
	_opacity = HSlider.new()
	_opacity.min_value = UiPreset.OPACITY_MIN
	_opacity.max_value = UiPreset.OPACITY_MAX
	_opacity.step = 0.01
	_opacity.value = UiPreset.OPACITY_MAX
	_opacity.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_opacity.size_flags_vertical = Control.SIZE_SHRINK_CENTER
	_opacity.custom_minimum_size = Vector2(200, 24)
	_opacity.value_changed.connect(_on_opacity_changed)
	slider_row.add_child(_opacity)
	_opacity_value = Label.new()
	_opacity_value.custom_minimum_size = Vector2(48, 0)
	_opacity_value.horizontal_alignment = HORIZONTAL_ALIGNMENT_RIGHT
	slider_row.add_child(_opacity_value)
	grid.add_child(slider_row)

	var spacer_two := Control.new()
	grid.add_child(spacer_two)
	_opacity_note = Label.new()
	_opacity_note.theme_type_variation = &"HintLabel"
	_opacity_note.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_opacity_note.custom_minimum_size = Vector2(300, 0)
	_opacity_note.text = "How much of the 3D view shows through the floating panels of the Sandbox style (40 % to 100 % opaque)."
	grid.add_child(_opacity_note)

	_build_rendering(grid)


## The Rendering block (T-144 A), in the same grid as the rows above so the columns line up (review item 6): a section heading, then
## anti-aliasing and temporal anti-aliasing, both for the 3D view only. Its rows take focus like the others, as a dialog is outside the
## shell's focus guard.
func _build_rendering(grid: GridContainer) -> void:
	var heading := Label.new()
	heading.text = "Rendering"
	heading.theme_type_variation = &"PanelTitle"
	grid.add_child(heading)
	grid.add_child(Control.new())

	var msaa_label := Label.new()
	msaa_label.text = "Anti-aliasing"
	grid.add_child(msaa_label)
	_msaa = OptionButton.new()
	_msaa.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	for samples in UserSettings.MSAA_CHOICES:
		_msaa.add_item(_msaa_name(samples))
		_msaa.set_item_metadata(_msaa.item_count - 1, samples)
	_msaa.item_selected.connect(_on_msaa_selected)
	grid.add_child(_msaa)

	var msaa_note := Label.new()
	msaa_note.theme_type_variation = &"HintLabel"
	msaa_note.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	msaa_note.custom_minimum_size = Vector2(300, 0)
	msaa_note.text = ("Smooths jagged edges in the 3D view, such as far-away track. The panels and the ribbon are not affected. "
		+ "Higher settings use more video memory.")
	grid.add_child(Control.new())
	grid.add_child(msaa_note)

	var taa_label := Label.new()
	taa_label.text = "Temporal anti-aliasing"
	grid.add_child(taa_label)
	_taa = CheckBox.new()
	_taa.toggled.connect(_on_taa_toggled)
	grid.add_child(_taa)

	var taa_note := Label.new()
	taa_note.theme_type_variation = &"HintLabel"
	taa_note.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	taa_note.custom_minimum_size = Vector2(300, 0)
	taa_note.text = "Smooths shimmering edges further. It can blur motion."
	grid.add_child(Control.new())
	grid.add_child(taa_note)


static func _msaa_name(samples: int) -> String:
	if samples == 0:
		return "Off"
	return "MSAA %d×" % samples


func _on_msaa_selected(index: int) -> void:
	msaa_selected.emit(_msaa.get_item_metadata(index))


func _on_taa_toggled(on: bool) -> void:
	taa_toggled.emit(on)


func _on_style_selected(index: int) -> void:
	_refresh_labels()
	preset_selected.emit(_style.get_item_metadata(index))


func _on_opacity_changed(value: float) -> void:
	_refresh_labels()
	opacity_changed.emit(value)


func _refresh_labels() -> void:
	_opacity_value.text = "%d %%" % roundi(_opacity.value * 100.0)
	var chosen: StringName = _style.get_item_metadata(maxi(_style.selected, 0))
	if chosen == UiPreset.SANDBOX:
		_style_note.text = "The 3D view fills the window and the panels float over it as translucent cards."
	else:
		_style_note.text = "A light theme with a ribbon and docked panels around the 3D view."
