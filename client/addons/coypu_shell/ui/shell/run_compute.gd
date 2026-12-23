class_name RunCompute
extends RefCounted
## Compute runs (T-170 B2), on the ribbon's Animate tab: the shared COYPU engines run on the selected alignment, or the project's only
## one, with the project's vehicles, as a job ([method Session.compute_runs]). [UiShell] owns one and routes the command to
## [method toggle]. While the compute runs, the command reads "Stop computing" and a second press cancels the job, which ends the
## engines' child process. The progress and the outcome go to the status bar.
##
## T-255: the command opens the [RunComputeDialog] given to [method set_dialog], which chooses the vehicles, tiers, pattern and directions
## and starts the compute with them ([method compute]); without a dialog the command computes with the backend's defaults.
##
## The outcome is read from the reply's codes and keys (`E_CANCELLED`, `E_EMPTY` with `kinematics.no_vehicles`, the warnings'
## `run.not_coypu_comparable` and `speeds.unconverged`), never from the backend's English sentences.
##
## [member request_override] and [member cancel_override] are test seams: nothing in the application sets them. Each replaces one call with
## a Callable of the same shape: the request, `(alignment_id: String, job_id: String, choices: Dictionary) -> IpcEnvelope`, and the cancel,
## `(job_id: String) -> IpcEnvelope`.

## The compute started or ended.
signal busy_changed(busy: bool)

const KEY_NO_VEHICLES := "kinematics.no_vehicles"
const KEY_NOT_COMPARABLE := "run.not_coypu_comparable"
const KEY_UNCONVERGED := "speeds.unconverged"
const KEY_UNUSABLE := "kinematics.vehicle_unusable"
const KEY_REFUSED := "kinematics.vehicle_refused"
const KEY_SOURCE_FALLBACK := "kinematics.source_text_fallback"
const KEY_NOT_CERTIFIED := "kinematics.not_certified"
const EMPTY_CODE := "E_EMPTY"
const PHASE_READING := "reading"
const PHASE_COMPUTING := "computing"

var request_override: Callable
var cancel_override: Callable

var _ribbon: Ribbon
var _dialog: RunComputeDialog
var _job := ""
var _stopping := false


func setup(ribbon: Ribbon) -> void:
	_ribbon = ribbon
	Backend.job_progress.connect(_on_job_progress)


func is_busy() -> bool:
	return not _job.is_empty()


## The job id of the compute in flight, or "".
func job_id() -> String:
	return _job


## The dialog the command opens (T-255); null computes at once with the backend's defaults.
func set_dialog(dialog: RunComputeDialog) -> void:
	_dialog = dialog


func dialog() -> RunComputeDialog:
	return _dialog


## The ribbon command: opens the compute dialog on the target alignment, or stops the compute in flight.
func toggle() -> void:
	if is_busy():
		await cancel()
	elif _dialog != null:
		await _dialog.open_for(target_alignment())
	else:
		await compute()


## The alignment a compute runs on: the selected alignment, else the project's only alignment, else "".
static func target_alignment() -> String:
	var selection := Session.selection()
	if selection.kind() == SelectionState.KIND_ALIGNMENT and not selection.id().is_empty():
		return selection.id()
	var alignments := Session.alignments()
	if alignments.size() == 1:
		var only: Variant = alignments[0].get("alignment_id")
		return String(only) if only is String else ""
	return ""


## Coroutine. One compute, from the request to the outcome on the status bar, with `choices` ([method Session.compute_runs]) on
## `alignment_id`, else on [method target_alignment]. Without an alignment to compute it says so and sends nothing. Resolves to the
## reply, or null when nothing was sent.
func compute(choices: Dictionary = {}, alignment_id: String = "") -> IpcEnvelope:
	if is_busy():
		return null
	if alignment_id.is_empty():
		alignment_id = target_alignment()
	if alignment_id.is_empty():
		EventBus.status_message.emit(tr("Select an alignment to compute its runs."))
		return null
	var job := Backend.new_job_id()
	_job = job
	_stopping = false
	_show_busy(true)
	EventBus.status_message.emit(progress_text({}))
	var envelope: IpcEnvelope
	if request_override.is_valid():
		envelope = await request_override.call(alignment_id, job, choices)
	else:
		envelope = await Session.compute_runs(alignment_id, job, choices)
	_job = ""
	_stopping = false
	_show_busy(false)
	EventBus.status_message.emit(outcome_text(envelope))
	return envelope


