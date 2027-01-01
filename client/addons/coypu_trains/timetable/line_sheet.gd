class_name LineSheet
extends SheetModel
## The line timetable as a table (T-311): the stops of one direction in rows, its trips in columns. The first rows hold a trip's number, its days
## and its duty, the first columns a stop's name, its planned time from the stop before and its dwell.
##
## Behind the last trip stand empty columns: a time typed in one makes a trip, whose other stops take the line's planned times. Behind the last
## stop stands an empty row: a name typed there makes a stop. A trip keeps its column while it is typed in, and [method arrange] puts the
## trips in order of time.
##
## A stop's row shows the departure, at the trip's last stop the arrival. With [member arrivals] a stop where the line dwells has a row for each.

const STOP := 0
const RUN := 1
const DWELL := 2
const FIXED := 3
const SPARE_TRIPS := 12
const MAX_TRIPS := 5000
const MAX_STOPS := 200
const MAX_NUMBER := 999999
const NOTE_MAX := 200
const DAY_S := 86400.0
const NIGHT_S := 21600.0

const NUMBER := &"number"
const DAYS := &"days"
const DUTY := &"duty"
const VEHICLE := &"vehicle"
const NOTE := &"note"
const STOP_ROW := &"stop"
const NEW_STOP := &"new"

const BOTH := 0
const ARRIVAL := 1
const DEPARTURE := 2

var store: TimetableStore
var line_id := ""
var direction := 0
var day := ""  # a day type's code, or "" for every day
var arrivals := false
var details := false

var _order: Array[String] = []  # the trips, a column each
var _rows: Array = []  # [kind, stop index, which time]
var _drafts := {}  # column -> {row kind: text}: what was typed in an empty column before its first time
var _marks := {}  # "trip id|stop index" -> mark; the index is -1 for the trip itself


func _init(from: TimetableStore) -> void:
	store = from


## Shows a direction of a line on a day type, its trips in order of time.
func show_line(new_line: String, new_direction: int, new_day: String) -> void:
	line_id = new_line
	direction = new_direction
	day = new_day
	arrange()


## Puts the trips in order of time, and leaves out those that do not run on the day.
func arrange() -> void:
	_order = store.data.trips_on(line_id, direction, day) if store.data != null else ([] as Array[String])
	_drafts.clear()
	_make_rows()
	mark_issues()
	changed.emit(true)


## The timetable was read again: the trips that are still there keep their columns.
func follow() -> void:
	var now := store.data.trips_on(line_id, direction, day) if store.data != null else ([] as Array[String])
	var kept: Array[String] = []
	for trip_id in _order:
		if now.has(trip_id):
			kept.append(trip_id)
	for trip_id in now:
		if not _order.has(trip_id):
			kept.append(trip_id)
	_order = kept if kept.size() < now.size() + 1 and _order.size() > 0 and now.size() - _order.size() < SPARE_TRIPS else now
	_make_rows()
	changed.emit(true)


func _make_rows() -> void:
	_rows = [[NUMBER, -1, BOTH], [DAYS, -1, BOTH], [DUTY, -1, BOTH]]
	if details:
		_rows.append_array([[VEHICLE, -1, BOTH], [NOTE, -1, BOTH]])
	var stops := stops()
	for i in stops.size():
		if arrivals and i > 0 and i < stops.size() - 1 and float(stops[i].get("dwell_s", 0.0)) > 0.0:
			_rows.append([STOP_ROW, i, ARRIVAL])
			_rows.append([STOP_ROW, i, DEPARTURE])
		else:
			_rows.append([STOP_ROW, i, BOTH])
	if not line_id.is_empty():
		_rows.append([NEW_STOP, stops.size(), BOTH])


func stops() -> Array:
	return store.data.stops_of(line_id, direction) if store.data != null else []


func trip_ids() -> Array[String]:
	return _order


## The trip of a column, or empty.
func trip_at(column: int) -> Dictionary:
	var index := column - FIXED
	return store.data.trips.get(_order[index], {}) if index >= 0 and index < _order.size() else {}


func column_of(trip_id: String) -> int:
	var index := _order.find(trip_id)
	return index + FIXED if index >= 0 else -1


## The row of a stop, its departure's where it has two; -1 when there is none.
func row_of(stop_index: int) -> int:
	for row in range(_rows.size() - 1, -1, -1):
		if _rows[row][0] == STOP_ROW and int(_rows[row][1]) == stop_index:
			return row
	return -1


