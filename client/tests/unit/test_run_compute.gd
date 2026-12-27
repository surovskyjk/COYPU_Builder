extends GdUnitTestSuite
## T-170 B2: Compute runs on the Animate tab ([RunCompute]). It computes the selected alignment, or the project's only one; while the
## compute runs the command reads "Stop computing" and a second press cancels that job; the progress and the outcome go to the status
## bar, and the outcome is read from the reply's codes and keys, never from its English sentences. The request and the cancel are
## replaced through the seams, so no backend runs.

signal _released

const _SHELL_SCENE := "res://addons/coypu_shell/ui/shell/ui_shell.tscn"
const _ALIGNMENT_A := "compute_test_a"
const _ALIGNMENT_B := "compute_test_b"

var _requests: Array = []
var _cancels: Array = []
var _messages: PackedStringArray = PackedStringArray()
var _reply: IpcEnvelope


func before_test() -> void:
	_requests.clear()
	_cancels.clear()
	_messages = PackedStringArray()
	_reply = null
	EventBus.status_message.connect(_on_status)


func after_test() -> void:
	EventBus.status_message.disconnect(_on_status)
	Session.selection().clear()
	Session.set_import_coypu_result({})


func _on_status(text: String) -> void:
	_messages.append(text)


func _alignments(ids: Array) -> void:
	var entries: Array = []
	for id: String in ids:
		entries.append({"alignment_id": id, "name": id})
	Session.set_import_coypu_result({"alignments": entries})


func _make_shell() -> UiShell:
	var host := Control.new()
	host.set_anchors_preset(Control.PRESET_TOP_LEFT)
	host.size = Vector2(1600.0, 900.0)
	add_child(host)
	auto_free(host)
	var shell := (load(_SHELL_SCENE) as PackedScene).instantiate() as UiShell
	host.add_child(shell)
	await get_tree().process_frame
	await get_tree().process_frame
	return shell


## The request seam: records the call and waits until the test releases it with `_reply`.
func _pending_request(alignment_id: String, job_id: String, choices: Dictionary = {}) -> IpcEnvelope:
	_requests.append([alignment_id, job_id, choices])
	await _released
	return _reply


## T-255: the `coypu.scenarios` read the compute dialog makes when it opens: one vehicle on I150.
static func _scenarios(_alignment_id: String) -> Dictionary:
	return {"alignment_id": _ALIGNMENT_A, "tiers": ["I100", "I130", "I150", "K"], "patterns": ["Os", "Sp", "Ex"], "active_pattern": "Os",
		"design_tier": "I150", "vehicles": [{"trainset_id": "t1", "name": "Train", "source": "archive", "vehicle_index": 0,
		"permitted_tiers": ["I100", "I130", "I150", "K"], "own_profile": false}], "cells": []}


func _cancel(job_id: String) -> IpcEnvelope:
	_cancels.append(job_id)
	var envelope := IpcEnvelope.new()
	envelope.type = "res"
	envelope.result = {"cancelled": true}
	return envelope


static func _result(runs: Array, extra: Dictionary = {}) -> IpcEnvelope:
	var envelope := IpcEnvelope.new()
	envelope.type = "res"
	var result := {"alignment_id": _ALIGNMENT_A, "revision": 3, "runs": runs, "cached": false, "engine_s": 4.2, "child_s": 6.84,
		"warnings": [], "warning_refs": []}
	result.merge(extra, true)
	envelope.result = result
	return envelope


static func _error(code: String, key: String, message: String) -> IpcEnvelope:
	var envelope := IpcEnvelope.new()
	envelope.type = "err"
	envelope.error = {"code": code, "message": message, "key": key, "args": {}}
	return envelope


static func _run(refs: Array = []) -> Dictionary:
	return {"run_id": "r", "name": "Train (I150)", "origin": "computed", "stale": false, "warnings": [], "warning_refs": refs}


# --- the alignment ---------------------------------------------------------------------------------------------------------

