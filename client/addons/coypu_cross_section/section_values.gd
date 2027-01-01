class_name SectionValues
extends RefCounted
## The texts of a parameter's values and the tables of values along a region (T-321). A value along the track is an expression without
## names, with its unit, as the section file writes it (`1.7 m`, `5 %`, `1:1.5`, `0.5`). [method number_of] reads the simple forms, so the
## graph can place a point and a drag can write one; the backend stays the judge of every value sent.
##
## A table is an array of `{station, value}`, stations rising. Between two points its value runs straight in the evaluated number, and it
## stays before the first and after the last point (T-320, contract 2): [method value_at] is that rule, for the graph and the numbers beside
## it. Nothing else is computed here.

const UNITS := {"m": 1.0, "mm": 0.001, "cm": 0.01, "km": 1000.0, "%": 0.01, "‰": 0.001, "kg": 1.0, "kg/m": 1.0, "": 1.0}
## Two points of a table stand at least this far apart.
const MIN_STEP_M := 0.001
## A mass per metre in the file's language, which has no unit of its own for it.
const PER_METRE := "kg / 1 m"

static var _simple: RegEx
static var _term: RegEx
static var _per_metre: RegEx


static func _regex() -> void:
	if _simple == null:
		const UNIT := "(kg\\s*/\\s*(?:1\\s*)?m|km|mm|cm|m|kg|%|‰)"
		_simple = RegEx.create_from_string("^\\s*([-+]?)\\s*(1\\s*:\\s*)?([0-9]+(?:\\.[0-9]+)?|\\.[0-9]+)\\s*" + UNIT + "?\\s*$")
		_term = RegEx.create_from_string("\\s*([-+]?)\\s*([0-9.:]+\\s*" + UNIT.replace("(kg", "(?:kg") + "?)\\s*")
		_per_metre = RegEx.create_from_string("kg\\s*/\\s*(1\\s*)?m\\s*$")


## `text` as it is stored: a decimal comma of a plain number read as a point ("1,7 m" is "1.7 m"), a mass per metre as the file's language
## writes it ("60 kg/m" is "60 kg / 1 m"), else as typed.
static func stored(text: String) -> String:
	_regex()
	var body := text.strip_edges().replace(Fmt.MINUS, "-")
	if body.contains(",") and not body.contains("("):
		body = body.replace(",", ".")
	return _per_metre.sub(body, PER_METRE)


## `text` as a field shows it: a plain number with the active locale's decimal separator, any other expression as the file holds it.
static func shown(text: String) -> String:
	if is_nan(number_of(text)) or text.contains("("):
		return text
	return _per_metre.sub(text, "kg/m").replace(".", Fmt.number(0.5, 1).substr(1, 1))


## The unit of the plain value `text` as [constant UNITS] names it; "" for a plain number, a slope and anything else.
static func symbol_of(text: String) -> String:
	_regex()
	var hit := _simple.search(stored(text))
	return _symbol(hit) if hit != null else _unit_of_first(stored(text))


static func _symbol(hit: RegExMatch) -> String:
	return "kg/m" if hit.get_string(4).contains("/") else hit.get_string(4)


static func is_slope(text: String) -> bool:
	_regex()
	var hit := _simple.search(stored(text))
	return hit != null and not hit.get_string(2).is_empty()


## What a unit measures: a length, a mass, a mass per metre, or a plain number.
static func kind_of(symbol: String) -> StringName:
	return &"length" if symbol in ["m", "mm", "cm", "km"] else &"number" if symbol in ["", "%", "‰"] else StringName(symbol)


## The number `text` names, in SI units (a slope `1:n` is 1/n), or NAN when it is not a sum of plain values with units.
static func number_of(text: String) -> float:
	_regex()
	var body := stored(text)
	var hit := _simple.search(body)
	if hit != null:
		return _number(hit)
	var sum := 0.0
	var at := 0
	var terms := 0
	while at < body.length():
		var part := _term.search(body, at)
		if part == null or part.get_start() != at or part.get_end() == at or terms > 0 and part.get_string(1).is_empty():
			return NAN
		hit = _simple.search(part.get_string())
		if hit == null or _symbol(hit) != _unit_of_first(body):
			return NAN
		sum += _number(hit)
		terms += 1
		at = part.get_end()
	return sum if terms > 0 else NAN