## The column of the trip with this number, or -1.
func column_numbered(number: int) -> int:
	for i in _order.size():
		if _number(_order[i], {}) == number:
			return FIXED + i
	return -1


## The row of the numbers, the days, the duties and the like, or -1.
func row_of_kind(kind: StringName) -> int:
	return _rows.find_custom(func(row: Array) -> bool: return row[0] == kind)


## The row `row` as [kind, stop index, which time]. A paste may go on below the table, where each row is one more stop.
func _row(row: int) -> Array:
	if row < _rows.size():
		return _rows[row]
	return [NEW_STOP, stops().size() + row - _rows.size() + 1, BOTH]


# --- the table's shape --------------------------------------------------------------------------------------------------------------------

func rows() -> int:
	return _rows.size()


func columns() -> int:
	return FIXED + _order.size() + SPARE_TRIPS if not _rows.is_empty() and stops().size() > 0 else 0


func max_rows() -> int:
	return _rows.size() + maxi(MAX_STOPS - stops().size() - 1, 0)


func max_columns() -> int:
	return columns() + maxi(MAX_TRIPS - (store.data.trips.size() if store.data != null else 0) - SPARE_TRIPS, 0)


func frozen_rows() -> int:
	return 3


func frozen_columns() -> int:
	return FIXED


func column_width(column: int) -> float:
	return [150.0, 40.0, 58.0][column] if column < FIXED else 52.0


func column_title(column: int) -> String:
	match column:
		STOP:
			return tr("Stop", "timetable")
		RUN:
			return tr("min")
		DWELL:
			return tr("dwell s")
	return letters(column - FIXED)


## A, B … Z, AA: the columns' names, as spreadsheets have them.
static func letters(index: int) -> String:
	var out := ""
	var left := index + 1
	while left > 0:
		out = char(65 + (left - 1) % 26) + out
		left = (left - 1) / 26
	return out


func row_title(row: int) -> String:
	var kind: Array = _row(row)
	if kind[0] == NEW_STOP:
		return "+"
	return str(int(kind[1]) + 1) if kind[0] == STOP_ROW and int(kind[2]) != DEPARTURE else ""


func key_of(cell: Vector2i) -> Array:
	var kind: Array = _row(cell.y)
	return [_order[cell.x - FIXED] if cell.x >= FIXED and cell.x - FIXED < _order.size() else cell.x, kind[0], kind[1], kind[2], cell.y]


func find(key: Array) -> Vector2i:
	var row := int(key[4])
	for i in _rows.size():
		if _rows[i][0] == key[1] and _rows[i][1] == key[2] and _rows[i][2] == key[3]:
			row = i
	return Vector2i(column_of(key[0]) if key[0] is String else int(key[0]), row)


# --- what a cell shows --------------------------------------------------------------------------------------------------------------------

func text(cell: Vector2i) -> String:
	var kind: Array = _row(cell.y)
	if cell.x < FIXED:
		return _fixed_text(cell.x, kind)
	var trip := trip_at(cell.x)
	if trip.is_empty():
		return String((_drafts.get(cell.x, {}) as Dictionary).get(kind[0], ""))
	match kind[0]:
		NUMBER:
			return str(int(trip["number"]))
		DAYS:
			return " ".join(PackedStringArray(trip["day_types"]))
		DUTY:
			return _duty_text(trip)
		VEHICLE:
			return VehicleNames.name_of(trip.get("trainset_id"))
		NOTE:
			return String(trip.get("note", ""))
		STOP_ROW:
			return _time_text(trip, int(kind[1]), int(kind[2]))
	return ""


func _fixed_text(column: int, kind: Array) -> String:
	if kind[0] == STOP_ROW:
		var stop: Dictionary = stops()[kind[1]]
		if int(kind[2]) == DEPARTURE:
			return ""
		match column:
			STOP:
				return String(stop["name"])
			RUN:
				return ClockText.minutes_text(float(stop.get("run_s", 0.0))) if int(kind[1]) > 0 else ""
		return str(roundi(float(stop.get("dwell_s", 0.0)))) if float(stop.get("dwell_s", 0.0)) > 0.0 else ""
	if column != STOP:
		return ""
	match kind[0]:
		NUMBER:
			return tr("Trip", "timetable")
		DAYS:
			return tr("Days", "timetable")
		DUTY:
			return tr("Duty", "timetable")
		VEHICLE:
			return tr("Vehicle")
		NOTE:
			return tr("Note")
	return ""


