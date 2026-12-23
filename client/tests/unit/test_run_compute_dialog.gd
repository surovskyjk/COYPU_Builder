extends GdUnitTestSuite
## T-255, contract 6: the compute dialog ([RunComputeDialog]). It lists the vehicles with their source, the tiers (`TTP` only when the read
## offers it), the pattern and the directions; its count line is vehicles × tiers × directions less the known not-permitted pairs and
## follows the choice with no backend call; "The archive's scenarios" fills the choice from the matrix's cells, naming the vehicles by
## their archive index; Compute runs [RunCompute] with the choice, shows the job's progress with a Cancel, and closes once the runs are
## made. The `coypu.scenarios` read and the compute are replaced through the seams, so no backend runs.

signal _released

const _ALIGNMENT := "dialog_test_line"

var _reads := 0
var _requests: Array = []
var _cancels: Array = []
var _reply: IpcEnvelope


func before_test() -> void:
	_reads = 0
	_requests.clear()
	_cancels.clear()
	_reply = null


func after_test() -> void:
	Session.set_import_coypu_result({})


## Three archive vehicles and a catalogue one. "Shunter" (index 1) is not permitted on I150; the catalogue vehicle runs on I130 only.
static func _scenarios(published: bool = false, cells: Array = []) -> Dictionary:
	var tiers: Array = ["I100", "I130", "I150", "K"]
	if published:
		tiers.push_front("TTP")
	return {
		"alignment_id": _ALIGNMENT, "tiers": tiers, "patterns": ["Os", "Sp", "Ex"], "active_pattern": "Sp", "design_tier": "I150",
		"vehicles": [
			{"trainset_id": "t0", "name": "Railcar", "source": "archive", "vehicle_index": 0, "permitted_tiers": tiers, "own_profile": false},
			{"trainset_id": "t1", "name": "Shunter", "source": "archive", "vehicle_index": 1, "permitted_tiers": ["I100", "I130"],
				"own_profile": false},
			{"trainset_id": "t2", "name": "Unit", "source": "archive", "vehicle_index": 2, "permitted_tiers": tiers, "own_profile": true},
			{"trainset_id": "c0", "name": "Catalogue train", "source": "catalogue", "vehicle_index": null, "permitted_tiers": ["I130"],
				"own_profile": false},
		],
		"cells": cells,
	}


## A four-cell matrix of vehicles 0 and 2, tier I130, pattern Ex, both directions.
static func _cells() -> Array:
	var cells: Array = []
	for index: int in [2, 0]:
		for direction: int in [1, -1]:
			cells.append({"vehicle_index": index, "vehicle_name": "v%d" % index, "pattern": "Ex", "tier": "I130", "direction": direction,
				"status": "ok", "raw_total_run_s": 900.0, "raw_origin_dest_s": 840.0, "trainset_id": "t%d" % index, "run_id": null})
	return cells


func _make_dialog(scenarios: Dictionary) -> RunComputeDialog:
	Session.set_import_coypu_result({"alignments": [{"alignment_id": _ALIGNMENT, "name": "Test line"}]})
	var dialog := RunComputeDialog.new()
	add_child(dialog)
	auto_free(dialog)
	var compute := RunCompute.new()
	compute.request_override = _pending_request
	compute.cancel_override = _cancel
	dialog.setup(compute)
	dialog.catalogue_reader = func() -> Array: return []
	dialog.requester = func(alignment_id: String) -> Dictionary:
		_reads += 1
		var read := scenarios.duplicate(true)
		read["alignment_id"] = alignment_id
		return read
	return dialog


func _pending_request(alignment_id: String, job_id: String, choices: Dictionary) -> IpcEnvelope:
	_requests.append([alignment_id, job_id, choices])
	await _released
	return _reply


func _cancel(job_id: String) -> IpcEnvelope:
	_cancels.append(job_id)
	var envelope := IpcEnvelope.new()
	envelope.type = "res"
	envelope.result = {"cancelled": true}
	return envelope