func test_the_target_is_the_selected_alignment_else_the_only_one_else_none() -> void:
	_alignments([_ALIGNMENT_A])
	assert_str(RunCompute.target_alignment()).is_equal(_ALIGNMENT_A)
	_alignments([_ALIGNMENT_A, _ALIGNMENT_B])
	assert_str(RunCompute.target_alignment()).is_empty()
	Session.selection().select(SelectionState.KIND_ALIGNMENT, _ALIGNMENT_B)
	assert_str(RunCompute.target_alignment()).is_equal(_ALIGNMENT_B)
	Session.selection().select(SelectionState.KIND_SOURCE, "a_source")
	assert_str(RunCompute.target_alignment()).is_empty()


func test_without_an_alignment_to_compute_nothing_is_sent_and_the_status_says_so() -> void:
	_alignments([_ALIGNMENT_A, _ALIGNMENT_B])
	var compute := RunCompute.new()
	compute.request_override = _pending_request
	await compute.compute()
	assert_array(_requests).is_empty()
	assert_array(Array(_messages)).is_equal(["Select an alignment to compute its runs."])


# --- the command, the progress and the cancel ------------------------------------------------------------------------------

## Acceptance (the client's Compute runs): the ribbon command opens the compute dialog (T-255), whose Compute starts the job on the
## alignment with the dialog's choice; the command reads "Stop computing" while it runs, shows the job's own progress and no other job's,
## and a second press cancels that job. The command reads "Compute runs" again after the reply.
func test_the_command_computes_shows_progress_and_a_second_press_cancels_the_job() -> void:
	_alignments([_ALIGNMENT_A])
	var shell := await _make_shell()
	var compute := shell.run_compute()
	compute.request_override = _pending_request
	compute.cancel_override = _cancel
	var dialog := compute.dialog()
	dialog.requester = _scenarios
	var ribbon := shell.ribbon()
	var button := ribbon.button(Ribbon.CMD_RUNS_COMPUTE)
	button.pressed.emit()
	await get_tree().process_frame
	assert_bool(dialog.visible).is_true()
	assert_array(_requests).is_empty()
	dialog.run_compute()
	await get_tree().process_frame
	assert_int(_requests.size()).is_equal(1)
	var job: String = _requests[0][1]
	assert_str(_requests[0][0]).is_equal(_ALIGNMENT_A)
	assert_str(str(_requests[0][2])).is_equal(str({"vehicle_ids": ["t1"], "tiers": ["I150"], "pattern": "Os", "directions": [1, -1]}))
	assert_str(compute.job_id()).is_equal(job)
	assert_bool(compute.is_busy()).is_true()
	assert_str(button.text).is_equal("Stop computing")
	Backend.job_progress.emit("another-job", {"phase": "computing", "done": 0, "total": 1})
	Backend.job_progress.emit(job, {"phase": "computing", "done": 0, "total": 1})
	assert_str(_messages[_messages.size() - 1]).is_equal(RunCompute.progress_text({"phase": "computing", "done": 0, "total": 1}))
	assert_int(_messages.size()).is_equal(2)
	button.pressed.emit()
	await get_tree().process_frame
	assert_array(_cancels).is_equal([job])
	assert_str(_messages[_messages.size() - 1]).is_equal("Stopping the compute…")
	Backend.job_progress.emit(job, {"phase": "computing", "done": 1, "total": 1})
	assert_str(_messages[_messages.size() - 1]).is_equal("Stopping the compute…")
	_reply = _error(Backend.CANCELLED_CODE, "job.cancelled", "'kinematics.compute' was cancelled")
	_released.emit()
	await get_tree().process_frame
	assert_bool(compute.is_busy()).is_false()
	assert_str(button.text).is_equal("Compute runs")
	assert_str(_messages[_messages.size() - 1]).is_equal("The compute was stopped; the runs are as they were.")
	button.pressed.emit()
	await get_tree().process_frame
	dialog.run_compute()
	await get_tree().process_frame
	assert_int(_requests.size()).is_equal(2)
	assert_str(_requests[1][1]).is_not_equal(job)
	_reply = _result([_run()])
	_released.emit()
	await get_tree().process_frame
	assert_array(_cancels).is_equal([job])