func _duty_text(trip: Dictionary) -> String:
	var found := PackedStringArray()
	for code: String in ([_duty_day()] if not _duty_day().is_empty() else trip["day_types"]):
		var block := store.data.block_of(String(trip["id"]), code)
		if not block.is_empty() and not found.has(String(store.data.blocks[block]["number"])):
			found.append(String(store.data.blocks[block]["number"]))
	return ", ".join(found)


## The day type the duties are typed for: the one shown, or the only one there is.
func _duty_day() -> String:
	if day.is_empty() and store.data != null and store.data.day_types.size() == 1:
		return String(store.data.day_types[0]["code"])
	return day


func _time_text(trip: Dictionary, stop: int, which: int) -> String:
	var times := store.data.times_of(trip)
	if 2 * stop + 1 >= times.size():
		return ""
	if not is_nan(times[2 * stop + 1]):
		return ClockText.text(times[2 * stop + (0 if which == ARRIVAL else 1)])
	var ends := store.data.ends_of(trip)
	return ClockText.PASSED if stop > ends.x and stop < ends.y else ""


func look(cell: Vector2i) -> int:
	var kind: Array = _row(cell.y)
	if cell.x < FIXED:
		if kind[0] != STOP_ROW and kind[0] != NEW_STOP:
			return LOOK_MUTED
		var timing: bool = kind[0] == STOP_ROW and bool(stops()[kind[1]].get("timing_point", false))
		return (LOOK_BOLD if timing else LOOK_PLAIN) if cell.x == STOP else LOOK_RIGHT | LOOK_MUTED
	if kind[0] == NEW_STOP:
		return LOOK_SHADED
	var out := LOOK_CENTRE
	if _drafts.has(cell.x):
		return out | LOOK_MUTED
	if kind[0] == NUMBER:
		out |= LOOK_BOLD
	elif int(kind[2]) == ARRIVAL or kind[0] == DAYS:
		out |= LOOK_MUTED
	return out


func tip(cell: Vector2i) -> String:
	var kind: Array = _row(cell.y)
	if cell.x == RUN and kind[0] == STOP_ROW:
		return tr("The planned time from the stop before, in minutes: 2, 1.5 or 1:30")
	if cell.x == DWELL and kind[0] == STOP_ROW:
		return tr("How long a trip stands at the stop, in seconds")
	if kind[0] == NEW_STOP and cell.x < FIXED:
		return tr("Type a name to add a stop")
	var trip := trip_at(cell.x)
	if trip.is_empty():
		return tr("Type a time to add a trip") if cell.x >= FIXED and kind[0] == STOP_ROW else text(cell)
	var lines := PackedStringArray([tr("Trip %s") % str(int(trip["number"]))])
	if kind[0] == STOP_ROW:
		var times := store.data.times_of(trip)
		var at := 2 * int(kind[1])
		lines.append(String(stops()[kind[1]]["name"]))
		if at + 1 < times.size() and not is_nan(times[at]) and times[at] != times[at + 1]:
			lines.append(tr("arrives %s, departs %s") % [ClockText.text(times[at]), ClockText.text(times[at + 1])])
	for issue: Dictionary in store.issues():
		if issue.get("trip_id") == trip["id"] and int(_stop_of(issue)) == int(kind[1]):
			lines.append(Messages.text(String(issue["key"]), issue.get("args", {}), String(issue.get("message", ""))))
	return "\n".join(lines)


static func _stop_of(issue: Dictionary) -> int:
	return int(issue["stop_index"]) if issue.get("stop_index") != null else -1


func mark(cell: Vector2i) -> int:
	if cell.x < FIXED or cell.x - FIXED >= _order.size() or _marks.is_empty():
		return MARK_NONE
	var kind: Array = _row(cell.y)
	if kind[0] != STOP_ROW and kind[0] != NUMBER:
		return MARK_NONE
	return _marks.get("%s|%d" % [_order[cell.x - FIXED], kind[1]], MARK_NONE)


## Marks the cells the last check names.
func mark_issues() -> void:
	_marks.clear()
	for issue: Dictionary in store.issues():
		if issue.get("trip_id") == null:
			continue
		var key := "%s|%d" % [issue["trip_id"], _stop_of(issue)]
		_marks[key] = maxi(int(_marks.get(key, MARK_NONE)), mark_of(String(issue["severity"])))


