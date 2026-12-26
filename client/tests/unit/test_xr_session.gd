extends GdUnitTestSuite
## VR mode (T-237, contracts 1 and 2; acceptance 1 and 2). Enter VR says why it is unavailable (not in VR mode, no runtime, no session)
## and is enabled only with a running session. Entering stops the camera manager's own follow, places the XR origin 1.6 m below the
## desktop camera at its yaw, switches the 3D view's viewport to the headset and the look to `vr`; leaving undoes each step, and the
## runtime ending its session leaves VR by itself. The ribbon group sits in the Home tab's View group and the Home tab still fits.

const _SHELL_SCENE := "res://addons/coypu_shell/ui/shell/ui_shell.tscn"
## The desktop camera's focus, base-relative: a few kilometres out, as on a long line.
const _FOCUS := [2400.0, 12.0, -3100.0]
const _SHIFT := [2000.0, 0.0, -3000.0]

var _viewport: SubViewport
var _world: Node3D
var _cameras: CameraManager
var _session: XrSession


func before_test() -> void:
	Session.view().set_look(ViewState.ENGINEERING)
	_viewport = SubViewport.new()
	_viewport.size = Vector2i(64, 64)
	add_child(_viewport)
	_world = Node3D.new()
	_world.name = "World"
	_viewport.add_child(_world)
	_cameras = CameraManager.new()
	_world.add_child(_cameras)
	_session = XrSession.new()
	add_child(_session)
	_session.setup(_cameras, _viewport, _world, UserSettings.new())
	_session.set_args_seam(PackedStringArray())


func after_test() -> void:
	if is_instance_valid(_session):
		_session.free()
	if is_instance_valid(_viewport):
		_viewport.free()
	MockXRInterface.unregister()
	Session.view().set_look(ViewState.ENGINEERING)
	Origin.auto_shift = false
	Origin.shift_to(0.0, 0.0, 0.0)


## The orbit camera held at [constant _FOCUS], settled, as the desktop shows it.
func _pose_desktop(yaw: float = -0.6) -> OrbitCamera:
	var orbit := _cameras.get_node("OrbitCamera") as OrbitCamera
	orbit.set_view(yaw, deg_to_rad(-25.0), 150.0)
	orbit.hold_at(PackedFloat64Array(_FOCUS))
	orbit.update(1000.0)
	orbit.update(1000.0)
	return orbit


## Acceptance 1: started without VR mode, Enter VR is unavailable and says so.
func test_without_vr_mode_the_reason_is_not_vr_mode() -> void:
	assert_bool(_session.available()).is_false()
	assert_str(_session.unavailable_reason()).is_equal(XrSession.NOT_VR_MODE)
	assert_bool(_session.enter()).is_false()
	assert_bool(_session.is_in_vr()).is_false()


func test_vr_mode_requested_without_a_runtime_says_no_runtime() -> void:
	_session.set_args_seam(PackedStringArray(["--xr-mode", "on"]))
	_session.set_runtime_seam(false)
	assert_str(_session.unavailable_reason()).is_equal(XrSession.NO_RUNTIME)
	assert_bool(XrSession.vr_mode_requested(PackedStringArray(["--xr-mode=on"]))).is_true()
	assert_bool(XrSession.vr_mode_requested(PackedStringArray(["--vr"]))).is_true()
	assert_bool(XrSession.vr_mode_requested(PackedStringArray(["--xr-mode", "off"]))).is_false()


## Acceptance 1: an interface without a running session says no_session, and a running session makes VR available.
func test_the_mock_without_a_session_says_no_session_and_a_running_one_enables_vr() -> void:
	var mock := MockXRInterface.register(false)
	assert_str(_session.unavailable_reason()).is_equal(XrSession.NO_SESSION)
	assert_bool(_session.enter()).is_false()
	mock.start_session()
	assert_str(_session.unavailable_reason()).is_equal("")
	assert_bool(_session.available()).is_true()


func test_every_reason_has_a_sentence() -> void:
	for key in [XrSession.NOT_VR_MODE, XrSession.NO_RUNTIME, XrSession.NO_SESSION]:
		assert_str(XrSession.reason_text(key)).is_not_empty()
	assert_str(XrSession.reason_text("")).is_empty()


