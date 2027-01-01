class_name VrFirstUseCapture
extends RefCounted
## The pictures of VR's first use (T-313, scenarios `vr_first_use_1280` and its Czech twin), driven by [CaptureDriver]: what the left
## eye sees through [MockXRInterface], with the head and the hands posed as a user's: the welcome, a step of Show me how, what each button
## does in every mode, every page of the panel, and the arc on ground one can stand on and where one cannot. Then the desktop's side.
##
## Each picture is a crop of the eye at its own resolution, about 20 pixels to a degree, so a text is as legible as in a headset.

const CHECK := "vr_first_use"
const CROP := Vector2i(1280, 800)
const HEAD := Vector3(0.0, 1.62, 0.0)
const LEFT_REST := Vector3(-0.22, 1.05, -0.3)
const RIGHT_REST := Vector3(0.24, 1.08, -0.32)
const PAGES: Array[StringName] = [XrPanelUi.GO, XrPanelUi.PLACES, XrPanelUi.KEYPAD, XrPanelUi.TOOLS, XrPanelUi.LOOK, XrPanelUi.HELP]

var _driver: CaptureDriver
var _main: Node
var _shell: UiShell
var _session: XrSession
var _rig: XrRig
var _mock: MockXRInterface
var _eye := EyeSnapshot.new()


func _init(driver: CaptureDriver, main: Node, shell: UiShell) -> void:
	_driver = driver
	_main = main
	_shell = shell
	_session = main.xr_session()
	_rig = _session.rig()


## Coroutine. Runs the block `{time_s, station_m}`: the run's moment for the cab, and where the walk and the table are pictured.
func run(block: Dictionary) -> void:
	_shell.apply_preset(&"engineering")
	_shell.set_chrome_visible(true)
	_main.playback().seek(float(block["time_s"]))
	_main.xr_session().welcome_on_enter = true
	await _desktop_dialog()
	_mock = MockXRInterface.register(true)
	_eye.setup(_main.xr_session()._viewport, null)
	_rest()
	_look(0.0, 0.0)
	_session.enter()
	await _driver._frames(30)
	_driver._record_check(CHECK, "vr_welcome", _rig.guide().state() == XrGuide.State.WELCOME, {})
	_point_at_panel("WelcomeWalk")
	await _shot("vr_welcome", _panel_centre())
	_rig.panel().ui().button("WelcomeShow").pressed.emit()
	_point_at_panel("TryMe")
	await _shot("vr_step_press", _panel_centre())
	_rig.guide().next(_rig)
	await _walk_to(float(block["station_m"]))
	await _shot("vr_step_move", _panel_centre())
	_rig.guide().close(_rig)
	await _walk(float(block["station_m"]))
	await _labels("vr_labels_walk")
	await _pages()
	_rig.set_mode(XrRig.Mode.CAB)
	await _driver._frames(40)
	await _labels("vr_labels_cab")
	_rig.set_mode(XrRig.Mode.TABLE)
	_rig.table_mode().set_denominator(_rig, 500.0)
	await _driver._frames(60)
	_raise_hands(-0.12)
	_mock.set_button(XrInput.LEFT, &"grip_click", true)
	_mock.set_button(XrInput.RIGHT, &"grip_click", true)
	_look(0.0, -34.0)
	await _shot("vr_labels_table", Vector3(0.0, 1.05, -0.5))
	_mock.set_button(XrInput.LEFT, &"grip_click", false)
	_mock.set_button(XrInput.RIGHT, &"grip_click", false)
	await _desktop_bar()
	_session.leave()
	await _driver._frames(5)
	MockXRInterface.unregister()


func _desktop_dialog() -> void:
	var desktop := _main.get_node("XrDesktop") as XrDesktop
	desktop._ask(XrSession.NOT_VR_MODE if _session.runtime_installed() else XrSession.NO_RUNTIME)
	await _driver._frames(10)
	await _driver._shot_png("vr_desktop_restart", CHECK)
	desktop.dialog().hide()
	_shell.settings_dialog().popup_centered()
	_shell.settings_dialog()._body.ensure_control_visible(_shell.settings_dialog().vr_row())
	await _driver._frames(10)
	_shell.settings_dialog()._body.scroll_vertical = int(_shell.settings_dialog().vr_row().position.y)
	await _driver._frames(5)
	await _driver._shot_png("vr_desktop_settings", CHECK)
	_shell.settings_dialog().hide()


func _desktop_bar() -> void:
	_rest()
	_look(0.0, -20.0)
	await _driver._frames(20)
	await _driver._shot_png("vr_desktop_bar", CHECK)


func _walk_to(station_m: float) -> void:
	_rig.walk().place_beside_track(_rig, station_m)
	await _driver._frames(30)
	await _driver._wait_settled("vr_first_use")
	await _driver._frames(60)


## The arc: to a place on the ground, with the user turned at the end, and to places one cannot stand at.
func _walk(station_m: float) -> void:
	_rig.set_mode(XrRig.Mode.WALK)
	await _walk_to(station_m)
	_rig.walk().place_beside_track(_rig, station_m)
	_look(0.0, -14.0)
	_aim(XrInput.RIGHT, RIGHT_REST, Vector3(0.12, -0.22, -1.0))
	await _driver._frames(20)
	_mock.set_axis(XrInput.RIGHT, &"primary", Vector2(0.0, 1.0))
	await _driver._frames(3)
	_mock.set_axis(XrInput.RIGHT, &"primary", Vector2(0.7, 0.7))
	await _driver._frames(20)
	var arc := _rig.arc()
	_driver._record_check(CHECK, "vr_arc_allowed", arc.shown_reason().is_empty() and arc.visible, {"reason": arc.shown_reason()})
	await _shot("vr_arc_allowed", HEAD + Vector3(0.6, -1.4, -5.0))
	_look(35.0, -8.0)
	_aim(XrInput.RIGHT, RIGHT_REST, Vector3(-1.0, 0.1, -1.0))
	await _driver._frames(20)
	_driver._record_check(CHECK, "vr_arc_refused", not arc.shown_reason().is_empty(), {"reason": arc.shown_reason()})
	await _shot("vr_arc_refused", HEAD + Vector3(-2.0, -0.4, -2.0))
	_mock.set_axis(XrInput.RIGHT, &"primary", Vector2.ZERO)
	_rest()
	await _driver._frames(30)