static func mark_of(severity: String) -> int:
	return {"error": MARK_ERROR, "warning": MARK_WARNING}.get(severity, MARK_NOTE)


# --- what a cell takes --------------------------------------------------------------------------------------------------------------------

func is_editable(cell: Vector2i) -> bool:
	if store.data == null or line_id.is_empty() or cell.x >= max_columns() or cell.y >= max_rows():
		return false
	var kind: Array = _row(cell.y)
	if cell.x < FIXED:
		if kind[0] == NEW_STOP:
			return true
		return kind[0] == STOP_ROW and int(kind[2]) != DEPARTURE and not (cell.x == RUN and int(kind[1]) == 0)
	return kind[0] != DUTY or not _duty_day().is_empty()


func problem(cell: Vector2i, typed: String) -> String:
	var kind: Array = _row(cell.y)
	if cell.x < FIXED:
		return _fixed_problem(cell.x, kind, typed)
	var there := not trip_at(cell.x).is_empty()
	if typed.is_empty() and (not there or kind[0] in [DUTY, VEHICLE, NOTE, STOP_ROW, NEW_STOP]):
		return ""
	match kind[0]:
		NUMBER:
			if not typed.is_valid_int() or typed.to_int() < 0 or typed.to_int() > MAX_NUMBER:
				return tr("A trip's number is a whole number, for example 105.")
		DAYS:
			if store.data.parse_days(typed).is_empty():
				return tr("No such day type. The timetable has: %s") % ", ".join(store.data.day_codes())
		DUTY:
			if typed.length() > 12:
				return tr("A duty's number has at most 12 characters.")
		VEHICLE:
			if VehicleNames.find(typed).is_empty():
				return tr("The project has no vehicle of this name.")
		NOTE:
			if typed.length() > NOTE_MAX:
				return tr("A note has at most 200 characters.")
		_:
			if not ClockText.is_passed(typed) and is_nan(ClockText.parse(typed)):
				return tr("%s is no time. Write 6:30, 6.30 or 630, up to 30:00 for the night after, or | where the trip does not stop.") % typed
	return ""


func _fixed_problem(column: int, kind: Array, typed: String) -> String:
	match column:
		STOP:
			if typed.is_empty() and kind[0] == STOP_ROW:
				return tr("A stop needs a name. To take it out, choose its whole row and press Delete.")
			if typed.length() > 80:
				return tr("A stop's name has at most 80 characters.")
		RUN:
			if not typed.is_empty() and is_nan(ClockText.parse_minutes(typed)):
				return tr("This is no running time. Write minutes: 2, 1.5 or 1:30.")
		DWELL:
			if not typed.is_empty() and (not typed.is_valid_int() or typed.to_int() < 0 or typed.to_int() > 3600):
				return tr("A dwell is a whole number of seconds, 0 to 3600.")
	return ""


func is_relative(typed: String) -> bool:
	return ClockText.is_shift(typed)


func shifted(cell: Vector2i, typed: String) -> String:
	var kind: Array = _row(cell.y)
	var by := ClockText.parse_shift(typed)
	var now := text(cell)
	if now.is_empty():
		return ""
	if cell.x == RUN:
		return ClockText.minutes_text(maxf(ClockText.parse_minutes(now) + by, 0.0))
	if cell.x == DWELL:
		return str(maxi(now.to_int() + roundi(by / 60.0), 0))
	if cell.x >= FIXED and kind[0] == NUMBER:
		return str(maxi(now.to_int() + roundi(by / 60.0), 0))
	if cell.x >= FIXED and kind[0] == STOP_ROW and not ClockText.is_passed(now):
		var moved := ClockText.parse(now) + by
		# A time out of the day is left for the cell to refuse.
		return ClockText.text(moved) if moved >= 0.0 else typed
	return ""


func pasted(read: Array[PackedStringArray], at: Vector2i) -> Dictionary:
	return LinePaste.place(self, read, at) if store.data != null else {}


