class_name RunComputeDialog
extends ConfirmationDialog
## Compute runs (T-255, contract 6): the ribbon's command opens this dialog, which chooses what the shared engines run and starts the
## compute through [RunCompute]. It shows the alignment the compute runs on, a checklist of the project's vehicles with where each one's
## rows come from, the tiers (`TTP` only when the project keeps the published line speed), the stopping pattern and the directions, and a
## line with the number of runs the choice makes. "The archive's scenarios" fills the choice from the archive's scenario matrix.
##
## Rules this dialog keeps:
## - Its choices come from one `coypu.scenarios` read when it opens; the count line is worked out from them, with no backend call.
## - The count is vehicles × tiers × directions, less the pairs of a vehicle and a tier the read says the vehicle is not permitted on.
## - While the compute runs, the progress line follows its job and Cancel stops it, as the ribbon's second press does. The dialog closes
##   when the compute has made its runs; a refusal or a stop stays in the dialog as a sentence ([method RunCompute.outcome_text]).
## - Every backend text goes through [Messages]; the dialog computes nothing the backend owns.

const WIDTH_PX := 640
const VEHICLES_HEIGHT_PX := 150.0
const FORWARD := 1
const REVERSE := -1
const DEFAULT_PATTERN := "Os"
const DEFAULT_TIER := "I150"
const ARCHIVE_SOURCE := "archive"
const PUBLISHED_TIER := "TTP"

## `func(alignment_id: String) -> Dictionary` (a coroutine): the `coypu.scenarios` result, or `{"error": sentence}`. Tests replace it.
var requester: Callable = func(alignment_id: String) -> Dictionary: return await Session.fetch_scenarios(alignment_id)

## `func() -> Array` (a coroutine): the vehicles of the built-in catalogue (T-299). Tests replace it.
var catalogue_reader: Callable = func() -> Array:
	if Session.vehicle_catalogue().is_empty():
		await Session.fetch_catalogue()
	return Session.vehicle_catalogue()
## `func(spec_key: String) -> Variant` (a coroutine): the trainset made from a catalogue vehicle, or null. Tests replace it.
var vehicle_maker: Callable = func(spec_key: String) -> Variant: return await Session.create_trainset(spec_key)

var _add: MenuButton
var _offered: Array[Dictionary] = []
var _compute: RunCompute
var _alignment_id := ""
var _scenarios: Dictionary = {}
var _alignment: Label
var _vehicle_list: VBoxContainer
var _vehicle_scroll: ScrollContainer
var _vehicle_boxes: Array[CheckBox] = []
var _all: Button
var _none: Button
var _tier_row: HBoxContainer
var _tier_boxes: Array[CheckBox] = []
var _pattern: OptionButton
var _forward: CheckBox
var _reverse: CheckBox
var _preset: Button
var _preset_label: Label
var _count: Label
var _progress: Label
var _cancel_job: Button
var _error: Label
var _loading := false


func _init() -> void:
	name = "RunComputeDialog"
	title = tr("Compute runs")
	ok_button_text = tr("Compute")
	cancel_button_text = tr("Close")
	dialog_hide_on_ok = false
	exclusive = true
	min_size = Vector2i(WIDTH_PX, 0)
	_build()
	confirmed.connect(_on_confirmed)


func _ready() -> void:
	if not Backend.job_progress.is_connected(_on_job_progress):
		Backend.job_progress.connect(_on_job_progress)


## The compute this dialog starts and stops.
func setup(compute: RunCompute) -> void:
	_compute = compute
	if not _compute.busy_changed.is_connected(_on_busy_changed):
		_compute.busy_changed.connect(_on_busy_changed)


# --- static helpers (pure; unit-tested) ------------------------------------------------------------------

