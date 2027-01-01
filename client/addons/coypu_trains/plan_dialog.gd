class_name PlanDialog
extends ConfirmationDialog
## Make a plan… and Edit… (T-295). Making a plan asks for a run each way, the time between departures and the number of trains; editing one
## lists its services, each a run with its first departure, its repeat and its colour. OK sends one `run_plan.set`, one undo step. A refusal
## is shown in the dialog, which stays open.

## The plan `plan_id` was stored.
signal stored(plan_id: String)

const WIDTH_PX := 620
const ROWS_H := 210.0
const DEFAULT_INTERVAL_S := 600.0
const DEFAULT_TRAINS := 4
const NO_RUN := ""

## `(method, params) -> IpcEnvelope`, a coroutine.
var requester := Callable()

var _runs: Array = []  # [run id, label, direction], the runs that can be services
var _plan_id := ""
var _busy := false
var _name := LineEdit.new()
var _headway := NumberField.new()
var _quick := GridContainer.new()
var _forward := _option()
var _reverse := _option()
var _interval := NumberField.new()
var _trains := NumberField.new()
var _services := VBoxContainer.new()
var _scroll := ScrollContainer.new()
var _add := Button.new()
var _error := Label.new()
var _rows: Array[Dictionary] = []  # {box, run, departure, trains, repeat, colour, name}


func _init() -> void:
	name = "PlanDialog"
	exclusive = false
	dialog_hide_on_ok = false
	cancel_button_text = tr("Cancel")
	min_size = Vector2i(WIDTH_PX, 0)
	var body := VBoxContainer.new()
	body.add_theme_constant_override(&"separation", 8)
	add_child(body)
	var head := GridContainer.new()
	head.columns = 4
	head.add_theme_constant_override(&"h_separation", 10)
	head.add_child(_label(tr("Name")))
	_name.max_length = 80
	_name.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	head.add_child(_name)
	head.add_child(_label(tr("Mark followers under [s]")))
	_bound(_headway, 0.0, 3600.0, 120.0)
	_headway.tooltip_text = tr("The diagram marks a train that runs closer than this behind another one on the same track.")
	head.add_child(_headway)
	body.add_child(head)
	_quick.columns = 2
	_quick.add_theme_constant_override(&"h_separation", 10)
	_bound(_interval, 1.0, 86400.0, DEFAULT_INTERVAL_S)
	_bound(_trains, 1.0, 150.0, DEFAULT_TRAINS)
	for row: Array in [[tr("Forward run"), _forward], [tr("Reverse run"), _reverse], [tr("Time between departures [s]"), _interval],
			[tr("Trains each way"), _trains]]:
		_quick.add_child(_label(row[0]))
		(row[1] as Control).size_flags_horizontal = Control.SIZE_EXPAND_FILL
		_quick.add_child(row[1])
	body.add_child(_quick)
	_scroll.custom_minimum_size.y = ROWS_H
	_scroll.horizontal_scroll_mode = ScrollContainer.SCROLL_MODE_DISABLED
	_services.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_scroll.add_child(_services)
	body.add_child(_scroll)
	_add.text = tr("Add a service")
	_add.size_flags_horizontal = Control.SIZE_SHRINK_BEGIN
	_add.pressed.connect(func() -> void: add_row({}))
	body.add_child(_add)
	_error.theme_type_variation = &"ErrorLabel"
	_error.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_error.custom_minimum_size.x = WIDTH_PX - 40.0
	_error.visible = false
	body.add_child(_error)
	confirmed.connect(func() -> void: submit())


# --- what is sent (pure; unit-tested) -----------------------------------------------------------------------------------------------------

## The services of a quick plan: `trains` trains of each run given, one every `interval_s` seconds from both ends, the first at 0.
static func quick_services(forward_run: String, reverse_run: String, interval_s: float, trains: int) -> Array:
	var out: Array = []
	for run: Array in [[forward_run, TranslationServer.translate("Forward")], [reverse_run, TranslationServer.translate("Reverse")]]:
		if String(run[0]).is_empty():
			continue
		var service := {"run_id": run[0], "departure_s": 0.0, "trains": trains, "name": run[1]}
		if trains > 1:
			service["repeat_s"] = interval_s
		out.append(service)
	return out