## A paste adds no stop without a question.
func paste_question(edits: Array) -> String:
	var added := {}  # the new stop's index -> its name
	for edit: Array in edits:
		var kind: Array = _row((edit[0] as Vector2i).y)
		if kind[0] == NEW_STOP and not String(edit[1]).is_empty():
			var name := String(edit[1]) if (edit[0] as Vector2i).x == STOP else String(added.get(kind[1], ""))
			added[kind[1]] = name if not name.is_empty() else tr("Stop %s") % str(int(kind[1]) + 1)
	if added.is_empty():
		return ""
	return tr_n("What you paste has %s more stop than the line: %s. Add it to the line?", "What you paste has %s more stops than the line: %s. Add them to the line?",
		added.size()) % [Fmt.count(added.size()), ", ".join(PackedStringArray(added.values().slice(0, 5))) + (", …" if added.size() > 5 else "")]


## Stores the cells of one action as one edit: the stops, then the trips column by column, then their duties.
func apply(edits: Array) -> void:
	var data := store.data
	var new_stops: Array = stops().duplicate(true)
	var by_column := {}
	var stops_changed := false
	for edit: Array in edits:
		var cell: Vector2i = edit[0]
		var kind: Array = _row(cell.y)
		var typed := String(edit[1])
		if kind[0] == NEW_STOP and not typed.is_empty():
			while new_stops.size() <= int(kind[1]):
				new_stops.append({"stop_id": null, "name": tr("Stop %s") % str(new_stops.size() + 1), "station": null, "run_s": 0.0, "dwell_s": 0.0,
					"timing_point": false})
			stops_changed = true
		if cell.x >= FIXED:
			if not by_column.has(cell.x):
				by_column[cell.x] = []
			by_column[cell.x].append([kind, typed])
		elif int(kind[1]) >= 0 and int(kind[1]) < new_stops.size() and (kind[0] == STOP_ROW or not typed.is_empty()):
			stops_changed = true
			_set_stop(new_stops[kind[1]], cell.x, typed)
	var params := {}
	if stops_changed:
		params["lines"] = with_stops(data, line_id, direction, new_stops)
	var plan := TimetableData.plan_of(new_stops)
	var put := {}
	var order := _order.duplicate()
	var duties := {}  # trip id -> the number typed
	var refused := 0
	var columns_ := by_column.keys()
	columns_.sort()
	for column: int in columns_:
		var trip := trip_at(column)
		var is_new := trip.is_empty()
		if is_new:
			_keep_draft(column, by_column[column])
			trip = _begun(by_column[column], order, put, plan, new_stops.size())
			if trip.is_empty():
				continue
			by_column[column] = _with_draft(column, by_column[column])
		var made := _changed_trip(trip, by_column[column], plan, new_stops.size(), is_new, duties)
		if made.is_empty():
			refused += 1
			continue
		put[made["id"]] = made
		if is_new:
			order.append(made["id"])
	if stops_changed and new_stops.size() != stops().size():
		_pad_times(put, new_stops.size())
	if not put.is_empty():
		params["put_trips"] = put.values()
	var blocks := data.assigned(duties, _duty_day()) if not duties.is_empty() else []
	blocks = data.released(put, blocks)
	if not blocks.is_empty():
		params["put_blocks"] = blocks
	if refused > 0:
		said.emit(tr("A trip needs two stops at least. To take a trip out, choose its whole column and press Delete."))
	if params.is_empty():
		changed.emit(false)
		return
	_order = order
	store.edit(params)
	_make_rows()
	changed.emit(false)


## The lines of the timetable with other stops in one direction.
static func with_stops(data: TimetableData, line: String, way: int, new_stops: Array) -> Array:
	var out := data.lines.duplicate(true)
	for entry: Dictionary in out:
		if String(entry["id"]) == line:
			if not new_stops.is_empty():
				new_stops[0]["run_s"] = 0.0
			entry["directions"][way]["stops"] = new_stops
	return out


static func _set_stop(stop: Dictionary, column: int, typed: String) -> void:
	match column:
		STOP:
			if not typed.is_empty():
				stop["name"] = typed
				stop["stop_id"] = null
		RUN:
			stop["run_s"] = ClockText.parse_minutes(typed) if not typed.is_empty() else 0.0
		DWELL:
			stop["dwell_s"] = float(typed.to_int()) if not typed.is_empty() else 0.0


## What was typed in an empty column waits there for a time: a number, the days, a duty.
func _keep_draft(column: int, cells: Array) -> void:
	var draft: Dictionary = _drafts.get(column, {})
	for cell: Array in cells:
		if cell[0][0] in [NUMBER, DAYS, DUTY, VEHICLE, NOTE]:
			draft[cell[0][0]] = cell[1]
			if String(cell[1]).is_empty():
				draft.erase(cell[0][0])
	if draft.is_empty():
		_drafts.erase(column)
	else:
		_drafts[column] = draft


