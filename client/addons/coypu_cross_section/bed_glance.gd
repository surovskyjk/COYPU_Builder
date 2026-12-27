class_name BedGlance
extends VBoxContainer
## The ballast bed at a glance (T-321, contract 5), in two places of [RegionParameters].
##
## At the head of *Two tracks*: one bed, two beds, by the spacing as the section's own rule decides (`bed_split`: 0, 1 or its expression),
## or changing along the track; and a command that splits or joins the beds from the cursor on, over some metres. Under the *Welded rail*
## switch: a line that says which shape the bed has at the cursor's station and why. The shape follows from the values the backend gives
## for that station (`corridor.section`'s `parameters`), the ones eased over the run-out included: this node only compares and words them.

signal value_set(parameter: String, text: String)
signal table_wanted()
signal turn_wanted(over_m: float)

## What is known of the bed at the cursor: its values, nothing yet, nothing since the cursor is elsewhere, or nothing since the read failed.
enum State { KNOWN, READING, OUTSIDE, FAILED }

const OVER_M := 50.0
const RADIUS := "curve_radius"
const ONE := "0"
const TWO := "1"
const ALONG := "along"
const SHAPE_BASIC := &"basic"
const SHAPE_WIDENED := &"widened"
const SHAPE_RAISED := &"raised"
## A width or a height that is less than this from its full size, or from nothing, is at it.
const EPS_M := 0.0005
const BUSY_ALPHA := 0.5

var _group: StringName
var _region: Dictionary = {}
var _values: Dictionary = {}
var _station: Dictionary = {}
var _state := State.READING
var _cursor := NAN
var _choices: Array[Button] = []
var _line: Label
var _part: Button
var _over: NumberField


static func of(group: StringName) -> BedGlance:
	var made := BedGlance.new()
	made._build(group)
	return made


func _build(group_key: StringName) -> void:
	_group = group_key
	name = "Glance"
	add_theme_constant_override(&"separation", 4)
	if _group == SectionParameterGroups.TWO_TRACKS:
		var choices := HFlowContainer.new()
		choices.name = "Choices"
		choices.add_theme_constant_override(&"h_separation", 4)
		var buttons := ButtonGroup.new()
		_add_choice(choices, buttons, "One", tr("One bed"), tr("The two tracks lie in one ballast bed along the whole region."), ONE)
		_add_choice(choices, buttons, "Two", tr("Two beds"), tr("Each track has its own ballast bed along the whole region."), TWO)
		_add_choice(choices, buttons, "Spacing", tr("By the spacing"), tr("The section's own rule: two beds where the tracks lie far enough apart."), "")
		_add_choice(choices, buttons, "Along", RegionParameters.mode_text(RegionParameters.Mode.ALONG),
			tr("The beds part and join by the table of “Beds apart” below."), ALONG)
		add_child(choices)
	_line = Label.new()
	_line.name = "Line"
	_line.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_line.theme_type_variation = &"HintLabel"
	add_child(_line)
	if _group == SectionParameterGroups.TWO_TRACKS:
		var row := HBoxContainer.new()
		row.name = "PartRow"
		_part = Button.new()
		_part.name = "Part"
		_part.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		_part.clip_text = true
		_part.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
		ProfileEditor.act_on_press(_part)
		_part.pressed.connect(turn_at_cursor)
		row.add_child(_part)
		var over := Label.new()
		over.text = tr("over")
		row.add_child(over)
		_over = NumberField.new()
		_over.name = "Over"
		_over.minimum = 0.0
		_over.minimum_exclusive = true
		_over.custom_minimum_size = Vector2(48.0, 0.0)
		_over.tooltip_text = tr("The length over which one bed becomes two, or two become one.")
		_over.set_value(OVER_M)
		row.add_child(_over)
		var unit := Label.new()
		unit.text = tr("m")
		row.add_child(unit)
		add_child(row)


func _add_choice(box: Control, buttons: ButtonGroup, node_name: String, text: String, tip: String, value: String) -> void:
	var button := Button.new()
	button.name = node_name
	button.text = text
	button.tooltip_text = tip
	button.toggle_mode = true
	button.button_group = buttons
	button.set_meta(&"value", value)
	button.pressed.connect(_choose.bind(value))
	box.add_child(button)
	_choices.append(button)


func group() -> StringName:
	return _group


func parameter() -> String:
	return SectionParameterGroups.BED_SPLIT if _group == SectionParameterGroups.TWO_TRACKS else SectionParameterGroups.WELDED_RAIL


func choice(node_name: String) -> Button:
	return get_node("Choices/%s" % node_name) as Button


func part_button() -> Button:
	return _part


func over_field() -> NumberField:
	return _over


func line_text() -> String:
	return _line.text


## Whether the line still says what held before the cursor moved on: it is drawn pale until the new values are read.
func is_busy() -> bool:
	return _line.modulate.a < 1.0


