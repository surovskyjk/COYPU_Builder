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
	var parent := view.get_parent()
	if parent != null:
		parent.add_child(self)
		parent.move_child(self, view.get_index() + 1)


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