## The cells typed with the draft of the column before them. With one time alone the empty cells beside it say nothing: the other stops take
## the planned times.
func _with_draft(column: int, cells: Array) -> Array:
	var out: Array = []
	var draft: Dictionary = _drafts.get(column, {})
	for kind: StringName in draft:
		out.append([[kind, -1, BOTH], draft[kind]])
	_drafts.erase(column)
	var times := cells.filter(func(cell: Array) -> bool: return int(cell[0][1]) >= 0 and not String(cell[1]).is_empty()).size()
	for cell: Array in cells:
		if int(cell[0][1]) >= 0 and (times > 1 or not String(cell[1]).is_empty()):
			out.append(cell)
	return out


## A new trip from the first time typed in its column, empty when none was.
func _begun(cells: Array, order: Array[String], put: Dictionary, plan: PackedFloat64Array, stop_count: int) -> Dictionary:
	for cell: Array in cells:
		var at := ClockText.parse(cell[1]) if int(cell[0][1]) >= 0 else NAN
		if is_nan(at) or int(cell[0][1]) >= stop_count:
			continue
		var before: Dictionary = {}
		if not order.is_empty():
			before = put.get(order[-1], store.data.trips.get(order[-1], {}))
		var days: Array = [day] if not day.is_empty() else (before["day_types"] if not before.is_empty() else [store.data.day_codes()[0]])
		return TimetableData.new_trip(line_id, direction, _next_number(order, put), days, at - plan[2 * int(cell[0][1]) + 1])
	return {}


## The number after the last trip's, by the step of the last two: 2 when there is one trip, as odd numbers go one way and even ones back.
func _next_number(order: Array[String], put: Dictionary) -> int:
	if order.is_empty():
		return 1 + direction
	var last := _number(order[-1], put)
	var step := last - _number(order[-2], put) if order.size() > 1 else 2
	return last + (step if step > 0 and step <= 10 else 2)


func _number(trip_id: String, put: Dictionary) -> int:
	return int((put.get(trip_id, store.data.trips.get(trip_id, {"number": 0})) as Dictionary)["number"])


## `trip` with the cells `cells`, `[row, text]` each; empty when it would stop at fewer than two stops. The duties typed go to `duties`.
func _changed_trip(trip: Dictionary, cells: Array, plan: PackedFloat64Array, stop_count: int, is_new: bool, duties: Dictionary) -> Dictionary:
	var out := trip.duplicate()
	var times := PackedFloat64Array()
	if is_new:
		for at in plan:
			times.append(at + float(trip["departure_s"]))
	else:
		times = store.data.times_of(trip).duplicate()
		while times.size() < 2 * stop_count:
			times.append(NAN)
	var timed := is_new
	var clock := cells.filter(func(cell: Array) -> bool: return int(cell[0][1]) >= 0)
	if not is_new and trip.get("times") == null and clock.size() == 1 and int(clock[0][0][1]) == 0 and not is_nan(ClockText.parse(clock[0][1])):
		# A trip on the planned times stays on them: another departure moves it whole.
		out["departure_s"] = ClockText.parse(clock[0][1])
		cells = cells.filter(func(cell: Array) -> bool: return int(cell[0][1]) < 0)
	for cell: Array in cells:
		var kind: Array = cell[0]
		var typed := String(cell[1])
		match kind[0]:
			NUMBER:
				if not typed.is_empty():
					out["number"] = typed.to_int()
			DAYS:
				if not typed.is_empty():
					out["day_types"] = store.data.parse_days(typed)
			DUTY:
				if not (is_new and typed.is_empty()):
					duties[out["id"]] = typed
			VEHICLE:
				var found := VehicleNames.find(typed)
				out["trainset_id"] = found if not found.is_empty() else null
			NOTE:
				out["note"] = typed
			_:
				if int(kind[1]) < stop_count:
					timed = true
					times = _with_time(times, plan, int(kind[1]), int(kind[2]), typed)
	return TimetableData._store_times(out, times, plan) if timed else out