## The number of runs a choice makes: for each chosen vehicle, the chosen tiers it is permitted on, times the chosen directions.
## `vehicles` are `coypu.scenarios` vehicles (`trainset_id`, `permitted_tiers`).
static func run_count(vehicles: Array, vehicle_ids: Array, tiers: Array, directions: Array) -> int:
	var count := 0
	for vehicle: Variant in vehicles:
		if not vehicle is Dictionary or not vehicle_ids.has(String((vehicle as Dictionary).get("trainset_id", ""))):
			continue
		var permitted: Array = (vehicle as Dictionary).get("permitted_tiers", [])
		for tier: Variant in tiers:
			if permitted.has(tier):
				count += directions.size()
	return count


## The count line: the runs the choice makes, the product it comes from, and how many runs the not-permitted pairs take away.
static func count_text(vehicles: Array, vehicle_ids: Array, tiers: Array, directions: Array) -> String:
	var count := run_count(vehicles, vehicle_ids, tiers, directions)
	var product := vehicle_ids.size() * tiers.size() * directions.size()
	var factors := TranslationServer.translate("%s × %s × %s") % [
		TranslationServer.translate_plural("%s vehicle", "%s vehicles", vehicle_ids.size()) % Fmt.count(vehicle_ids.size()),
		TranslationServer.translate_plural("%s tier", "%s tiers", tiers.size()) % Fmt.count(tiers.size()),
		TranslationServer.translate_plural("%s direction", "%s directions", directions.size()) % Fmt.count(directions.size()),
	]
	var runs := TranslationServer.translate_plural("%s run", "%s runs", count) % Fmt.count(count)
	if count == product:
		return TranslationServer.translate("This makes %s: %s.") % [runs, factors]
	var left := product - count
	return TranslationServer.translate_plural(
		"This makes %s: %s, less %s run of a vehicle on a tier it is not permitted on.",
		"This makes %s: %s, less %s runs of vehicles on tiers they are not permitted on.", left
	) % [runs, factors, Fmt.count(left)]


## The choice "The archive's scenarios" makes from a `coypu.scenarios` result: the vehicles its cells name by their archive index, mapped
## to the trainsets made for them; the cells' tiers, in the result's order; the cells' directions; and the first cell's pattern. Empty
## when the result has no cell.
static func preset_from(scenarios: Dictionary) -> Dictionary:
	var cells: Array = scenarios.get("cells", [])
	if cells.is_empty():
		return {}
	var indices: Array[int] = []
	var cell_tiers := PackedStringArray()
	var directions: Array[int] = []
	for cell: Variant in cells:
		if not cell is Dictionary:
			continue
		var entry := cell as Dictionary
		var index := int(entry.get("vehicle_index", -1))
		if not indices.has(index):
			indices.append(index)
		var tier := String(entry.get("tier", ""))
		if not cell_tiers.has(tier):
			cell_tiers.append(tier)
		var direction := int(entry.get("direction", FORWARD))
		if not directions.has(direction):
			directions.append(direction)
	var vehicle_ids: Array[String] = []
	for vehicle: Variant in scenarios.get("vehicles", []):
		if vehicle is Dictionary and (vehicle as Dictionary).get("vehicle_index") != null:
			if indices.has(int((vehicle as Dictionary)["vehicle_index"])):
				vehicle_ids.append(String((vehicle as Dictionary).get("trainset_id", "")))
	var tiers: Array[String] = []
	for tier: Variant in scenarios.get("tiers", []):
		if cell_tiers.has(String(tier)):
			tiers.append(String(tier))
	directions.sort()
	directions.reverse()
	var first: Dictionary = cells[0] if cells[0] is Dictionary else {}
	return {"vehicle_ids": vehicle_ids, "tiers": tiers, "pattern": String(first.get("pattern", DEFAULT_PATTERN)), "directions": directions}


