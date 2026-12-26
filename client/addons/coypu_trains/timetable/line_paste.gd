class_name LinePaste
extends RefCounted
## Where the cells of a table copied out of a spreadsheet belong in the line timetable (T-311). Between the trips' numbers and the first stop the
## line timetable has rows of its own, and between the stops' names and the first trip columns, so a table pasted cell by cell would land shifted.
##
## A paste is told by its first column, the names of the line's stops, and by its row of trip numbers: each time goes to its stop and its trip,
## and a number the table does not show makes a new trip. What does not fit is refused as a whole, with the reason.

const FIXED := LineSheet.FIXED
const PLAN_COLUMNS := 3
const DAYS_WORDS: Array[String] = ["runs on", "jede", "days", "dny", "day type", "druh dne"]
const DUTY_WORDS: Array[String] = ["duty", "vehicle duty", "vykon", "vozovy vykon"]
const _ACCENTS := {"á": "a", "ä": "a", "à": "a", "â": "a", "ą": "a", "č": "c", "ć": "c", "ç": "c", "ď": "d", "é": "e", "ě": "e", "è": "e", "ê": "e", "ë": "e",
	"ę": "e", "í": "i", "î": "i", "ľ": "l", "ĺ": "l", "ł": "l", "ň": "n", "ń": "n", "ó": "o", "ö": "o", "ô": "o", "ő": "o", "ř": "r", "ŕ": "r", "š": "s",
	"ś": "s", "ť": "t", "ú": "u", "ů": "u", "ü": "u", "ű": "u", "ý": "y", "ž": "z", "ź": "z", "ż": "z"}


## The cells of `read`, pasted at `at`: `{}` when they go cell by cell, `{"edits": [[cell, text]], "said": String}`, or `{"refused": String}`.
static func place(sheet: LineSheet, read: Array[PackedStringArray], at: Vector2i) -> Dictionary:
	if sheet.stops().is_empty() or read.is_empty() or read[0].size() < 2 or _lies_right(sheet, read, at):
		return _by_count(sheet, read, at)
	var stops := _stops_of(sheet, read)
	var matched := 0
	var unknown := PackedStringArray()
	for row in read.size():
		if stops[row] >= 0:
			matched += 1
		elif _is_name(read[row]):
			unknown.append(read[row][0].strip_edges())
	if matched == 0:
		if at.x >= FIXED and not unknown.is_empty():
			return {"refused": TranslationServer.translate("The line has no stop called %s, so nothing was pasted.") % unknown[0]}
		return _by_count(sheet, read, at)
	if matched < 2 and unknown.size() > matched:
		return _by_count(sheet, read, at)
	var head := _head_row(read, stops)
	var columns := _trip_columns(sheet, read, stops, head, at)
	if columns.is_empty():
		return {} if at.x < FIXED else {"refused": TranslationServer.translate("The copied cells hold no times, so nothing was pasted.")}
	if not unknown.is_empty():
		return {"refused": TranslationServer.translate("The line has no stop called %s, so nothing was pasted. Add the stop first, or leave its row out.") % ", ".join(unknown.slice(0, 5))}
	return _by_names(sheet, read, stops, head, columns)


## A name without case, accents and doubled spaces.
static func plain(text: String) -> String:
	var out := ""
	for mark in " ".join(text.strip_edges().to_lower().split(" ", false)):
		out += String(_ACCENTS.get(mark, mark))
	return out


## Whether the names pasted are those that stand there already, as in a copy of this very table.
static func _lies_right(sheet: LineSheet, read: Array[PackedStringArray], at: Vector2i) -> bool:
	if at.x != 0:
		return false
	var same := 0
	for row in read.size():
		if at.y + row >= sheet.rows():
			break
		if plain(read[row][0]) != plain(sheet.text(Vector2i(0, at.y + row))):
			return false
		same += int(not read[row][0].strip_edges().is_empty())
	return same > 0


## The stop each row is for, or -1. Two stops of one name are told apart by their order.
static func _stops_of(sheet: LineSheet, read: Array[PackedStringArray]) -> PackedInt32Array:
	var names: Array = sheet.stops().map(func(stop: Dictionary) -> String: return plain(String(stop["name"])))
	var out := PackedInt32Array()
	var last := -1
	for row in read:
		var name := plain(row[0])
		var found := names.find(name, last + 1) if not name.is_empty() else -1
		if found < 0 and not name.is_empty():
			found = names.find(name)
		if found >= 0:
			last = found
		out.append(found)
	return out


## Whether a row starts with a text that can only be a stop's name: it has a time, and its text is no number, time or label.
static func _is_name(row: PackedStringArray) -> bool:
	var text := plain(row[0])
	if text.is_empty() or text.is_valid_float() or not is_nan(ClockText.parse(text)) or DAYS_WORDS.has(text) or DUTY_WORDS.has(text):
		return false
	return Array(row).slice(1).any(func(cell: String) -> bool: return is_clock(cell))