## `times` with the text of one cell: no stop for an empty one or a bar, else the departure, or the arrival. A stop that shows one time keeps
## its dwell. A time that is within six hours of the stop before only a day later is one of the next night.
static func _with_time(times: PackedFloat64Array, plan: PackedFloat64Array, stop: int, which: int, typed: String) -> PackedFloat64Array:
	var a := 2 * stop
	var at := ClockText.parse(typed)
	if is_nan(at):
		times[a] = NAN
		times[a + 1] = NAN
		return times
	var before := NAN
	for i in range(1, a, 2):
		before = times[i] if not is_nan(times[i]) else before
	if not is_nan(before) and at + DAY_S <= ClockText.DAY_END_S and absf(at + DAY_S - before) <= NIGHT_S:
		at += DAY_S  # typed 0:02 after 23:50
	var dwell := plan[a + 1] - plan[a] if is_nan(times[a]) else times[a + 1] - times[a]
	if which == ARRIVAL:
		times[a + 1] = at + dwell if is_nan(times[a + 1]) else maxf(times[a + 1], at)
		times[a] = at
		if range(stop + 1, times.size() / 2).all(func(later: int) -> bool: return is_nan(times[2 * later + 1])):
			times[a + 1] = at
	else:
		times[a] = at - dwell if which == BOTH or is_nan(times[a]) else minf(times[a], at)
		times[a + 1] = at
	return times


## The trips of the direction with times of their own get an entry for each stop that came at the end.
func _pad_times(put: Dictionary, stop_count: int) -> void:
	for trip_id in store.data.trips_on(line_id, direction):
		var trip: Dictionary = put.get(trip_id, store.data.trips[trip_id])
		if trip.get("times") != null and (trip["times"] as Array).size() < stop_count:
			var out := trip.duplicate()
			out["times"] = (trip["times"] as Array).duplicate()
			while (out["times"] as Array).size() < stop_count:
				out["times"].append(null)
			put[trip_id] = out


# --- stops and trips as a whole -----------------------------------------------------------------------------------------------------------

## Takes the trips of whole columns out.
func remove_columns(from: int, to: int) -> bool:
	if from < FIXED:
		said.emit(tr("Choose the columns of the trips to take out."))
		return true
	var gone: Array[String] = []
	for column in range(from, to + 1):
		_drafts.erase(column)
		if column - FIXED < _order.size():
			gone.append(_order[column - FIXED])
	drop_trips(gone)
	return true


func drop_trips(gone: Array[String]) -> void:
	if gone.is_empty():
		changed.emit(false)
		return
	_order = _order.filter(func(trip_id: String) -> bool: return not gone.has(trip_id))
	store.edit({"drop_trips": Array(gone)})
	_make_rows()
	changed.emit(true)


## Takes the stops of whole rows out, and their times out of the trips.
func remove_rows(from: int, to: int) -> bool:
	var gone: Array[int] = []
	for row in range(from, to + 1):
		if _rows[row][0] == STOP_ROW and not gone.has(int(_rows[row][1])):
			gone.append(int(_rows[row][1]))
	if gone.is_empty():
		return false
	if stops().size() - gone.size() < 2:
		said.emit(tr("A line needs two stops at least."))
		return true
	var left: Array = []
	for i in stops().size():
		if not gone.has(i):
			left.append((stops()[i] as Dictionary).duplicate())
	_change_stops(left, func(times: Array) -> Array:
		var out: Array = []
		for i in times.size():
			if not gone.has(i):
				out.append(times[i])
		return out)
	return true


## Puts a new stop before the stop `at`, passed by the trips that have times of their own.
func insert_stop(at: int) -> void:
	if stops().size() >= MAX_STOPS:
		said.emit(tr("A line has at most 200 stops."))
		return
	var more: Array = stops().duplicate(true)
	more.insert(at, {"stop_id": null, "name": tr("New stop"), "station": null, "run_s": 0.0, "dwell_s": 0.0, "timing_point": false})
	_change_stops(more, func(times: Array) -> Array:
		var out := times.duplicate()
		out.insert(at, null)
		return out)


## Marks the stop as a timing point, or not.
func toggle_timing_point(at: int) -> void:
	var new_stops: Array = stops().duplicate(true)
	new_stops[at]["timing_point"] = not bool(new_stops[at].get("timing_point", false))
	store.edit({"lines": with_stops(store.data, line_id, direction, new_stops)})
	changed.emit(false)


