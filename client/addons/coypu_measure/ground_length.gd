class_name GroundLength
extends RefCounted
## The true length on the ground beside a measured map length (T-309). The backend computes it with the map's scale in the middle of the
## points (`measure.points`' `ground_length`); it is shown when it differs from the map's horizontal length by more than 1 mm.

const SHOWN_FROM_M := 0.001


## "On the ground 1 000.118 m, 118 mm longer than on the map", or "" when there is nothing to say.
static func line(reply: Dictionary) -> String:
	if reply.get("ground_length") == null:
		return ""
	var ground := float(reply["ground_length"])
	var difference := ground - float(reply.get("horizontal_length", 0.0))
	if absf(difference) <= SHOWN_FROM_M:
		return ""
	var amount := Fmt.number(absf(difference) * 1000.0, 0 if absf(difference) >= 0.01 else 1)
	if difference > 0.0:
		return TranslationServer.translate("On the ground %s, %s mm longer than on the map") % [MeasureText.length(ground), amount]
	return TranslationServer.translate("On the ground %s, %s mm shorter than on the map") % [MeasureText.length(ground), amount]