static func _texts(boxes: Array[CheckBox]) -> PackedStringArray:
	var texts := PackedStringArray()
	for box in boxes:
		texts.append(box.text)
	return texts


static func _pressed(boxes: Array[CheckBox]) -> PackedStringArray:
	var texts := PackedStringArray()
	for box in boxes:
		if box.button_pressed:
			texts.append(box.text)
	return texts


# --- the count ---------------------------------------------------------------------------------------------------------------

func test_the_count_is_vehicles_by_tiers_by_directions_less_the_not_permitted_pairs() -> void:
	var vehicles: Array = _scenarios()["vehicles"]
	assert_int(RunComputeDialog.run_count(vehicles, ["t0", "t2"], ["I130", "I150"], [1, -1])).is_equal(8)
	# Shunter is not permitted on I150, the catalogue train on I150 and K
	assert_int(RunComputeDialog.run_count(vehicles, ["t0", "t1", "c0"], ["I150", "K"], [1, -1])).is_equal(4)
	assert_int(RunComputeDialog.run_count(vehicles, ["t1"], ["I150"], [1])).is_equal(0)
	assert_int(RunComputeDialog.run_count(vehicles, [], ["I150"], [1])).is_equal(0)
	assert_str(RunComputeDialog.count_text(vehicles, ["t0", "t2"], ["I130", "I150"], [1, -1])).is_equal(
		"This makes 8 runs: 2 vehicles × 2 tiers × 2 directions.")
	assert_str(RunComputeDialog.count_text(vehicles, ["t0", "t1", "c0"], ["I150", "K"], [1, -1])).is_equal(
		"This makes 4 runs: 3 vehicles × 2 tiers × 2 directions, less 8 runs of vehicles on tiers they are not permitted on.")
	assert_str(RunComputeDialog.count_text(vehicles, ["t1"], ["I150"], [1])).is_equal(
		"This makes 0 runs: 1 vehicle × 1 tier × 1 direction, less 1 run of a vehicle on a tier it is not permitted on.")


# --- the choices ----------------------------------------------------------------------------------------------------------

func test_the_dialog_lists_the_vehicles_with_their_source_and_the_tiers_pattern_and_directions() -> void:
	var dialog := _make_dialog(_scenarios())
	await dialog.open_for(_ALIGNMENT)
	assert_bool(dialog.visible).is_true()
	assert_str(dialog.alignment_text()).is_equal("Test line")
	assert_array(Array(_texts(dialog.vehicle_boxes()))).is_equal([
		"Railcar · from the archive", "Shunter · from the archive", "Unit · from the archive", "Catalogue train · Builder catalogue"])
	assert_array(Array(_pressed(dialog.vehicle_boxes()))).has_size(4)
	var list_height := (dialog.vehicle_boxes()[0].get_parent().get_parent() as Control).custom_minimum_size.y
	assert_float(list_height).append_failure_message("the list is as tall as its four vehicles").is_between(
		4.0 * dialog.vehicle_boxes()[0].get_combined_minimum_size().y, RunComputeDialog.VEHICLES_HEIGHT_PX)
	assert_str(dialog.vehicle_boxes()[1].tooltip_text).is_equal("Permitted on I100, I130")
	assert_str(dialog.vehicle_boxes()[2].tooltip_text).is_equal("Runs its own speed profile on every tier.")
	assert_array(Array(_texts(dialog.tier_boxes()))).is_equal(["I100", "I130", "I150", "K"])
	assert_array(Array(_pressed(dialog.tier_boxes()))).is_equal(["I150"])
	var pattern := dialog.pattern_button()
	assert_str(pattern.get_item_text(pattern.selected)).is_equal("Sp")
	assert_array(Array(_pressed(dialog.direction_boxes()))).is_equal(["Forward", "Reverse"])
	assert_bool(dialog.preset_button().visible).append_failure_message("no matrix, no preset").is_false()
	var preset_row := dialog.preset_button().get_parent()
	var preset_label := preset_row.get_child(dialog.preset_button().get_index() - 1) as Label
	assert_bool(preset_label.visible).append_failure_message("no matrix, no Preset label").is_false()
	# 4 vehicles × I150 × 2 directions, less Shunter's and the catalogue train's I150 in both directions
	assert_str(dialog.count_line()).is_equal(
		"This makes 4 runs: 4 vehicles × 1 tier × 2 directions, less 4 runs of vehicles on tiers they are not permitted on.")
	assert_bool(dialog.get_ok_button().disabled).is_false()


