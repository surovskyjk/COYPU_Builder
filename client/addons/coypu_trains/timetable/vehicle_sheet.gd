class_name VehicleSheet
extends SheetModel
## The vehicle timetable as a table (T-311): every duty of one day type with its trips below it, then the trips in no duty. A duty's own row has
## its number, its vehicle and the times it leaves the depot and is back.
##
## A trip goes to another duty by typing that duty's number in its row, or by dragging the row's head onto the duty. A number no duty has makes
## one. The rows are put in order after every change; the cursor stays with its trip.

const DUTY := 0
const TRIP := 1
const LINE := 2
const FROM := 3
const DEPARTS := 4
const TO := 5
const ARRIVES := 6
const LAYOVER := 7
const VEHICLE := 8
const NOTE := 9
const COLUMNS := 10
const WIDTHS: Array[float] = [64.0, 70.0, 44.0, 122.0, 62.0, 122.0, 62.0, 62.0, 110.0, 130.0]

const BLOCK_ROW := &"block"
const TRIP_ROW := &"trip"
const FREE_ROW := &"free"
const NEW_ROW := &"new"

var store: TimetableStore
var day := ""

var _rows: Array = []  # [kind, id of the duty or the trip, id of the trip's duty]
var _where := {}  # "kind|id" -> row
var _marks := {}  # "kind|id" -> mark
var _count_free := 0


func _init(from: TimetableStore) -> void:
	store = from


func show_day(new_day: String) -> void:
	day = new_day
	arrange()


func arrange() -> void:
	_make_rows()
	mark_issues()
	changed.emit(true)


func _make_rows() -> void:
	_rows = []
	_where.clear()
	_count_free = 0
	var data := store.data
	if data == null or day.is_empty():
		return
	for block_id in data.blocks_on(day):
		_rows.append([BLOCK_ROW, block_id, block_id])
		for trip_id: String in data.blocks[block_id]["trips"]:
			if data.trips.has(trip_id):
				_rows.append([TRIP_ROW, trip_id, block_id])
	_rows.append([NEW_ROW, "", ""])
	var free: Array[String] = []
	for trip_id: String in data.trips:
		if (data.trips[trip_id]["day_types"] as Array).has(day) and data.block_of(trip_id, day).is_empty():
			free.append(trip_id)
	_count_free = free.size()
	if not free.is_empty():
		_rows.append([FREE_ROW, "", ""])
		for trip_id in data.sorted_trips(free):
			_rows.append([TRIP_ROW, trip_id, ""])
	for row in _rows.size():
		_where["%s|%s" % [_rows[row][0], _rows[row][1]]] = row


func free_count() -> int:
	return _count_free


func row_of_trip(trip_id: String) -> int:
	return int(_where.get("%s|%s" % [TRIP_ROW, trip_id], -1))


func row_of_block(block_id: String) -> int:
	return int(_where.get("%s|%s" % [BLOCK_ROW, block_id], -1))


# --- the table's shape --------------------------------------------------------------------------------------------------------------------

func rows() -> int:
	return _rows.size()


func columns() -> int:
	return COLUMNS if not _rows.is_empty() else 0


func frozen_columns() -> int:
	return 2


func column_width(column: int) -> float:
	return WIDTHS[column]


func column_title(column: int) -> String:
	return [tr("Duty", "timetable"), tr("Trip", "timetable"), tr("Line", "timetable"), tr("From", "timetable"), tr("Departs"),
		tr("To", "timetable"), tr("Arrives"), tr("Layover"), tr("Vehicle"), tr("Note")][column]


func row_title(row: int) -> String:
	return {TRIP_ROW: "≡", NEW_ROW: "+"}.get(_rows[row][0], "")


func key_of(cell: Vector2i) -> Array:
	return [cell.x, "%s|%s" % [_rows[cell.y][0], _rows[cell.y][1]], cell.y] if cell.y < _rows.size() else [cell.x, "", cell.y]


func find(key: Array) -> Vector2i:
	return Vector2i(key[0], int(_where.get(key[1], key[2])))


# --- what a cell shows --------------------------------------------------------------------------------------------------------------------

func text(cell: Vector2i) -> String:
	var row: Array = _rows[cell.y]
	match row[0]:
		BLOCK_ROW:
			return _block_text(store.data.blocks[row[1]], cell.x)
		TRIP_ROW:
			return _trip_text(store.data.trips[row[1]], String(row[2]), cell.x)
		FREE_ROW:
			return tr("no duty") if cell.x == DUTY else (tr_n("%s trip", "%s trips", _count_free) % Fmt.count(_count_free) if cell.x == TRIP else "")
	return ""