func _labels(shot: String) -> void:
	_raise_hands(0.0)
	_look(0.0, -18.0)
	_mock.set_float(XrInput.RIGHT, &"trigger", 0.0)
	await _driver._frames(60)
	_driver._record_check(CHECK, shot, _rig.labels().is_shown(XrInput.LEFT) and _rig.labels().is_shown(XrInput.RIGHT),
			{"left": _rig.labels().texts(XrInput.LEFT), "right": _rig.labels().texts(XrInput.RIGHT)})
	await _shot(shot, Vector3(0.0, 1.42, -0.45))


## Every page of the panel at the wrist, with the ray on a button.
func _pages() -> void:
	var panel := _rig.panel()
	_grip(XrInput.LEFT, Vector3(-0.1, 1.2, -0.36))
	_look(8.0, -12.0)
	panel.to_wrist(true)
	await _driver._frames(10)
	for page in PAGES:
		panel.ui().show_page(page)
		await _driver._frames(3)
		_point_at_panel({XrPanelUi.GO: "GoHere", XrPanelUi.PLACES: "Place1", XrPanelUi.KEYPAD: "Key5", XrPanelUi.TOOLS: "Measure", XrPanelUi.LOOK: "LookPosture",
			XrPanelUi.HELP: "ShowMe"}[page])
		await _shot("vr_panel_%s" % page, _panel_centre())
	_rig.set_measuring(false)
	panel.to_wrist()


func _panel_centre() -> Vector3:
	return _rig.panel().transform.origin


func _rest() -> void:
	_aim(XrInput.LEFT, LEFT_REST, Vector3(0.1, -0.35, -1.0))
	_aim(XrInput.RIGHT, RIGHT_REST, Vector3(-0.05, -0.3, -1.0))


## Both controllers raised before the eyes, as one looks at them.
func _raise_hands(down_m: float) -> void:
	_aim(XrInput.LEFT, Vector3(-0.13, 1.42 + down_m, -0.42), Vector3(0.15, 0.35, -1.0))
	_aim(XrInput.RIGHT, Vector3(0.13, 1.42 + down_m, -0.42), Vector3(-0.15, 0.35, -1.0))


func _look(yaw_deg: float, pitch_deg: float) -> void:
	_mock.set_head(Transform3D(Basis.from_euler(Vector3(deg_to_rad(pitch_deg), deg_to_rad(yaw_deg), 0.0)), HEAD))


## A controller at `at` pointing along `direction`; its handle falls away from the pointing direction by 35°, as a held one's does.
func _aim(side: StringName, at: Vector3, direction: Vector3) -> void:
	var aim := Transform3D(Basis.looking_at(direction, Vector3.UP), at)
	_mock.set_hand(side, aim, Transform3D(aim.basis * Basis(Vector3.RIGHT, deg_to_rad(35.0)), at))


func _grip(side: StringName, at: Vector3) -> void:
	_aim(side, at, Vector3(0.3, 0.1, -1.0))


func _point_at_panel(button_name: String) -> void:
	var target := _rig.panel().point_of(_rig.panel().ui().centre_of(button_name))
	_aim(XrInput.RIGHT, RIGHT_REST, target - RIGHT_REST)


## Saves the eye around `about` (the tracking space) as `<shot>.png`, and the whole eye at half its size.
func _shot(shot: String, about: Vector3) -> void:
	await _driver._frames(12)
	await RenderingServer.frame_post_draw
	var image := _eye.capture()
	if image == null:
		_driver._errors.append("%s: the eye could not be read" % shot)
		return
	var local := _mock.head().affine_inverse() * about
	var half := Vector2(tan(deg_to_rad(MockXRInterface.FOV_H_DEG * 0.5)), tan(deg_to_rad(MockXRInterface.FOV_V_DEG * 0.5)))
	var at := Vector2(local.x / -local.z / half.x, -local.y / -local.z / half.y) if local.z < -0.01 else Vector2.ZERO
	var centre := (at * 0.5 + Vector2(0.5, 0.5)) * Vector2(image.get_size())
	var corner := (Vector2i(centre) - CROP / 2).clamp(Vector2i.ZERO, image.get_size() - CROP)
	image.convert(Image.FORMAT_RGB8)
	var lit := CaptureDriver.lit_share(image)
	var file := "%s.png" % shot
	var saved := image.get_region(Rect2i(corner, CROP)).save_png(_driver._out_dir.path_join(file))
	image.resize(image.get_width() / 2, image.get_height() / 2, Image.INTERPOLATE_BILINEAR)
	image.save_png(_driver._out_dir.path_join("%s_eye.png" % shot))
	_driver._manifest_shots.append({"name": shot, "file": file, "camera": "vr", "ui": "hidden", "source_boundaries": false, "attribution": ""})
	_driver._record_check(CHECK, shot + "_saved", saved == OK and lit >= CaptureDriver.LIT_SHARE, {"file": file, "lit": snappedf(lit, 0.001)})
