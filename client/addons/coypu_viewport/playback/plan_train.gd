class_name PlanTrain
extends RefCounted
## One train of a service plan (T-295): its run on the plan's clock, the track it runs on and its trainset. A repeated service is several
## of these. The [PlanPlayback] gives it a [TrainsetNode] while it is drawn.

var run: RunTable
var table: AlignmentTable
var trainset: Dictionary = {}
var colour := Color.WHITE
var name := ""
var service_name := ""
## The service's index in the plan, and which of its trains this is, from 0.
var service := 0
var repeat := 0

var node: TrainsetNode
var poses: Array = []


func alignment_id() -> String:
	return table.alignment_id() if table != null else ""


func direction() -> int:
	return run.direction()


func trainset_id() -> String:
	return String(trainset.get("trainset_id", ""))


func length_m() -> float:
	return float(trainset.get("length_m", 0.0))


func is_under_way(t: float) -> bool:
	return run.is_under_way(t)
