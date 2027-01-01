class_name DockPanel
extends PanelContainer
## One panel of the shell (T-140): a title bar and a body. The same instance lives in a dock slot (docked)
## or in the floating layer (floating); [UiShell] moves it with [method Node.reparent], so its children, scroll
## position, selected row and typed values are never rebuilt. Later tasks fill [method body] (layers T-142,
## inspector T-143, timeline T-141) and need no knowledge of where the panel currently sits.
##
## Floating panels draw the theme's panel box with the preset's corner radius and a translucent
## background ([method apply_style]); docked panels use the theme's box as it is.

## The slot of the bottom panel, which keeps its width: its tab bar and its Profile tab are sized to the window (T-199 item 3).
const BOTTOM_PANEL_ID := &"timeline"
var _id: StringName = &""
var _title_label: Label
var _header: PanelContainer
var _scroll: ScrollContainer
var _body: VBoxContainer
var _placeholder: Label
var _floating := false
var _opacity := 1.0
var _radius_px := 0
var _margin: MarginContainer
var _placeholder_text := ""
var _pill := false
var _header_shown := true
## The header's fold control was pressed: the owner decides whether the body folds or opens (T-199 item 15).
signal collapse_pressed
var _collapse_button: Button
var _collapsed := false
## The body's top and bottom margins when a panel sets them (T-137 B); (-1, -1) keeps the style's own.
var _body_margins := Vector2i(-1, -1)
var _side_margin := -1  # the same for both sides


## `id` names the slot (&"layers", &"inspector", &"timeline"); `placeholder` is the one line the body shows
## until the task that owns the panel puts real content in it.
static func create(panel_id: StringName, panel_title: String, placeholder: String) -> DockPanel:
	var panel := DockPanel.new()
	panel._id = panel_id
	panel.name = String(panel_id).capitalize().replace(" ", "") + "Panel"
	panel.theme_type_variation = &"DockPanel"
	panel.mouse_filter = Control.MOUSE_FILTER_STOP
	panel.clip_contents = true
	panel._build(panel_title, placeholder)
	return panel


func panel_id() -> StringName:
	return _id


func title() -> String:
	return _title_label.text


## The header's text, where the panel names what it shows (T-350).
func set_title(text: String) -> void:
	_title_label.text = text
	_title_label.tooltip_text = text
	_title_label.mouse_filter = Control.MOUSE_FILTER_PASS
	_title_label.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS


## The vertical container the owning task adds its content to.
func body() -> VBoxContainer:
	return _body


## The scroll container around the body (its position is part of the state that survives a style switch).
func scroll() -> ScrollContainer:
	return _scroll


## Bounds the body's width by the panel's (T-268, F376): the panel scrolls only up and down, its content is laid out at the panel's
## width however wide its widest row asks to be, so its rows give way (an ellipsis, a field that shrinks) rather than a sideways scroll
## bar showing. The panel's own minimum width stays its header's, so it never grows past its slot.
func bound_width() -> void:
	if _margin.get_parent() is WidthBound:
		return
	var bound := WidthBound.new()
	bound.name = "Bound"
	bound.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	bound.size_flags_vertical = Control.SIZE_EXPAND_FILL
	_scroll.remove_child(_margin)
	bound.add_child(_margin)
	_scroll.add_child(bound)
	_scroll.horizontal_scroll_mode = ScrollContainer.SCROLL_MODE_DISABLED
	# A row that wraps can grow after the body was sorted, and the next row then lay over it (T-357: a selected corridor surface). So a
	# body that needs more height is laid out once more, after the sort that may be running.
	_body.minimum_size_changed.connect(func() -> void: _body.queue_sort.call_deferred())


## Whether [method bound_width] bounds the body's width.
func is_width_bound() -> bool:
	return _margin.get_parent() is WidthBound


## A container whose minimum width is none and whose child takes its width: the least height is the child's.
class WidthBound extends Container:
	func _get_minimum_size() -> Vector2:
		var tallest := 0.0
		for child: Node in get_children():
			if child is Control and (child as Control).visible:
				tallest = maxf(tallest, (child as Control).get_combined_minimum_size().y)
		return Vector2(0.0, tallest)

	func _notification(what: int) -> void:
		if what == NOTIFICATION_SORT_CHILDREN:
			for child: Node in get_children():
				if child is Control:
					fit_child_in_rect(child as Control, Rect2(Vector2.ZERO, size))


