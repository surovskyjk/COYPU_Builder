class_name ClockText
extends RefCounted
## The times of a timetable as they are typed and shown (T-311): seconds from midnight of the service day, up to 30 h, so 25:10 is ten past one
## of the next night. `630`, `6:30`, `6.30` and `6,30` are half past six, `6` is six, and seconds go after the minutes, `6:30:20`.

const DAY_END_S := 108000.0
const NO_TIME := NAN
## What stands for a stop passed by, as printed timetables have it.
const PASSED := "|"
const _PASSED_WORDS: Array[String] = ["|", "-", "–", "—", "‖"]


## The seconds a text names, or [constant NO_TIME].
static func parse(text: String) -> float:
	var body := text.strip_edges()
	if body.is_empty():
		return NO_TIME
	for sign_: String in [".", ",", ";"]:
		body = body.replace(sign_, ":")
	var parts := body.split(":")
	for part: String in parts:
		if not _is_digits(part):
			return NO_TIME
	var hours := 0
	var minutes := 0
	var seconds := 0
	match parts.size():
		1:
			if body.length() > 4:
				return NO_TIME
			hours = body.to_int() if body.length() <= 2 else body.left(-2).to_int()
			minutes = 0 if body.length() <= 2 else body.right(2).to_int()
		2, 3:
			if parts[0].length() > 2 or parts[1].length() != 2 or parts.size() == 3 and parts[2].length() != 2:
				return NO_TIME
			hours = parts[0].to_int()
			minutes = parts[1].to_int()
			seconds = parts[2].to_int() if parts.size() == 3 else 0
		_:
			return NO_TIME
	if minutes > 59 or seconds > 59:
		return NO_TIME
	var out := hours * 3600.0 + minutes * 60.0 + seconds
	return out if out <= DAY_END_S else NO_TIME


## A time as the tables show it: "6:30", and "6:30:20" when it has seconds.
static func text(seconds: float) -> String:
	if is_nan(seconds):
		return ""
	var whole := maxi(roundi(seconds), 0)
	if whole % 60 == 0:
		return "%d:%02d" % [whole / 3600, (whole / 60) % 60]
	return "%d:%02d:%02d" % [whole / 3600, (whole / 60) % 60, whole % 60]


static func is_passed(typed: String) -> bool:
	return _PASSED_WORDS.has(typed.strip_edges())


## Whether a text moves a time: a sign and an amount.
static func is_shift(typed: String) -> bool:
	return not is_nan(parse_shift(typed))


## The seconds a text such as "+5" (minutes), "-1:30" (hours and minutes) or "+30s" moves a time by, or NAN.
static func parse_shift(typed: String) -> float:
	var body := typed.strip_edges().replace("−", "-")
	if body.length() < 2 or not (body[0] == "+" or body[0] == "-"):
		return NAN
	var way := -1.0 if body[0] == "-" else 1.0
	body = body.substr(1).strip_edges()
	if body.ends_with("s"):
		var amount := body.trim_suffix("s").strip_edges()
		return way * amount.to_int() if _is_digits(amount) and amount.length() <= 6 else NAN
	if _is_digits(body):
		return way * 60.0 * body.to_int() if body.length() <= 4 else NAN
	var clock := parse(body)
	return way * clock if not is_nan(clock) else NAN


## The seconds of a running time in minutes: "2", "1.5", "1,5" or "1:30". NAN when it is none, or longer than a day.
static func parse_minutes(typed: String) -> float:
	var body := typed.strip_edges().replace(",", ".")
	var out := NAN
	if body.contains(":"):
		var parts := body.split(":")
		if parts.size() == 2 and _is_digits(parts[0]) and _is_digits(parts[1]) and parts[1].length() == 2 and parts[1].to_int() < 60:
			out = parts[0].to_int() * 60.0 + parts[1].to_int()
	elif body.is_valid_float() and not body.begins_with("-") and not body.begins_with("+"):
		out = roundf(body.to_float() * 60.0)
	return out if not is_nan(out) and out <= 86400.0 else NAN


## A running time in minutes: "2", and "1:30" when it has seconds.
static func minutes_text(seconds: float) -> String:
	var whole := maxi(roundi(seconds), 0)
	return str(whole / 60) if whole % 60 == 0 else "%d:%02d" % [whole / 60, whole % 60]


static func _is_digits(part: String) -> bool:
	if part.is_empty():
		return false
	for i in part.length():
		if part[i] < "0" or part[i] > "9":
			return false
	return true