static func _unit_of_first(body: String) -> String:
	var part := _term.search(body)
	var hit := _simple.search(part.get_string()) if part != null else null
	return _symbol(hit) if hit != null else ""


static func _number(hit: RegExMatch) -> float:
	var number := hit.get_string(3).to_float()
	if not hit.get_string(2).is_empty():
		if number <= 0.0 or not hit.get_string(4).is_empty():
			return NAN
		number = 1.0 / number
	number *= float(UNITS[_symbol(hit)])
	return -number if hit.get_string(1) == "-" else number


## `value` (SI) written as `like` is: in its unit, or as a slope `1:n`. Without a usable `like`, in the SI unit `unit`, as the backend names
## it (`m`, `m^-1 kg`). What this gives is always an expression of the file's language.
static func text_like(value: float, like: String, unit: String, places := 6) -> String:
	_regex()
	var hit := _simple.search(stored(like))
	if hit != null and not hit.get_string(2).is_empty() and value > 0.0:
		return "1:%s" % _trimmed(1.0 / value, mini(places, 4))
	var symbol := _symbol(hit) if hit != null and hit.get_string(2).is_empty() else ""
	if symbol.is_empty():
		symbol = "kg/m" if unit == "m^-1 kg" else unit
	if not UNITS.has(symbol):
		return _by_factors(value, symbol)
	return ("%s %s" % [_trimmed(value / float(UNITS[symbol]), places), PER_METRE if symbol == "kg/m" else symbol]).strip_edges()


## A value whose unit the language has no name for (`m^2 kg`): the number times each base unit's power.
static func _by_factors(value: float, unit: String) -> String:
	var parts := PackedStringArray([_trimmed(value, 6)])
	for factor in unit.split(" ", false):
		parts.append("(1 %s)^%s" % [factor.get_slice("^", 0), factor.get_slice("^", 1)] if factor.contains("^") else "1 %s" % factor)
	return " * ".join(parts)


static func _trimmed(value: float, decimals: int) -> String:
	var text := Fmt.number(value, decimals, true)
	return text.rstrip("0").rstrip(".") if text.contains(".") else text


## The value of a parameter as a person reads it: "1.725 m", "1:1.5", "5 %", in the form of `like` and with four decimals at most.
static func label(value: float, like: String, unit: String) -> String:
	return shown(text_like(value, like, unit, 4))


# --- tables ------------------------------------------------------------------------------------------------------

## The table's numbers: one `Vector2`-like pair `[station, value]` per point, as doubles; empty when a value cannot be read here.
static func numbers(points: Array) -> Array:
	var out: Array = []
	for point: Dictionary in points:
		var value := number_of(String(point.get("value", "")))
		if is_nan(value):
			return []
		out.append([float(point.get("station", 0.0)), value])
	return out


## The value of the table `pairs` ([method numbers]) at `station`: straight between two points, constant beyond the ends. NAN without points.
static func value_at(pairs: Array, station: float) -> float:
	if pairs.is_empty() or is_nan(station):
		return NAN
	if station <= float(pairs[0][0]):
		return float(pairs[0][1])
	for i in range(1, pairs.size()):
		if station <= float(pairs[i][0]):
			var from := float(pairs[i - 1][0])
			var t := (station - from) / (float(pairs[i][0]) - from)
			return lerpf(float(pairs[i - 1][1]), float(pairs[i][1]), t)
	return float(pairs[pairs.size() - 1][1])


## Whether `station` lies between two points of different values.
static func is_changing(pairs: Array, station: float) -> bool:
	for i in range(1, pairs.size()):
		if station > float(pairs[i - 1][0]) and station < float(pairs[i][0]):
			return not is_equal_approx(float(pairs[i - 1][1]), float(pairs[i][1]))
	return false