## `kinematics.compute`'s choices from `form` (`vehicle_ids`, `tiers`, `pattern`, `directions`), checked before anything is sent.
## Returns `{"ok": true, "choices": {...}}` or `{"ok": false, "error": sentence}`.
static func build_choices(form: Dictionary) -> Dictionary:
	var vehicle_ids: Array = form.get("vehicle_ids", [])
	var tiers: Array = form.get("tiers", [])
	var directions: Array = form.get("directions", [])
	if vehicle_ids.is_empty():
		return {"ok": false, "error": TranslationServer.translate("Choose at least one vehicle.")}
	if tiers.is_empty():
		return {"ok": false, "error": TranslationServer.translate("Choose at least one tier.")}
	if directions.is_empty():
		return {"ok": false, "error": TranslationServer.translate("Choose at least one direction.")}
	return {"ok": true, "choices": {
		"vehicle_ids": vehicle_ids.duplicate(), "tiers": tiers.duplicate(), "pattern": String(form.get("pattern", DEFAULT_PATTERN)),
		"directions": directions.duplicate(),
	}}


## "from the archive" or "catalogue": where a vehicle's rows come from.
static func source_text(vehicle: Dictionary) -> String:
	if String(vehicle.get("source", "")) == ARCHIVE_SOURCE:
		return TranslationServer.translate("from the archive")
	return TranslationServer.translate("Builder catalogue")


# --- the window ------------------------------------------------------------------------------------------------------------

## Coroutine. Opens the dialog for `alignment_id` and reads its choices (`coypu.scenarios`). An empty id shows why nothing can be computed.
func open_for(alignment_id: String) -> void:
	prepare(alignment_id, {})
	if not visible:
		popup_centered(Vector2i(WIDTH_PX, 0))
	if alignment_id.is_empty():
		return
	_loading = true
	_refresh()
	var read: Dictionary = await requester.call(alignment_id)
	_loading = false
	if alignment_id != _alignment_id:
		return
	if read.has("error"):
		_show_error(String(read["error"]))
		_refresh()
		return
	prepare(alignment_id, read)
	_offer(await catalogue_reader.call())


## The catalogue vehicles that can run (they have running data), those of `mode` first, each group by title.
static func offered_vehicles(catalogue: Array, mode: String) -> Array[Dictionary]:
	var found: Array[Dictionary] = []
	for vehicle: Variant in catalogue:
		if vehicle is Dictionary and (vehicle as Dictionary).get("dynamics") != null:
			found.append(vehicle)
	found.sort_custom(func(a: Dictionary, b: Dictionary) -> bool:
		var first := String(a.get("mode", "")) == mode
		if first != (String(b.get("mode", "")) == mode):
			return first
		return String(a.get("name", "")).naturalnocasecmp_to(String(b.get("name", ""))) < 0)
	return found


## A catalogue vehicle in the list: its title and its mode.
static func offered_text(vehicle: Dictionary) -> String:
	var mode := String(vehicle.get("mode", ""))
	return TranslationServer.translate("%s · %s") % [String(vehicle.get("name", "")), String(InspectorPanel.mode_names().get(mode, mode))]


## Coroutine. Puts the catalogue vehicle `spec_key` in the project and shows it chosen, with the rest of the choice as it was.
func add_vehicle(spec_key: String) -> void:
	if _alignment_id.is_empty() or _loading:
		return
	var before := collect_form()
	var alignment_id := _alignment_id
	_loading = true
	_refresh()
	var made: Variant = await vehicle_maker.call(spec_key)
	var read: Dictionary = await requester.call(alignment_id) if made is Dictionary else {}
	_loading = false
	if alignment_id != _alignment_id:
		return
	if not made is Dictionary or read.has("error"):
		_refresh()
		_show_error(String(read.get("error", tr("The vehicle could not be added."))))
		return
	var had_vehicles := not _vehicle_boxes.is_empty()
	prepare(alignment_id, read)
	if had_vehicles:
		(before["vehicle_ids"] as Array).append(String((made as Dictionary).get("trainset_id", "")))
		set_form(before)


func add_vehicle_button() -> MenuButton:
	return _add