## Acceptance 1, through the ribbon group: disabled with the reason's sentence, then enabled once the session runs.
func test_enter_vr_is_disabled_with_the_reason_until_a_session_runs() -> void:
	var group: XrRibbonGroup = auto_free(XrRibbonGroup.new())
	add_child(group)
	group.setup(_session)
	assert_bool(group.enter_button().disabled).is_true()
	assert_str(group.enter_button().tooltip_text).contains(XrSession.reason_text(XrSession.NOT_VR_MODE))
	var mock := MockXRInterface.register(false)
	await get_tree().process_frame
	assert_bool(group.enter_button().disabled).is_true()
	assert_str(group.enter_button().tooltip_text).contains(XrSession.reason_text(XrSession.NO_SESSION))
	mock.start_session()
	await get_tree().process_frame
	assert_bool(group.enter_button().disabled).is_false()
	assert_bool(group.enter_button().visible).is_true()
	assert_bool(group.leave_button().visible).is_false()
	group.enter_button().pressed.emit()
	assert_bool(_session.is_in_vr()).is_true()
	assert_bool(group.enter_button().visible).is_false()
	assert_bool(group.leave_button().visible).is_true()
	group.leave_button().pressed.emit()
	assert_bool(_session.is_in_vr()).is_false()
	assert_bool(group.enter_button().visible).is_true()


## Acceptance 2: entering switches the viewport to the headset, the look to vr and the current camera to the headset's; the XR origin
## is 1.6 m below the desktop camera (so the standing head is where the camera was) at its yaw.
func test_entering_places_the_origin_below_the_desktop_camera_at_its_yaw() -> void:
	MockXRInterface.register(true)
	var orbit := _pose_desktop()
	var desktop := _cameras.active_camera()
	var desktop64 := Origin.render_to_base(desktop.global_position)
	var entered := [0]
	_session.entered.connect(func() -> void: entered[0] += 1)
	assert_bool(_session.enter()).is_true()
	var rig := _session.rig()
	assert_int(entered[0]).is_equal(1)
	assert_bool(_viewport.use_xr).is_true()
	assert_that(Session.view().look()).is_equal(ViewState.VR)
	assert_bool(rig.camera().current).is_true()
	assert_bool(desktop.current).is_false()
	assert_bool(rig.current).is_true()
	assert_bool(_cameras.follow_enabled).is_false()
	var below := Origin.diff64(desktop64, rig.anchor())
	assert_float(below[0]).is_equal_approx(0.0, 1e-4)
	assert_float(below[1]).is_equal_approx(1.6, 1e-4)
	assert_float(below[2]).is_equal_approx(0.0, 1e-4)
	assert_float(rad_to_deg(angle_difference(rig.yaw(), orbit.yaw()))).is_equal_approx(0.0, 0.01)
	var forward := -desktop.global_basis.z
	var rig_forward := -rig.basis.z
	assert_float(rad_to_deg(Vector2(forward.x, forward.z).angle_to(Vector2(rig_forward.x, rig_forward.z)))).is_equal_approx(0.0, 0.01)
	assert_vector(rig.camera().global_position).is_equal_approx(desktop.global_position, Vector3.ONE * 1e-3)


## The placement holds with the render origin a few kilometres away: the anchor is the float64 point, and the node is at anchor − O.
func test_entering_with_the_origin_shifted_places_the_rig_through_origin() -> void:
	Origin.shift_to(_SHIFT[0], _SHIFT[1], _SHIFT[2])
	MockXRInterface.register(true)
	_pose_desktop(1.1)
	var desktop := _cameras.active_camera()
	var desktop64 := Origin.render_to_base(desktop.global_position)
	_session.enter()
	var rig := _session.rig()
	assert_bool(Origin.is_placed(rig)).is_true()
	var below := Origin.diff64(desktop64, rig.anchor())
	assert_float(below[1]).is_equal_approx(1.6, 1e-4)
	assert_float(absf(below[0]) + absf(below[2])).is_less(1e-4)
	assert_vector(rig.position).is_equal_approx(Origin.local_of(rig.anchor()), Vector3.ONE * 1e-3)
	assert_float(rad_to_deg(angle_difference(rig.yaw(), 1.1))).is_equal_approx(0.0, 0.01)
	Origin.shift_to(_SHIFT[0] + 500.0, 0.0, _SHIFT[2])
	assert_vector(rig.position).is_equal_approx(Origin.local_of(rig.anchor()), Vector3.ONE * 1e-3)


