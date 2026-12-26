extends GdUnitTestSuite
## A quit while a worker's task is under way, or done and not yet waited for, ends the program well. The engine frees such a task after the
## scripts are gone and crashes on its callable, so whoever begins a task has to claim it when the root leaves the tree. Each case runs a
## program of its own, `quit_with_work.gd`: the fault shows only as its exit code.

const PROGRAM := "res://tests/helpers/quit_with_work.gd"
const DEADLINE_MS := 60000


@warning_ignore("unused_parameter")
func test_a_quit_claims_the_workers_tasks(whose: String, test_parameters := [
	["image_done"],
	["image_under_way"],
	["material"],
	["drawing"],
]) -> void:
	assert_int(await _exit_code(whose)).is_equal(0)


## The program's exit code; -1 when it did not end in time.
func _exit_code(whose: String) -> int:
	var pid := OS.create_process(OS.get_executable_path(),
		["--headless", "--path", ProjectSettings.globalize_path("res://"), "--script", PROGRAM, "--", whose])
	var end := Time.get_ticks_msec() + DEADLINE_MS
	while OS.is_process_running(pid):
		if Time.get_ticks_msec() > end:
			OS.kill(pid)
			return -1
		await get_tree().process_frame
	return OS.get_process_exit_code(pid)