func _offer(catalogue: Array) -> void:
	_offered = offered_vehicles(catalogue, _alignment_mode(_alignment_id))
	var popup := _add.get_popup()
	popup.clear()
	for index in _offered.size():
		popup.add_item(offered_text(_offered[index]), index)
	_refresh()


func _on_add_chosen(index: int) -> void:
	add_vehicle(String(_offered[index].get("key", "")))


static func _alignment_mode(alignment_id: String) -> String:
	for summary: Dictionary in Session.alignments():
		if String(summary.get("alignment_id", "")) == alignment_id:
			return String(summary.get("mode", ""))
	return ""


## Fills the dialog from a `coypu.scenarios` result without showing it (tests, and the capture driver which shows it itself). Every
## vehicle is chosen, the design tier, the active pattern and both directions.
func prepare(alignment_id: String, scenarios: Dictionary) -> void:
	_alignment_id = alignment_id
	_scenarios = scenarios
	_show_error("")
	DataText.show(_alignment, _alignment_name(alignment_id) if not alignment_id.is_empty() else tr("Select an alignment to compute its runs."))
	for box in _vehicle_boxes:
		_vehicle_list.remove_child(box)
		box.queue_free()
	_vehicle_boxes.clear()
	for vehicle: Variant in scenarios.get("vehicles", []):
		if not vehicle is Dictionary:
			continue
		var entry := vehicle as Dictionary
		var box := CheckBox.new()
		box.text = tr("%s · %s") % [String(entry.get("name", "")), source_text(entry)]
		box.set_meta(&"trainset_id", String(entry.get("trainset_id", "")))
		box.button_pressed = true
		box.tooltip_text = _vehicle_tip(entry)
		box.toggled.connect(func(_on: bool) -> void: _refresh())
		_vehicle_list.add_child(box)
		_vehicle_boxes.append(box)
	for box in _tier_boxes:
		_tier_row.remove_child(box)
		box.queue_free()
	_tier_boxes.clear()
	var design_tier := String(scenarios.get("design_tier", DEFAULT_TIER))
	for tier: Variant in scenarios.get("tiers", []):
		var box := CheckBox.new()
		box.text = String(tier)
		box.set_meta(&"tier", String(tier))
		box.button_pressed = String(tier) == design_tier
		if String(tier) == PUBLISHED_TIER:
			box.tooltip_text = tr("The published line speed")
		else:
			box.tooltip_text = tr("The cant design's %s speed tier") % String(tier)
		box.toggled.connect(func(_on: bool) -> void: _refresh())
		_tier_row.add_child(box)
		_tier_boxes.append(box)
	_pattern.clear()
	var patterns: Array = scenarios.get("patterns", [])
	var active := String(scenarios.get("active_pattern", DEFAULT_PATTERN))
	for pattern: Variant in patterns:
		_pattern.add_item(String(pattern))
		_pattern.set_item_metadata(_pattern.item_count - 1, String(pattern))
		if String(pattern) == active:
			_pattern.select(_pattern.item_count - 1)
	_forward.button_pressed = true
	_reverse.button_pressed = true
	_preset.visible = not (scenarios.get("cells", []) as Array).is_empty()
	_preset_label.visible = _preset.visible
	# the list is as tall as its vehicles, up to VEHICLES_HEIGHT_PX, and scrolls beyond
	_vehicle_scroll.custom_minimum_size.y = minf(VEHICLES_HEIGHT_PX, _vehicle_list.get_combined_minimum_size().y)
	_refresh()
	_fit.call_deferred()


## Fills the choice from the archive's scenario matrix ([method preset_from]); nothing when the archive has none.
func apply_preset() -> void:
	var preset := preset_from(_scenarios)
	if preset.is_empty():
		return
	set_form(preset)


