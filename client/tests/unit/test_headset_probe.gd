extends GdUnitTestSuite
## The test process and the reading of the system (T-324, acceptance 2). **The computer's own OpenXR runtime is never started here:** every
## process gets its runtime from `XR_RUNTIME_JSON`, which names a manifest this suite wrote, or is a stand-in that is no VR program at all.

const DIR := "user://headset_suite"
const LIMIT_S := 60.0

var _probe: XrHeadsetProbe
var _answers: Array[Dictionary] = []
var _variable := ""
var _had_variable := false


func before() -> void:
	DirAccess.make_dir_recursive_absolute(ProjectSettings.globalize_path(DIR))
	_had_variable = OS.has_environment("XR_RUNTIME_JSON")
	_variable = OS.get_environment("XR_RUNTIME_JSON")


func before_test() -> void:
	OS.set_environment("XR_RUNTIME_JSON", _path("nothing.json"))
	_answers = []
	_probe = XrHeadsetProbe.new()
	add_child(_probe)
	_probe.finished.connect(func(answer: Dictionary) -> void: _answers.append(answer))


func after_test() -> void:
	if is_instance_valid(_probe):
		_probe.free()


func after() -> void:
	if _had_variable:
		OS.set_environment("XR_RUNTIME_JSON", _variable)
	else:
		OS.unset_environment("XR_RUNTIME_JSON")


static func _path(file: String) -> String:
	return ProjectSettings.globalize_path(DIR).path_join(file)


static func _write(file: String, text: String) -> String:
	var opened := FileAccess.open(_path(file), FileAccess.WRITE)
	opened.store_string(text)
	opened.close()
	return _path(file)


static func _manifest(library: String, name_: String = "Example runtime") -> String:
	return JSON.stringify({"file_format_version": "1.0.0", "runtime": {"library_path": library, "name": name_}})