## `points` with one point at `station`, replacing a point that stands there already; sorted.
static func with_point(points: Array, station: float, value: String) -> Array:
	var out := points.filter(func(point: Dictionary) -> bool: return absf(float(point["station"]) - station) >= MIN_STEP_M)
	out.append({"station": station, "value": value})
	out.sort_custom(func(a: Dictionary, b: Dictionary) -> bool: return float(a["station"]) < float(b["station"]))
	return out


## `points` with the point `(station, value)` replaced by `(to_station, to_value)`, sorted; null when the table no longer holds it.
static func replaced(points: Array, station: float, value: String, to_station: float, to_value: String) -> Variant:
	var at := _index_of(points, station, value)
	if at < 0:
		return null
	var out := points.duplicate(true)
	out[at] = {"station": to_station, "value": to_value}
	out.sort_custom(func(a: Dictionary, b: Dictionary) -> bool: return float(a["station"]) < float(b["station"]))
	return out


## `points` without the point `(station, value)`; null when the table no longer holds it.
static func without(points: Array, station: float, value: String) -> Variant:
	var at := _index_of(points, station, value)
	if at < 0:
		return null
	var out := points.duplicate(true)
	out.remove_at(at)
	return out


static func _index_of(points: Array, station: float, value: String) -> int:
	for index in points.size():
		if float((points[index] as Dictionary)["station"]) == station and String((points[index] as Dictionary)["value"]) == value:
			return index
	return -1


## `points` with one more at `station`, with the value the table has there (`like` when it holds none).
static func with_point_on(points: Array, station: float, like: String, unit: String) -> Array:
	var said := ChangeAlong.said_at(points, station, unit)
	return with_point(points, station, said if not said.is_empty() else like)


## `points` with one more: 20 m after the last one in the region from `from` to `to`, or half way to its end when that is nearer; where no
## room is left there, in the middle of the longest gap. A table may go past the region, as after a split; the new point never does.
static func with_one_more(points: Array, from: float, to: float, like: String, unit: String) -> Array:
	var stops: Array = [from]
	for point: Dictionary in points:
		if float(point["station"]) > from and float(point["station"]) < to:
			stops.append(float(point["station"]))
	var last := float(stops[-1])
	var station := last + minf(20.0, (to - last) * 0.5)
	if to - last < 1.0 or points.any(func(point: Dictionary) -> bool: return float(point["station"]) == to):
		stops.append(to)
		var longest := 0.0
		for index in range(1, stops.size()):
			if float(stops[index]) - float(stops[index - 1]) > longest:
				longest = float(stops[index]) - float(stops[index - 1])
				station = float(stops[index - 1]) + longest * 0.5
		if longest < 2.0 * MIN_STEP_M:
			return points.duplicate(true)
	return with_point_on(points, station, like, unit)


# --- a region's parameters -----------------------------------------------------------------------------------------

static func overrides_of(region: Dictionary) -> Dictionary:
	return region.get("parameter_overrides", {}) if region.get("parameter_overrides") is Dictionary else {}


static func profiles_of(region: Dictionary) -> Dictionary:
	return region.get("parameter_profiles", {}) if region.get("parameter_profiles") is Dictionary else {}


## `regions` with region `index`'s `parameter` taken from the section (`text` blank, no `points`), the same along the region (`text`), or
## changing along the track (`points`): never two of them at once. Empty when `index` names no region.
static func with_parameter(regions: Array, index: int, parameter: String, text: String, points: Array = []) -> Array:
	if index < 0 or index >= regions.size():
		return []
	var out := regions.duplicate(true)
	var region: Dictionary = out[index]
	var overrides := overrides_of(region).duplicate()
	var profiles := profiles_of(region).duplicate(true)
	overrides.erase(parameter)
	profiles.erase(parameter)
	if not points.is_empty():
		profiles[parameter] = points
	elif not text.strip_edges().is_empty():
		overrides[parameter] = stored(text)
	region["parameter_overrides"] = overrides
	if profiles.is_empty():
		region.erase("parameter_profiles")
	else:
		region["parameter_profiles"] = profiles
	return out