## A name no plan of `taken` has: "Plan 1", "Plan 2" and on.
static func free_name(taken: PackedStringArray) -> String:
	var number := 1
	while taken.has(TranslationServer.translate("Plan %s") % Fmt.count(number)):
		number += 1
	return TranslationServer.translate("Plan %s") % Fmt.count(number)


# --- opening ------------------------------------------------------------------------------------------------------------------------------

## Asks for a new plan from `runs` (`run.list`'s summaries). `taken` are the names in use.
func make_plan(runs: Array, taken: PackedStringArray) -> void:
	_plan_id = ""
	title = tr("Make a plan")
	ok_button_text = tr("Make")
	_show_runs(runs)
	_name.text = free_name(taken)
	_headway.set_value(120.0)
	for pick: Array in [[_forward, 1], [_reverse, -1]]:
		var button: OptionButton = pick[0]
		button.clear()
		button.add_item(tr("None", "run"))
		button.set_item_metadata(0, NO_RUN)
		for run: Array in _runs:
			if int(run[2]) == int(pick[1]):
				DataText.add_item(button, run[1])
				button.set_item_metadata(button.item_count - 1, run[0])
		button.select(1 if button.item_count > 1 else 0)
		button.tooltip_text = button.get_item_text(button.selected)
	_show_parts(true)


## Edits the plan of `entry` (a `run_plan.list` entry).
func edit_plan(entry: Dictionary, runs: Array) -> void:
	_plan_id = String(entry["id"])
	title = tr("Edit the plan")
	ok_button_text = tr("Apply")
	_show_runs(runs)
	var plan: Dictionary = entry["plan"]
	_name.text = String(plan["name"])
	_headway.set_value(float(plan["headway_s"]))
	for row: Dictionary in _rows:
		(row["box"] as Node).queue_free()
	_rows.clear()
	for index in (plan["services"] as Array).size():
		var service: Dictionary = (plan["services"][index] as Dictionary).duplicate()
		var now: Variant = (entry["runs"][index] as Dictionary).get("run_id")
		if now is String:
			service["run_id"] = now
		add_row(service)
	_show_parts(false)


func _show_parts(quick: bool) -> void:
	_quick.visible = quick
	_scroll.visible = not quick
	_add.visible = not quick
	_error.visible = false
	reset_size()
	if is_inside_tree():
		popup_centered(Vector2i(WIDTH_PX, 0))


func _show_runs(runs: Array) -> void:
	_runs = []
	for summary: Dictionary in runs:
		if summary.get("alignment_id") is String and summary.get("trainset_id") is String:
			_runs.append([String(summary["run_id"]), PlanText.run_label(summary), int(summary.get("direction", 1))])


