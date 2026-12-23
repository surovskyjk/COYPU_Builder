extends GdUnitTestSuite
## T-163 Part B (acceptance 8), through the real `Backend` autoload and a real backend process: the import dialog's Cancel stops an
## inspection that is parsing a large GeoJSON in a child process, shows "Stopping…" and then closes; the open of a project shows its
## progress, and its Cancel stops it and leaves the backend's project as it was. The large file and the saved project are made by
## the test under `user://` and removed afterwards.
##
## The backend runs with the inspection's test seam on (T-250, F186): an `import.inspect` is held after its parse until its job
## is cancelled, so the Cancel always comes while the inspection is busy, on any machine, with no delay to hope for it.

var _READY_TIMEOUT_SEC := IpcProcessSupervisor.startup_timeout_sec()
const _POLL_STEP_SEC := 0.02
const _LONG_TIMEOUT_SEC := 300.0
const _CRS := "EPSG:5514"
## Over the backend's 8 MiB threshold, so the parse runs in a child process, and large enough that it runs for a while.
const _BUILDINGS := 100000
const _STOP_TIMEOUT_SEC := 30.0
const _STOP_LIMIT_MS := 1000.0
const _CANCELS := 10
## The saved project of the open: as many buildings as the inspection, in four sources. An open reads each from its stored
## products (T-181), a fraction of a second each, and looks at its Cancel before each one, so the Cancel stops it soon.
const _OPEN_SOURCES := 4
const _OPEN_SOURCE_BUILDINGS := 25000
## The open's sources phase must last this many times what a Cancel needs to reach the backend (the poll step and a round trip),
## or the Cancel cannot be sure to come before the open ends.
const _WINDOW_FACTOR := 5
## The backend's test seam that holds an inspection until its Cancel (`handlers.HOLD_INSPECT_ENV`, T-250).
const _HOLD_INSPECT_ENV := "COYPU_TEST_HOLD_INSPECT"

var _paths: Array[String] = []
var _replies: Dictionary = {}


func before() -> void:
	OS.set_environment(_HOLD_INSPECT_ENV, "1")  # the backend started here inherits it
	Backend.start()
	var elapsed := 0.0
	while Backend.state() != Backend.State.READY and elapsed < _READY_TIMEOUT_SEC:
		await get_tree().create_timer(_POLL_STEP_SEC).timeout
		elapsed += _POLL_STEP_SEC


func after() -> void:
	for path in _paths:
		if FileAccess.file_exists(path):
			DirAccess.remove_absolute(path)
	Session.set_project_info({})
	Backend.shutdown()
	OS.unset_environment(_HOLD_INSPECT_ENV)


func after_test() -> void:
	_replies.clear()


## A GeoJSON of `count` square buildings in S-JTSK / Krovak East North, written under `user://`, the first of them the building
## numbered `first` of one grid. Returns its absolute path.
func _large_buildings(count: int, first: int = 0) -> String:
	var path := ProjectSettings.globalize_path("user://t163b_buildings_%d.geojson" % Time.get_ticks_usec())
	_paths.append(path)
	var parts := PackedStringArray()
	parts.append("{\"type\":\"FeatureCollection\",\"features\":[")
	for k in count:
		var i := first + k
		var e := -746000.0 + float(i % 500) * 12.0
		var n := -1043000.0 + floorf(float(i) / 500.0) * 12.0
		parts.append(
			("%s{\"type\":\"Feature\",\"id\":\"b%d\",\"properties\":{\"building\":\"yes\",\"height\":9.5},\"geometry\":{\"type\":\"Polygon\","
			+ "\"coordinates\":[[[%.1f,%.1f],[%.1f,%.1f],[%.1f,%.1f],[%.1f,%.1f],[%.1f,%.1f]]]}}")
			% [("," if k > 0 else ""), i, e, n, e + 8.0, n, e + 8.0, n + 8.0, e, n + 8.0, e, n]
		)
	parts.append("]}")
	var file := FileAccess.open(path, FileAccess.WRITE)
	file.store_string("".join(parts))
	file.close()
	return path


## The dialog's requests go to the real backend; each reply is kept under its method, the last one winning.
func _recording_requester(method: String, params: Dictionary) -> IpcEnvelope:
	var reply := await Backend.request(method, params, ImportDialog.request_timeout_sec(method))
	_replies[method] = reply
	return reply


func _await_until(condition: Callable, timeout_sec: float) -> bool:
	var elapsed := 0.0
	while not bool(condition.call()) and elapsed < timeout_sec:
		await get_tree().create_timer(_POLL_STEP_SEC).timeout
		elapsed += _POLL_STEP_SEC
	return bool(condition.call())