## Sets the choice: `vehicle_ids`, `tiers`, `pattern`, `directions` (each optional).
func set_form(form: Dictionary) -> void:
	if form.has("vehicle_ids"):
		for box in _vehicle_boxes:
			box.set_pressed_no_signal((form["vehicle_ids"] as Array).has(String(box.get_meta(&"trainset_id"))))
	if form.has("tiers"):
		for box in _tier_boxes:
			box.set_pressed_no_signal((form["tiers"] as Array).has(String(box.get_meta(&"tier"))))
	if form.has("pattern"):
		for i in _pattern.item_count:
			if String(_pattern.get_item_metadata(i)) == String(form["pattern"]):
				_pattern.select(i)
	if form.has("directions"):
		_forward.set_pressed_no_signal((form["directions"] as Array).has(FORWARD))
		_reverse.set_pressed_no_signal((form["directions"] as Array).has(REVERSE))
	_refresh()


## The choice as the widgets hold it ([method build_choices] takes it).
func collect_form() -> Dictionary:
	var vehicle_ids: Array[String] = []
	for box in _vehicle_boxes:
		if box.button_pressed:
			vehicle_ids.append(String(box.get_meta(&"trainset_id")))
	var tiers: Array[String] = []
	for box in _tier_boxes:
		if box.button_pressed:
			tiers.append(String(box.get_meta(&"tier")))
	var directions: Array[int] = []
	if _forward.button_pressed:
		directions.append(FORWARD)
	if _reverse.button_pressed:
		directions.append(REVERSE)
	var pattern := String(_pattern.get_item_metadata(_pattern.selected)) if _pattern.selected >= 0 else DEFAULT_PATTERN
	return {"vehicle_ids": vehicle_ids, "tiers": tiers, "pattern": pattern, "directions": directions}


## Chooses every vehicle (`on`) or none.
func choose_all_vehicles(on: bool) -> void:
	for box in _vehicle_boxes:
		box.set_pressed_no_signal(on)
	_refresh()


## Coroutine. Checks the choice and runs the compute through [RunCompute]; closes the dialog when the compute made its runs. Resolves to
## the reply, or null when nothing was sent.
func run_compute() -> IpcEnvelope:
	if _compute == null or _compute.is_busy() or _alignment_id.is_empty():
		return null
	_show_error("")
	var built := build_choices(collect_form())
	if not bool(built["ok"]):
		_show_error(String(built["error"]))
		return null
	var envelope: IpcEnvelope = await _compute.compute(built["choices"], _alignment_id)
	if envelope == null:
		return null
	if envelope.type == "res":
		hide()
	else:
		_show_error(RunCompute.outcome_text(envelope))
	return envelope


## Coroutine: stops the compute in flight, as the ribbon's second press does.
func cancel_running() -> void:
	if _compute != null:
		await _compute.cancel()


func alignment_text() -> String:
	return _alignment.text


func count_line() -> String:
	return _count.text


func progress_text() -> String:
	return _progress.text if _progress.visible else ""


func error_text() -> String:
	return _error.text if _error.visible else ""


func preset_button() -> Button:
	return _preset


func cancel_job_button() -> Button:
	return _cancel_job


func vehicle_boxes() -> Array[CheckBox]:
	return _vehicle_boxes


func tier_boxes() -> Array[CheckBox]:
	return _tier_boxes


func pattern_button() -> OptionButton:
	return _pattern


func direction_boxes() -> Array[CheckBox]:
	var boxes: Array[CheckBox] = [_forward, _reverse]
	return boxes


func _alignment_name(alignment_id: String) -> String:
	for summary: Dictionary in Session.alignments():
		if String(summary.get("alignment_id", "")) == alignment_id:
			var name_value: Variant = summary.get("name")
			if name_value is String and not String(name_value).is_empty():
				return String(name_value)
	return alignment_id


func _vehicle_tip(vehicle: Dictionary) -> String:
	if bool(vehicle.get("own_profile", false)):
		return tr("Runs its own speed profile on every tier.")
	var permitted: Array = vehicle.get("permitted_tiers", [])
	if permitted.is_empty():
		return tr("Permitted on no tier: it makes no run.")
	return tr("Permitted on %s") % ", ".join(PackedStringArray(permitted))