## Acceptance 2: leaving restores the desktop rig's camera and pose, the look, use_xr and the follow, property by property.
func test_leaving_restores_every_property_entering_changed() -> void:
	MockXRInterface.register(true)
	Session.view().set_look(ViewState.PRESENTATION)
	_pose_desktop()
	var desktop := _cameras.active_camera()
	var before := _desktop_state(desktop)
	var left := [0]
	_session.left.connect(func() -> void: left[0] += 1)
	_session.enter()
	_session.leave()
	var after := _desktop_state(desktop)
	for key: String in before:
		assert_that(after[key]).override_failure_message("%s not restored" % key).is_equal(before[key])
	assert_int(left[0]).is_equal(1)
	assert_bool(_session.rig().camera().current).is_false()
	assert_bool(_session.rig().active).is_false()
	assert_bool(_session.rig().vignette().visible).is_false()


func _desktop_state(desktop: Camera3D) -> Dictionary:
	return {
		"look": Session.view().look(), "use_xr": _viewport.use_xr, "follow": _cameras.follow_enabled, "mode": _cameras.mode(),
		"current": desktop.current, "camera": _cameras.active_camera(), "transform": desktop.global_transform,
		"rig_current": _session.rig().current, "size": _viewport.size, "views": _viewport.view_count, "canvas": _viewport.canvas_cull_mask,
	}


## The 3D view in its box, as the shell has it. While VR draws, the engine gives it the headset's size; after the user's leave, after the
## runtime's and after an entry that did not come about it has its box's again, the size the box has by then too, and the middle of the box is
## the middle of the picture (T-325).
func test_the_view_has_its_boxs_size_again() -> void:
	var box: SubViewportContainer = auto_free(SubViewportContainer.new())
	box.stretch = true
	box.size = Vector2(680.0, 500.0)
	add_child(box)
	_viewport.reparent(box)
	_pose_desktop()
	await get_tree().process_frame
	_check_box(box)
	assert_bool(_session.enter()).is_false()  # no runtime
	_check_box(box)
	var mock := MockXRInterface.register(true)
	for how in 3:
		assert_bool(_session.enter()).is_true()
		await get_tree().process_frame
		await get_tree().process_frame
		assert_that(_viewport.size).is_equal(Vector2i(2064, 2208))
		assert_int(_viewport.view_count).is_equal(2)
		if how == 0:
			_session.leave()
		elif how == 1:
			mock.end_session()
			await get_tree().process_frame
			await get_tree().process_frame
		else:
			box.size = Vector2(900.0, 400.0)
			_session.leave()
		assert_bool(_session.is_in_vr()).is_false()
		_check_box(box)
		await get_tree().process_frame
		_check_box(box)
		if how == 1:
			mock = MockXRInterface.register(true)
	_viewport.reparent(self)


func _check_box(box: SubViewportContainer) -> void:
	assert_that(_viewport.size).is_equal(Vector2i(box.size))
	assert_int(_viewport.view_count).is_equal(1)
	var camera := _cameras.active_camera()
	assert_float(camera.project_ray_normal(box.size * 0.5).dot(-camera.global_basis.z)).is_equal_approx(1.0, 1e-5)


## The names, the readouts and the marks that lie on the desktop's picture are not drawn for the headset, at any entry, and are there again
## after it (T-325).
func test_what_lies_on_the_desktops_picture_is_not_in_the_headset() -> void:
	MockXRInterface.register(true)
	var before := _viewport.canvas_cull_mask
	assert_int(before).is_not_equal(0)
	for entry in 3:
		assert_bool(_session.enter()).is_true()
		assert_int(_viewport.canvas_cull_mask).is_equal(0)
		_session._leave(entry == 1)
		assert_int(_viewport.canvas_cull_mask).is_equal(before)


## Nothing of the rig is seen on the desktop, before VR and after it. The pointer's dot stood as a white ball at the base point of every
## project (found in a picture of the trains, 2026-12-26).
func test_nothing_of_the_rig_is_seen_on_the_desktop() -> void:
	MockXRInterface.register(true)
	_pose_desktop()
	assert_array(_seen_parts()).is_empty()
	_session.enter()
	assert_array(_seen_parts()).is_not_empty()
	_session.leave()
	assert_array(_seen_parts()).is_empty()


func _seen_parts() -> Array:
	return _session.rig().find_children("*", "VisualInstance3D", true, false).filter(func(node: Node) -> bool: return (node as Node3D).is_visible_in_tree())