## Adds a service's row, from its `PlanServiceDTO` or, when empty, for the first run.
func add_row(service: Dictionary) -> void:
	var box := HBoxContainer.new()
	box.add_theme_constant_override(&"separation", 6)
	var row := {"box": box, "run": _option(), "departure": NumberField.new(), "trains": NumberField.new(), "repeat": NumberField.new(),
		"colour": ColorPickerButton.new(), "name": String(service.get("name", ""))}
	var pick: OptionButton = row["run"]
	pick.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	var wanted := String(service.get("run_id", ""))
	for run: Array in _runs:
		pick.add_item(run[1])
		pick.set_item_metadata(pick.item_count - 1, run[0])
		if run[0] == wanted:
			pick.select(pick.item_count - 1)
	if not wanted.is_empty() and (pick.selected < 0 or String(pick.get_selected_metadata()) != wanted):
		pick.add_item(tr("A run that is not computed now"))
		pick.set_item_metadata(pick.item_count - 1, wanted)
		pick.select(pick.item_count - 1)
	pick.tooltip_text = pick.get_item_text(pick.selected) if pick.selected >= 0 else ""
	var repeat: Variant = service.get("repeat_s")
	_bound(row["departure"], 0.0, 86400.0, float(service.get("departure_s", 0.0)))
	_bound(row["trains"], 1.0, 300.0, float(service.get("trains", 1)))
	_bound(row["repeat"], 1.0, 86400.0, float(repeat) if repeat != null else DEFAULT_INTERVAL_S)
	var colour: ColorPickerButton = row["colour"]
	colour.color = Color(String(service["colour"])) if service.get("colour") is String else Color(0.12, 0.47, 0.71)
	colour.edit_alpha = false
	colour.custom_minimum_size = Vector2(30.0, 0.0)
	colour.tooltip_text = tr("The service's colour in the diagram. The first two colours follow the look of the app.")
	var remove := Button.new()
	remove.text = "×"
	remove.tooltip_text = tr("Remove this service")
	remove.pressed.connect(func() -> void:
		_rows.erase(row)
		box.queue_free())
	for part: Array in [[pick, ""], [row["departure"], tr("from [s]")], [row["trains"], tr("trains")], [row["repeat"], tr("every [s]")],
			[colour, ""], [remove, ""]]:
		if not String(part[1]).is_empty():
			box.add_child(_label(part[1]))
			(part[0] as Control).custom_minimum_size.x = 58.0
		box.add_child(part[0])
	_services.add_child(box)
	_rows.append(row)


# --- sending ------------------------------------------------------------------------------------------------------------------------------

## The `run_plan.set` parameters the dialog stands for.
func params() -> Dictionary:
	var services: Array = []
	if _quick.visible:
		services = quick_services(_chosen(_forward), _chosen(_reverse), _interval.value(), roundi(_trains.value()))
	else:
		for row: Dictionary in _rows:
			var trains := roundi((row["trains"] as NumberField).value())
			var service := {"run_id": _chosen(row["run"]), "departure_s": (row["departure"] as NumberField).value(), "trains": trains,
				"colour": "#" + (row["colour"] as ColorPickerButton).color.to_html(false), "name": row["name"]}
			if trains > 1:
				service["repeat_s"] = (row["repeat"] as NumberField).value()
			services.append(service)
	var out := {"plan": {"name": _name.text.strip_edges(), "services": services, "headway_s": _headway.value()}}
	if not _plan_id.is_empty():
		out["id"] = _plan_id
	return out


func _fields_valid() -> bool:
	var fields: Array = [_headway]
	if _quick.visible:
		fields.append_array([_interval, _trains])
	else:
		for row: Dictionary in _rows:
			fields.append_array([row["departure"], row["trains"], row["repeat"]])
	return fields.all(func(field: NumberField) -> bool: return field.is_valid())


## Coroutine. Sends the plan; true when it is stored.
func submit() -> bool:
	if _busy:
		return false
	if not _fields_valid():
		_show_error(tr("A number is missing or out of its range."))
		return false
	var sent := params()
	if (sent["plan"]["services"] as Array).is_empty():
		_show_error(tr("Choose at least one run."))
		return false
	_busy = true
	var reply: IpcEnvelope = await requester.call("run_plan.set", sent)
	_busy = false
	if reply == null or reply.type != "res":
		_show_error(Messages.of_error(reply.error) if reply != null else "")
		return false
	hide()
	stored.emit(String(reply.result["id"]))
	return true


func error_text() -> String:
	return _error.text if _error.visible else ""


func row_count() -> int:
	return _rows.size()


func _show_error(text: String) -> void:
	_error.text = text
	_error.visible = true


static func _chosen(button: OptionButton) -> String:
	return String(button.get_selected_metadata()) if button.selected >= 0 else ""


static func _bound(field: NumberField, low: float, high: float, value: float) -> void:
	field.minimum = low
	field.maximum = high
	field.set_value(value)


static func _label(text: String) -> Label:
	var label := Label.new()
	label.text = text
	return label


static func _option() -> OptionButton:
	var button := OptionButton.new()
	button.fit_to_longest_item = false
	button.clip_text = true
	button.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
	button.custom_minimum_size.x = 120.0
	button.item_selected.connect(func(index: int) -> void: button.tooltip_text = button.get_item_text(index))
	return button