func test_the_import_dialogs_cancel_stops_a_parsing_inspection_shows_stopping_and_closes() -> void:
	assert_int(Backend.state()).is_equal(Backend.State.READY)
	var created := await Backend.request("project.new", {"crs": _CRS})
	assert_str(created.type).is_equal("res")
	Session.set_project_info(created.result)
	var big := _large_buildings(_BUILDINGS)
	var stops: Array[float] = []
	for attempt in _CANCELS:
		_replies.clear()
		var dialog := ImportDialog.new()
		add_child(dialog)
		dialog.requester = _recording_requester
		dialog.popup_centered()
		dialog.prepare([])
		await _await_until(func() -> bool: return _replies.has("import.formats"), 10.0)
		dialog.set_files(PackedStringArray([big]))
		dialog.go_next()
		assert_bool(await _await_until(func() -> bool: return not dialog.job_id().is_empty(), 5.0)).is_true()
		# the backend parses the file, then holds the inspection until its Cancel (the test seam)
		assert_bool(dialog.is_busy()).append_failure_message("the inspection ended before the Cancel").is_true()
		dialog.get_cancel_button().pressed.emit()
		await get_tree().process_frame
		await get_tree().process_frame
		assert_bool(dialog.visible).is_true()
		assert_bool(dialog.is_stopping()).is_true()
		assert_str(dialog.busy_line()).contains(tr("Stopping…"))
		var started := Time.get_ticks_msec()
		assert_bool(await _await_until(func() -> bool: return not dialog.visible, _STOP_TIMEOUT_SEC)).is_true()
		stops.append(float(Time.get_ticks_msec() - started))
		assert_str(String((_replies["import.inspect"] as IpcEnvelope).error.get("code", ""))).is_equal(Backend.CANCELLED_CODE)
		assert_bool((_replies["job.cancel"] as IpcEnvelope).result.get("cancelled", false)).is_true()
		assert_bool(dialog.is_busy()).is_false()
		dialog.prepare([])
		assert_int(dialog.step()).is_equal(ImportDialog.STEP_SOURCE)
		assert_int(Backend.state()).is_equal(Backend.State.READY)
		dialog.free()
	print("T-163 B: the inspections stopped %s ms after their Cancel" % str(stops))
	TimingBudget.assert_within_budget(self, stops, _STOP_LIMIT_MS, "a cancelled inspection's dialog closed", false)


