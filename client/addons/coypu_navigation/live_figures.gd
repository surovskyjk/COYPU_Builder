class_name LiveFigures
extends Node
## The one source of the figures (T-328): of the train, or of the nearest place on a track. The desktop's card and the panel in VR read
## [method now]; so can the cab's display. Every value is the backend's, read from its baked tables and interpolated: nothing is calculated here
## but the difference of two stations, of two times, and the radius as the inverse of the curvature.

## Whose figures they are: the train's while the view goes with it and else the place's, always the train's, or always the place's.
enum Whose { AUTO, TRAIN, PLACE }

## The figures are made anew at most this often: they are read by eye.
const REFRESH_MS := 100
## A curvature below this is a straight: a radius over 100 km.
const STRAIGHT_CURVATURE := 1e-5
## A train this near to a stop, at the end of its run, stands at it: a last stop can lie up to 1.5 m past the run's last row.
const AT_STOP_M := 2.0
## A track's table that has not come this long after it was dropped is asked for here: after several edits in a row nobody else may.
const ASK_AFTER_MS := 1000

var whose := Whose.AUTO

var _model: NavModel
var _view := Callable()
var _permitted: PermittedSpeeds
var _set := FigureSet.new()
var _made := -REFRESH_MS
var _compared := []  # the train's table, the project's, whether they have the same curvature and cant, and the same gradients too
var _missing := {}  # the track whose table is missing: {id, since, asked}
var _runs_changed := false
var _run_again: Array[RunTable] = []  # the train's run, and the same one read anew


## `view` gives the user's [NavPlace].
func setup(model: NavModel, view: Callable) -> void:
	name = "LiveFigures"
	_model = model
	_view = view
	_permitted = PermittedSpeeds.new()
	add_child(_permitted)
	EventBus.runs_changed.connect(func() -> void: _runs_changed = true)


func permitted() -> PermittedSpeeds:
	return _permitted


## The figures now, at most [constant REFRESH_MS] old.
func now() -> FigureSet:
	var ms := Time.get_ticks_msec()
	if ms - _made >= REFRESH_MS:
		_made = ms
		_model.refresh(ms)
		_set = compute(_view.call())
	return _set


func set_whose(wanted: Whose) -> void:
	whose = wanted
	_made = -REFRESH_MS


## The figures for the user's place `place`.
func compute(place: NavPlace) -> FigureSet:
	var driven := _model.playback()
	if whose == Whose.TRAIN or whose == Whose.AUTO and place.rides:
		return of_train(driven) if driven != null else FigureSet.new()
	return of_place(place.about[0], place.about[2])


## The figures of the bound train, whatever the view looks at.
func of_train(driven: PlaybackController) -> FigureSet:
	var out := FigureSet.new()
	out.of_train = true
	if driven == null or not driven.is_bound():
		return out
	var run := driven.run_table()
	var bound := bound_table(driven)
	var table := _current_table(driven.alignment_id())
	var t := driven.time()
	_track_figures(out, table, driven.lead_station(), run.direction())
	out.alignment_id = driven.alignment_id()
	out.track_name = _name_of(out.alignment_id)
	out.station_m = driven.lead_station()
	out.offset_m = 0.0
	out.speed_ms = run.speed_at(t)
	out.accel_ms2 = run.accel_at(t)
	_compare(bound, table)
	out.run_is_old = _summary_of(run.run_id()).get("stale", false) == true or (table != null and not _compared[3])
	if _compared[2]:
		_cant_figures(out, run, t)
	out.permitted_kmh = _permitted.kmh(out.alignment_id, _tier_of(run.run_id()), out.station_m)
	for entry: Dictionary in driven.stop_times():
		if t < float(entry["depart_s"]):
			var stop: Dictionary = entry["stop"]
			out.at_stop = t >= float(entry["arrive_s"])
			_next_stop(out, stop, 0.0 if out.at_stop else absf(float(stop.get("station_m", out.station_m)) - out.station_m))
			out.next_stop_s = maxf(float(entry["arrive_s"]) - t, 0.0)
			break
	if not out.has_next_stop and t >= run.end_s() and not driven.stop_times().is_empty():
		var last: Dictionary = driven.stop_times()[-1]["stop"]
		if absf(float(last.get("station_m", INF)) - out.station_m) <= AT_STOP_M:
			out.at_stop = true
			_next_stop(out, last, 0.0)
			out.next_stop_s = 0.0
	return out


## The cant deficiency at `t`, and the designed cant where the backend took that: the client only shows which.
func _cant_figures(out: FigureSet, run: RunTable, t: float) -> void:
	var source := run
	if run.cant_source() == RunTable.WITHOUT_CANT:
		if _runs_changed:
			_runs_changed = false
			_read_again(run, out.alignment_id)
		if _run_again.size() == 2 and _run_again[0] == run and run.is_under_way(t):
			source = _run_again[1]
			t -= run.start_s()
	out.deficiency_mm = source.cant_deficiency_at(t)
	out.without_cant = source.cant_source() == RunTable.WITHOUT_CANT
	var designed := source.design_cant_at(t)
	if not is_nan(designed):
		out.cant_mm = designed
		out.cant_tier = source.cant_tier()