func test_ttp_is_offered_only_when_the_read_lists_it() -> void:
	var dialog := _make_dialog(_scenarios(true))
	await dialog.open_for(_ALIGNMENT)
	assert_array(Array(_texts(dialog.tier_boxes()))).is_equal(["TTP", "I100", "I130", "I150", "K"])
	assert_str(dialog.tier_boxes()[0].tooltip_text).is_equal("The published line speed")
	dialog.hide()
	var without := _make_dialog(_scenarios(false))
	await without.open_for(_ALIGNMENT)
	assert_array(Array(_texts(without.tier_boxes()))).not_contains(["TTP"])


## The count line follows each change of the choice, and none of them asks the backend: the dialog read its choices once.
func test_the_count_line_follows_the_choice_with_no_backend_call() -> void:
	var dialog := _make_dialog(_scenarios())
	await dialog.open_for(_ALIGNMENT)
	assert_int(_reads).is_equal(1)
	dialog.tier_boxes()[1].button_pressed = true  # I130
	assert_str(dialog.count_line()).is_equal(
		"This makes 12 runs: 4 vehicles × 2 tiers × 2 directions, less 4 runs of vehicles on tiers they are not permitted on.")
	dialog.direction_boxes()[1].button_pressed = false
	assert_str(dialog.count_line()).is_equal(
		"This makes 6 runs: 4 vehicles × 2 tiers × 1 direction, less 2 runs of vehicles on tiers they are not permitted on.")
	dialog.choose_all_vehicles(false)
	assert_str(dialog.count_line()).is_equal("This makes 0 runs: 0 vehicles × 2 tiers × 1 direction.")
	assert_bool(dialog.get_ok_button().disabled).append_failure_message("nothing to compute").is_true()
	dialog.vehicle_boxes()[0].button_pressed = true
	assert_str(dialog.count_line()).is_equal("This makes 2 runs: 1 vehicle × 2 tiers × 1 direction.")
	assert_bool(dialog.get_ok_button().disabled).is_false()
	dialog.choose_all_vehicles(true)
	assert_array(Array(_pressed(dialog.vehicle_boxes()))).has_size(4)
	assert_int(_reads).is_equal(1)
	assert_array(_requests).is_empty()


func test_a_choice_without_a_vehicle_a_tier_or_a_direction_is_refused_before_anything_is_sent() -> void:
	var form := {"vehicle_ids": ["t0"], "tiers": ["I150"], "pattern": "Os", "directions": [1]}
	assert_bool(bool(RunComputeDialog.build_choices(form)["ok"])).is_true()
	for field: String in ["vehicle_ids", "tiers", "directions"]:
		var partial := form.duplicate(true)
		partial[field] = []
		var built := RunComputeDialog.build_choices(partial)
		assert_bool(bool(built["ok"])).is_false()
		assert_str(String(built["error"])).starts_with("Choose at least one ")


# --- the preset -----------------------------------------------------------------------------------------------------------