func test_the_open_shows_its_progress_and_its_cancel_leaves_the_project() -> void:
	assert_int(Backend.state()).is_equal(Backend.State.READY)
	var created := await Backend.request("project.new", {"crs": _CRS})
	assert_str(created.type).is_equal("res")
	for index in _OPEN_SOURCES:
		var big := _large_buildings(_OPEN_SOURCE_BUILDINGS, index * _OPEN_SOURCE_BUILDINGS)
		var imported := await Backend.request(
			"import.run", {"kind": "buildings", "path": big, "settings": {"horizontal_crs": _CRS}}, _LONG_TIMEOUT_SEC
		)
		assert_str(imported.type).append_failure_message(str(imported.error)).is_equal("res")
	var saved_path := ProjectSettings.globalize_path("user://t163b_open_%d.coypub" % Time.get_ticks_usec())
	_paths.append(saved_path)
	var saved := await Backend.request("project.save", {"path": saved_path}, _LONG_TIMEOUT_SEC)
	assert_str(saved.type).is_equal("res")
	var previous := await Backend.request("project.new", {"crs": _CRS})  # the project a cancelled open must leave
	assert_str(previous.type).is_equal("res")
	Session.set_project_info(previous.result)
	# What a Cancel needs to reach the backend: the test's poll step, and the longest of three round trips.
	var round_trip_ms := 0
	for _attempt in 3:
		var sent_at := Time.get_ticks_msec()
		assert_str((await Backend.request("project.get", {})).type).is_equal("res")
		round_trip_ms = maxi(round_trip_ms, Time.get_ticks_msec() - sent_at)
	var cancel_ms := roundi(_POLL_STEP_SEC * 1000.0) + round_trip_ms

	var host := Node.new()
	add_child(host)
	auto_free(host)
	var files := ProjectFiles.new()
	files.setup(host)
	var reloads := [0]
	files.set_reload_override(func() -> void: reloads[0] += 1)
	files.progress_delay_sec = 0.0
	var progress: Array[Dictionary] = []
	var sources_at := [-1]  # when the first job.progress of the sources phase came
	var on_progress := func(_job_id: String, event: Dictionary) -> void:
		progress.append(event)
		if sources_at[0] < 0 and String(event.get("phase", "")) == "sources":
			sources_at[0] = Time.get_ticks_msec()
	Backend.job_progress.connect(on_progress)

	# An open that runs to its end shows its progress line, from the backend's job.progress.
	files.open_file(saved_path)
	assert_bool(await _await_until(func() -> bool: return files.opening_window() != null, 5.0)).is_true()
	var window := files.opening_window()
	assert_bool(await _await_until(func() -> bool: return files.opening_cancel_button().visible, 5.0)).is_true()
	assert_bool(window.dialog_text.contains("\n")).append_failure_message("no progress line").is_true()
	assert_bool(await _await_until(func() -> bool: return files.opening_window() == null, _LONG_TIMEOUT_SEC)).is_true()
	var window_ms: int = Time.get_ticks_msec() - int(sources_at[0])
	assert_int(reloads[0]).is_equal(1)
	assert_bool(progress.is_empty()).append_failure_message("the open sent no job.progress").is_false()
	assert_int(sources_at[0]).append_failure_message("the open sent no progress of its sources phase").is_not_negative()
	# The window a Cancel has: from the first progress of the sources phase to the end of the open.
	print("T-163 B: the open read %d sources in %d ms; a Cancel reaches the backend in %d ms" % [_OPEN_SOURCES, window_ms, cancel_ms])
	assert_int(window_ms).append_failure_message(
		"the open's sources phase took %d ms, under %d times the %d ms a Cancel needs: give the saved project more buildings"
		% [window_ms, _WINDOW_FACTOR, cancel_ms]
	).is_greater_equal(_WINDOW_FACTOR * cancel_ms)

	# The same open, cancelled: the backend keeps the project it held, and nothing is reloaded.
	var back := await Backend.request("project.new", {"crs": _CRS})
	assert_str(back.type).is_equal("res")
	Session.set_project_info(back.result)
	# a fresh File group: the one that reloaded stays disabled, as the scene it belongs to is being replaced
	files = ProjectFiles.new()
	files.setup(host)
	files.set_reload_override(func() -> void: reloads[0] += 1)
	files.progress_delay_sec = 0.0
	var replies := {}
	files.set_request_override(func(method: String, params: Dictionary, timeout_sec: float) -> IpcEnvelope:
		var reply := await Backend.request(method, params, timeout_sec)
		replies[method] = reply
		return reply)
	progress.clear()
	files.open_file(saved_path)
	assert_bool(await _await_until(func() -> bool: return files.opening_window() != null and files.opening_cancel_button().visible, 5.0)).is_true()
	# The Cancel comes as soon as the open reads its sources (the backend's "sources" phase), which it stops between two of them.
	sources_at[0] = -1
	assert_bool(await _await_until(func() -> bool: return sources_at[0] >= 0 or files.opening_window() == null, _LONG_TIMEOUT_SEC)).is_true()
	var opening := files.opening_window()
	assert_object(opening).append_failure_message("the open finished before its Cancel").is_not_null()
	if opening == null:
		Backend.job_progress.disconnect(on_progress)
		return
	files.cancel_open()
	print("T-163 B: the Cancel was sent %d ms into the sources phase" % (Time.get_ticks_msec() - int(sources_at[0])))
	assert_str(opening.dialog_text).ends_with("\n" + tr("Stopping…"))
	var started := Time.get_ticks_msec()
	assert_bool(await _await_until(func() -> bool: return files.opening_window() == null, _STOP_TIMEOUT_SEC)).is_true()
	var stopped_ms := Time.get_ticks_msec() - started
	print("T-163 B: the open stopped %d ms after its Cancel" % stopped_ms)
	# One sample: a guard against an open that waits for what it no longer needs, so it is unscaled. That the Cancel was in time is
	# proved below, by the open's own answer; it takes about 0.1 s.
	assert_float(float(stopped_ms)).is_less(_STOP_LIMIT_MS)
	Backend.job_progress.disconnect(on_progress)
	var late := "the open finished before its Cancel reached the backend"
	assert_str(String((replies["project.open"] as IpcEnvelope).error.get("code", ""))).append_failure_message(late).is_equal(Backend.CANCELLED_CODE)
	assert_bool((replies["job.cancel"] as IpcEnvelope).result.get("cancelled", false)).append_failure_message(late).is_true()
	assert_int(reloads[0]).is_equal(1)
	assert_bool(files.failure_dialog().visible).is_false()
	var held := await Backend.request("project.get", {})
	assert_str(String(held.result.get("project_id", ""))).is_equal(String(back.result.get("project_id", "")))
	assert_int(Backend.state()).is_equal(Backend.State.READY)