## The headset shows the 3D view whatever page stands in its place on the desktop, and with no window drawn. Leaving gives the page shown
## then its say again (T-313).
func test_vr_renders_while_another_page_is_shown() -> void:
	var view: Control = auto_free(Control.new())
	add_child(view)
	_session.free()
	_session = XrSession.new()
	add_child(_session)
	_session.setup(_cameras, _viewport, _world, UserSettings.new(), view)
	MockXRInterface.register(true)
	view.visible = false  # the Sheets page: the shell switches the 3D view off
	_viewport.render_target_update_mode = SubViewport.UPDATE_DISABLED
	_session.enter()
	assert_int(_viewport.render_target_update_mode).is_equal(SubViewport.UPDATE_ALWAYS)
	assert_bool(DisplayServer.has_additional_outputs()).is_true()
	await get_tree().process_frame
	assert_bool(_session.mirror().visible).override_failure_message("the mirror covers the page").is_false()
	view.visible = true
	_viewport.render_target_update_mode = SubViewport.UPDATE_DISABLED  # and again while in VR
	await get_tree().process_frame
	await get_tree().process_frame
	assert_int(_viewport.render_target_update_mode).is_equal(SubViewport.UPDATE_ALWAYS)
	assert_bool(_session.mirror().visible).is_true()
	_session.leave()
	assert_int(_viewport.render_target_update_mode).is_equal(SubViewport.UPDATE_ALWAYS)
	assert_bool(DisplayServer.has_additional_outputs()).is_false()
	_session.enter()
	view.visible = false
	_session.leave()
	assert_int(_viewport.render_target_update_mode).is_equal(SubViewport.UPDATE_DISABLED)


## Acceptance 2: the runtime ending its session leaves VR by itself.
func test_the_session_ending_leaves_vr() -> void:
	var mock := MockXRInterface.register(true)
	_session.enter()
	mock.end_session()
	await get_tree().process_frame
	await get_tree().process_frame
	assert_bool(_session.is_in_vr()).is_false()
	assert_bool(_viewport.use_xr).is_false()
	assert_that(Session.view().look()).is_equal(ViewState.ENGINEERING)
	assert_bool(_cameras.active_camera().current).is_true()


## The interface going away without a signal is noticed on the next frame too.
func test_the_interface_going_away_leaves_vr() -> void:
	MockXRInterface.register(true)
	_session.enter()
	MockXRInterface.unregister()
	await get_tree().process_frame
	assert_bool(_session.is_in_vr()).is_false()


## In VR the camera manager no longer moves the render origin from the desktop camera, wherever that camera is.
func test_in_vr_the_camera_manager_does_not_follow_the_desktop_camera() -> void:
	MockXRInterface.register(true)
	Origin.auto_shift = true
	_pose_desktop()
	_session.enter()
	var origin_before := Origin.render_origin()
	var orbit := _cameras.get_node("OrbitCamera") as OrbitCamera
	orbit.hold_at(Origin.offset64(PackedFloat64Array(_FOCUS), Vector3(5000.0, 0.0, 0.0)))
	orbit.update(1000.0)
	_cameras._process(0.0)
	assert_that(Origin.render_origin()).is_equal(origin_before)
	_session.leave()
	_cameras._process(0.0)
	assert_that(Origin.render_origin()).is_not_equal(origin_before)


## A camera mode switch on the desktop while in VR does not take the view from the headset.
func test_a_camera_mode_switch_in_vr_keeps_the_headset_camera() -> void:
	MockXRInterface.register(true)
	_session.enter()
	_cameras.set_mode(CameraManager.Mode.WAYSIDE)
	await get_tree().process_frame
	await get_tree().process_frame
	assert_bool(_session.rig().camera().current).is_true()
	_session.leave()
	assert_bool(_cameras.active_camera().current).is_true()


func test_the_yaw_of_a_view_is_its_turn_about_the_vertical() -> void:
	for yaw in [-2.5, -0.6, 0.0, 0.3, 1.1, 3.0]:
		var view := Basis(Vector3.UP, yaw) * Basis(Vector3.RIGHT, -0.4)
		assert_float(angle_difference(XrSession.yaw_of(view), yaw)).is_equal_approx(0.0, 1e-5)