## Kills the mutant "the preset ignores the matrix's vehicle indices": the cells name vehicles 2 and 0, so the preset chooses their
## trainsets, t0 and t2, and neither Shunter nor the catalogue train.
func test_the_preset_takes_the_matrix_vehicles_by_their_archive_index() -> void:
	var preset := RunComputeDialog.preset_from(_scenarios(false, _cells()))
	assert_array(preset["vehicle_ids"]).is_equal(["t0", "t2"])
	assert_array(preset["tiers"]).is_equal(["I130"])
	assert_str(String(preset["pattern"])).is_equal("Ex")
	assert_array(preset["directions"]).is_equal([1, -1])
	assert_dict(RunComputeDialog.preset_from(_scenarios())).is_empty()


func test_the_preset_button_fills_the_dialog_from_the_matrix() -> void:
	var dialog := _make_dialog(_scenarios(false, _cells()))
	await dialog.open_for(_ALIGNMENT)
	assert_bool(dialog.preset_button().visible).is_true()
	assert_str(dialog.preset_button().text).is_equal("The archive's scenarios")
	dialog.preset_button().pressed.emit()
	assert_array(Array(_pressed(dialog.vehicle_boxes()))).is_equal(["Railcar · from the archive", "Unit · from the archive"])
	assert_array(Array(_pressed(dialog.tier_boxes()))).is_equal(["I130"])
	var pattern := dialog.pattern_button()
	assert_str(pattern.get_item_text(pattern.selected)).is_equal("Ex")
	assert_array(Array(_pressed(dialog.direction_boxes()))).is_equal(["Forward", "Reverse"])
	assert_str(dialog.count_line()).is_equal("This makes 4 runs: 2 vehicles × 1 tier × 2 directions.")
	var form := dialog.collect_form()
	assert_str(str(form)).is_equal(str({"vehicle_ids": ["t0", "t2"], "tiers": ["I130"], "pattern": "Ex", "directions": [1, -1]}))


# --- the compute ----------------------------------------------------------------------------------------------------------

## Compute sends the dialog's choice; while it runs the dialog shows the job's progress and its Cancel, and Close is disabled; the dialog
## closes once the runs are made.
func test_compute_sends_the_choice_shows_the_progress_and_closes_with_the_runs() -> void:
	var dialog := _make_dialog(_scenarios(false, _cells()))
	await dialog.open_for(_ALIGNMENT)
	dialog.apply_preset()
	dialog.get_ok_button().pressed.emit()
	await get_tree().process_frame
	assert_int(_requests.size()).is_equal(1)
	assert_str(_requests[0][0]).is_equal(_ALIGNMENT)
	assert_str(str(_requests[0][2])).is_equal(str({"vehicle_ids": ["t0", "t2"], "tiers": ["I130"], "pattern": "Ex", "directions": [1, -1]}))
	var job: String = _requests[0][1]
	assert_str(dialog.progress_text()).is_equal("Computing runs: reading the inputs…")
	assert_bool(dialog.cancel_job_button().visible).is_true()
	assert_bool(dialog.get_cancel_button().disabled).is_true()
	assert_bool(dialog.get_ok_button().disabled).is_true()
	Backend.job_progress.emit("another-job", {"phase": "computing", "done": 0, "total": 1})
	assert_str(dialog.progress_text()).is_equal("Computing runs: reading the inputs…")
	Backend.job_progress.emit(job, {"phase": "computing", "done": 0, "total": 1})
	assert_str(dialog.progress_text()).is_equal("Computing runs: the engines are running…")
	var envelope := IpcEnvelope.new()
	envelope.type = "res"
	envelope.result = {"alignment_id": _ALIGNMENT, "runs": [{"run_id": "r"}], "cached": false, "child_s": 1.0, "warnings": [], "warning_refs": []}
	_reply = envelope
	_released.emit()
	await get_tree().process_frame
	assert_bool(dialog.visible).append_failure_message("the dialog stays open after the runs are made").is_false()
	assert_bool(dialog.cancel_job_button().visible).is_false()
	assert_str(dialog.progress_text()).is_empty()


