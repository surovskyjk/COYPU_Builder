class_name XrTourLine
extends RefCounted
## Where the tour's places are along the line (T-325): chainages and offsets of points, in float64 and base-relative, read from the line's
## frame table. Offsets are metres in plan, positive to the right looking along increasing chainages.

## The train may overhang its lead's chainage on either side: a chapter on foot begins this far beyond its length.
const TRAIN_CLEAR_M := 30.0
const PROJECT_STEPS := 6


## The chainage of the point of `table` nearest to `at`. It looks at every row, so it is for the start of a chapter, not for each frame.
static func station_near(table: AlignmentTable, at: PackedFloat64Array) -> float:
	var points := table.positions()
	var best := 0
	var best_sq := INF
	for index in points.size():
		var dx := float(points[index].x) - at[0]
		var dz := float(points[index].z) - at[2]
		var away := dx * dx + dz * dz
		if away < best_sq:
			best_sq = away
			best = index
	return project(table, at, table.stations()[best]) if not points.is_empty() else 0.0


## The chainage of the point of `table` nearest to `at`, looked for from the chainage `guess` near it.
static func project(table: AlignmentTable, at: PackedFloat64Array, guess: float) -> float:
	var s := guess
	for i in PROJECT_STEPS:
		var centre := table.position64_at(s)
		var along := forward(table, s)
		var step := (at[0] - centre[0]) * float(along.x) + (at[2] - centre[2]) * float(along.z)
		s = clampf(s + step, table.station_start(), table.station_end())
		if absf(step) < 1e-4:
			break
	return s


## The direction of increasing chainages at `s`, in plan.
static func forward(table: AlignmentTable, s: float) -> Vector3:
	var ahead := table.position64_at(minf(s + 1.0, table.station_end()))
	var behind := table.position64_at(maxf(s - 1.0, table.station_start()))
	return Vector3(ahead[0] - behind[0], 0.0, ahead[2] - behind[2]).normalized()


## How far `at` is to the right of the line at the chainage `s`.
static func offset(table: AlignmentTable, at: PackedFloat64Array, s: float) -> float:
	var centre := table.position64_at(s)
	var right := forward(table, s).cross(Vector3.UP)
	return (at[0] - centre[0]) * float(right.x) + (at[2] - centre[2]) * float(right.z)


## The point `right_m` to the right of the line at `s` and `up_m` above it, across the track as its cant lays it.
static func across(table: AlignmentTable, s: float, right_m: float, up_m: float) -> PackedFloat64Array:
	var up := Basis(table.sample(s).rotation).y
	var right := forward(table, s).cross(up).normalized()
	return Origin.offset64(table.position64_at(s), right * right_m + up * up_m)


## `s`, or the nearest chainage where the bound train does not stand.
static func clear_of_train(rig: XrRig, s: float) -> float:
	var table := rig.table()
	var playback := rig.playback()
	if table == null or playback == null or not is_instance_valid(playback) or not playback.is_bound():
		return s
	var lead := playback.lead_station()
	var clear := TRAIN_CLEAR_M
	var train := rig.subject()
	if train != null and is_instance_valid(train):
		for index in train.car_count():
			clear += float(train.car(index).spec().get("length_m", 0.0))
	if absf(s - lead) >= clear:
		return s
	var ends: Array[float] = [lead + clear, lead - clear]
	if s < lead:
		ends.reverse()
	for end in ends:
		if end >= table.station_start() and end <= table.station_end():
			return end
	return s
