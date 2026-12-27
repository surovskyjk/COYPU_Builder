class_name CableChecks
extends RefCounted
## The names and the sentences of the cables' checks in the check run (T-317, F459). [ChecksSession] reads them beside its own and the
## building checks', so an issue of a cable shows in the issue list and in the report as any other does. Every value and limit is the
## backend's; `route` is the route's name.

const KEY_PREFIX := "check."
const ID_PREFIX := "cable."
## The checks that compare no value with a limit.
const WITHOUT_VALUE: Array[String] = ["cable.missing_end", "cable.missing_track", "cable.across_structure"]


## Whether `check` (a check's id, or an issue's key) is one of the cables'.
static func is_cable(check: String) -> bool:
	return check.trim_prefix(KEY_PREFIX).begins_with(ID_PREFIX)


static func has_no_value(check: String) -> bool:
	return WITHOUT_VALUE.has(check)


## The sentence template of a check's key, or "" for a check that is not one of these.
static func template_of(key: String) -> String:
	match key.trim_prefix(KEY_PREFIX):
		"cable.shallow":
			return TranslationServer.translate("The cables of {route} lie too shallow at {at}")
		"cable.too_close":
			return TranslationServer.translate("The cables {cable} and {other} run too close to each other at {at}")
		"cable.near_track":
			return TranslationServer.translate("{route} runs too close to the axis of a track at {at}")
		"cable.near_foundation":
			return TranslationServer.translate("{route} passes too close to the foundation of {object} at {at}")
		"cable.missing_end":
			return TranslationServer.translate("The cable {cable} of {route} has no object at one end")
		"cable.missing_track":
			return TranslationServer.translate("Piece {piece} of {route} has lost its track or its stations")
		"cable.across_structure":
			return TranslationServer.translate("{route} runs in the ground through {structure} at {at}")
	return ""


## The name of a check, or the check's id when it is not one of these.
static func title(check: String) -> String:
	match check:
		"cable.shallow":
			return TranslationServer.translate("Cover of the cables")
		"cable.too_close":
			return TranslationServer.translate("Power cables beside signalling and telecom cables")
		"cable.near_track":
			return TranslationServer.translate("Buried cables beside a track")
		"cable.near_foundation":
			return TranslationServer.translate("Buried cables beside foundations")
		"cable.missing_end":
			return TranslationServer.translate("Cables without an end")
		"cable.missing_track":
			return TranslationServer.translate("Cable routes that lost their track")
		"cable.across_structure":
			return TranslationServer.translate("Buried cables through a bridge or a tunnel")
	return check