## Closing the dialog by its title bar while the engines run leaves the compute running; it ends as it would with the dialog open.
func test_closing_the_dialog_while_it_computes_does_not_stop_the_compute() -> void:
	var dialog := _make_dialog(_scenarios())
	await dialog.open_for(_ALIGNMENT)
	dialog.run_compute()
	await get_tree().process_frame
	dialog.canceled.emit()
	dialog.hide()
	await get_tree().process_frame
	assert_array(_cancels).append_failure_message("closing the dialog cancelled the compute").is_empty()
	assert_bool(dialog._compute.is_busy()).is_true()
	var envelope := IpcEnvelope.new()
	envelope.type = "res"
	envelope.result = {"alignment_id": _ALIGNMENT, "runs": [{"run_id": "r"}], "cached": false, "child_s": 1.0, "warnings": [], "warning_refs": []}
	_reply = envelope
	_released.emit()
	await get_tree().process_frame
	assert_bool(dialog._compute.is_busy()).is_false()
	assert_bool(dialog.visible).is_false()


## Cancel stops the job as the ribbon's second press does; the dialog stays open and says the runs are as they were.
func test_cancel_stops_the_compute_and_the_dialog_says_so() -> void:
	var dialog := _make_dialog(_scenarios())
	await dialog.open_for(_ALIGNMENT)
	dialog.run_compute()
	await get_tree().process_frame
	var job: String = _requests[0][1]
	dialog.cancel_job_button().pressed.emit()
	await get_tree().process_frame
	assert_array(_cancels).is_equal([job])
	var cancelled := IpcEnvelope.new()
	cancelled.type = "err"
	cancelled.error = {"code": Backend.CANCELLED_CODE, "key": "job.cancelled", "message": "cancelled", "args": {}}
	_reply = cancelled
	_released.emit()
	await get_tree().process_frame
	assert_bool(dialog.visible).is_true()
	assert_str(dialog.error_text()).is_equal("The compute was stopped; the runs are as they were.")
	assert_bool(dialog.get_cancel_button().disabled).is_false()


func test_without_an_alignment_the_dialog_says_so_and_offers_no_compute() -> void:
	var dialog := _make_dialog(_scenarios())
	await dialog.open_for("")
	assert_str(dialog.alignment_text()).is_equal("Select an alignment to compute its runs.")
	assert_int(_reads).is_equal(0)
	assert_bool(dialog.get_ok_button().disabled).is_true()
	assert_object(await dialog.run_compute()).is_null()
	assert_array(_requests).is_empty()


## A read the backend refused shows its sentence, and Compute stays disabled.
func test_a_refused_read_shows_its_sentence() -> void:
	var dialog := _make_dialog({})
	dialog.requester = func(_alignment_id: String) -> Dictionary: return {"error": "the alignment is not in the project"}
	await dialog.open_for(_ALIGNMENT)
	assert_str(dialog.error_text()).is_equal("the alignment is not in the project")
	assert_bool(dialog.get_ok_button().disabled).is_true()


# --- the import's warnings (contract 1) -----------------------------------------------------------------------------------

## The warnings of an `import.coypu` reach the status line after the open through Messages, the keyed "runs not saved" among them.
func test_an_imports_warnings_become_one_status_line_through_messages() -> void:
	var result := {
		"warnings": ["2 stops snapped", "the archive saved no run for A, B, so they come without runs; compute them with Compute runs"],
		"warning_refs": [{"key": "", "args": {}, "message": "2 stops snapped"},
			{"key": "coypu.runs_not_saved", "args": {"vehicles": "A, B"},
			"message": "the archive saved no run for A, B, so they come without runs; compute them with Compute runs"}],
	}
	assert_str(ProjectFiles.import_warnings_text(result)).is_equal(
		"2 stops snapped; the archive saved no run for A, B, so they come without runs; compute them with Compute runs")
	assert_str(ProjectFiles.import_warnings_text({"warnings": [], "warning_refs": []})).is_empty()