## Coroutine. Reads the train's run anew after the project's runs changed: a compute may have designed a cant for its track, which had none.
## An answer that an edit of the track overtook is not taken.
func _read_again(run: RunTable, alignment_id: String) -> void:
	if _summary_of(run.run_id()).is_empty():
		return
	var track := Session.alignment_table(alignment_id)
	var again := await Session.fetch_run_table(run.run_id(), run.dt())
	if not is_instance_valid(self):
		return
	if Session.alignment_table(alignment_id) != track:
		_runs_changed = true
	elif again != null and again.row_count() == run.row_count():
		_run_again = [run, again]


## The project's table of the track `id`, or null while it is read anew after an edit.
func _current_table(id: String) -> AlignmentTable:
	var table := Session.alignment_table(id)
	if table != null:
		_missing = {}
	elif _missing.get("id") != id:
		_missing = {"id": id, "since": Time.get_ticks_msec(), "asked": false}
	elif not _missing["asked"] and Time.get_ticks_msec() - int(_missing["since"]) >= ASK_AFTER_MS:
		_missing["asked"] = true
		Session.fetch_alignment_table(id)
	return table


## The figures of the place on a track nearest to (`x`, `z`) (base-relative, Godot axes). They are along the increasing chainage, and those of a moving
## train have no value; the next stop is the bound run's.
func of_place(x: float, z: float) -> FigureSet:
	var out := FigureSet.new()
	var driven := _model.playback()
	var found := _model.nearest(x, z, driven.alignment_id() if driven != null else "")
	if found.is_empty():
		return out
	_track_figures(out, (found["track"] as NavTrack).table, found["station"], 1)
	out.offset_m = found["distance"]
	var on_run := driven != null and driven.alignment_id() == out.alignment_id
	out.permitted_kmh = _permitted.kmh(out.alignment_id, _tier_of(driven.run_table().run_id()) if on_run else "", out.station_m)
	if on_run:
		var best := {}
		for stop: Dictionary in driven.run_table().stops():
			var ahead := (float(stop.get("station_m", 0.0)) - out.station_m) * driven.run_table().direction()
			if ahead >= 0.0 and (best.is_empty() or ahead < float(best["ahead"])):
				best = {"stop": stop, "ahead": ahead}
		if not best.is_empty():
			_next_stop(out, best["stop"], best["ahead"])
	return out


## The frame table the train of `driven` runs on.
static func bound_table(driven: PlaybackController) -> AlignmentTable:
	for train in driven.trains():
		if train.run == driven.run_table():
			return train.table
	return Session.alignment_table(driven.alignment_id())


func _track_figures(out: FigureSet, table: AlignmentTable, station: float, way: int) -> void:
	if table == null or table.row_count() == 0:
		return
	var at := table.sample(station)
	var plan := Origin.plan_of(at.position.x, at.position.z)
	out.alignment_id = table.alignment_id()
	out.track_name = _name_of(out.alignment_id)
	out.station_m = station
	out.gradient = at.gradient * way
	var straight := absf(at.curvature) < STRAIGHT_CURVATURE
	out.radius_m = INF if straight else 1.0 / absf(at.curvature)
	out.turn = 0 if straight else int(signf(at.curvature)) * way
	out.cant_mm = at.cant_mm
	out.height_m = at.elevation
	if Origin.has_base_point():
		out.easting = plan[0]
		out.northing = plan[1]


static func _next_stop(out: FigureSet, stop: Dictionary, distance_m: float) -> void:
	out.has_next_stop = true
	out.next_stop = String(stop.get("name", "")).strip_edges()
	out.next_stop_m = distance_m


func _name_of(id: String) -> String:
	var line := _model.track(id)
	return line.name if line != null else ""


## Whether the run's column of cant deficiency is that of the track as it is now. The train keeps the table it was bound with, and an edit gives
## the project another one: the column holds while the curvature and the cant are the same. While the new table is missing nothing is known of it,
## so nothing holds.
func _compare(bound: AlignmentTable, current: AlignmentTable) -> void:
	if not _compared.is_empty() and _compared[0] == bound and _compared[1] == current:
		return
	var holds := bound != null and current != null and (current == bound
		or bound.curvature_column() == current.curvature_column() and bound.cant_mm_column() == current.cant_mm_column())
	_compared = [bound, current, holds, holds and (current == bound or bound.gradient_column() == current.gradient_column())]


static func _summary_of(run_id: String) -> Dictionary:
	for summary: Dictionary in Session.runs():
		if summary.get("run_id") == run_id:
			return summary
	return {}


static func _tier_of(run_id: String) -> String:
	var tier: Variant = _summary_of(run_id).get("tier")
	return tier if tier is String else ""
