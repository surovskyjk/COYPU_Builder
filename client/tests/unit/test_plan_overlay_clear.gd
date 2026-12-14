extends GdUnitTestSuite
## The plan view's overlay in Sandbox (T-199 item 2): the compass and the scale bar stay inside the free rectangle of the 3D view, which
## excludes the floating Inspector and every other dock, the open report and the status bar. Engineering has no floating dock; there
## the overlay keeps its usual corners.

const _SHELL_SCENE := "res://addons/coypu_shell/ui/shell/ui_shell.tscn"
const _SANDBOX := &"sandbox"
const _SIZE := Vector2i(1280, 720)
const _METRES_PER_PX := 1.0

var _shell: UiShell


func after_test() -> void:
	if is_instance_valid(_shell):
		_shell.close_dialogs()
	_shell = null
	await get_tree().process_frame
	await get_tree().process_frame
	get_window().size = Vector2i(64, 64)


func _shell_in(preset_id: StringName) -> UiShell:
	get_window().size = _SIZE
	var host := Control.new()
	host.set_anchors_preset(Control.PRESET_TOP_LEFT)
	host.size = Vector2(_SIZE)
	add_child(host)
	auto_free(host)
	_shell = (load(_SHELL_SCENE) as PackedScene).instantiate() as UiShell
	host.add_child(_shell)
	await get_tree().process_frame
	await get_tree().process_frame
	_shell._settings.set_preset_id(preset_id)
	_shell.apply_preset(preset_id, _shell._settings.panel_opacity())
	await get_tree().process_frame
	await get_tree().process_frame
	return _shell


## The overlay laid over the 3D view, as the plan view lays it, with the view's size.
func _overlay() -> PlanAnnotations:
	var overlay: PlanAnnotations = auto_free(PlanAnnotations.new())
	_shell.view_container().add_child(overlay)
	overlay.set_anchors_preset(Control.PRESET_TOP_LEFT)
	overlay.position = Vector2.ZERO
	overlay.size = _shell.view_rect().size
	return overlay


## The status bar in the view's own pixels.
func _status_in_view() -> Rect2:
	var view := _shell.view_rect()
	var status := _shell._status_bar.get_global_rect()
	return Rect2(status.position - view.position, status.size)


func test_in_sandbox_the_compass_and_the_scale_bar_keep_to_the_free_rectangle() -> void:
	await _shell_in(_SANDBOX)
	var overlay := _overlay()
	var free := _shell.free_view_rect()
	assert_bool(free.has_area()).append_failure_message("no free rectangle in Sandbox").is_true()
	assert_bool(free.intersects(_status_in_view())).append_failure_message("the free rectangle runs under the status bar").is_false()
	var bar := overlay._scale_bar_rect(overlay.get_theme_default_font(), overlay.get_theme_default_font_size(), _METRES_PER_PX)
	assert_bool(bar.has_area()).append_failure_message("the scale bar has no area").is_true()
	assert_bool(free.encloses(bar)).append_failure_message("the scale bar %s is outside the free rectangle %s" % [str(bar), str(free)]).is_true()
	assert_bool(free.has_point(overlay.compass_centre())).append_failure_message("the compass %s is outside the free rectangle %s" %
		[str(overlay.compass_centre()), str(free)]).is_true()
	for dock: Rect2 in _shell.view_exclusions():
		assert_bool(bar.intersects(dock)).append_failure_message("the scale bar %s overlaps the dock %s" % [str(bar), str(dock)]).is_false()
		assert_bool(Rect2(overlay.compass_centre(), Vector2.ONE).intersects(dock)).append_failure_message(
			"the compass overlaps the dock %s" % str(dock)).is_false()


func test_in_engineering_the_overlay_keeps_its_corners() -> void:
	await _shell_in(&"engineering")
	var overlay := _overlay()
	var whole := Rect2(Vector2.ZERO, overlay.size)
	var centre := overlay.compass_centre()
	assert_float(centre.x).append_failure_message("the compass left the top-right corner").is_greater(whole.size.x * 0.5)
	assert_float(centre.y).append_failure_message("the compass left the top of the view").is_less(whole.size.y * 0.5)