func _block_text(block: Dictionary, column: int) -> String:
	match column:
		DUTY:
			return String(block["number"])
		TRIP:
			var held := (block["trips"] as Array).size()
			return tr_n("%s trip", "%s trips", held) % Fmt.count(held)
		FROM, TO:
			return tr("depot")
		DEPARTS:
			return _clock(block.get("pull_out_s"))
		ARRIVES:
			return _clock(block.get("pull_in_s"))
		LAYOVER:
			return tr("%s h") % ClockText.text(span_of(block)) if not (block["trips"] as Array).is_empty() else ""
		VEHICLE:
			return VehicleNames.name_of(block.get("trainset_id"))
		NOTE:
			return String(block.get("note", ""))
	return ""


static func _clock(value: Variant) -> String:
	return ClockText.text(float(value)) if value != null else ""


## How long a duty lasts, from the depot, or its first departure, to the depot or its last arrival [s].
func span_of(block: Dictionary) -> float:
	var held: Array = (block["trips"] as Array).filter(func(trip_id: String) -> bool: return store.data.trips.has(trip_id))
	if held.is_empty():
		return 0.0
	var from: float = float(block["pull_out_s"]) if block.get("pull_out_s") != null else store.data.departure_of(store.data.trips[held[0]])
	var to: float = float(block["pull_in_s"]) if block.get("pull_in_s") != null else store.data.arrival_of(store.data.trips[held[-1]])
	return maxf(to - from, 0.0)


func _trip_text(trip: Dictionary, block_id: String, column: int) -> String:
	var data := store.data
	match column:
		DUTY:
			return String(data.blocks[block_id]["number"]) if not block_id.is_empty() else ""
		TRIP:
			return str(int(trip["number"]))
		LINE:
			return String(data.line_of(String(trip["line_id"])).get("number", ""))
		FROM:
			return data.stop_name(trip, data.ends_of(trip).x)
		DEPARTS:
			return ClockText.text(data.departure_of(trip))
		TO:
			return data.stop_name(trip, data.ends_of(trip).y)
		ARRIVES:
			return ClockText.text(data.arrival_of(trip))
		LAYOVER:
			var layover := layover_after(trip, block_id)
			if is_nan(layover):
				return ""
			return ("−" if layover < 0.0 else "") + ClockText.minutes_text(absf(layover))
		VEHICLE:
			return VehicleNames.name_of(trip.get("trainset_id"))
		NOTE:
			return String(trip.get("note", ""))
	return ""


## The time from a trip's arrival to the departure of the next one of its duty [s], NAN after the last.
func layover_after(trip: Dictionary, block_id: String) -> float:
	if block_id.is_empty():
		return NAN
	var held: Array = store.data.blocks[block_id]["trips"]
	var at := held.find(trip["id"])
	if at < 0 or at + 1 >= held.size() or not store.data.trips.has(held[at + 1]):
		return NAN
	return store.data.departure_of(store.data.trips[held[at + 1]]) - store.data.arrival_of(trip)


func look(cell: Vector2i) -> int:
	var out := LOOK_CENTRE if cell.x in [LINE, DEPARTS, ARRIVES, LAYOVER] else LOOK_PLAIN
	match _rows[cell.y][0]:
		BLOCK_ROW:
			return out | LOOK_SHADED | (LOOK_BOLD if cell.x in [DUTY, DEPARTS, ARRIVES] else LOOK_PLAIN) \
				| (LOOK_MUTED if cell.x in [TRIP, FROM, TO, LAYOVER] else LOOK_PLAIN)
		FREE_ROW:
			return out | LOOK_SHADED | LOOK_MUTED
		NEW_ROW:
			return out
	return out | (LOOK_MUTED if cell.x == DUTY else LOOK_PLAIN)