## Coroutine. Stops the compute in flight (`job.cancel`): the backend ends the engines' child, and the compute's reply says it was
## cancelled.
func cancel() -> void:
	if _job.is_empty() or _stopping:
		return
	_stopping = true
	EventBus.status_message.emit(tr("Stopping the compute…"))
	if cancel_override.is_valid():
		await cancel_override.call(_job)
	else:
		await Session.cancel_job(_job)


func _show_busy(busy: bool) -> void:
	if _ribbon != null:
		if busy:
			_ribbon.relabel(Ribbon.CMD_RUNS_COMPUTE, tr("Stop computing"), tr("Stop the compute in progress. The runs stay as they were."))
		else:
			_ribbon.relabel(
				Ribbon.CMD_RUNS_COMPUTE,
				tr("Compute runs"),
				tr("Run the shared COYPU engines on the selected alignment with the project's vehicles. Press again to cancel."),
			)
	busy_changed.emit(busy)


func _on_job_progress(job: String, progress: Dictionary) -> void:
	if job.is_empty() or job != _job or _stopping:
		return
	EventBus.status_message.emit(progress_text(progress))


## The status bar's line for one `job.progress` of a compute: its inputs read, then the engines running.
static func progress_text(progress: Dictionary) -> String:
	var phase := String(progress.get("phase", "")) if progress.get("phase") is String else ""
	if phase == PHASE_COMPUTING:
		if int(progress.get("done", 0)) >= 1:
			return TranslationServer.translate("Computing runs: publishing the results…")
		return TranslationServer.translate("Computing runs: the engines are running…")
	return TranslationServer.translate("Computing runs: reading the inputs…")


## The status bar's line for a compute's reply: stopped, failed, or how many runs it made, and what its warnings mean.
static func outcome_text(envelope: IpcEnvelope) -> String:
	if Backend.is_cancelled(envelope):
		return TranslationServer.translate("The compute was stopped; the runs are as they were.")
	if envelope.type != "res":
		var error: Dictionary = envelope.error
		if String(error.get("code", "")) == EMPTY_CODE and String(error.get("key", "")) == KEY_NO_VEHICLES:
			return TranslationServer.translate("No vehicle of the project can be run by the engines. Add one with Add vehicle…, or open a COYPU run to bring its vehicles.")
		return TranslationServer.translate("Compute runs failed: %s") % Messages.of_error(error)
	var result: Dictionary = envelope.result
	var runs: Array = result.get("runs", [])
	var text := ""
	if runs.is_empty():
		text = TranslationServer.translate("The engines made no run: no chosen vehicle is permitted on the chosen tiers.")
	elif bool(result.get("cached", false)):
		text = TranslationServer.translate_plural(
			"%s run computed, from the results kept in this session.", "%s runs computed, from the results kept in this session.", runs.size()
		) % Fmt.count(runs.size())
	else:
		text = TranslationServer.translate_plural("%s run computed in %s s.", "%s runs computed in %s s.", runs.size()) % [
			Fmt.count(runs.size()), Fmt.number(float(result.get("child_s", 0.0)), 1)
		]
	var notes := PackedStringArray([text])
	var left_out := _count_keys(result.get("warning_refs", []), [KEY_UNUSABLE, KEY_REFUSED])
	if left_out > 0:
		notes.append(TranslationServer.translate_plural("%s vehicle was left out.", "%s vehicles were left out.", left_out) % Fmt.count(left_out))
	var refused := _count_keys(result.get("warning_refs", []), [KEY_NOT_CERTIFIED])
	if refused > 0:
		notes.append(TranslationServer.translate_plural(
			"%s vehicle and tier pair is not permitted, so it made no run.", "%s vehicle and tier pairs are not permitted, so they made no run.", refused
		) % Fmt.count(refused))
	if _count_keys(result.get("warning_refs", []), [KEY_UNCONVERGED]) > 0:
		notes.append(TranslationServer.translate("A speed tier did not converge, so its speeds are provisional."))
	if _count_keys(result.get("warning_refs", []), [KEY_SOURCE_FALLBACK]) > 0:
		notes.append(TranslationServer.translate("The engines read Builder's own geometry, not the imported file, so the runs may not match COYPU's bit for bit."))
	for run: Variant in runs:
		if run is Dictionary and _count_keys((run as Dictionary).get("warning_refs", []), [KEY_NOT_COMPARABLE]) > 0:
			notes.append(TranslationServer.translate("Runs of Builder catalogue vehicles are not COYPU-comparable."))
			break
	return " ".join(notes)


static func _count_keys(refs: Variant, keys: Array) -> int:
	var found := 0
	if refs is Array:
		for ref: Variant in refs:
			if ref is Dictionary and keys.has(String((ref as Dictionary).get("key", ""))):
				found += 1
	return found
