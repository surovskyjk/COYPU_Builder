class_name XrMirror
extends TextureRect
## The left eye shown in the desktop 3D view while in VR (T-237, contract 2; ADR 0026 §2).
##
## With `use_xr` on, the 3D view's [SubViewport] renders both eyes into a two-layer target of the headset's size, and its texture is the
## left eye (layer 0): the engine draws it in the [SubViewportContainer] as it is, stretched to the view's shape. This mirror covers the
## view with the same texture at the eye's own aspect, cropped to fill, so the desktop shows what the left eye sees undistorted. It takes
## no input: events pass to the view beneath.

var _view: Control
var _on := false
var _caption: Label  # what the user in the headset is doing (T-325)


## Shows `viewport`'s texture over `view` (the 3D view's container). The mirror is the container's next sibling, so it draws above the
## view and below the panels; it is hidden until [method show_mirror].
func setup(viewport: SubViewport, view: Control) -> void:
	_view = view
	name = "XrMirror"
	texture = viewport.get_texture()
	expand_mode = TextureRect.EXPAND_IGNORE_SIZE
	stretch_mode = TextureRect.STRETCH_KEEP_ASPECT_COVERED
	mouse_filter = Control.MOUSE_FILTER_IGNORE
	visible = false
	_caption = Label.new()
	_caption.name = "Caption"
	_caption.visible = false
	_caption.add_theme_font_size_override(&"font_size", 20)
	_caption.add_theme_color_override(&"font_color", Color.WHITE)
	var plate := StyleBoxFlat.new()
	plate.bg_color = CoypuLook.dark(&"ground", 0.85)
	plate.set_corner_radius_all(6)
	plate.set_content_margin_all(10)
	_caption.add_theme_stylebox_override(&"normal", plate)
	_caption.set_anchors_and_offsets_preset(Control.PRESET_CENTER_BOTTOM, Control.PRESET_MODE_MINSIZE, 16)
	_caption.grow_horizontal = Control.GROW_DIRECTION_BOTH
	_caption.grow_vertical = Control.GROW_DIRECTION_BEGIN
	add_child(_caption)
	var parent := view.get_parent()
	if parent != null:
		parent.add_child(self)
		parent.move_child(self, view.get_index() + 1)


## One line at the mirror's foot, for someone who watches: the step of the tour. Empty hides it.
func set_caption(text: String) -> void:
	if _caption.text != text:
		_caption.text = text
	_caption.visible = not text.is_empty()


## Whether the mirror takes the pointer in the view's place ([XrTableGuard]): what lies under it hears of no move and no press.
func set_covering(on: bool) -> void:
	mouse_filter = Control.MOUSE_FILTER_STOP if on else Control.MOUSE_FILTER_IGNORE


func caption() -> String:
	return _caption.text if _caption.visible else ""


func show_mirror(on: bool) -> void:
	_on = on
	visible = on
	if on:
		_follow_view()


func _process(_delta: float) -> void:
	if _on:
		_follow_view()


func _follow_view() -> void:
	if _view == null or not is_instance_valid(_view):
		return
	visible = _view.visible  # another page in the 3D view's place is not covered
	position = _view.position
	size = _view.size
