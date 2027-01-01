extends GdUnitTestSuite
## The composition root's part of the drawing distance (T-340): what the 3D view and the table on their way through [DistanceWiring] get.


## What the wiring asks of the main scene.
class Main:
	extends Node
	var cameras: CameraManager
	var session: XrSession

	func camera_manager() -> CameraManager:
		return cameras

	func xr_session() -> XrSession:
		return session

	func path_camera() -> Camera3D:
		return null

	func view_camera() -> Camera3D:
		return session.rig().camera() if session.is_in_vr() else cameras.active_camera()


## Something with a limit of its own, which counts how often it is told.
class Follower:
	extends Node
	var told := 0

	func follow_draw_distance() -> void:
		told += 1


var _viewport: SubViewport
var _main: Main
var _settings: UserSettings
var _wiring: DistanceWiring
var _follower: Follower


func before_test() -> void:
	DrawDistance.reset()
	Origin.shift_to(0.0, 0.0, 0.0)
	_viewport = SubViewport.new()
	add_child(_viewport)
	var world := Node3D.new()
	_viewport.add_child(world)
	Origin.bind_world(world)
	_main = Main.new()
	add_child(_main)
	_main.cameras = CameraManager.new()
	world.add_child(_main.cameras)
	_settings = UserSettings.new()
	_main.session = XrSession.new()
	_main.add_child(_main.session)
	_main.session.setup(_main.cameras, _viewport, world, _settings)
	_main.session.set_args_seam(PackedStringArray())
	_follower = Follower.new()
	_follower.add_to_group(DrawDistance.FOLLOWERS)
	_main.add_child(_follower)
	var environment := WorldEnvironment.new()
	environment.environment = Environment.new()
	_viewport.add_child(environment)
	_wiring = DistanceWiring.new()
	_main.add_child(_wiring)
	_wiring.setup(_main, _viewport, _settings, environment)
	_wiring.set_process(false)


func after_test() -> void:
	_main.free()
	_viewport.free()
	Origin.bind_world(null)
	Origin.auto_shift = false
	Origin.shift_to(0.0, 0.0, 0.0)
	DrawDistance.reset()


func _zoom(distance_m: float) -> void:
	var orbit := _main.cameras.get_node("OrbitCamera") as OrbitCamera
	orbit.set_view(-0.6, deg_to_rad(-25.0), distance_m)
	orbit.update(1000.0)
	_wiring.refresh()


## The track round the place looked at shows at every setting as far out as it does at the full distance, and its end lies in the view.
func test_zooming_out_keeps_the_track() -> void:
	for metres: int in [DrawDistance.FULL_M, DrawDistance.MEDIUM_M, DrawDistance.NEAR_M]:
		_settings.set_draw_distance_m(DrawDistance.VIEW, metres)
		for distance_m: float in [150.0, 1400.0, 2000.0, 2900.0]:
			_zoom(distance_m)
			var limit := DrawDistance.track_limit(TrackCorridor.CHUNK_LOD_FAR_M)
			assert_float(limit).append_failure_message("%d m, %.0f m out" % [metres, distance_m]).is_greater(distance_m)
			assert_float(limit).is_less_equal(TrackCorridor.CHUNK_LOD_FAR_M)
			assert_float(DrawDistance.reach()).is_equal_approx(metres + distance_m, 1.0)


## A zoom at the full distance tells nobody anything, and at a shorter one only now and then.
func test_a_zoom_is_told_seldom() -> void:
	_zoom(150.0)
	_follower.told = 0
	for step in 60:
		_zoom(150.0 + 40.0 * step)
	assert_int(_follower.told).is_equal(0)
	_settings.set_draw_distance_m(DrawDistance.VIEW, DrawDistance.NEAR_M)
	_zoom(150.0)
	_follower.told = 0
	for step in 60:
		_zoom(150.0 + 40.0 * step)
	assert_int(_follower.told).is_between(3, 15)


## The table keeps what it loaded by the user's distance and the hands, not by its edge.
func test_the_table_keeps_what_it_loaded() -> void:
	var mock := MockXRInterface.register(true)
	mock.set_head(Transform3D(Basis(), Vector3(0.0, 1.6, 0.0)))
	assert_bool(_main.session.enter()).is_true()
	var rig := _main.session.rig()
	rig.set_mode(XrRig.Mode.TABLE)
	_wiring.refresh()
	assert_float(DrawDistance.reach()).is_equal_approx(XrTableMode.TABLE_SIZE_M.length() * 250.0, 0.1)
	assert_float(DrawDistance.keep()).is_greater_equal(20000.0)
	_settings.set_draw_distance_m(DrawDistance.TABLE, DrawDistance.NEAR_M)
	rig.table_mode().set_denominator(rig, 5000.0)
	_wiring.refresh()
	assert_float(DrawDistance.reach()).is_equal(1500.0)
	assert_float(DrawDistance.keep()).append_failure_message("a pull of 30 cm at 1 : 5000 is 1500 m").is_greater(3000.0)
	_main.session.leave()
	MockXRInterface.unregister()
