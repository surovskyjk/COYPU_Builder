class_name Fmt
extends RefCounted
## Every number, length, station, speed, time and count the client shows (ADR 0019, T-168). The decimal separator
## comes from the active locale; English output is the output the client always had. A unit after a number (m, km/h,
## s, %) is written by the caller, not translated. set_decimal_separator() is the test locale's hook.

const GROUP_SEPARATOR := " "
const COMMA_LANGUAGES := ["cs", "sk", "de", "fr", "pl", "ru", "es", "it", "nl", "pt"]
## The `bias_minutes` of [method local_time] that means the system's own offset from UTC.
const SYSTEM_BIAS := -100000

static var _separator_override := ""
## The system's offset from UTC by date: since which unix second each holds, ascending, and its minutes ([method set_utc_offsets]).
static var _offsets_since := PackedInt64Array()
static var _offsets_minutes := PackedInt32Array()


## Replaces the decimal separator for the rest of the run; an empty string restores the locale's own.
static func set_decimal_separator(separator: String) -> void:
	_separator_override = separator


static func _decimal_separator() -> String:
	if not _separator_override.is_empty():
		return _separator_override
	var language := TranslationServer.get_locale().get_slice("_", 0).to_lower()
	return "," if COMMA_LANGUAGES.has(language) else "."


## A number with `decimals` fixed decimals: number(2.5, 2) is "2.50". With a negative `decimals` the number is shown as
## it is, without trailing zeros: number(2.5, -1) is "2.5", number(60.0, -1) is "60". `machine` keeps "." as the decimal
## point, for a text field that reads the text back: number(2.5, 1, true) is "2.5" in every locale. A value that rounds to nought has no sign: number(-0.001, 1) is "0.0".
static func number(value: float, decimals: int, machine := false) -> String:
	var text: String
	if decimals < 0:
		text = String.num(value)
		if text.contains("."):
			text = text.rstrip("0").rstrip(".")
	else:
		text = ("%." + str(decimals) + "f") % value
	if text.begins_with("-") and text.trim_prefix("-").replace(".", "").replace("0", "").is_empty():
		text = text.trim_prefix("-")
	return text if machine else text.replace(".", _decimal_separator())


## A length in metres with a fixed number of decimals: length_m(12.345) is "12.35 m".
static func length_m(value: float, decimals := 2) -> String:
	return number(value, decimals) + " m"


## A chainage: `station_m` in metres, shown in km with `decimals` decimals (three by default, metres; six is the millimetre):
## station(13450.0) is "km 13.450", station(13450.0, 6) is "km 13.450000".
static func station(station_m: float, decimals := 3) -> String:
	return "km " + number(station_m / 1000.0, decimals)


## The station a text names, in metres, or NAN: the one parser of every field that takes a station (T-305). With a unit the text is
## in it: "km 13.306", "13.306 km", "13 306 m". Without one a whole number is metres ("13306"), and one with decimals is kilometres
## ("13.306"), unless four or more digits stand before them ("13306.5"), which no line's kilometres have. Spaces part the thousands,
## and a comma is a decimal separator, as a point is.
static func parse_station(text: String) -> float:
	var body := text.strip_edges().to_lower()
	for space: String in [" ", "\u00a0", "\u202f", "\u2009"]:
		body = body.replace(space, "")
	body = body.replace(",", ".").replace("\u2212", "-")
	var in_km := body.begins_with("km") or body.ends_with("km")
	var in_m := not in_km and body.ends_with("m")
	body = body.trim_prefix("km").trim_suffix("km") if in_km else body.trim_suffix("m")
	if not body.is_valid_float():
		return NAN
	var point := body.find(".")
	if not in_km and not in_m:
		in_km = point >= 0 and body.substr(0, point).trim_prefix("-").trim_prefix("+").length() < 4
	return roundf(body.to_float() * 1.0e9) / 1.0e6 if in_km else body.to_float()