## Whether a text is a time as timetables have it, and not a small number.
static func is_clock(text: String) -> bool:
	var body := text.strip_edges()
	return body.length() >= 3 and not is_nan(ClockText.parse(body))


static func _is_number(text: String) -> bool:
	var body := text.strip_edges()
	return not body.is_empty() and body.is_valid_int() and body.to_int() >= 0


## The row of the trips' numbers above the first stop, or -1: the one with the most whole numbers.
static func _head_row(read: Array[PackedStringArray], stops: PackedInt32Array) -> int:
	var best := -1
	var most := 0
	for row in read.size():
		if stops[row] >= 0:
			break
		var count := Array(read[row]).slice(1).filter(_is_number).size()
		if count >= most and count > 0:
			best = row
			most = count
	return best


## The table's column for each column of the paste that holds a trip.
static func _trip_columns(sheet: LineSheet, read: Array[PackedStringArray], stops: PackedInt32Array, head: int, at: Vector2i) -> Dictionary:
	var out := {}
	var new_column := FIXED + sheet.trip_ids().size()
	if head >= 0:
		for x in range(1, read[head].size()):
			if not _is_number(read[head][x]):
				continue
			var column := sheet.column_numbered(read[head][x].strip_edges().to_int())
			if column < 0 or out.values().has(column):
				column = new_column
				new_column += 1
			out[x] = column
		return out
	var next := maxi(at.x, FIXED)
	for x in range(1, read[0].size()):
		var filled := 0
		var clocks := 0
		for row in read.size():
			var cell := read[row][x].strip_edges()
			if stops[row] < 0 or cell.is_empty():
				continue
			filled += 1
			var is_time := is_clock(cell) and (x >= PLAN_COLUMNS or ClockText.parse(cell) >= 10800.0)
			clocks += int(is_time or ClockText.is_passed(cell))
		if clocks * 2 > filled:
			out[x] = next
			next += 1
	return out


static func _by_names(sheet: LineSheet, read: Array[PackedStringArray], stops: PackedInt32Array, head: int, columns: Dictionary) -> Dictionary:
	var cells := {}  # cell -> text; a stop's second row, its departure, comes after its first and stays
	var stop := -1
	for row in read.size():
		var target := -1
		var label := plain(read[row][0])
		if stops[row] >= 0:
			stop = stops[row]
			target = sheet.row_of(stop)
		elif row == head:
			target = sheet.row_of_kind(LineSheet.NUMBER)
		elif DAYS_WORDS.has(label):
			target = sheet.row_of_kind(LineSheet.DAYS)
		elif DUTY_WORDS.has(label):
			target = sheet.row_of_kind(LineSheet.DUTY)
		elif label.is_empty() and stop >= 0 and Array(read[row]).any(is_clock):
			target = sheet.row_of(stop)
		if target < 0:
			continue
		for x: int in columns:
			cells[Vector2i(columns[x], target)] = read[row][x].strip_edges()
	var edits: Array = cells.keys().map(func(cell: Vector2i) -> Array: return [cell, cells[cell]])
	var told := ""
	if head >= 0:
		told = TranslationServer.translate_plural("%s trip was pasted by its number and the names of the stops.",
			"%s trips were pasted by their numbers and the names of the stops.", columns.size()) % Fmt.count(columns.size())
	return {"edits": edits, "said": told}


## Trip numbers with the times of every stop right below them, without a column of names, pasted at the numbers' row.
static func _by_count(sheet: LineSheet, read: Array[PackedStringArray], at: Vector2i) -> Dictionary:
	var rows := read.filter(func(row: PackedStringArray) -> bool: return Array(row).any(func(cell: String) -> bool: return not cell.strip_edges().is_empty()))
	if at.y != sheet.row_of_kind(LineSheet.NUMBER) or at.x < FIXED or rows.size() < 2:
		return {}
	var numbers: Array = Array(rows[0]).filter(func(cell: String) -> bool: return not cell.strip_edges().is_empty())
	var second: Array = Array(rows[1]).filter(func(cell: String) -> bool: return not cell.strip_edges().is_empty())
	var are_days := second.all(func(cell: String) -> bool: return not sheet.store.data.parse_days(cell).is_empty())
	if numbers.is_empty() or not numbers.all(_is_number) or are_days or not second.any(is_clock):
		return {}
	if rows.size() - 1 != sheet.stops().size():
		return {"refused": TranslationServer.translate("The copied cells have %s rows of times and the line has %s stops, so nothing was pasted. Copy the names of the stops too.") \
			% [Fmt.count(rows.size() - 1), Fmt.count(sheet.stops().size())]}
	var edits: Array = []
	for row in rows.size():
		var target := at.y if row == 0 else sheet.row_of(row - 1)
		for x in (rows[row] as PackedStringArray).size():
			edits.append([Vector2i(at.x + x, target), rows[row][x].strip_edges()])
	return {"edits": edits, "said": ""}
