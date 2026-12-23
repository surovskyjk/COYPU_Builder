class_name StationField
extends NumberField
## A field that takes a station (T-305). Its value is in metres, as every station is; it shows kilometres with three decimals, "km
## 13.306", and reads every form of [method Fmt.parse_station]. The tooltip gives the forms and the exact value, since the text is
## rounded to the metre and the value is not.

const KM_DECIMALS := 3
const EXACT_DECIMALS := 3

var _given := NAN


## Stores the owner's value. Its own text typed again means that value, not the text's whole metre: the end of a range at 18184.97 m
## shows as "km 18.185", which lies outside the range.
func set_value(new_value: float) -> void:
	_given = new_value
	super(new_value)


func shown_text(v: float) -> String:
	return Fmt.station(v, KM_DECIMALS)


func _plain_of(typed: String) -> String:
	var station := _given if typed.strip_edges() == shown_text(_given) else Fmt.parse_station(typed)
	return exact_text(station) if is_finite(station) else ""


func _get_tooltip(_at_position: Vector2) -> String:
	var lines := PackedStringArray()
	if not tooltip_text.is_empty():
		lines.append(tooltip_text)
	lines.append(tr("Type 13.306 or km 13.306 in kilometres, or 13306 or 13 306 m in metres."))
	if is_valid() and not text.strip_edges().is_empty():
		lines.append(tr("Exactly %s") % Fmt.length_m(value(), EXACT_DECIMALS))
	return "\n".join(lines)
