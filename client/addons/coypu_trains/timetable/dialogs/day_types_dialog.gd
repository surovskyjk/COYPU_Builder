class_name DayTypesDialog
extends TimetableDialog
## The day types of a timetable (T-311): their codes, as the tables show them, and their names. Another code goes into the trips and duties of
## the day type with it.

var _rows := VBoxContainer.new()
var _list: Array[Dictionary] = []  # {box, code, name, was}
var _add := Button.new()


func _init() -> void:
	super()
	name = "DayTypesDialog"
	title = tr("Day types")
	ok_button_text = tr("Apply")
	_add.text = tr("Add a day type")
	_add.size_flags_horizontal = Control.SIZE_SHRINK_BEGIN
	_add.pressed.connect(func() -> void: add_row("", "", ""))
	for control: Control in [_rows, _add]:
		_body.add_child(control)
		_body.move_child(control, _told.get_index())


## The day types a new timetable begins with.
static func usual() -> Array:
	return [{"code": TranslationServer.translate("W", "day type"), "name": TranslationServer.translate("Working days")},
		{"code": TranslationServer.translate("Sa", "day type"), "name": TranslationServer.translate("Saturday")},
		{"code": TranslationServer.translate("Su", "day type"), "name": TranslationServer.translate("Sunday and holidays")}]


func open() -> void:
	for row in _list:
		(row["box"] as Node).queue_free()
	_list.clear()
	for day: Dictionary in store.data.day_types:
		add_row(String(day["code"]), String(day.get("name", "")), String(day["code"]))
	popup_here()


func add_row(code: String, text: String, was: String) -> Dictionary:
	var box := HBoxContainer.new()
	box.add_theme_constant_override(&"separation", 6)
	var row := {"box": box, "code": LineEdit.new(), "name": LineEdit.new(), "was": was}
	row["code"].text = code
	row["code"].max_length = 8
	row["code"].placeholder_text = tr("Code")
	row["code"].custom_minimum_size.x = 80.0
	row["name"].text = text
	row["name"].max_length = 80
	row["name"].placeholder_text = tr("Name")
	row["name"].size_flags_horizontal = Control.SIZE_EXPAND_FILL
	var remove := Button.new()
	remove.text = "×"
	remove.tooltip_text = tr("Remove this day type")
	remove.pressed.connect(func() -> void:
		_list.erase(row)
		box.queue_free())
	for control: Control in [row["code"], row["name"], remove]:
		box.add_child(control)
	_rows.add_child(box)
	_list.append(row)
	return row


func _submit() -> bool:
	var days: Array = []
	var now := {}  # code before -> code now
	for row in _list:
		var code := String(row["code"].text).strip_edges()
		if code.is_empty() or code.contains(" ") or code.contains(",") or code.contains(";") or code.contains("|"):
			refuse(tr("A day type's code has 1 to 8 characters, with no space, comma or bar."))
			return false
		if days.any(func(day: Dictionary) -> bool: return String(day["code"]).to_lower() == code.to_lower()):
			refuse(tr("The code %s is there twice.") % code)
			return false
		days.append({"code": code, "name": String(row["name"].text).strip_edges()})
		if not String(row["was"]).is_empty():
			now[row["was"]] = code
	if days.is_empty():
		refuse(tr("A timetable needs a day type."))
		return false
	var put_trips: Array = []
	var put_blocks: Array = []
	var drop_blocks: Array = []
	var alone := 0
	for trip_id: String in store.data.trips:
		var trip: Dictionary = store.data.trips[trip_id]
		var codes: Array = []
		for code: String in trip["day_types"]:
			if now.has(code):
				codes.append(now[code])
		alone += int(codes.is_empty())
		if codes != trip["day_types"]:
			var out := trip.duplicate()
			out["day_types"] = codes
			put_trips.append(out)
	if alone > 0:
		refuse(tr_n("%s trip runs on no other day than one removed here. Give it another day first.",
			"%s trips run on no other day than one removed here. Give them another day first.", alone) % Fmt.count(alone))
		return false
	for block_id: String in store.data.blocks:
		var block: Dictionary = store.data.blocks[block_id]
		var code := String(block["day_type"])
		if not now.has(code):
			drop_blocks.append(block_id)
		elif now[code] != code:
			var out := block.duplicate()
			out["day_type"] = now[code]
			put_blocks.append(out)
	if days == store.data.day_types:
		return true
	store.edit({"day_types": days, "put_trips": put_trips, "put_blocks": put_blocks, "drop_blocks": drop_blocks}, true)
	return true
