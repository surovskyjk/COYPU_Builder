class_name NavigationCapture
extends RefCounted
## The pictures of the map and the live figures (T-328, scenarios `navigation_1280` and its Czech twin): on the desktop in every view and both
## styles, with the figures of the train and of a place, turned with the view, and hidden; and in VR, through [MockXRInterface].

const CHECK := "navigation"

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
	_shell.set_chrome_visible(true)
	_main.playback().pause()
	_main.playback().seek(float(block["time_s"]))
	var cameras: CameraManager = _main.camera_manager()
	var map := _wiring.card().map()
	map.set_width_m(float(block["width_m"]))
	for preset: StringName in [&"engineering", &"sandbox"]:
		_shell.apply_preset(preset)
		cameras.set_mode(CameraManager.Mode.CAB)
		await _shot("navigation_cab_%s" % preset)
		_check_figures("navigation_cab_%s" % preset, true)
	_shell.apply_preset(&"engineering")
	_wiring.navigation().set_turning(true)
	map.set_width_m(6000.0)
	cameras.set_mode(CameraManager.Mode.ORBIT)
	await _shot("navigation_orbit_turning")
	_wiring.navigation().set_turning(false)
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
	_wiring.card()._open_menu()
	await _shot("navigation_menu")
	_wiring.card().menu().hide()


func _shot(shot: String) -> void:
	await _driver._frames(10)
	await _driver._wait_settled(shot)
	await _driver._frames(20)
	await _driver._shot_png(shot, CHECK)


## The card is open and in the view, and its figures are those of the train or of a place.
func _check_figures(shot: String, of_train: bool) -> void:
	var card := _wiring.card()
	var figures := _wiring.navigation().figures.now()
	var inside := _shell.view_rect().encloses(card.get_global_rect())
	_driver._record_check(CHECK, shot, card.is_open() and inside and figures != null and figures.of_train == of_train,
			{"open": card.is_open(), "inside": inside, "title": card.title_text(), "station_m": figures.station_m})