func tip(cell: Vector2i) -> String:
	var row: Array = _rows[cell.y]
	var lines := PackedStringArray()
	match row[0]:
		NEW_ROW:
			return tr("Type a number to add a duty")
		TRIP_ROW:
			if cell.x == DUTY:
				lines.append(tr("The number of the trip's duty. Another number moves the trip, no number takes it out."))
			elif cell.x == LAYOVER and not text(cell).is_empty():
				lines.append(tr("Minutes until the next trip of the duty departs"))
			else:
				lines.append(tr("Trip %s") % text(Vector2i(TRIP, cell.y)))
				lines.append("%s %s → %s %s" % [text(Vector2i(FROM, cell.y)), text(Vector2i(DEPARTS, cell.y)), text(Vector2i(TO, cell.y)),
					text(Vector2i(ARRIVES, cell.y))])
		BLOCK_ROW:
			if cell.x == LAYOVER:
				lines.append(tr("The duty's length"))
			elif cell.x == DEPARTS:
				lines.append(tr("When the vehicle leaves the depot"))
			elif cell.x == ARRIVES:
				lines.append(tr("When the vehicle is back in the depot"))
			else:
				lines.append(text(cell))
		_:
			return text(cell)
	for issue: Dictionary in store.issues():
		if _issue_key(issue) == "%s|%s" % [row[0], row[1]] and issue.get("day_type") in [null, day]:
			lines.append(Messages.text(String(issue["key"]), issue.get("args", {}), String(issue.get("message", ""))))
	return "\n".join(lines).strip_edges()


static func _issue_key(issue: Dictionary) -> String:
	if issue.get("trip_id") != null:
		return "%s|%s" % [TRIP_ROW, issue["trip_id"]]
	return "%s|%s" % [BLOCK_ROW, issue["block_id"]] if issue.get("block_id") != null else ""


func mark(cell: Vector2i) -> int:
	if cell.x != (DUTY if _rows[cell.y][0] == BLOCK_ROW else TRIP) or _marks.is_empty():
		return MARK_NONE
	return _marks.get("%s|%s" % [_rows[cell.y][0], _rows[cell.y][1]], MARK_NONE)


func mark_issues() -> void:
	_marks.clear()
	for issue: Dictionary in store.issues():
		var key := _issue_key(issue)
		if not key.is_empty() and issue.get("day_type") in [null, day]:
			_marks[key] = maxi(int(_marks.get(key, MARK_NONE)), LineSheet.mark_of(String(issue["severity"])))


# --- what a cell takes --------------------------------------------------------------------------------------------------------------------

func is_editable(cell: Vector2i) -> bool:
	if cell.y >= _rows.size():
		return false
	match _rows[cell.y][0]:
		BLOCK_ROW:
			return cell.x in [DUTY, DEPARTS, ARRIVES, VEHICLE, NOTE]
		TRIP_ROW:
			return cell.x in [DUTY, TRIP, DEPARTS, VEHICLE, NOTE]
	return _rows[cell.y][0] == NEW_ROW and cell.x == DUTY


func problem(cell: Vector2i, typed: String) -> String:
	var kind: StringName = _rows[cell.y][0]
	match cell.x:
		DUTY:
			if typed.length() > 12:
				return tr("A duty's number has at most 12 characters.")
			if kind == BLOCK_ROW and typed.is_empty():
				return tr("A duty needs a number. To take the duty out, choose its whole row and press Delete.")
			if kind != TRIP_ROW and not typed.is_empty() and not store.data.block_numbered(typed, day) in ["", _rows[cell.y][1]]:
				return tr("There is a duty %s already.") % typed
		TRIP:
			if not typed.is_valid_int() or typed.to_int() < 0 or typed.to_int() > LineSheet.MAX_NUMBER:
				return tr("A trip's number is a whole number, for example 105.")
		DEPARTS, ARRIVES:
			if is_nan(ClockText.parse(typed)) and not (kind == BLOCK_ROW and typed.is_empty()):
				if typed.is_empty():
					return tr("A time is missing. Write 6:30, 6.30 or 630, up to 30:00 for the night after.")
				return tr("%s is no time. Write 6:30, 6.30 or 630, up to 30:00 for the night after.") % typed
		VEHICLE:
			if not typed.is_empty() and VehicleNames.find(typed).is_empty():
				return tr("The project has no vehicle of this name.")
		NOTE:
			if typed.length() > LineSheet.NOTE_MAX:
				return tr("A note has at most 200 characters.")
	return ""


func is_relative(typed: String) -> bool:
	return ClockText.is_shift(typed)


func shifted(cell: Vector2i, typed: String) -> String:
	var at := ClockText.parse(text(cell)) if cell.x in [DEPARTS, ARRIVES] else NAN
	if is_nan(at):
		return ""
	var moved := at + ClockText.parse_shift(typed)
	return ClockText.text(moved) if moved >= 0.0 else typed


