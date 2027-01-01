class_name DrivenLine
extends RefCounted
## The track under the bound train as the project has it now, and whether the run is of before (T-327, T-328): the one source of the gradient for the
## driver's desk and for the map's figures. The train itself keeps the table it was bound with, and so does everything the run gives.

## A track's table that has not come this long after it was dropped is asked for here: after several edits in a row nobody else may.
const ASK_AFTER_MS := 1000

## The project's table, or null while it is read anew after an edit.
var table: AlignmentTable
## Whether the run's columns still belong to the track: its curvature and its cant are those of the table the train was bound with. While the new
## table is missing nothing is known of it, so nothing holds.
var column_holds := false
## The run was computed or attached before its track or the project changed.
var run_is_old := false

var _bound: AlignmentTable
var _compared: AlignmentTable
var _gradients_hold := false
var _missing := {}  # the track whose table is missing: {id, since, asked}


## Looks at the track `id`, whose run `run_id` the train took up on the table `bound`.
func look(id: String, run_id: String, bound: AlignmentTable) -> void:
	table = _now(id)
	if table == null or bound == null:
		column_holds = false
		_gradients_hold = false
		_compared = null
	elif _bound != bound or _compared != table:
		column_holds = table == bound or bound.curvature_column() == table.curvature_column() and bound.cant_mm_column() == table.cant_mm_column()
		_gradients_hold = column_holds and (table == bound or bound.gradient_column() == table.gradient_column())
		_compared = table
	_bound = bound
	run_is_old = summary_of(run_id).get("stale", false) == true or table != null and not _gradients_hold


func _now(id: String) -> AlignmentTable:
	var current := Session.alignment_table(id)
	if current != null:
		_missing = {}
	elif _missing.get("id") != id:
		_missing = {"id": id, "since": Time.get_ticks_msec(), "asked": false}
	elif not _missing["asked"] and Time.get_ticks_msec() - int(_missing["since"]) >= ASK_AFTER_MS:
		_missing["asked"] = true
		Session.fetch_alignment_table(id)
	return current


static func summary_of(run_id: String) -> Dictionary:
	for summary: Dictionary in Session.runs():
		if summary.get("run_id") == run_id:
			return summary
	return {}
