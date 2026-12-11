extends GdUnitTestSuite
## Review item 6 (decision 2): the Opening modal is centred in the window that holds the shell. This suite has its own file because
## it embeds the root window to place the shell in a window at (300, 200), and the root's embedding cannot be restored cleanly
## while the suite that shares it still runs (Godot's deferred window updates then fail on a freed window).

const _SHELL_SCENE := "res://addons/coypu_shell/ui/shell/ui_shell.tscn"

var _window_size_before := Vector2i.ZERO
var _embed_before := false
var _embed_changed := false
var _embedded_host: Window


func after_test() -> void:
	if is_instance_valid(_embedded_host):
		_embedded_host.hide()
		_embedded_host.free()
	if _embed_changed:
		get_tree().root.gui_embed_subwindows = _embed_before
		_embed_changed = false
	if _window_size_before != Vector2i.ZERO:
		get_tree().root.size = _window_size_before
		_window_size_before = Vector2i.ZERO


## The test runner's window is 64 × 64 and not embedded: the test widens it to the app's size, and after_test restores it.
func _widen_test_window() -> void:
	var window := get_tree().root
	if _window_size_before == Vector2i.ZERO:
		_window_size_before = window.size
	window.size = Vector2i(1600, 900)

## Review decision 2 and review item 6: the modal is centred in the window that holds the shell. That window is placed at (300, 200)
## inside an embedded root, so adding its screen position to the modal would put the modal off by that much. The text has a contrast
## of at least 4.5:1 with the dialogs' panel.
func test_the_opening_modal_is_centred_in_its_window_and_legible() -> void:
	var root := get_tree().root
	_widen_test_window()
	_embed_before = root.gui_embed_subwindows
	root.gui_embed_subwindows = true
	_embed_changed = true
	_embedded_host = Window.new()
	_embedded_host.position = Vector2i(300, 200)
	_embedded_host.size = Vector2i(1280, 680)
	root.add_child(_embedded_host)
	var shell := (load(_SHELL_SCENE) as PackedScene).instantiate() as UiShell
	_embedded_host.add_child(shell)
	await get_tree().process_frame
	await get_tree().process_frame
	assert_bool(_embedded_host.is_embedded()).is_true()
	var files := shell.project_files()
	files.show_opening_preview("Kralupy")
	await get_tree().process_frame
	var window := files.opening_window()
	assert_object(window).is_not_null()
	var size := Vector2i(ProjectFiles.OPENING_WIDTH_PX, ProjectFiles.OPENING_HEIGHT_PX)
	assert_int(window.position.x).is_equal((_embedded_host.size.x - size.x) / 2)
	assert_int(window.position.y).is_equal((_embedded_host.size.y - size.y) / 2)
	var text := window.get_label().get_theme_color(&"font_color")
	var panel := window.get_theme_stylebox(&"panel") as StyleBoxFlat
	assert_object(panel).is_not_null()
	assert_float(_contrast(text, panel.bg_color)).is_greater_equal(4.5)
	files.dismiss_opening()
	assert_object(files.opening_window()).is_null()
	# Freed and let the deferred window updates run before the root's embedding is restored.
	_embedded_host.hide()
	await get_tree().process_frame
	await get_tree().process_frame
	root.gui_embed_subwindows = _embed_before
	_embed_changed = false
	await get_tree().process_frame
	_embedded_host.free()
	_embedded_host = null
	await get_tree().process_frame

func _luminance(colour: Color) -> float:
	return 0.2126 * _linear(colour.r) + 0.7152 * _linear(colour.g) + 0.0722 * _linear(colour.b)


func _linear(channel: float) -> float:
	return channel / 12.92 if channel <= 0.03928 else pow((channel + 0.055) / 1.055, 2.4)


## The WCAG contrast ratio of two colours.
func _contrast(a: Color, b: Color) -> float:
	var la := _luminance(a)
	var lb := _luminance(b)
	return (maxf(la, lb) + 0.05) / (minf(la, lb) + 0.05)
