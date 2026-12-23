class_name UnderlayOptions
extends VBoxContainer
## The attached drawings beneath a plan (T-283, contract 2), a block of the [ViewportOptionsDialog]: a tick for each base-map source of the
## project, a tick for each of its layers, one grey or the drawing's own colours, and a factor on the line width.
##
## The choice is the viewport's options `basemap_records`, `basemap_layers`, `basemap_colours` and `basemap_weight`
## (`docs/data-contracts/drawings.md`). A default is not written, so an untouched viewport keeps its options.

const RECORDS := "basemap_records"
const LAYERS := "basemap_layers"
const COLOURS := "basemap_colours"
const WEIGHT := "basemap_weight"
const GREY := "grey"
const OWN := "own"
const WEIGHT_MIN := 0.25
const WEIGHT_MAX := 8.0
const WEIGHT_STEP := 0.25
const LIST_HEIGHT_PX := 100.0
const INDENT_PX := 24

var _list: VBoxContainer
var _none: Label
var _scroll: ScrollContainer
var _colours: OptionButton
var _weight: SpinBox
var _details: HBoxContainer
var _rows := {}  # source id -> {"on": CheckBox, "box": Control, "layers": {name: CheckBox}}
var _missing := PackedStringArray()  # ids the viewport names and the project does not list


func _init() -> void:
	name = "Underlay"
	add_theme_constant_override(&"separation", 6)
	var caption := Label.new()
	caption.text = tr("Drawings under the design")
	caption.theme_type_variation = &"PanelCaption"
	add_child(caption)
	_none = Label.new()
	_none.theme_type_variation = &"HintLabel"
	_none.text = tr("The project has no attached drawing. Import a DXF, or drop it on the window.")
	_none.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_none.custom_minimum_size = Vector2(320, 0)
	add_child(_none)
	_scroll = ScrollContainer.new()
	_scroll.custom_minimum_size = Vector2(0, LIST_HEIGHT_PX)
	_scroll.horizontal_scroll_mode = ScrollContainer.SCROLL_MODE_DISABLED
	add_child(_scroll)
	_list = VBoxContainer.new()
	_list.name = "Drawings"
	_list.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_scroll.add_child(_list)
	_details = HBoxContainer.new()
	_details.add_theme_constant_override(&"separation", 8)
	add_child(_details)
	_colours = OptionButton.new()
	_colours.name = "Colours"
	_colours.fit_to_longest_item = false
	_colours.clip_text = true
	_colours.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
	_colours.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	for item: Array in [[tr("One grey"), GREY], [tr("The drawing's own colours"), OWN]]:
		_colours.add_item(String(item[0]))
		_colours.set_item_metadata(_colours.item_count - 1, item[1])
	_colours.tooltip_text = tr("The colours of the drawings on this sheet.")
	_details.add_child(_colours)
	var weight_caption := Label.new()
	weight_caption.text = tr("Line width ×")
	_details.add_child(weight_caption)
	_weight = SpinBox.new()
	_weight.name = "Weight"
	_weight.min_value = WEIGHT_MIN
	_weight.max_value = WEIGHT_MAX
	_weight.step = WEIGHT_STEP
	_weight.tooltip_text = tr("A factor on the width of the drawings' lines.")
	_details.add_child(_weight)


# --- static helpers (pure; unit-tested) ------------------------------------------------------------------

## The ids of `basemap_records`, comma-separated text.
static func record_ids(options: Dictionary) -> PackedStringArray:
	var found := PackedStringArray()
	for part: String in String(options.get(RECORDS, "")).split(",", false):
		if not part.strip_edges().is_empty() and part.strip_edges() not in found:
			found.append(part.strip_edges())
	return found


## The chosen layers by source id, from the JSON text of `basemap_layers`; empty when it cannot be read.
static func chosen_layers(options: Dictionary) -> Dictionary:
	var text := String(options.get(LAYERS, ""))
	if text.is_empty():
		return {}
	var json := JSON.new()
	return json.data if json.parse(text) == OK and json.data is Dictionary else {}