## A speed given in metres per second, in km/h with one decimal: speed_kmh(20.0) is "72.0 km/h".
static func speed_kmh(metres_per_second: float) -> String:
	return number(maxf(metres_per_second, 0.0) * 3.6, 1) + " km/h"


## A time of a playback position: "m:ss.s" below an hour, "h:mm:ss" from one hour up, the tenth rounded. With `whole`,
## whole seconds rounded down, as an axis label shows them: duration(59.9, true) is "0:59".
static func duration(seconds: float, whole := false) -> String:
	if whole:
		var seconds_whole := maxi(int(floorf(maxf(seconds, 0.0))), 0)
		if seconds_whole >= 3600:
			return "%d:%02d:%02d" % [seconds_whole / 3600, (seconds_whole / 60) % 60, seconds_whole % 60]
		return "%d:%02d" % [seconds_whole / 60, seconds_whole % 60]
	var tenths := maxi(roundi(maxf(seconds, 0.0) * 10.0), 0)
	if tenths >= 36000:
		var whole_seconds := tenths / 10
		return "%d:%02d:%02d" % [whole_seconds / 3600, (whole_seconds / 60) % 60, whole_seconds % 60]
	var minutes := tenths / 600
	var rest := tenths % 600
	return "%d:%02d%s%d" % [minutes, rest / 10, _decimal_separator(), rest % 10]


## A count as a plain integer: count(2140) is "2140". With `grouped`, a space between each group of three digits:
## count(2140, true) is "2 140". Only the change report groups its counts; the other counts were never grouped.
static func count(amount: int, grouped := false) -> String:
	if not grouped:
		return str(amount)
	var digits := str(absi(amount))
	var text := ""
	for index in digits.length():
		if index > 0 and (digits.length() - index) % 3 == 0:
			text += GROUP_SEPARATOR
		text += digits[index]
	return "-" + text if amount < 0 else text


## Takes the system's offsets from UTC by date (T-400), as the backend's hello brings them: pairs of the unix second an offset holds from
## and its minutes, oldest first. The engine itself knows only the offset of today.
static func set_utc_offsets(pairs: Array) -> void:
	_offsets_since.clear()
	_offsets_minutes.clear()
	for pair: Array in pairs:
		_offsets_since.append(int(pair[0]))
		_offsets_minutes.append(int(pair[1]))


## The system's offset from UTC in minutes at the time `unix`. Without the offsets by date, or when they are not of the zone the system
## is in at `now` (it was changed while the app runs), the offset of today. `now` and `today` are a test's hooks.
static func system_bias(unix: int, now: int = int(Time.get_unix_time_from_system()), today: int = SYSTEM_BIAS) -> int:
	if today == SYSTEM_BIAS:
		today = int(Time.get_time_zone_from_system().get("bias", 0))
	if _offsets_since.is_empty() or _offset_at(now) != today:
		return today
	return _offset_at(unix)


static func _offset_at(unix: int) -> int:
	return _offsets_minutes[maxi(_offsets_since.bsearch(unix, false) - 1, 0)]


## An ISO 8601 UTC time as the user's local date and time to the minute (T-182): local_time("2026-12-10T13:05:00+00:00", 60) is
## "2026-12-10 14:05". `bias_minutes` is the offset from UTC (a test's hook); left out, the system's own at that time is used, in summer
## and in winter ([method system_bias]). A text that is not such a time is returned as it is.
static func local_time(iso: String, bias_minutes: int = SYSTEM_BIAS) -> String:
	if iso.length() < 19 or iso[4] != "-" or iso[10] != "T":
		return iso
	var unix := Time.get_unix_time_from_datetime_string(iso.substr(0, 19))
	var bias := system_bias(unix) if bias_minutes == SYSTEM_BIAS else bias_minutes
	var local := Time.get_datetime_dict_from_unix_time(unix + bias * 60)
	return "%04d-%02d-%02d %02d:%02d" % [local["year"], local["month"], local["day"], local["hour"], local["minute"]]