func _refresh() -> void:
	var form := collect_form()
	var vehicles: Array = _scenarios.get("vehicles", [])
	_count.text = count_text(vehicles, form["vehicle_ids"], form["tiers"], form["directions"]) if not vehicles.is_empty() else (
		tr("Reading the vehicles…") if _loading else tr("The project has no vehicle to run. Add one with Add vehicle…"))
	var busy := _compute != null and _compute.is_busy()
	var count := run_count(vehicles, form["vehicle_ids"], form["tiers"], form["directions"])
	get_ok_button().disabled = busy or _loading or _alignment_id.is_empty() or count == 0
	get_cancel_button().disabled = busy
	_cancel_job.visible = busy
	_progress.visible = busy
	_add.disabled = busy or _loading or _offered.is_empty()
	for control: BaseButton in [_all, _none, _forward, _reverse, _preset, _pattern]:
		control.disabled = busy or _loading
	for box in _vehicle_boxes + _tier_boxes:
		box.disabled = busy


func _on_busy_changed(busy: bool) -> void:
	if busy:
		_progress.text = RunCompute.progress_text({})
	_refresh()


func _on_job_progress(job_id: String, progress: Dictionary) -> void:
	if _compute == null or job_id.is_empty() or job_id != _compute.job_id():
		return
	_progress.text = RunCompute.progress_text(progress)


func _on_confirmed() -> void:
	run_compute()


func _show_error(sentence: String) -> void:
	_error.text = sentence
	_error.visible = not sentence.is_empty()
	_fit.call_deferred()


## Shrinks the dialog to its rows at its fixed width after a row is shown or hidden, and centres it again in the window.
func _fit() -> void:
	if not visible:
		return
	size = Vector2i(WIDTH_PX, 0)
	reset_size()
	var area := Vector2i(get_tree().root.get_visible_rect().size)
	position = Vector2i(maxi((area.x - size.x) / 2, 0), maxi((area.y - size.y) / 2, 0))