## The ribbon group joins the Home tab's View group, under its one caption, and every Home tab still fits at 1280 px in both presets.
func test_the_vr_buttons_sit_in_the_view_group_and_the_home_tab_fits() -> void:
	var window_size := get_window().size
	get_window().size = Vector2i(1280, 720)
	var host := Control.new()
	host.set_anchors_preset(Control.PRESET_TOP_LEFT)
	host.size = Vector2(1280.0, 720.0)
	add_child(host)
	var shell := (load(_SHELL_SCENE) as PackedScene).instantiate() as UiShell
	host.add_child(shell)
	await get_tree().process_frame
	var ribbon := shell.ribbon()
	var group := XrRibbonGroup.new()
	group.setup(_session)
	ribbon.add_group(&"view", Ribbon.TAB_HOME, group)
	var view_column := group.get_parent().get_parent()
	assert_str(String(view_column.get_meta(&"group"))).is_equal("view")
	assert_str(String(group.get_parent().name)).is_equal("Commands")
	var captions := 0
	for column: Node in view_column.get_parent().get_children():
		if column.has_meta(&"group") and column.get_meta(&"group") == &"view":
			captions += 1
	assert_int(captions).is_equal(1)
	# The buttons take the ribbon buttons' own styles (not the default theme's), with narrower side margins.
	await get_tree().process_frame
	var orbit := ribbon.button(Ribbon.CMD_CAMERA_ORBIT)
	for style in XrRibbonGroup.STYLES:
		var own := orbit.get_theme_stylebox(style) as StyleBoxFlat
		var vr := group.enter_button().get_theme_stylebox(style) as StyleBoxFlat
		if own == null:
			continue
		assert_object(vr).is_not_null()
		assert_that(vr.bg_color).override_failure_message("%s colour" % style).is_equal(own.bg_color)
		assert_float(vr.content_margin_left).is_equal(minf(own.content_margin_left, XrRibbonGroup.SIDE_MARGIN_PX))
		assert_float(vr.content_margin_top).is_equal(own.content_margin_top)
	for preset: StringName in [&"engineering", &"sandbox"]:
		shell.apply_preset(preset)
		ribbon.set_active_tab(Ribbon.TAB_HOME)
		await get_tree().process_frame
		await get_tree().process_frame
		assert_object(group.get_parent()).is_not_null()
		assert_str(group.enter_button().text).is_equal("VR" if preset == &"engineering" else "")
		var limit := 1256.0 if preset == &"engineering" else 1280.0
		var width := ribbon.get_combined_minimum_size().x
		print("T-237 ribbon Home tab in %s at 1280 px: %.1f px (limit %.1f)" % [preset, width, limit])
		assert_float(width).append_failure_message("the Home tab is %.1f px wide in %s" % [width, preset]).is_less_equal(limit)
	host.free()
	get_window().size = window_size


## T-240: entering asks the runtime for 90 Hz when it lists that rate, and the rate it got is reported (and logged).
func test_entering_asks_for_90_hz_when_the_runtime_lists_it() -> void:
	var mock := MockXRInterface.register(true)
	mock.refresh_hz = 72.0
	_pose_desktop()
	assert_bool(_session.enter()).is_true()
	var report := _session.refresh_report()
	assert_bool(bool(report["askable"])).is_true()
	assert_bool(bool(report["asked"])).is_true()
	assert_float(float(report["rate_hz"])).is_equal(XrSession.TARGET_REFRESH_HZ)
	assert_float(mock.get_display_refresh_rate()).is_equal(XrSession.TARGET_REFRESH_HZ)
	assert_float(FrameTimingMonitor.refresh_rate()).is_equal(XrSession.TARGET_REFRESH_HZ)
	assert_str(XrSession.refresh_rate_line(report)).contains("90.0 Hz")


## T-240: a runtime that does not list 90 Hz keeps its rate, and one that lists none cannot be asked: its own setting holds.
func test_a_runtime_without_90_hz_keeps_its_rate() -> void:
	var mock := MockXRInterface.register(true)
	mock.refresh_hz = 72.0
	mock.available_rates_hz = [72.0, 120.0]
	var report := XrSession.request_refresh_rate(mock)
	assert_bool(bool(report["askable"])).is_true()
	assert_bool(bool(report["asked"])).is_false()
	assert_float(float(report["rate_hz"])).is_equal(72.0)
	assert_array(report["available_hz"] as Array).is_equal([72.0, 120.0])
	mock.available_rates_hz = []
	report = XrSession.request_refresh_rate(mock)
	assert_bool(bool(report["askable"])).is_false()
	assert_bool(bool(report["asked"])).is_false()
	assert_str(XrSession.refresh_rate_line(report)).contains("runtime's own setting")
	assert_bool(bool(XrSession.request_refresh_rate(null)["askable"])).is_false()