## A process that only waits, on this system.
static func _sleeper(_answer: String, _log: String, _until: float) -> PackedStringArray:
	if OS.get_name() == "Windows":
		return PackedStringArray(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", "Start-Sleep -Seconds 60"])
	return PackedStringArray(["/bin/sleep", "60"])


## Whether the child process has ended and left nothing behind. On Linux the engine prints an error when it is asked about a child it has
## ended itself, and `/proc` still lists a child that ended and was never collected, so the folder there tells both.
static func _is_gone(pid: int) -> bool:
	return not (OS.is_process_running(pid) if OS.get_name() == "Windows" else DirAccess.dir_exists_absolute("/proc/%d" % pid))


func _wait_for_answer() -> Dictionary:
	var until := Time.get_ticks_msec() + int(LIMIT_S * 1000.0)
	while _answers.is_empty() and Time.get_ticks_msec() < until:
		await get_tree().process_frame
	assert_int(_answers.size()).is_equal(1)
	return _answers[0] if not _answers.is_empty() else {}


## The real process of the app, without a window, against each broken runtime. It answers in words and ends.
func test_the_real_process_against_no_runtime_and_broken_manifests() -> void:
	for case: Array in [["nothing.json", ""], ["nowhere.json", _manifest("./nowhere/library.dll")], ["broken.json", "{ this is no JSON"]]:
		if not String(case[1]).is_empty():
			_write(case[0], case[1])
		OS.set_environment("XR_RUNTIME_JSON", _path(case[0]))
		_answers = []
		_probe.limit_s = 50.0  # a busy test machine starts the engine slowly
		_probe.start()
		var pid := _probe.pid()
		assert_int(pid).is_greater(0)
		var answer: Dictionary = await _wait_for_answer()
		assert_str(answer.get("outcome", "")).override_failure_message("%s: %s" % [case[0], answer]).is_equal(XrHeadsetProbe.NO_RUNTIME)
		assert_bool(_is_gone(pid)).is_true()
		assert_bool(_probe.is_running()).is_false()
		assert_bool(FileAccess.file_exists(ProjectSettings.globalize_path(XrHeadsetFacts.DIR).path_join(XrHeadsetProbe.LAST_LOG))).is_true()


## A runtime that never answers: the test ends at its limit, and the process with it.
func test_a_runtime_that_never_answers_ends_at_the_limit() -> void:
	assert_float(XrHeadsetProbe.LIMIT_S + XrHeadsetProbe.CLOSE_S).is_less(XrHeadsetProbe.HARD_END_S)
	_probe.command = _sleeper
	_probe.limit_s = 1.0
	_probe.start()
	var pid := _probe.pid()
	assert_bool(OS.is_process_running(pid)).is_true()
	var answer: Dictionary = await _wait_for_answer()
	assert_str(answer["outcome"]).is_equal(XrHeadsetProbe.TIMEOUT)
	assert_bool(_is_gone(pid)).is_true()


## The app closing, or its window, ends the process at once, without an answer.
func test_no_process_outlives_the_node() -> void:
	_probe.command = _sleeper
	_probe.start()
	var pid := _probe.pid()
	_probe.stop()
	assert_bool(_is_gone(pid)).is_true()
	_probe.start()
	pid = _probe.pid()
	assert_bool(OS.is_process_running(pid)).is_true()
	_probe.free()
	assert_bool(_is_gone(pid)).is_true()
	assert_array(_answers).is_empty()


## A process that wrote its last word and then hangs in closing is ended, and its word counts.
func test_a_prepared_good_answer_is_read_and_the_process_ended() -> void:
	var good := {"last": true, "initialised": true, "runtime": "Example runtime", "version": "1.2.3", "system": "Example headset", "eye": [2064, 2208],
		"rates_hz": [90.0], "rate_hz": 90.0, "began": true, "worn": true, "hands": {}}
	_probe.command = func(answer_path: String, log_path: String, until: float) -> PackedStringArray:
		var file := FileAccess.open(answer_path, FileAccess.WRITE)
		file.store_string(JSON.stringify(good))
		file.close()
		return _sleeper(answer_path, log_path, until)
	_probe.start()
	var pid := _probe.pid()
	var answer: Dictionary = await _wait_for_answer()
	assert_str(answer["outcome"]).is_equal(XrHeadsetProbe.ANSWERED)
	assert_str(answer["system"]).is_equal("Example headset")
	assert_float(float(answer["seconds"])).is_less(_probe.limit_s)
	assert_bool(_is_gone(pid)).is_true()


## The last word waits beside the file, as when Windows refused to replace it while the app read it: it still counts, and nothing is left behind.
func test_a_last_word_beside_the_file_counts() -> void:
	var paths: Array[String] = []
	_probe.command = func(answer_path: String, _log_path: String, _until: float) -> PackedStringArray:
		paths.append(answer_path)
		for word: Array in [[answer_path, false], [answer_path + ".part", true]]:
			var file := FileAccess.open(word[0], FileAccess.WRITE)
			file.store_string(JSON.stringify({"last": word[1], "initialised": true, "began": true, "worn": true}))
			file.close()
		return PackedStringArray(["cmd.exe", "/c", "exit"] if OS.get_name() == "Windows" else ["/bin/sh", "-c", "exit"])
	_probe.start()
	assert_str((await _wait_for_answer())["outcome"]).is_equal(XrHeadsetProbe.ANSWERED)
	assert_bool(FileAccess.file_exists(paths[0]) or FileAccess.file_exists(paths[0] + ".part")).is_false()


## The countdown never promises more than the time that is left before the hard end.
func test_the_time_left_to_the_wearer() -> void:
	for case: Array in [[0.0, 50.0, 20.0], [5.0, 50.0, 15.0], [0.0, 13.0, 13.0], [25.0, 30.0, 0.0], [3.0, -1.0, 0.0]]:
		assert_float(XrHeadsetTestScene.left_s(case[0], case[1])).is_equal_approx(case[2], 0.001)


## Nothing is told before the test starts; a process that ends without a word is a failure.
func test_a_process_that_ends_without_a_word_is_a_failure() -> void:
	for i in 3:
		await get_tree().process_frame
	assert_array(_answers).is_empty()
	_probe.command = func(_a: String, _b: String, _c: float) -> PackedStringArray:
		return PackedStringArray(["cmd.exe", "/c", "exit"] if OS.get_name() == "Windows" else ["/bin/sh", "-c", "exit"])
	_probe.start()
	var pid := _probe.pid()
	assert_str((await _wait_for_answer())["outcome"]).is_equal(XrHeadsetProbe.FAILED)
	assert_bool(_is_gone(pid)).is_true()


## The engine's own sentences in the log, each with what it means and OpenXR's name of the error.
func test_the_log_tells_the_fault() -> void:
	for case: Array in [
		["ERROR: OpenXR: Failed to get system for our form factor [XR_ERROR_FORM_FACTOR_UNAVAILABLE]", XrHeadsetProbe.NO_HEADSET, "XR_ERROR_FORM_FACTOR_UNAVAILABLE"],
		["ERROR: Failed to create XR instance [XR_ERROR_RUNTIME_UNAVAILABLE].", XrHeadsetProbe.NO_INSTANCE, "XR_ERROR_RUNTIME_UNAVAILABLE"],
		["ERROR: OpenXR: Failed to get Vulkan graphics requirements [XR_ERROR_SYSTEM_INVALID]", XrHeadsetProbe.GRAPHICS, "XR_ERROR_SYSTEM_INVALID"],
		["OpenXR: Failed to create session [XR_ERROR_LIMIT_REACHED]", XrHeadsetProbe.NO_SESSION, "XR_ERROR_LIMIT_REACHED"],
		["ERROR: OpenXR: Failed to enumerate number of extension properties\n at: [here]", XrHeadsetProbe.NO_RUNTIME, ""],
		["nothing of use", XrHeadsetProbe.TIMEOUT, ""],
	]:
		var answer := XrHeadsetProbe.classify({}, case[0], XrHeadsetProbe.TIMEOUT)
		assert_str(answer["outcome"]).is_equal(case[1])
		assert_str(answer["detail"]).is_equal(case[2])
	assert_str(XrHeadsetProbe.classify({"last": true, "initialised": true, "began": true, "worn": false}, "", XrHeadsetProbe.TIMEOUT)["outcome"]).is_equal(XrHeadsetProbe.ASLEEP)


## A process that has begun and then dies, or hangs until the limit, has failed: its last word is missing.
func test_a_process_without_a_last_word_has_failed() -> void:
	for otherwise: String in [XrHeadsetProbe.FAILED, XrHeadsetProbe.TIMEOUT]:
		for worn: bool in [false, true]:
			assert_str(XrHeadsetProbe.classify({"last": false, "initialised": true, "began": true, "worn": worn}, "", otherwise)["outcome"]).is_equal(XrHeadsetProbe.FAILED)


## The wearer has 20 s from the runtime's answer, and the controllers 8 s from then on; only both controllers end the test sooner.
func test_when_the_test_has_seen_enough() -> void:
	for case: Array in [[1.0, 0.0, false, true, false], [19.9, 0.0, false, false, false], [20.0, 0.0, false, false, true], [20.0, 1.0, true, false, false],
			[27.0, 8.0, true, false, true], [12.0, 11.0, true, false, false], [4.0, 2.9, true, true, false], [4.0, 3.0, true, true, true]]:
		assert_bool(XrHeadsetTestScene.is_over(case[0], case[1], case[2], case[3])).override_failure_message(str(case)).is_equal(case[4])
	# After a start of the runtime that takes half a minute the wearer still has the 20 s, and the controllers some.
	assert_float(XrHeadsetProbe.LIMIT_S - XrHeadsetTestScene.SPARE_S - 30.0).is_greater_equal(XrHeadsetTestScene.WEAR_S)


## The arguments of the real process: VR mode, the test's scene, the app's own project, and the file to answer in.
func test_the_arguments_of_the_process() -> void:
	var args := XrHeadsetProbe.default_command("/tmp/answer.json", "/tmp/test.log", 1000.0)
	assert_str(args[0]).is_equal(OS.get_executable_path())
	assert_str(args[args.find("--language") + 1]).is_equal(TranslationServer.get_locale())
	for part: String in ["--xr-mode", "on", "--log-file", "/tmp/test.log", XrHeadsetProbe.SCENE, "/tmp/answer.json"]:
		assert_bool(part in args).is_true()
	assert_int(args.find(XrHeadsetProbe.SCENE)).is_less(args.find("--"))
	assert_bool(ResourceLoader.exists(XrHeadsetProbe.SCENE)).is_true()


## What the test's scene reads of an interface, from the scripted headset.
func test_the_facts_of_an_interface() -> void:
	assert_bool(XrHeadsetTestScene.facts_of(null)["initialised"]).is_false()
	var mock := MockXRInterface.register(true)
	mock.set_hand(&"left", Transform3D.IDENTITY, Transform3D.IDENTITY)
	var facts := XrHeadsetTestScene.facts_of(mock)
	assert_bool(facts["initialised"] and facts["began"] and facts["worn"]).is_true()
	assert_array(facts["eye"]).is_equal([2064, 2208])
	assert_array(facts["rates_hz"]).contains([90.0])
	assert_bool(facts["hands"]["left"]["seen"]).is_true()
	assert_bool(facts["hands"]["right"]["seen"]).is_false()
	mock.set_focused(false)
	assert_bool(XrHeadsetTestScene.facts_of(mock)["worn"]).is_false()
	MockXRInterface.unregister()


## A manifest's name and its library, and each way it can be broken.
func test_the_manifests() -> void:
	_write("library.dll", "x")
	var good := XrHeadsetFacts.manifest(_write("good.json", _manifest(".\\library.dll")))
	assert_str(good["state"]).is_equal(XrHeadsetFacts.OK_STATE)
	assert_str(good["name"]).is_equal("Example runtime")
	assert_str(XrHeadsetFacts.manifest(_write("lost.json", _manifest("bin\\lost.dll")))["state"]).is_equal(XrHeadsetFacts.NO_LIBRARY)
	assert_str(XrHeadsetFacts.manifest(_write("text.json", "hello"))["state"]).is_equal(XrHeadsetFacts.BROKEN)
	assert_str(XrHeadsetFacts.manifest(_write("list.json", "[1]"))["state"]).is_equal(XrHeadsetFacts.BROKEN)
	assert_str(XrHeadsetFacts.manifest(_path("gone.json"))["state"]).is_equal(XrHeadsetFacts.MISSING)
	assert_str(XrHeadsetFacts.manifest("/programs/oculus-runtime/gone.json")["name"]).is_equal("Meta Horizon Link")


## What the system gave becomes facts, and what it did not give stays not known.
func test_the_facts_from_what_the_system_gave() -> void:
	var memory := {"physical": 32 << 30, "free": 8 << 30}
	var raw := {"active": _path("nothing.json"), "available": [_path("nothing.json"), _path("other.json")], "programs": "vrserver", "power": "Offline",
		"network": ["Wireless80211"], "categories": [0], "public_allowed": ["steam.exe"], "gpus": ["Example GPU, 8188, 6000", "Another, 4096, 100"], "usb": 1}
	var facts := XrHeadsetFacts.facts_of(raw, "Windows", "", "Example GPU", memory)
	assert_int((facts["runtimes"] as Array).size()).is_equal(2)
	assert_array(facts["programs"]).is_equal(["vrserver"])
	assert_str(facts["network"]).is_equal("wireless")
	assert_str(facts["network_public"]).is_equal("yes")
	assert_str(facts["power"]).is_equal("battery")
	assert_array(facts["public_allowed"]).is_equal(["steam.exe"])
	assert_int(facts["gpu_free_mb"]).is_equal(6000)
	assert_int(facts["memory_free_mb"]).is_equal(8192)
	assert_str(XrHeadsetFacts.network_of(PackedStringArray(["Wireless80211", "GigabitEthernet"]))).is_equal("wired")
	var empty := XrHeadsetFacts.facts_of({}, "Windows", "", "", {})
	assert_bool(empty["runtimes_known"] or empty["programs_known"]).is_false()
	assert_int(empty["usb"]).is_equal(-1)
	assert_str(empty["power"]).is_equal("unknown")
	var named := XrHeadsetFacts.facts_of({"active": ""}, "Windows", _path("nothing.json"), "", {})
	assert_bool(named["from_variable"]).is_true()
	assert_str(named["runtimes"][0]["state"]).is_equal(XrHeadsetFacts.MISSING)


## This computer is read without blocking a frame, and says at least which programs run; nothing is changed, and no process stays.
func test_this_computer_is_read() -> void:
	var reader := XrHeadsetFacts.new()
	add_child(reader)
	var got: Array[Dictionary] = []
	reader.done.connect(func(facts: Dictionary) -> void: got.append(facts))
	reader.read()
	var until := Time.get_ticks_msec() + int(LIMIT_S * 1000.0)
	while got.is_empty() and Time.get_ticks_msec() < until:
		await get_tree().process_frame
	assert_int(got.size()).is_equal(1)
	assert_bool(reader.is_reading()).is_false()
	assert_bool(got[0]["runtimes_known"]).is_true()
	assert_int(got[0]["memory_total_mb"]).is_greater(0)
	if OS.get_name() == "Windows":
		assert_bool(got[0]["programs_known"]).is_true()
		assert_str(got[0]["power"]).is_not_empty()
	reader.command = func(_out: String) -> PackedStringArray: return _sleeper("", "", 0.0)
	reader.read()
	var pid: int = reader._pid
	assert_bool(OS.is_process_running(pid)).is_true()
	reader.free()
	assert_bool(_is_gone(pid)).is_true()