func test_the_progress_lines_follow_the_phases() -> void:
	var reading := RunCompute.progress_text({"phase": "reading", "done": 0})
	var running := RunCompute.progress_text({"phase": "computing", "done": 0, "total": 1})
	var publishing := RunCompute.progress_text({"phase": "computing", "done": 1, "total": 1})
	assert_str(reading).is_equal("Computing runs: reading the inputs…")
	assert_str(running).is_equal("Computing runs: the engines are running…")
	assert_str(publishing).is_equal("Computing runs: publishing the results…")
	assert_str(RunCompute.progress_text({})).is_equal(reading)


# --- the outcome, by code and key ------------------------------------------------------------------------------------------

func test_the_outcome_counts_the_runs_and_names_the_child_seconds() -> void:
	assert_str(RunCompute.outcome_text(_result([_run(), _run(), _run(), _run()]))).is_equal("4 runs computed in 6.8 s.")
	assert_str(RunCompute.outcome_text(_result([_run()]))).is_equal("1 run computed in 6.8 s.")
	assert_str(RunCompute.outcome_text(_result([_run(), _run()], {"cached": true}))).is_equal(
		"2 runs computed, from the results kept in this session.")
	assert_str(RunCompute.outcome_text(_result([]))).is_equal(
		"The engines made no run: no chosen vehicle is permitted on the chosen tiers.")
	# T-255: each pair of a vehicle and a tier that is not permitted is counted, by its key
	var refused := {"key": "kinematics.not_certified", "message": "x", "args": {"vehicle": "B", "tier": "I150"}}
	assert_str(RunCompute.outcome_text(_result([_run()], {"warning_refs": [refused, refused]}))).is_equal(
		"1 run computed in 6.8 s. 2 vehicle and tier pairs are not permitted, so they made no run.")


## The warnings are recognised by their keys: the same reply with other English sentences gives the same line, and a sentence that names a
## key's text with another key adds nothing.
func test_the_outcome_reads_the_warning_keys_not_their_sentences() -> void:
	var comparable := {"key": "run.not_coypu_comparable", "message": "x", "args": {}}
	var unconverged := {"key": "speeds.unconverged", "message": "y", "args": {"tier": "K", "iterations": 30}}
	var unusable := {"key": "kinematics.vehicle_unusable", "message": "z", "args": {}}
	var reply := _result([_run([comparable]), _run()], {"warning_refs": [unconverged, unusable, unusable]})
	assert_str(RunCompute.outcome_text(reply)).is_equal(
		"2 runs computed in 6.8 s. 2 vehicles were left out. A speed tier did not converge, so its speeds are provisional. "
		+ "Runs of Builder catalogue vehicles are not COYPU-comparable.")
	# T-170 B2c: an imported alignment computed from Builder's own text because its file is not kept.
	var fallback := {"key": "kinematics.source_text_fallback", "message": "w", "args": {"reason": "saved_before"}}
	assert_str(RunCompute.outcome_text(_result([_run()], {"warning_refs": [fallback]}))).is_equal(
		"1 run computed in 6.8 s. The engines read Builder's own geometry, not the imported file, so the runs may not match COYPU's bit for bit.")
	var disguised := {"key": "kinematics.warning", "message": "Runs of Builder catalogue vehicles are not COYPU-comparable.", "args": {}}
	assert_str(RunCompute.outcome_text(_result([_run([disguised])]))).is_equal("1 run computed in 6.8 s.")


func test_a_refusal_is_read_by_its_code_and_key() -> void:
	assert_str(RunCompute.outcome_text(_error("E_EMPTY", "kinematics.no_vehicles", "anything"))).is_equal(
		"No vehicle of the project can be run by the engines. Add one with Add vehicle…, or open a COYPU run to bring its vehicles.")
	assert_str(RunCompute.outcome_text(_error("E_EMPTY", "other.key", "the backend's sentence"))).is_equal(
		"Compute runs failed: the backend's sentence")
	assert_str(RunCompute.outcome_text(_error("E_CANCELLED", "", "no key at all"))).is_equal(
		"The compute was stopped; the runs are as they were.")