func show_region(region: Dictionary, values: Dictionary, cursor: float) -> void:
	_region = region
	_values = values
	_cursor = cursor
	_refresh()


func set_cursor(station: float) -> void:
	_cursor = station
	_refresh()


## The backend's values for the cursor's station, and whether they are that ([enum State]).
func set_station_values(values: Dictionary, state: State) -> void:
	_station = values
	_state = state
	_refresh()


func _points() -> Array:
	var held: Variant = SectionValues.profiles_of(_region).get(parameter())
	return Array(held) if held is Array else []


## The value the region holds for this glance's parameter along its whole length; "" when it comes from the section, or changes.
func _held() -> String:
	return String(SectionValues.overrides_of(_region).get(parameter(), ""))


func _choose(value: String) -> void:
	if value == ALONG:
		if _points().is_empty():
			table_wanted.emit()
	elif value != _held() or not _points().is_empty():
		value_set.emit(parameter(), value)
	_refresh()


func _inside() -> bool:
	return not is_nan(_cursor) and _cursor >= float(_region.get("station_from", 0.0)) and _cursor <= float(_region.get("station_to", 0.0))


func _refresh() -> void:
	var state := State.OUTSIDE if not _inside() else _state
	if _group == SectionParameterGroups.TWO_TRACKS:
		_refresh_split(state)
		return
	_show_line(state, shape_text(_station) if state == State.KNOWN else "")


## Writes `text`, or why there is none. While the values are read the line before stays, pale, so the rows under it do not jump.
func _show_line(state: State, text: String) -> void:
	var said := _line.get_meta(&"known", false) as bool
	_line.modulate.a = BUSY_ALPHA if state == State.READING and said else 1.0
	if state == State.READING and said:
		return
	_line.set_meta(&"known", state == State.KNOWN)
	match state:
		State.KNOWN:
			_line.text = text
		State.READING:
			_line.text = tr("At the cursor: reading the bed…")
		State.OUTSIDE:
			_line.text = tr("Put the cursor in this region to see its bed there.")
		State.FAILED:
			_line.text = tr("At the cursor: the bed could not be read.")


func _refresh_split(state: State) -> void:
	var held := _held()
	var along := not _points().is_empty()
	var now := SectionValues.number_of(held) if not held.is_empty() else NAN
	for button in _choices:
		var value := String(button.get_meta(&"value"))
		var on := value == ALONG if along else value.is_empty() if held.is_empty() else value in [ONE, TWO] and value.to_float() == now
		button.set_pressed_no_signal(on)
	# The table and one value of the region are known at once; what the spacing gives is the backend's to say.
	var there := float(_station.get(parameter(), NAN)) if state == State.KNOWN else NAN
	if along and state != State.OUTSIDE:
		there = SectionValues.value_at(SectionValues.numbers(_points()), _cursor)
	elif not is_nan(now) and state != State.OUTSIDE:
		there = now
	if not is_nan(there):
		state = State.KNOWN
	elif state == State.KNOWN:
		state = State.FAILED
	_show_line(state, split_text(there))
	var joins := not is_nan(there) and there >= 0.5
	_part.text = tr("Join here") if joins else tr("Split here")
	_part.disabled = not _inside()
	_part.tooltip_text = tr("From the cursor on, two beds become one over the length beside, and stay one up to the first point of the table that says so already. Points between them go.") if joins else \
		tr("From the cursor on, one bed becomes two over the length beside, and they stay two up to the first point of the table that says so already. Points between them go.")


static func split_text(split: float) -> String:
	if is_nan(split):
		return ""
	if split <= 0.0:
		return TranslationServer.translate("At the cursor: one bed")
	if split >= 1.0:
		return TranslationServer.translate("At the cursor: two beds")
	return TranslationServer.translate("At the cursor: the beds are %s %% apart") % Fmt.number(split * 100.0, 0)


## Asks for the table that splits the beds from the cursor on, or joins them where they are apart there.
func turn_at_cursor() -> void:
	if _inside() and _over.is_valid():
		turn_wanted.emit(_over.value())


# --- the bed's shape -----------------------------------------------------------------------------------------------

static func _most(at: Dictionary, names: Array) -> float:
	var most := 0.0
	for parameter_name: String in names:
		most = maxf(most, float(at.get(parameter_name, 0.0)))
	return most


## How much wider the bed's crown is at the station of the values `at`, on its wider side; eased over the run-out.
static func wider_of(at: Dictionary) -> float:
	return _most(at, ["wider_l", "wider_r"] if at.has("wider_l") or at.has("wider_r") else ["widened"])


static func higher_of(at: Dictionary) -> float:
	return _most(at, ["higher_l", "higher_r"] if at.has("higher_l") or at.has("higher_r") else ["raised"])