func placeholder_label() -> Label:
	return _placeholder


func is_floating() -> bool:
	return _floating


func opacity() -> float:
	return _opacity


## Floating panels get a rounded, translucent card; docked ones the plain theme box. `radius_px` is the preset's
## corner radius. The text and icons stay fully opaque: only the card's own fill is translucent.
func apply_style(floating: bool, opacity: float, radius_px: int) -> void:
	_floating = floating
	_opacity = UiPreset.clamp_opacity(opacity)
	_radius_px = radius_px
	fit_panel_style(self, floating, _opacity, radius_px)
	_fit_header()


## How much of the theme's drop shadow a floating card keeps at `opacity`: none at the lowest opacity, all of it
## when fully opaque. The shadow is drawn under the whole card, so at full strength it would darken the scene
## seen through a translucent card and make the opacity slider look as if it did nothing.
static func shadow_scale(opacity: float) -> float:
	var t := (UiPreset.clamp_opacity(opacity) - UiPreset.OPACITY_MIN) / (UiPreset.OPACITY_MAX - UiPreset.OPACITY_MIN)
	return t * t


## Pill form (the floating timeline): no header, the title leads the single line of the body, tight margins.
## State is untouched; only visibility and margins change.
func set_pill(pill: bool) -> void:
	_pill = pill
	_header.visible = _header_shown and not pill
	_apply_margins()
	_placeholder.autowrap_mode = TextServer.AUTOWRAP_OFF if pill else TextServer.AUTOWRAP_WORD_SMART
	_placeholder.text = tr("%s   %s") % [_title_label.text, _placeholder_text] if pill else _placeholder_text
	_placeholder.clip_text = pill


func is_pill() -> bool:
	return _pill


## Shows or hides the title bar of the panel. The bottom slot hides it: its tab bar names its tabs instead (T-137 B).
## Shows (or hides) the header's control that folds the body away and opens it again (T-199 item 15). The owner says what it does.
func set_collapsible(on: bool) -> void:
	_collapse_button.visible = on


## Folds the body away: the header stays, with the control to open it again. The control's text says what it does next.
func set_collapsed(collapsed: bool) -> void:
	_collapsed = collapsed
	_scroll.visible = not collapsed
	_collapse_button.text = tr("Open") if collapsed else tr("Fold")
	_collapse_button.tooltip_text = tr("Open the section") if collapsed else tr("Fold the section to its header")


func is_collapsed() -> bool:
	return _collapsed


## The height of the header alone: what a folded panel takes.
func header_height() -> float:
	return _header.get_combined_minimum_size().y


func set_header_visible(shown: bool) -> void:
	_header_shown = shown
	_header.visible = shown and not _pill


## Sets the body's top and bottom margins and, when given, those at its sides, in pixels, for a panel whose body hosts tabs; the margins a pill or a docked
## panel takes by default come back with [code]set_body_margins_px(-1, -1)[/code] (T-137 B).
func set_body_margins_px(top: int, bottom: int, side := -1) -> void:
	_body_margins = Vector2i(top, bottom)
	_side_margin = side
	_apply_margins()


func _apply_margins() -> void:
	var side := 24 if _pill else 12
	var top := 17 if _pill else 12
	var bottom := 0 if _pill else 12
	if _body_margins.x >= 0:
		top = _body_margins.x
		bottom = _body_margins.y
	if _side_margin >= 0:
		side = _side_margin
	_margin.add_theme_constant_override("margin_left", side)
	_margin.add_theme_constant_override("margin_right", side)
	_margin.add_theme_constant_override("margin_top", top)
	_margin.add_theme_constant_override("margin_bottom", bottom)