## `options` with the choice of `form` (`sources`: ids, `layers`: names by id where not every layer is ticked, `colours`, `weight`). Keys at
## their default are removed.
static func merged(options: Dictionary, form: Dictionary) -> Dictionary:
	var found := options.duplicate()
	for key: String in [RECORDS, LAYERS, COLOURS, WEIGHT]:
		found.erase(key)
	var sources: PackedStringArray = form.get("sources", PackedStringArray())
	if sources.is_empty():
		return found
	found[RECORDS] = ",".join(sources)
	var layers: Dictionary = form.get("layers", {})
	if not layers.is_empty():
		found[LAYERS] = JSON.stringify(layers, "", true)
	if String(form.get("colours", GREY)) != GREY:
		found[COLOURS] = String(form["colours"])
	if not is_equal_approx(float(form.get("weight", 1.0)), 1.0):
		found[WEIGHT] = float(form["weight"])
	return found


# --- the block ---------------------------------------------------------------------------------------------

## The tick of a source, or null.
func source_check(source_id: String) -> CheckBox:
	return (_rows[source_id] as Dictionary)["on"] if _rows.has(source_id) else null


## The tick of a source's layer, or null.
func layer_check(source_id: String, layer: String) -> CheckBox:
	return ((_rows[source_id] as Dictionary)["layers"] as Dictionary).get(layer) if _rows.has(source_id) else null


func colours_choice() -> OptionButton:
	return _colours


func weight_box() -> SpinBox:
	return _weight


## Shows the base-map sources of `sources` (`Session.sources()` entries) with what `options` chooses.
func show_options(options: Dictionary, sources: Array[Dictionary]) -> void:
	for child: Node in _list.get_children():
		_list.remove_child(child)
		child.queue_free()
	_rows.clear()
	var ids := record_ids(options)
	var layers := chosen_layers(options)
	_missing = ids.duplicate()
	for source in sources:
		if String(source.get("kind", "")) != "basemap" or not bool(source.get("available", true)):
			continue
		var source_id := String(source.get("id", ""))
		if source_id in _missing:
			_missing.remove_at(_missing.find(source_id))
		_add_source(source, source_id in ids, layers.get(source_id))
	var listed := not _rows.is_empty()
	_none.visible = not listed
	_scroll.visible = listed
	_details.visible = listed
	_colours.select(1 if String(options.get(COLOURS, GREY)) == OWN else 0)
	_weight.set_value_no_signal(clampf(float(options.get(WEIGHT, 1.0)), WEIGHT_MIN, WEIGHT_MAX))


## The choice as [method merged] takes it.
func form() -> Dictionary:
	var sources := _missing.duplicate()
	var layers := {}
	for source_id: String in _rows:
		var row: Dictionary = _rows[source_id]
		if not (row["on"] as CheckBox).button_pressed:
			continue
		sources.append(source_id)
		var checks: Dictionary = row["layers"]
		var ticked := checks.keys().filter(func(layer: String) -> bool: return (checks[layer] as CheckBox).button_pressed)
		if ticked.size() != checks.size():
			layers[source_id] = ticked
	return {"sources": sources, "layers": layers, "colours": String(_colours.get_selected_metadata()), "weight": _weight.value}


func _add_source(source: Dictionary, on: bool, chosen: Variant) -> void:
	var source_id := String(source.get("id", ""))
	var check := CheckBox.new()
	check.name = "Source"
	check.text = String(source.get("name", ""))
	check.tooltip_text = check.text
	check.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
	check.button_pressed = on
	_list.add_child(check)
	var indent := MarginContainer.new()
	indent.add_theme_constant_override(&"margin_left", INDENT_PX)
	indent.visible = on
	var box := VBoxContainer.new()
	indent.add_child(box)
	_list.add_child(indent)
	check.toggled.connect(func(shown: bool) -> void: indent.visible = shown)
	var checks := {}
	for layer: Dictionary in source.get("layers", []):
		var layer_name := String(layer.get("name", ""))
		var tick := CheckBox.new()
		tick.text = tr("%s (%s)") % [layer_name, Fmt.count(int(layer.get("count", 0)), true)]
		tick.tooltip_text = layer_name
		tick.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
		tick.button_pressed = not (chosen is Array) or (chosen as Array).has(layer_name)
		box.add_child(tick)
		checks[layer_name] = tick
	_rows[source_id] = {"on": check, "layers": checks}