## The bed's shape for the values `at` of a station: basic, widened, or widened and raised (T-320, contract 7).
static func shape_of(at: Dictionary) -> StringName:
	# A section that works its shape out says it itself, with what its sleeper takes; the radii say it for one that does not.
	if at.has("wider_l") or at.has("widened"):
		return SHAPE_RAISED if higher_of(at) > EPS_M else SHAPE_WIDENED if wider_of(at) > EPS_M else SHAPE_BASIC
	var radius := float(at.get(RADIUS, 0.0))
	if float(at.get(SectionParameterGroups.WELDED_RAIL, 0.0)) < 0.5 or radius <= 0.0 or radius >= float(at.get("radius_basic", 0.0)):
		return SHAPE_BASIC
	var widens := float(at.get("bed_widening", 0.0)) > 0.0
	var raises := float(at.get("bed_heaping", 0.0)) > 0.0
	if radius < float(at.get("radius_widened", 0.0)) and raises:
		return SHAPE_RAISED
	return SHAPE_WIDENED if widens else SHAPE_BASIC


## What the bed is on its way to where its shape is changing at the station of `at`: "widened and raised bed, 2.4 of 5 cm wider and 4.8 of
## 10 cm higher"; "" where it has a whole shape.
static func run_out_text(at: Dictionary) -> String:
	var wider := wider_of(at)
	var higher := higher_of(at)
	var parts := PackedStringArray()
	var full := float(at.get("bed_widening", 0.0))
	if wider > EPS_M and wider < full - EPS_M:
		parts.append(TranslationServer.translate("%s of %s cm wider") % [_centimetres(wider), _centimetres(full)])
	full = float(at.get("bed_heaping", 0.0))
	if higher > EPS_M and higher < full - EPS_M:
		parts.append(TranslationServer.translate("%s of %s cm higher") % [_centimetres(higher), _centimetres(full)])
	if parts.is_empty():
		return ""
	var both := parts[0] if parts.size() == 1 else TranslationServer.translate("%s and %s") % [parts[0], parts[1]]
	return "%s, %s" % [shape_title(shape_of(at)), both]


static func _centimetres(metres: float) -> String:
	var text := Fmt.number(metres * 100.0, 1, true).trim_suffix(".0")
	return text.replace(".", Fmt.number(0.5, 1).substr(1, 1))


static func shape_title(shape: StringName) -> String:
	match shape:
		SHAPE_WIDENED:
			return TranslationServer.translate("widened bed")
		SHAPE_RAISED:
			return TranslationServer.translate("widened and raised bed")
	return TranslationServer.translate("basic bed")


## On which sleepers the values `at` ask for an anchor: 0 none, 3 every third, 2 every second, 1 every one, -1 where not even that is enough.
static func anchors_of(at: Dictionary) -> int:
	var radius := float(at.get(RADIUS, 0.0))
	if float(at.get(SectionParameterGroups.WELDED_RAIL, 0.0)) < 0.5 or radius <= 0.0 or radius >= float(at.get("radius_heaped", 0.0)):
		return 0
	for every: int in [3, 2, 1]:
		if radius >= float(at.get("radius_anchor_%d" % every, 0.0)):
			return every
	return -1


## The line under *Welded rail*: the shape, why, and the sleeper anchors the curve needs.
static func shape_text(at: Dictionary) -> String:
	if at.is_empty():
		return ""
	return TranslationServer.translate("At the cursor: %s") % _shape_reason(at) + _anchor_text(at)


static func _shape_reason(at: Dictionary) -> String:
	var radius := float(at.get(RADIUS, 0.0))
	var welded := float(at.get(SectionParameterGroups.WELDED_RAIL, 0.0)) >= 0.5
	var running := run_out_text(at)
	if not running.is_empty():
		return TranslationServer.translate("on the way to the %s") % running
	var shape := shape_of(at)
	if shape != SHAPE_BASIC:
		var limit := float(at.get("radius_widened" if shape == SHAPE_RAISED else "radius_basic", 0.0))
		if radius <= 0.0 or radius >= limit:
			return shape_title(shape)
		return TranslationServer.translate("%s, since the curve's radius is %s, below %s") % [shape_title(shape), Fmt.length_m(radius, 0),
			Fmt.length_m(limit, 0)]
	if not welded:
		return TranslationServer.translate("basic bed, since the track is jointed")
	if radius <= 0.0:
		return TranslationServer.translate("basic bed, since the track is straight")
	if at.has("changes") and float(at["changes"]) < 0.5 and radius < float(at.get("radius_basic", 0.0)):
		return TranslationServer.translate("basic bed, since these sleepers take no wider one")
	return TranslationServer.translate("basic bed, the curve's radius is %s") % Fmt.length_m(radius, 0)


static func _anchor_text(at: Dictionary) -> String:
	match anchors_of(at):
		3:
			return ". " + TranslationServer.translate("Needs an anchor on every third sleeper.")
		2:
			return ". " + TranslationServer.translate("Needs an anchor on every second sleeper.")
		1:
			return ". " + TranslationServer.translate("Needs an anchor on every sleeper.")
		-1:
			return ". " + TranslationServer.translate("Too tight for welded rail.")
	return ""
