class_name TableDistanceCapture
extends VrFirstUseCapture
## The pictures of the table's scale and edge and of the drawing distance (T-340, scenario `table_distance_1280`).

const EYE := Vector2i(1032, 1104)
const SCALES: Array[float] = [5000.0, 500.0, 100.0, 20.0, 10.0]
const GROUND_S := 60.0


## Runs the parts of the block's `table`: `scales`, `near` (the cut from close by), `panel` (the wrist panel and the Settings dialog) and
## `distance` (each preset of the 3D view and of the walk, with what it costs).
func run(block: Dictionary) -> void:
	var parts: PackedStringArray = block["table"]
	_main.set_first_look(true)
	_shell.apply_preset(&"engineering")
	_shell.set_chrome_visible(true)
	_main.playback().seek(float(block["time_s"]))
	if parts.has("panel"):
		await _dialog()
	if parts.has("distance"):
		(_main.camera_manager()._orbit() as OrbitCamera).set_view(-0.6, deg_to_rad(12.0), 260.0)
		await _distances(DrawDistance.VIEW, "view")
	_session.welcome_on_enter = false
	_mock = MockXRInterface.register(true)
	_mock.eye_size = EYE
	_eye.setup(_session._viewport, null)
	_rest()
	_look(0.0, 0.0)
	_session.enter()
	await _driver._frames(5)
	if parts.has("distance"):
		_rig.set_mode(XrRig.Mode.WALK)
		_rig.walk().place_beside_track(_rig, float(block["station_m"]))
		await _driver._frames(30)  # the place comes out of its fade
		_look(0.0, -4.0)
		await _distances(DrawDistance.WALK, "walk")
	_rig.set_mode(XrRig.Mode.TABLE)
	_rig.station_jump(float(block["station_m"]))
	if parts.has("distance"):
		_look(0.0, -36.0)
		_rig.table_mode().set_denominator(_rig, 5000.0)
		await _distances(DrawDistance.TABLE, "table")
	if parts.has("scales"):
		await _scales()
	if parts.has("near"):
		await _near()
	if parts.has("panel"):
		await _panel_pages()
	_session.leave()
	await _driver._frames(3)
	MockXRInterface.unregister()


func _scales() -> void:
	for denominator: float in SCALES:
		_rig.table_mode().set_denominator(_rig, denominator)
		await _table("table_%d" % int(denominator))
	_rig.table_mode().set_denominator(_rig, 500.0)
	_settings().set_xr_flag(&"table_edge", false)
	await _table("table_500_no_edge")
	_settings().set_xr_flag(&"table_edge", true)


## The cut sides and the track at close scales, seen with the head bent down to them, in both looks.
func _near() -> void:
	_aim(XrInput.LEFT, Vector3(-0.6, 0.3, 0.6), Vector3(0.0, -1.0, -0.1))
	_aim(XrInput.RIGHT, Vector3(0.6, 0.3, 0.6), Vector3(0.0, -1.0, -0.1))
	var table := _rig.table_mode()
	for look: StringName in [&"engineering", &"presentation"]:
		_shell.apply_preset(look)
		for denominator: float in [10.0, 20.0, 100.0]:
			table.set_denominator(_rig, denominator)
			for view: Array in [["left", Vector3(-1.0, 0.32, 0.35)], ["top", Vector3(-0.15, 0.4, 0.2)]]:
				var to := table.table_top() + (Vector3(-0.45, 0.0, 0.0) if view[0] == "left" else Vector3.ZERO)
				_mock.set_head(Transform3D(Basis(), table.table_top() + view[1]).looking_at(to))
				var shot := "near_%s_%d_%s" % [look, int(denominator), view[0]]
				await _settled(shot)
				await _picture(shot)
	_shell.apply_preset(&"engineering")


func _dialog() -> void:
	var dialog := _shell.settings_dialog()
	dialog.popup_centered()
	await _driver._frames(6)
	dialog._body.scroll_vertical = int(dialog.distance_box().position.y)
	await _driver._frames(3)
	await _driver._shot_png("settings_distance", CHECK)
	dialog._body.scroll_vertical = int(dialog.vr_row().position.y)
	await _driver._frames(3)
	await _driver._shot_png("settings_vr", CHECK)
	dialog.hide()


