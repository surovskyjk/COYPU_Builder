class_name DutiesDialog
extends TimetableDialog
## Make duties… (T-311): the fewest vehicles that can run a day's trips, first in, first out at each end. The dialog says how many before
## anything is stored.

## The duties were stored, made with this layover.
signal made(layover_s: float)

var _day := ""
var _line := ""
var _layover := LineEdit.new()
var _lines := option()
var _found := {}
var _serial := 0


func _init() -> void:
	super()
	name = "DutiesDialog"
	title = tr("Make duties")
	ok_button_text = tr("Make duties")
	add_field(tr("Least layover [min]"), _layover, tr("How long a vehicle stands at an end stop at least: 3, 2.5 or 2:30"))
	add_field(tr("Lines"), _lines)
	_layover.text = "3"
	_layover.text_changed.connect(func(_text: String) -> void: read())
	_lines.item_selected.connect(func(_index: int) -> void: read())


func open(day: String, line_id: String) -> void:
	_day = day
	_line = line_id
	_lines.clear()
	_lines.add_item(tr("All lines"))
	_lines.set_item_metadata(0, "")
	if not line_id.is_empty():
		_lines.add_item(tr("Only line %s") % store.data.line_of(line_id).get("number", ""))
		_lines.set_item_metadata(1, line_id)
	_lines.select(0)
	popup_here()
	read()


## Coroutine. Asks for the duties the fields stand for and tells how many they are.
func read() -> void:
	_serial += 1
	var serial := _serial
	_found = {}
	get_ok_button().disabled = true
	refuse("")
	var layover := ClockText.parse_minutes(_layover.text)
	if is_nan(layover) or _layover.text.strip_edges().is_empty():
		tell(tr("Write minutes: 5, 2.5 or 2:30."))
		return
	var only: Array = [chosen(_lines)] if not chosen(_lines).is_empty() else []
	var found := await store.result_of("timetable.make_blocks", {"id": store.data.id, "day_type": _day, "line_ids": only, "min_layover_s": layover})
	if serial != _serial:
		return
	if found.has("error"):
		tell("")
		refuse(String(found["error"]))
		return
	_found = found
	var trips := 0
	for block: Dictionary in found["blocks"]:
		trips += (block["trips"] as Array).size()
	get_ok_button().disabled = (found["blocks"] as Array).is_empty()
	var gone := (found["replaces"] as Array).size()
	var text := tr("%s for %s on day type %s.") % [tr_n("%s duty", "%s duties", (found["blocks"] as Array).size()) % Fmt.count((found["blocks"] as Array).size()),
		tr_n("%s trip", "%s trips", trips) % Fmt.count(trips), _day]
	if gone > 0:
		text += " " + tr_n("%s duty that is there now is replaced.", "%s duties that are there now are replaced.", gone) % Fmt.count(gone)
	tell(text)


func _submit() -> bool:
	if _found.is_empty():
		return false
	store.edit({"drop_blocks": _found["replaces"], "put_blocks": _found["blocks"]}, true)
	made.emit(ClockText.parse_minutes(_layover.text))
	return true
