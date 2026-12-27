class_name NavigationCapture
extends RefCounted
## The pictures of the map and the live figures (T-328, scenarios `navigation_1280` and its Czech twin): on the desktop in every view and both
## styles, with the figures of the train and of a place, turned with the view, and hidden, in the cab folded, opened and with an old run; and in VR, through [MockXRInterface].

const CHECK := "navigation"
const MAP_WAIT_MS := 8000

var _driver: CaptureDriver
var _main: Node
var _shell: UiShell
var _wiring: NavigationWiring


func _init(driver: CaptureDriver, main: Node, shell: UiShell) -> void:
	_driver = driver
	_main = main
	_shell = shell
	_wiring = main.navigation()


## Coroutine. Runs the block `{time_s, station_m, width_m}`: the run's moment, the place the view goes to, and the metres across the map.
func run(block: Dictionary) -> void:
	if bool(block["vr"]):
		await _run_vr(block)
		return
	_shell.set_chrome_visible(true)
	_main.playback().pause()
	_main.playback().seek(float(block["time_s"]))
	var cameras: CameraManager = _main.camera_manager()
	var map := _wiring.card().map()
	map.set_width_m(float(block["width_m"]))
	for preset: StringName in [&"engineering", &"sandbox"]:
		cameras.set_mode(CameraManager.Mode.ORBIT)  # the cab is entered in the style, as its first look depends on the panels
		_shell.apply_preset(preset)
		_wiring.navigation().set_turning(preset == &"sandbox")
		cameras.set_mode(CameraManager.Mode.CAB)
		await _shot("navigation_cab_%s" % preset)
		_wiring.card().open()
		await _shot("navigation_cab_open_%s" % preset)
		_check_figures("navigation_cab_open_%s" % preset, true)
		_wiring.card().close()
	cameras.set_mode(CameraManager.Mode.ORBIT)
	_shell.apply_preset(&"engineering")
	cameras.set_mode(CameraManager.Mode.CAB)
	await _shot_stale()
	_wiring.navigation().set_turning(false)
	map.set_width_m(4000.0)
	cameras.set_mode(CameraManager.Mode.ORBIT)
	await _shot("navigation_orbit")
	var table: AlignmentTable = _main.drawn_table(_main.playback().alignment_id())
	var at := table.position64_at(float(block["station_m"]))
	_wiring.go_to(Vector2(at[0], at[2]), 10.0)
	map.set_width_m(float(block["width_m"]))
	await _driver._frames(60)
	await _shot("navigation_place")
	_check_figures("navigation_place", false)
	_wiring.navigation().set_shown(false)
	await _shot("navigation_hidden")
	_wiring.navigation().set_shown(true)
	_shell.apply_preset(&"sandbox")
	cameras.set_mode(CameraManager.Mode.PLAN)
	await _shot("navigation_plan_sandbox")
	_shell.apply_preset(&"engineering")
	_wiring.card()._choose.pressed.emit()
	await _shot("navigation_menu")
	_wiring.card().menu().hide()


## The Map page through the left eye, with the poses and the pictures of [VrFirstUseCapture]: in the cab, on foot, at the table, and the choice of
## the figures; the panel is on the wrist, and last in the room.
func _run_vr(block: Dictionary) -> void:
	_shell.apply_preset(&"engineering")
	_main.playback().seek(float(block["time_s"]))
	var session: XrSession = _main.xr_session()
	var rig := session.rig()
	var hands := VrFirstUseCapture.new(_driver, _main, _shell)
	session.welcome_on_enter = false
	hands._mock = MockXRInterface.register(true)
	hands._eye.setup(session._viewport, null)
	hands._rest()
	hands._look(0.0, 0.0)
	session.enter()
	await _driver._frames(30)
	var ui := rig.panel().ui()
	ui.show_page(XrPanelUi.MAP)
	ui.map_page().map().set_width_m(float(block["width_m"]))
	hands._grip(XrInput.LEFT, Vector3(-0.1, 1.2, -0.36))
	hands._look(8.0, -12.0)
	rig.panel().to_wrist(true)
	for mode: Array in [[XrRig.Mode.CAB, "cab"], [XrRig.Mode.WALK, "walk"], [XrRig.Mode.TABLE, "table"]]:
		rig.set_mode(mode[0])
		if mode[0] == XrRig.Mode.WALK:
			rig.station_jump(float(block["station_m"]))
		await _driver._frames(5)
		await _driver._wait_settled("navigation_vr_%s" % mode[1])
		hands._point_at_panel("MapZoomIn")
		await hands._shot("navigation_vr_%s" % mode[1], hands._panel_centre())
		_driver._record_check(CHECK, "navigation_vr_%s" % mode[1], ui.map_page().is_visible_in_tree(), {"title": ui.map_page().title_text()})
	ui.button("MapChoose").pressed.emit()
	hands._point_at_panel("MapHeight")
	await hands._shot("navigation_vr_choice", hands._panel_centre())
	ui.button("MapDone").pressed.emit()
	for id in FigureText.ALL:
		_wiring.navigation().set_chosen(id, true)
	rig.set_mode(XrRig.Mode.CAB)
	hands._look(0.0, 0.0)
	await _driver._frames(10)
	rig.panel().place_in_room(rig.camera().transform)
	hands._point_at_panel("MapChoose")
	await hands._shot("navigation_vr_room", hands._panel_centre())
	session.leave()
	await _driver._frames(5)
	MockXRInterface.unregister()


## The desk while its run is older than the project.
func _shot_stale() -> void:
	var summary := DrivenLine.summary_of(_main.playback().run_table().run_id())
	var before: Variant = summary.get("stale", false)
	summary["stale"] = true
	await _shot("navigation_cab_stale")
	summary["stale"] = before


func _shot(shot: String) -> void:
	await _driver._frames(10)
	await _driver._wait_settled(shot)
	await _driver._frames(20)
	await _wait_for_the_map(shot)
	await _driver._shot_png(shot, CHECK)


## The map's own aerial photo comes a moment after the map has moved.
func _wait_for_the_map(shot: String) -> void:
	var map := _wiring.card().map()
	var until := Time.get_ticks_msec() + MAP_WAIT_MS
	while _wiring.card().is_open() and not map.is_ground_whole() and Time.get_ticks_msec() < until:
		await _driver.get_tree().process_frame
	if _wiring.card().is_open():
		await _driver._frames(3)
		_driver._record_check(CHECK, shot, map.is_ground_whole(), {"aerial photo of the map": map.is_ground_whole()})


## The card is open and in the view, and its figures are those of the train or of a place.
func _check_figures(shot: String, of_train: bool) -> void:
	var card := _wiring.card()
	var figures := _wiring.navigation().figures.now()
	var inside := _shell.view_rect().encloses(card.get_global_rect())
	_driver._record_check(CHECK, shot, card.is_open() and inside and figures != null and figures.of_train == of_train,
			{"open": card.is_open(), "inside": inside, "title": card.title_text(), "station_m": figures.station_m})