func _panel_pages() -> void:
	_look(8.0, -12.0)
	_rig.panel().to_wrist(true)
	await _driver._frames(10)
	await _settled("panel")
	for page: StringName in [XrPanelUi.TOOLS, XrPanelUi.LOOK]:
		_rig.panel().ui().show_page(page)
		await _shot("panel_%s" % page, _panel_centre())


## `mode` at each preset, from far to near and back to far: a picture, and what is loaded and drawn.
func _distances(mode: StringName, shot: String) -> void:
	for metres: int in [DrawDistance.FULL_M, DrawDistance.MEDIUM_M, DrawDistance.NEAR_M]:
		_settings().set_draw_distance_m(mode, metres)
		await _settled("%s_%d" % [shot, metres])
		await _picture("%s_%d" % [shot, metres], mode == DrawDistance.VIEW)
		var viewport: SubViewport = _main.world_viewport() if mode == DrawDistance.VIEW else _session._viewport
		var rid := viewport.get_viewport_rid()
		var times := PackedFloat64Array()
		for frame in 8:
			var from := Time.get_ticks_usec()
			await RenderingServer.frame_post_draw
			times.append((Time.get_ticks_usec() - from) / 1000.0)
		times.sort()
		var memory := _driver._memory_stats()
		print("distance ", JSON.stringify({
			"mode": mode, "metres": metres, "frame_ms": snappedf(times[4], 0.1), "tiles": _driver._terrain_field().attached_count(),
			"video_mb": snappedf(memory["video_mem_bytes"] / 1.0e6, 0.1), "buffer_mb": snappedf(memory["buffer_mem_bytes"] / 1.0e6, 0.1),
			"texture_mb": snappedf(memory["texture_mem_bytes"] / 1.0e6, 0.1),
			"triangles": RenderingServer.viewport_get_render_info(rid, RenderingServer.VIEWPORT_RENDER_INFO_TYPE_VISIBLE,
					RenderingServer.VIEWPORT_RENDER_INFO_PRIMITIVES_IN_FRAME),
			"draws": RenderingServer.viewport_get_render_info(rid, RenderingServer.VIEWPORT_RENDER_INFO_TYPE_VISIBLE,
					RenderingServer.VIEWPORT_RENDER_INFO_DRAW_CALLS_IN_FRAME),
		}))
	_settings().set_draw_distance_m(mode, int(DrawDistance.DEFAULTS[mode]))


func _settings() -> UserSettings:
	return _shell.settings()


## The model on the table as it is now, once its ground is there.
func _table(shot: String) -> void:
	_look(0.0, -36.0)
	await _settled(shot)
	await _picture(shot)
	print(shot, " at ", Time.get_ticks_msec() / 1000.0)


func _settled(shot: String) -> void:
	RenderingServer.render_loop_enabled = false  # nobody sees the frames of the wait
	var settled: Dictionary = await _main.view_settle().wait_settled(GROUND_S)
	RenderingServer.render_loop_enabled = true
	_driver._record_check(CHECK, shot + "_settled", bool(settled["ok"]), {"pending": settled.get("pending", [])})


## The whole left eye, or the desktop's 3D view, as `<shot>.png`.
func _picture(shot: String, desktop := false) -> void:
	await _driver._frames(4)
	await RenderingServer.frame_post_draw
	var image := (_main.world_viewport() as SubViewport).get_texture().get_image() if desktop else _eye.capture()
	if image == null:
		_driver._errors.append("%s: the picture could not be read" % shot)
		return
	image.convert(Image.FORMAT_RGB8)
	var lit := CaptureDriver.lit_share(image)
	var file := "%s.png" % shot
	var saved := image.save_png(_driver._out_dir.path_join(file))
	_driver._manifest_shots.append({"name": shot, "file": file, "camera": "vr", "ui": "hidden", "source_boundaries": false, "attribution": ""})
	_driver._record_check(CHECK, shot + "_saved", saved == OK and lit >= CaptureDriver.LIT_SHARE, {"file": file, "lit": snappedf(lit, 0.001)})