func _build() -> void:
	var column := VBoxContainer.new()
	column.add_theme_constant_override(&"separation", 10)
	add_child(column)

	var hint := Label.new()
	hint.text = tr("Runs the shared COYPU engines on the alignment: each chosen vehicle on each chosen tier, in each chosen direction, stopping as the pattern says.")
	hint.theme_type_variation = &"HintLabel"
	hint.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	hint.custom_minimum_size = Vector2(WIDTH_PX - 40, 0)
	column.add_child(hint)

	var grid := GridContainer.new()
	grid.columns = 2
	grid.add_theme_constant_override(&"h_separation", 12)
	grid.add_theme_constant_override(&"v_separation", 8)
	column.add_child(grid)

	_add_label(grid, tr("Alignment"))
	_alignment = Label.new()
	_alignment.name = "Alignment"
	_alignment.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_alignment.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
	grid.add_child(_alignment)

	var vehicles_label := _add_label(grid, tr("Vehicles"))
	vehicles_label.size_flags_vertical = Control.SIZE_SHRINK_BEGIN
	var vehicles := VBoxContainer.new()
	vehicles.add_theme_constant_override(&"separation", 4)
	vehicles.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	var choose_row := HBoxContainer.new()
	choose_row.add_theme_constant_override(&"separation", 6)
	_all = Button.new()
	_all.name = "AllVehicles"
	_all.text = tr("All")
	_all.tooltip_text = tr("Choose every vehicle")
	_all.pressed.connect(choose_all_vehicles.bind(true))
	choose_row.add_child(_all)
	_none = Button.new()
	_none.name = "NoVehicles"
	_none.text = tr("None", "none of the list")
	_none.tooltip_text = tr("Choose no vehicle")
	_none.pressed.connect(choose_all_vehicles.bind(false))
	choose_row.add_child(_none)
	_add = MenuButton.new()
	_add.name = "AddVehicle"
	_add.text = tr("Add vehicle…")
	_add.flat = false
	_add.tooltip_text = tr("Put a vehicle of the built-in catalogue into the project, so that it can run here")
	_add.get_popup().id_pressed.connect(_on_add_chosen)
	choose_row.add_child(_add)
	vehicles.add_child(choose_row)
	var scroll := ScrollContainer.new()
	_vehicle_scroll = scroll
	scroll.horizontal_scroll_mode = ScrollContainer.SCROLL_MODE_DISABLED
	scroll.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_vehicle_list = VBoxContainer.new()
	_vehicle_list.name = "Vehicles"
	_vehicle_list.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	scroll.add_child(_vehicle_list)
	vehicles.add_child(scroll)
	grid.add_child(vehicles)

	_add_label(grid, tr("Tiers"))
	_tier_row = HBoxContainer.new()
	_tier_row.name = "Tiers"
	_tier_row.add_theme_constant_override(&"separation", 10)
	grid.add_child(_tier_row)

	_add_label(grid, tr("Stopping pattern"))
	_pattern = OptionButton.new()
	_pattern.name = "Pattern"
	_pattern.tooltip_text = tr("The stops the trains call at: Os, every stop; Sp and Ex, the stops their pattern lists.")
	_pattern.size_flags_horizontal = Control.SIZE_SHRINK_BEGIN
	grid.add_child(_pattern)

	_add_label(grid, tr("Directions"))
	var directions := HBoxContainer.new()
	directions.add_theme_constant_override(&"separation", 10)
	_forward = CheckBox.new()
	_forward.name = "Forward"
	_forward.text = tr("Forward")
	_forward.toggled.connect(func(_on: bool) -> void: _refresh())
	directions.add_child(_forward)
	_reverse = CheckBox.new()
	_reverse.name = "Reverse"
	_reverse.text = tr("Reverse")
	_reverse.toggled.connect(func(_on: bool) -> void: _refresh())
	directions.add_child(_reverse)
	grid.add_child(directions)

	_preset_label = _add_label(grid, tr("Preset"))
	_preset = Button.new()
	_preset.name = "Preset"
	_preset.text = tr("The archive's scenarios")
	_preset.tooltip_text = tr("Choose the vehicles, tiers, pattern and directions of the archive's scenario matrix")
	_preset.size_flags_horizontal = Control.SIZE_SHRINK_BEGIN
	_preset.pressed.connect(apply_preset)
	grid.add_child(_preset)

	_count = Label.new()
	_count.name = "Count"
	_count.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_count.custom_minimum_size = Vector2(WIDTH_PX - 40, 0)
	column.add_child(_count)

	var progress_row := HBoxContainer.new()
	progress_row.add_theme_constant_override(&"separation", 8)
	_progress = Label.new()
	_progress.name = "Progress"
	_progress.visible = false
	_progress.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	progress_row.add_child(_progress)
	_cancel_job = Button.new()
	_cancel_job.name = "CancelJob"
	_cancel_job.text = tr("Cancel")
	_cancel_job.tooltip_text = tr("Stop the compute in progress. The runs stay as they were.")
	_cancel_job.visible = false
	_cancel_job.pressed.connect(cancel_running)
	progress_row.add_child(_cancel_job)
	column.add_child(progress_row)

	_error = Label.new()
	_error.name = "Error"
	_error.theme_type_variation = &"ErrorLabel"
	_error.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_error.custom_minimum_size = Vector2(WIDTH_PX - 40, 0)
	_error.visible = false
	column.add_child(_error)


func _add_label(grid: GridContainer, text: String) -> Label:
	var label := Label.new()
	label.text = text
	label.size_flags_vertical = Control.SIZE_SHRINK_CENTER
	grid.add_child(label)
	return label