## Gives `control` its theme's "panel" box, adapted to the style: floating adds the translucent fill and the
## rounded corners, docked keeps the theme's box. Always starts from the theme item (the control's own override
## from an earlier call is removed first), so it can be called again on a style or opacity change. Works for any
## [PanelContainer] the shell owns (the dock panels, the ribbon, the status bar).
static func fit_panel_style(control: Control, floating: bool, opacity: float, radius_px: int) -> void:
	control.remove_theme_stylebox_override(&"panel")
	var base := control.get_theme_stylebox(&"panel") as StyleBoxFlat
	if base == null:
		return
	var box := base.duplicate() as StyleBoxFlat
	if floating:
		var fill := box.bg_color
		fill.a *= UiPreset.clamp_opacity(opacity)
		box.bg_color = fill
		box.set_corner_radius_all(maxi(radius_px, 0))
		box.shadow_color.a *= shadow_scale(opacity)
	control.add_theme_stylebox_override(&"panel", box)


## The header's fill is square by default; floating, it takes the card's top corners so it does not poke out.
func _fit_header() -> void:
	_header.remove_theme_stylebox_override(&"panel")
	if not _floating:
		return
	var base := _header.get_theme_stylebox(&"panel") as StyleBoxFlat
	if base == null:
		return
	var box := base.duplicate() as StyleBoxFlat
	box.corner_radius_top_left = maxi(_radius_px - 1, 0)
	box.corner_radius_top_right = maxi(_radius_px - 1, 0)
	_header.add_theme_stylebox_override(&"panel", box)


func _build(panel_title: String, placeholder: String) -> void:
	var column := VBoxContainer.new()
	column.name = "Column"
	column.add_theme_constant_override(&"separation", 0)
	add_child(column)

	_header = PanelContainer.new()
	_header.name = "Header"
	_header.theme_type_variation = &"DockHeader"
	_header.mouse_filter = Control.MOUSE_FILTER_PASS
	column.add_child(_header)

	_title_label = Label.new()
	_title_label.name = "Title"
	_title_label.text = panel_title
	_title_label.theme_type_variation = &"PanelTitle"
	var header_row := HBoxContainer.new()
	header_row.name = "HeaderRow"
	_header.add_child(header_row)
	_title_label.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	header_row.add_child(_title_label)
	_collapse_button = Button.new()
	_collapse_button.name = "Collapse"
	_collapse_button.flat = true
	_collapse_button.focus_mode = Control.FOCUS_NONE
	_collapse_button.visible = false
	_collapse_button.pressed.connect(func() -> void: collapse_pressed.emit())
	_collapse_button.text = tr("Fold")
	_collapse_button.tooltip_text = tr("Fold the section to its header")
	header_row.add_child(_collapse_button)

	_scroll = ScrollContainer.new()
	_scroll.name = "Scroll"
	_scroll.size_flags_vertical = Control.SIZE_EXPAND_FILL
	# A side panel scrolls sideways inside its own width when a row is wider than it (T-199 item 3). With the scroll disabled the scroll's
	# minimum width is its content's, so the panel would grow past the window to fit one wide row. The bottom panel keeps its width.
	_scroll.horizontal_scroll_mode = ScrollContainer.SCROLL_MODE_DISABLED if _id == BOTTOM_PANEL_ID else ScrollContainer.SCROLL_MODE_AUTO
	column.add_child(_scroll)

	_margin = MarginContainer.new()
	_margin.name = "Margin"
	_margin.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	# Fills the scroll's height, so a body that hosts tabs (T-137 B) gets the room the slot has for them.
	_margin.size_flags_vertical = Control.SIZE_EXPAND_FILL
	for side in ["left", "top", "right", "bottom"]:
		_margin.add_theme_constant_override("margin_" + side, 12)
	_scroll.add_child(_margin)

	_body = VBoxContainer.new()
	_body.name = "Body"
	_body.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_body.size_flags_vertical = Control.SIZE_EXPAND_FILL
	_margin.add_child(_body)

	_placeholder_text = placeholder
	_placeholder = Label.new()
	_placeholder.name = "Placeholder"
	_placeholder.text = placeholder
	_placeholder.theme_type_variation = &"MutedLabel"
	_placeholder.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_placeholder.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_body.add_child(_placeholder)