## Takes the planned times of the direction from a trip's own.
func plan_from(trip_id: String) -> void:
	var times := store.data.times_of(store.data.trips[trip_id])
	var new_stops: Array = stops().duplicate(true)
	var before := NAN
	for i in new_stops.size():
		if is_nan(times[2 * i]):
			continue
		new_stops[i]["run_s"] = maxf(times[2 * i] - before, 0.0) if not is_nan(before) else 0.0
		new_stops[i]["dwell_s"] = maxf(times[2 * i + 1] - times[2 * i], 0.0)
		before = times[2 * i + 1]
	store.edit({"lines": with_stops(store.data, line_id, direction, new_stops)})
	changed.emit(false)


## Other stops of the direction, with the trips' own times brought in step by `carry`, `(times) -> times`, and the run `run` when it is given.
func _change_stops(new_stops: Array, carry: Callable, run: Variant = null) -> void:
	var put: Array = []
	var gone: Array = []
	for trip_id in store.data.trips_on(line_id, direction):
		var trip: Dictionary = store.data.trips[trip_id]
		if trip.get("times") == null:
			continue
		var out := trip.duplicate()
		out["times"] = carry.call(trip["times"])
		var served: Array = (out["times"] as Array).filter(func(time: Variant) -> bool: return time != null)
		if served.size() < 2:
			gone.append(trip_id)
			continue
		out["departure_s"] = served[0]["departure_s"]
		put.append(out)
	var lines := with_stops(store.data, line_id, direction, new_stops)
	for line: Dictionary in lines:
		if run is Dictionary and String(line["id"]) == line_id:
			line["directions"][direction]["run"] = run
	var params := {"lines": lines}
	if not put.is_empty():
		params["put_trips"] = put
	if not gone.is_empty():
		params["drop_trips"] = gone
		_order = _order.filter(func(trip_id: String) -> bool: return not gone.has(trip_id))
	store.edit(params)
	_make_rows()
	changed.emit(true)


## Takes other stops, those of the run `run`. The trips keep the times of their own at the stops that are there by the same name.
func take_stops(new_stops: Array, run: Variant) -> void:
	var before: Array = stops().map(func(stop: Dictionary) -> String: return String(stop["name"]).to_lower())
	var same := before.size() == new_stops.size()
	var from: Array[int] = []
	var last := -1
	for i in new_stops.size():
		var at := i if same else before.find(String(new_stops[i]["name"]).to_lower(), last + 1)
		from.append(at)
		last = maxi(at, last)
	if run is Dictionary:
		run["direction"] = int(run["direction"])
	_change_stops(new_stops, func(times: Array) -> Array:
		return from.map(func(at: int) -> Variant: return times[at] if at >= 0 else null), run)


## Adds trips the backend made, and shows them behind the others.
func add_trips(trips: Array) -> void:
	var made: Array = []
	for trip: Dictionary in trips:
		made.append(TimetableData.whole(trip))
		_order.append(String(trip["id"]))
	_drafts.clear()
	store.edit({"put_trips": made})
	changed.emit(true)


## Moves trips by `by` seconds, from the stop `from_stop` on when it is not the first. False when a time would leave the day.
func shift_trips(ids: Array[String], by: float, from_stop := 0) -> bool:
	var put: Array = []
	for trip_id in ids:
		var trip: Dictionary = store.data.trips[trip_id]
		if from_stop > store.data.ends_of(trip).y:
			continue
		var times := store.data.times_of(trip).duplicate()
		for i in range(2 * from_stop, times.size()):
			if not is_nan(times[i]):
				times[i] += by
				if times[i] < 0.0 or times[i] > ClockText.DAY_END_S:
					return false
		put.append(store.data.with_times(trip, times))
	if not put.is_empty():
		store.edit({"put_trips": put})
		changed.emit(false)
	return true


## Makes a trip the other way after each of `ids`, `layover` seconds after it arrives.
func copy_back(ids: Array[String], layover: float) -> void:
	var data := store.data
	if data.stops_of(line_id, 1 - direction).is_empty():
		said.emit(tr("The line has one direction. Add the way back in the line's properties."))
		return
	var put: Array = []
	for trip_id in ids:
		var trip: Dictionary = data.trips[trip_id]
		var back := TimetableData.new_trip(line_id, 1 - direction, int(trip["number"]) + 1, (trip["day_types"] as Array).duplicate(),
			data.arrival_of(trip) + layover)
		back["trainset_id"] = trip.get("trainset_id")
		put.append(back)
	store.edit({"put_trips": put})
	said.emit(tr_n("%s trip was made in the other direction.", "%s trips were made in the other direction.", put.size()) % Fmt.count(put.size()))
	changed.emit(false)