## Stores the cells of one action as one edit.
func apply(edits: Array) -> void:
	var data := store.data
	var trips := {}
	var blocks := {}
	var numbers := {}
	for edit: Array in edits:
		var row: Array = _rows[edit[0].y]
		var typed := String(edit[1])
		match row[0]:
			NEW_ROW:
				if not typed.is_empty():
					var fresh := TimetableData.new_block(typed, day)
					blocks[fresh["id"]] = fresh
			BLOCK_ROW:
				if not blocks.has(row[1]):
					blocks[row[1]] = (data.blocks[row[1]] as Dictionary).duplicate(true)
				_set_block(blocks[row[1]], edit[0].x, typed)
			TRIP_ROW:
				if edit[0].x == DUTY:
					numbers[row[1]] = typed
					continue
				if not trips.has(row[1]):
					trips[row[1]] = (data.trips[row[1]] as Dictionary).duplicate()
				_set_trip(trips[row[1]], edit[0].x, typed)
	var params := {}
	if not trips.is_empty():
		params["put_trips"] = trips.values()
	if not blocks.is_empty() and not numbers.is_empty():
		store.edit({"put_blocks": blocks.values()})  # the numbers below are read against the duties as they are named now
		blocks = {}
	var put := data.assigned(numbers, day) if not numbers.is_empty() else blocks.values()
	if not put.is_empty():
		params["put_blocks"] = put
	if params.is_empty():
		return
	store.edit(params)
	_make_rows()
	changed.emit(true)


static func _set_block(block: Dictionary, column: int, typed: String) -> void:
	match column:
		DUTY:
			block["number"] = typed
		DEPARTS:
			block["pull_out_s"] = ClockText.parse(typed) if not typed.is_empty() else null
		ARRIVES:
			block["pull_in_s"] = ClockText.parse(typed) if not typed.is_empty() else null
		_:
			_set_common(block, column, typed)


func _set_trip(trip: Dictionary, column: int, typed: String) -> void:
	match column:
		TRIP:
			trip["number"] = typed.to_int()
		DEPARTS:
			TimetableData.shift(trip, ClockText.parse(typed) - float(trip["departure_s"]))
		_:
			_set_common(trip, column, typed)


static func _set_common(part: Dictionary, column: int, typed: String) -> void:
	if column == VEHICLE:
		var found := VehicleNames.find(typed)
		part["trainset_id"] = found if not found.is_empty() else null
	elif column == NOTE:
		part["note"] = typed


## Delete on whole rows: a duty goes and its trips stay, and a trip leaves its duty.
func remove_rows(from: int, to: int) -> bool:
	var gone: Array = []
	var numbers := {}
	for row in range(from, to + 1):
		if _rows[row][0] == BLOCK_ROW:
			gone.append(_rows[row][1])
	for row in range(from, to + 1):
		if _rows[row][0] == TRIP_ROW and not String(_rows[row][2]).is_empty() and not gone.has(_rows[row][2]):
			numbers[_rows[row][1]] = ""
	if gone.is_empty() and numbers.is_empty():
		said.emit(tr("A trip in no duty is taken out in the line timetable."))
		return true
	var params := {}
	if not gone.is_empty():
		params["drop_blocks"] = gone
	if not numbers.is_empty():
		params["put_blocks"] = store.data.assigned(numbers, day)
	store.edit(params)
	_make_rows()
	changed.emit(true)
	return true


# --- dragging -----------------------------------------------------------------------------------------------------------------------------

func can_drag(row: int) -> bool:
	return _rows[row][0] == TRIP_ROW


func can_drop(from: int, to: int, at: int) -> bool:
	if at >= from and at <= to:
		return false
	return range(from, to + 1).any(func(row: int) -> bool: return _rows[row][0] == TRIP_ROW)


## The dragged trips go to the duty of the row `at`, to a new one on the empty row, or to none among the trips without a duty.
func drop(from: int, to: int, at: int) -> void:
	var number := ""
	match _rows[at][0]:
		NEW_ROW:
			number = store.data.free_block_number(day)
		BLOCK_ROW, TRIP_ROW:
			number = String(store.data.blocks[_rows[at][2]]["number"]) if not String(_rows[at][2]).is_empty() else ""
	var numbers := {}
	for row in range(from, to + 1):
		if _rows[row][0] == TRIP_ROW:
			numbers[_rows[row][1]] = number
	var put := store.data.assigned(numbers, day)
	if put.is_empty():
		return
	store.edit({"put_blocks": put})
	_make_rows()
	changed.emit(true)
